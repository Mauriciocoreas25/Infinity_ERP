"""
Endpoints REST de Facturación Electrónica FEL-SV (Normativa DTE 2.0).
Permite consultar salud/contingencia, emitir o reintentar DTEs, emitir FSE (14),
emitir/listar Eventos EOP (17) y ERET (18), consultar Sello MH,
obtener enlaces públicos firmados HMAC (PDF A4 / Ticket 80mm / JSON oficial) y reenviar por correo.
"""
from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy.orm import Session

from app.core.database import get_db, lock_query
from app.core.security import get_client_ip, get_current_user, require_admin
from app.models.models import Usuario, Venta
from app.schemas.schemas import StrictInModel
from app.services.audit_service import registrar_auditoria
from app.services.dte_service import (
    consultar_dte_fel,
    consultar_salud_y_contingencia_fel,
    detener_contingencia_fel,
    emitir_dte_fel,
    emitir_eop_fel,
    emitir_fse_fel,
    enviar_correo_dte_fel,
    iniciar_contingencia_fel,
    listar_eventos_fel,
    obtener_enlaces_publicos_dte,
)

router = APIRouter(prefix="/api/v1/fel", tags=["Facturación Electrónica FEL-SV (DTE 2.0)"])


class EnviarCorreoDteIn(StrictInModel):
    email: str | None = Field(default=None, max_length=150)


class IniciarContingenciaIn(StrictInModel):
    codigo_motivo: Literal["1", "2", "3", "4", "5"] = "2"
    descripcion_motivo: str = Field(..., min_length=5, max_length=250)


class ItemFseIn(StrictInModel):
    tipo_item: Literal[1, 2] = 1
    descripcion: str = Field(..., min_length=2, max_length=200)
    cantidad: Decimal = Field(..., gt=0, le=Decimal("100000.00"))
    precio_uni: Decimal = Field(..., gt=0, le=Decimal("1000000.00"))
    descuento: Decimal = Field(default=Decimal("0.00"), ge=0, le=Decimal("1000000.00"))


class EmitirFseIn(StrictInModel):
    nombre: str = Field(..., min_length=2, max_length=150)
    tipo_documento_mh: Literal["13", "36", "02", "03", "37"] = "13"
    num_documento: str = Field(..., min_length=4, max_length=25)
    cod_departamento: str = Field(default="14", min_length=2, max_length=2)
    cod_municipio: str = Field(default="20", min_length=2, max_length=2)
    direccion: str = Field(..., min_length=3, max_length=250)
    telefono: str | None = Field(default=None, max_length=25)
    correo: str | None = Field(default=None, max_length=150)
    cod_actividad: str | None = Field(default="10005", max_length=10)
    desc_actividad: str | None = Field(default="Otros", max_length=200)
    condicion_operacion: Literal[1, 2] = 1
    forma_pago: Literal["01", "03", "05", "99"] = "01"
    aplicar_retencion_renta: bool = False
    observaciones: str | None = Field(default=None, max_length=300)
    items: list[ItemFseIn] = Field(..., min_length=1, max_length=100)


class ItemEopIn(StrictInModel):
    tipo_documento: Literal["02", "97"] = "02"
    fecha_emision: date | None = None
    cantidad: int = Field(..., ge=1, le=100000)
    descripcion: str = Field(..., min_length=3, max_length=250)
    doc_del: str | None = Field(default=None, max_length=30)
    doc_al: str | None = Field(default=None, max_length=30)
    precio_uni: Decimal = Field(..., gt=0, le=Decimal("1000000.00"))
    venta_gravada: Decimal | None = Field(default=None, gt=0, le=Decimal("10000000.00"))


class EmitirEopIn(StrictInModel):
    items: list[ItemEopIn] = Field(..., min_length=1, max_length=100)


@router.get("/estado")
def estado_fel(_: Usuario = Depends(get_current_user)):
    return consultar_salud_y_contingencia_fel()


@router.post("/ventas/{id_venta}/emitir")
def emitir_o_reintentar_dte(
    id_venta: int,
    request: Request,
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_current_user),
):
    venta = lock_query(db.query(Venta).filter(Venta.id_venta == id_venta), db).first()
    if not venta:
        raise HTTPException(status_code=404, detail="Venta no encontrada.")
    if venta.estado == "Anulada":
        raise HTTPException(status_code=400, detail="No se puede emitir DTE para una venta anulada.")
    if venta.dte_estado == "PROCESADO" and venta.dte_sello_recibido:
        raise HTTPException(status_code=400, detail="Esta venta ya posee Sello de Recepción MH procesado.")

    res = emitir_dte_fel(db, venta)
    registrar_auditoria(
        db,
        user,
        "EMITIR_DTE_FEL",
        "Venta",
        venta.id_venta,
        {"dte_tipo": venta.dte_tipo, "dte_estado": venta.dte_estado, "sello": venta.dte_sello_recibido},
        ip_origen=get_client_ip(request),
    )
    db.commit()
    return res


