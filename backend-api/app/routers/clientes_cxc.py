from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.database import get_db, lock_query
from app.core.financial import round2
from app.core.security import get_client_ip, get_current_user, is_admin
from app.models.models import AbonoCxc, Cliente, CorteCaja, CuentaPorCobrar, Usuario
from app.services.audit_service import registrar_auditoria

router = APIRouter(prefix="/api/v1", tags=["Clientes y Cuentas por Cobrar (RF-07)"])


class ClienteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre: str = Field(..., min_length=2, max_length=150)
    tipo_documento: Literal["ConsumidorFinal", "DUI", "NIT"] = "DUI"
    documento: str | None = Field(default=None, max_length=30)
    nrc: str | None = Field(default=None, max_length=25)
    telefono: str | None = Field(default=None, max_length=25)
    correo: str | None = Field(default=None, max_length=150)
    direccion: str | None = Field(default=None, max_length=300)
    permite_credito: bool = False
    limite_credito: Decimal = Field(default=Decimal("0.00"), ge=0, le=Decimal("1000000.00"))
    dias_credito: int = Field(default=30, ge=0, le=365)


class AbonoCxcIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    monto: Decimal = Field(..., gt=0, le=Decimal("1000000.00"))
    metodo_pago: Literal["Efectivo", "Transferencia", "Tarjeta"] = "Efectivo"
    referencia: str | None = Field(default=None, max_length=100)
    notas: str | None = Field(default=None, max_length=300)


@router.get("/clientes")
def listar_clientes(db: Session = Depends(get_db), _: Usuario = Depends(get_current_user)):
    rows = db.query(Cliente).filter(Cliente.estado == True).order_by(Cliente.nombre).all()
    return [
        {
            "id_cliente": c.id_cliente,
            "nombre": c.nombre,
            "tipo_documento": c.tipo_documento,
            "documento": c.documento,
            "telefono": c.telefono,
            "correo": c.correo,
            "direccion": c.direccion,
            "permite_credito": c.permite_credito,
            "limite_credito": c.limite_credito,
            "dias_credito": c.dias_credito,
        }
        for c in rows
    ]


@router.post("/clientes", status_code=201)
def crear_cliente(
    payload: ClienteIn,
    request: Request,
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_current_user),
):
    permite = payload.permite_credito and is_admin(user)
    cli = Cliente(
        nombre=payload.nombre.strip(),
        tipo_documento=payload.tipo_documento,
        documento=payload.documento,
        nrc=payload.nrc,
        telefono=payload.telefono,
        correo=payload.correo,
        direccion=payload.direccion,
        permite_credito=permite,
        limite_credito=round2(payload.limite_credito) if permite else Decimal("0.00"),
        dias_credito=payload.dias_credito,
        estado=True,
    )
    db.add(cli)
    db.flush()
    registrar_auditoria(
        db,
        user,
        "CREAR_CLIENTE",
        "Cliente",
        cli.id_cliente,
        {"nombre": cli.nombre, "permite_credito": cli.permite_credito},
        ip_origen=get_client_ip(request),
    )
    db.commit()
    db.refresh(cli)
    return {"id_cliente": cli.id_cliente, "nombre": cli.nombre, "permite_credito": cli.permite_credito}


@router.get("/cxc")
def listar_cxc(db: Session = Depends(get_db), _: Usuario = Depends(get_current_user)):
    rows = db.query(CuentaPorCobrar).order_by(CuentaPorCobrar.fecha_vencimiento.asc()).all()
    return [
        {
            "id_cxc": c.id_cxc,
            "num_comprobante": c.venta.num_comprobante if c.venta else "",
            "cliente": c.cliente.nombre if c.cliente else "",
            "monto_total": c.monto_total,
            "monto_pagado": c.monto_pagado,
            "saldo_pendiente": c.saldo_pendiente,
            "fecha_vencimiento": c.fecha_vencimiento,
            "estado": c.estado,
        }
        for c in rows
    ]


@router.post("/cxc/{id_cxc}/abonos", status_code=201)
def registrar_abono_cxc(
    id_cxc: int,
    payload: AbonoCxcIn,
    request: Request,
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_current_user),
):
    cxc = lock_query(db.query(CuentaPorCobrar).filter(CuentaPorCobrar.id_cxc == id_cxc), db).first()
    if not cxc:
        raise HTTPException(status_code=404, detail="Cuenta por cobrar no encontrada.")
    if cxc.estado in ("Pagada", "Anulada"):
        raise HTTPException(status_code=400, detail=f"Esta cuenta se encuentra en estado '{cxc.estado}'.")

    monto = round2(payload.monto)
    if monto > Decimal(cxc.saldo_pendiente):
        raise HTTPException(status_code=400, detail="El abono excede el saldo pendiente.")

    corte = db.query(CorteCaja).filter(CorteCaja.id_usuario == user.id_usuario, CorteCaja.estado == "Abierta").first()
    # A-07: Abonos en efectivo exigen turno de caja abierto para no perder control de arqueo
    if payload.metodo_pago == "Efectivo" and not corte:
        raise HTTPException(status_code=400, detail="Debe abrir un turno de caja antes de recibir abonos en efectivo.")

    db.add(
        AbonoCxc(
            id_cxc=cxc.id_cxc,
            id_corte=corte.id_corte if corte else None,
            id_usuario=user.id_usuario,
            monto=monto,
            metodo_pago=payload.metodo_pago,
            referencia=payload.referencia,
            notas=payload.notas,
            es_anticipo_inicial=False,
        )
    )
    cxc.monto_pagado = round2(Decimal(cxc.monto_pagado) + monto)
    cxc.saldo_pendiente = round2(Decimal(cxc.monto_total) - Decimal(cxc.monto_pagado))
    cxc.estado = "Pagada" if cxc.saldo_pendiente == 0 else "Parcial"
    registrar_auditoria(
        db,
        user,
        "REGISTRAR_ABONO_CXC",
        "CuentaPorCobrar",
        cxc.id_cxc,
        {"monto": str(monto), "metodo": payload.metodo_pago, "saldo_pendiente": str(cxc.saldo_pendiente)},
        ip_origen=get_client_ip(request),
    )
    db.commit()
    return {"id_cxc": cxc.id_cxc, "saldo_pendiente": cxc.saldo_pendiente, "estado": cxc.estado}
