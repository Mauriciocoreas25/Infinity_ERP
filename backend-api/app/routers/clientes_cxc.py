from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.financial import round2
from app.core.security import get_current_user, require_admin
from app.models.models import AbonoCxc, Cliente, CorteCaja, CuentaPorCobrar, Usuario

router = APIRouter(prefix="/api/v1", tags=["Clientes y Cuentas por Cobrar (RF-07)"])


class ClienteIn(BaseModel):
    nombre: str = Field(..., min_length=2, max_length=150)
    tipo_documento: Literal["ConsumidorFinal", "DUI", "NIT"] = "DUI"
    documento: str | None = None
    nrc: str | None = None
    telefono: str | None = None
    correo: str | None = None
    direccion: str | None = None
    permite_credito: bool = False
    limite_credito: Decimal = Field(default=Decimal("0.00"), ge=0)
    dias_credito: int = Field(default=30, ge=0)


class AbonoCxcIn(BaseModel):
    monto: Decimal = Field(..., gt=0)
    metodo_pago: Literal["Efectivo", "Transferencia", "Tarjeta"] = "Efectivo"
    referencia: str | None = None
    notas: str | None = None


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
def crear_cliente(payload: ClienteIn, db: Session = Depends(get_db), user: Usuario = Depends(get_current_user)):
    # Solo Admin puede autorizar línea de crédito
    permite = payload.permite_credito and (user.rol and user.rol.nombre == "Admin")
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
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_current_user),
):
    cxc = db.query(CuentaPorCobrar).filter(CuentaPorCobrar.id_cxc == id_cxc).first()
    if not cxc:
        raise HTTPException(status_code=404, detail="Cuenta por cobrar no encontrada.")
    if cxc.estado == "Pagada":
        raise HTTPException(status_code=400, detail="Esta cuenta ya se encuentra pagada.")

    monto = round2(payload.monto)
    if monto > Decimal(cxc.saldo_pendiente):
        raise HTTPException(status_code=400, detail="El abono excede el saldo pendiente.")

    corte = db.query(CorteCaja).filter(CorteCaja.id_usuario == user.id_usuario, CorteCaja.estado == "Abierta").first()

    db.add(
        AbonoCxc(
            id_cxc=cxc.id_cxc,
            id_corte=corte.id_corte if corte else None,
            id_usuario=user.id_usuario,
            monto=monto,
            metodo_pago=payload.metodo_pago,
            referencia=payload.referencia,
            notas=payload.notas,
        )
    )
    cxc.monto_pagado = round2(Decimal(cxc.monto_pagado) + monto)
    cxc.saldo_pendiente = round2(Decimal(cxc.monto_total) - Decimal(cxc.monto_pagado))
    cxc.estado = "Pagada" if cxc.saldo_pendiente == 0 else "Parcial"
    db.commit()
    return {"id_cxc": cxc.id_cxc, "saldo_pendiente": cxc.saldo_pendiente, "estado": cxc.estado}
