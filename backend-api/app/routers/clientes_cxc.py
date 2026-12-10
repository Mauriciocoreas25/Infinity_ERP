from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.catalogos_mh import get_desc_actividad, is_valid_depto_muni, validar_correo_dte
from app.core.database import get_db, lock_query
from app.core.financial import round2
from app.core.security import get_client_ip, get_current_user, is_admin, require_admin
from app.models.models import AbonoCxc, Cliente, CorteCaja, CuentaPorCobrar, Usuario
from app.services.audit_service import registrar_auditoria

router = APIRouter(prefix="/api/v1", tags=["Clientes y Cuentas por Cobrar (RF-07)"])


class ClienteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre: str = Field(..., min_length=2, max_length=150)
    nombre_comercial: str | None = Field(default=None, max_length=150)
    tipo_documento: Literal["ConsumidorFinal", "DUI", "NIT"] = "DUI"
    tipo_documento_mh: Literal["13", "36", "02", "03", "37"] | None = None
    documento: str | None = Field(default=None, max_length=30)
    nrc: str | None = Field(default=None, max_length=25)
    cod_actividad: str | None = Field(default=None, max_length=10)
    desc_actividad: str | None = Field(default=None, max_length=200)
    cod_departamento: str | None = Field(default=None, max_length=4)
    cod_municipio: str | None = Field(default=None, max_length=4)
    es_contribuyente: bool = False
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
            "nombre_comercial": c.nombre_comercial,
            "tipo_documento": c.tipo_documento,
            "tipo_documento_mh": c.tipo_documento_mh,
            "documento": c.documento,
            "nrc": c.nrc,
            "cod_actividad": c.cod_actividad,
            "desc_actividad": c.desc_actividad or c.giro,
            "cod_departamento": c.cod_departamento,
            "cod_municipio": c.cod_municipio,
            "es_contribuyente": c.es_contribuyente,
            "telefono": c.telefono,
            "correo": c.correo,
            "direccion": c.direccion,
            "tiene_cuenta_web": c.clave_hash is not None,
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
    if (payload.cod_departamento or payload.cod_municipio) and not is_valid_depto_muni(
        payload.cod_departamento, payload.cod_municipio
    ):
        raise HTTPException(status_code=400, detail="Departamento o municipio inválido (CAT-012/CAT-013).")

    correo_ok, correo_clean, correo_err = validar_correo_dte(payload.correo)
    if not correo_ok:
        raise HTTPException(status_code=400, detail=correo_err)
    if correo_clean and db.query(Cliente).filter(Cliente.correo == correo_clean).first():
        raise HTTPException(status_code=409, detail="Ya existe un cliente registrado con ese correo electrónico.")

    doc_digits = "".join(ch for ch in (payload.documento or "") if ch.isdigit())
    tipo_doc_mh = payload.tipo_documento_mh
    tipo_doc_leg = payload.tipo_documento
    if len(doc_digits) == 14:
        # Un documento de 14 dígitos en El Salvador siempre corresponde a NIT (CAT-022 = 36)
        tipo_doc_mh = "36"
        tipo_doc_leg = "NIT"
    elif not tipo_doc_mh and doc_digits:
        tipo_doc_mh = "36" if (payload.tipo_documento == "NIT" or payload.es_contribuyente) else "13"

    desc_act = get_desc_actividad(payload.cod_actividad, payload.desc_actividad)
    permite = payload.permite_credito and is_admin(user)
    cli = Cliente(
        nombre=payload.nombre.strip(),
        nombre_comercial=payload.nombre_comercial.strip() if payload.nombre_comercial else None,
        tipo_documento=tipo_doc_leg,
        tipo_documento_mh=tipo_doc_mh,
        documento=payload.documento.strip() if payload.documento else None,
        nrc=payload.nrc.strip() if payload.nrc else None,
        giro=desc_act,
        cod_actividad=payload.cod_actividad.strip() if payload.cod_actividad else None,
        desc_actividad=desc_act,
        cod_departamento=payload.cod_departamento,
        cod_municipio=payload.cod_municipio,
        es_contribuyente=payload.es_contribuyente,
        telefono=payload.telefono.strip() if payload.telefono else None,
        correo=correo_clean,
        direccion=payload.direccion.strip() if payload.direccion else None,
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
        {"nombre": cli.nombre, "es_contribuyente": cli.es_contribuyente, "permite_credito": cli.permite_credito},
        ip_origen=get_client_ip(request),
    )
    db.commit()
    db.refresh(cli)
    return {"id_cliente": cli.id_cliente, "nombre": cli.nombre, "permite_credito": cli.permite_credito}


