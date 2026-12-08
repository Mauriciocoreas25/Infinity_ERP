import logging
from typing import Any

from sqlalchemy.orm import Session

from app.models.models import BitacoraAuditoria, Usuario

logger = logging.getLogger("carmenza.audit")


def registrar_auditoria(
    db: Session,
    user: Usuario | None,
    accion: str,
    entidad: str,
    id_entidad: str | int | None = None,
    detalle: dict[str, Any] | None = None,
    ip_origen: str | None = None,
) -> None:
    """Registra una entrada auditable en bitacora_auditoria dentro de la transacción actual."""
    uname = user.usuario_nombre if user else "SISTEMA"
    uid = user.id_usuario if user else None
    entry = BitacoraAuditoria(
        id_usuario=uid,
        usuario_nombre=uname,
        accion=accion[:60],
        entidad=entidad[:60],
        id_entidad=str(id_entidad)[:60] if id_entidad is not None else None,
        detalle_json=detalle,
        ip_origen=ip_origen[:64] if ip_origen else None,
    )
    db.add(entry)
    logger.info(
        "AUDIT user=%s accion=%s entidad=%s id=%s ip=%s",
        uname,
        accion,
        entidad,
        id_entidad,
        ip_origen or "-",
    )