@router.post("/ventas/{id_venta}/consultar")
def consultar_estado_dte(
    id_venta: int,
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
):
    venta = lock_query(db.query(Venta).filter(Venta.id_venta == id_venta), db).first()
    if not venta:
        raise HTTPException(status_code=404, detail="Venta no encontrada.")
    res = consultar_dte_fel(db, venta)
    db.commit()
    return res


@router.get("/ventas/{id_venta}/enlaces")
def obtener_enlaces_dte(
    id_venta: int,
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
):
    venta = db.query(Venta).filter(Venta.id_venta == id_venta).first()
    if not venta:
        raise HTTPException(status_code=404, detail="Venta no encontrada.")
    res = obtener_enlaces_publicos_dte(db, venta)
    db.commit()
    return res


@router.post("/ventas/{id_venta}/enviar-correo")
def enviar_dte_por_correo(
    id_venta: int,
    payload: EnviarCorreoDteIn,
    request: Request,
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_current_user),
):
    venta = db.query(Venta).filter(Venta.id_venta == id_venta).first()
    if not venta:
        raise HTTPException(status_code=404, detail="Venta no encontrada.")
    res = enviar_correo_dte_fel(db, venta, payload.email)
    registrar_auditoria(
        db,
        user,
        "ENVIAR_CORREO_DTE",
        "Venta",
        venta.id_venta,
        {"email": payload.email or (venta.cliente.correo if venta.cliente else None)},
        ip_origen=get_client_ip(request),
    )
    db.commit()
    return {"ok": True, "respuesta": res}


@router.post("/fse", status_code=201)
def emitir_factura_sujeto_excluido(
    payload: EmitirFseIn,
    request: Request,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_admin),
):
    """Emite Factura de Sujeto Excluido (FSE — DTE 14 v2) ante FEL-SV."""
    res = emitir_fse_fel(db, payload.model_dump())
    registrar_auditoria(
        db,
        admin,
        "EMITIR_FSE_14",
        "FEL",
        res.get("numero_control"),
        {"sujeto": payload.nombre, "total_pagar": res.get("total_pagar"), "estado": res.get("estado")},
        ip_origen=get_client_ip(request),
    )
    db.commit()
    return res


@router.post("/eventos/eop", status_code=201)
def emitir_evento_operaciones_especiales(
    payload: EmitirEopIn,
    request: Request,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_admin),
):
    """Emite Evento de Operaciones Especiales (EOP — tipoEvento 17 v1) para FVS (02) o Control Interno (97)."""
    res = emitir_eop_fel([it.model_dump() for it in payload.items])
    registrar_auditoria(
        db,
        admin,
        "EMITIR_EOP_17",
        "FEL",
        res.get("codigo_generacion") or res.get("event_id"),
        {"items": res.get("items_enviados"), "monto_total": res.get("monto_total"), "estado": res.get("estado")},
        ip_origen=get_client_ip(request),
    )
    db.commit()
    return res


@router.get("/eventos")
def obtener_historial_eventos_fel(_: Usuario = Depends(get_current_user)):
    """Devuelve el historial de Eventos 17 (EOP) y 18 (ERET) registrados en FEL-SV."""
    return listar_eventos_fel()


@router.post("/contingencia/iniciar")
def iniciar_contingencia(
    payload: IniciarContingenciaIn,
    request: Request,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_admin),
):
    res = iniciar_contingencia_fel(payload.codigo_motivo, payload.descripcion_motivo)
    registrar_auditoria(
        db,
        admin,
        "INICIAR_CONTINGENCIA_FEL",
        "FEL",
        payload.codigo_motivo,
        {"motivo": payload.descripcion_motivo},
        ip_origen=get_client_ip(request),
    )
    db.commit()
    return res


@router.post("/contingencia/detener")
def detener_contingencia(
    request: Request,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_admin),
):
    res = detener_contingencia_fel()
    registrar_auditoria(
        db,
        admin,
        "DETENER_CONTINGENCIA_FEL",
        "FEL",
        None,
        None,
        ip_origen=get_client_ip(request),
    )
    db.commit()
    return res