@router.put("/clientes/{id_cliente}")
def actualizar_cliente(
    id_cliente: int,
    payload: ClienteIn,
    request: Request,
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_current_user),
):
    cli = lock_query(db.query(Cliente).filter(Cliente.id_cliente == id_cliente, Cliente.estado == True), db).first()
    if not cli:
        raise HTTPException(status_code=404, detail="Cliente no encontrado.")
    if (payload.cod_departamento or payload.cod_municipio) and not is_valid_depto_muni(
        payload.cod_departamento, payload.cod_municipio
    ):
        raise HTTPException(status_code=400, detail="Departamento o municipio inválido (CAT-012/CAT-013).")

    correo_ok, correo_clean, correo_err = validar_correo_dte(payload.correo)
    if not correo_ok:
        raise HTTPException(status_code=400, detail=correo_err)
    if correo_clean:
        dup = db.query(Cliente).filter(Cliente.correo == correo_clean, Cliente.id_cliente != id_cliente).first()
        if dup:
            raise HTTPException(status_code=409, detail="Ya existe otro cliente registrado con ese correo electrónico.")

    doc_digits = "".join(ch for ch in (payload.documento or "") if ch.isdigit())
    tipo_doc_mh = payload.tipo_documento_mh
    tipo_doc_leg = payload.tipo_documento
    if len(doc_digits) == 14:
        tipo_doc_mh = "36"
        tipo_doc_leg = "NIT"
    elif not tipo_doc_mh and doc_digits:
        tipo_doc_mh = "36" if (payload.tipo_documento == "NIT" or payload.es_contribuyente) else "13"

    desc_act = get_desc_actividad(payload.cod_actividad, payload.desc_actividad)
    cli.nombre = payload.nombre.strip()
    cli.nombre_comercial = payload.nombre_comercial.strip() if payload.nombre_comercial else None
    cli.tipo_documento = tipo_doc_leg
    cli.tipo_documento_mh = tipo_doc_mh
    cli.documento = payload.documento.strip() if payload.documento else None
    cli.nrc = payload.nrc.strip() if payload.nrc else None
    cli.giro = desc_act
    cli.cod_actividad = payload.cod_actividad.strip() if payload.cod_actividad else None
    cli.desc_actividad = desc_act
    cli.cod_departamento = payload.cod_departamento
    cli.cod_municipio = payload.cod_municipio
    cli.es_contribuyente = payload.es_contribuyente
    cli.telefono = payload.telefono.strip() if payload.telefono else None
    cli.correo = correo_clean
    cli.direccion = payload.direccion.strip() if payload.direccion else None
    if is_admin(user):
        cli.permite_credito = payload.permite_credito
        cli.limite_credito = round2(payload.limite_credito) if payload.permite_credito else Decimal("0.00")
        cli.dias_credito = payload.dias_credito

    registrar_auditoria(
        db,
        user,
        "ACTUALIZAR_CLIENTE",
        "Cliente",
        cli.id_cliente,
        {"nombre": cli.nombre, "es_contribuyente": cli.es_contribuyente},
        ip_origen=get_client_ip(request),
    )
    db.commit()
    db.refresh(cli)
    return {"id_cliente": cli.id_cliente, "nombre": cli.nombre, "correo": cli.correo}


@router.delete("/clientes/{id_cliente}")
def eliminar_cliente(
    id_cliente: int,
    request: Request,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_admin),
):
    if id_cliente == 1:
        raise HTTPException(status_code=400, detail="No se puede eliminar el cliente genérico 'Consumidor Final'.")
    cli = lock_query(db.query(Cliente).filter(Cliente.id_cliente == id_cliente, Cliente.estado == True), db).first()
    if not cli:
        raise HTTPException(status_code=404, detail="Cliente no encontrado.")

    deuda_activa = (
        db.query(CuentaPorCobrar)
        .filter(
            CuentaPorCobrar.id_cliente == id_cliente,
            CuentaPorCobrar.estado.in_(["Pendiente", "Parcial"]),
            CuentaPorCobrar.saldo_pendiente > Decimal("0.00"),
        )
        .first()
    )
    if deuda_activa:
        raise HTTPException(
            status_code=409,
            detail="No se puede eliminar un cliente que mantiene saldo pendiente en Cuentas por Cobrar (CxC).",
        )

    cli.estado = False
    registrar_auditoria(
        db,
        admin,
        "ELIMINAR_CLIENTE",
        "Cliente",
        cli.id_cliente,
        {"nombre": cli.nombre, "documento": cli.documento},
        ip_origen=get_client_ip(request),
    )
    db.commit()
    return {"message": f"Cliente '{cli.nombre}' desactivado correctamente.", "id_cliente": cli.id_cliente}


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
