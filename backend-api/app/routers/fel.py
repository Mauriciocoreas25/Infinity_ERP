"""
Endpoints REST de Facturación Electrónica FEL-SV (Normativa DTE 2.0).
Permite consultar salud/contingencia, emitir o reintentar DTEs, consultar Sello MH,
obtener enlaces públicos firmados HMAC (PDF A4 / Ticket 80mm / JSON oficial) y reenviar por correo.
"""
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
    enviar_correo_dte_fel,
    iniciar_contingencia_fel,
    obtener_enlaces_publicos_dte,
)

router = APIRouter(prefix="/api/v1/fel", tags=["Facturación Electrónica FEL-SV (DTE 2.0)"])


class EnviarCorreoDteIn(StrictInModel):
    email: str | None = Field(default=None, max_length=150)


class IniciarContingenciaIn(StrictInModel):
    codigo_motivo: Literal["1", "2", "3", "4", "5"] = "2"
    descripcion_motivo: str = Field(..., min_length=5, max_length=250)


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
