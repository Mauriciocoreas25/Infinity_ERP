"""
Endpoints de Enlaces de Pago Wompi El Salvador para el Punto de Venta POS y CxC.
Reutiliza el mismo servicio unificado `wompi_service.py` que el E-Commerce Web.
"""
from datetime import datetime
from decimal import Decimal
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy.orm import Session

from app.core.database import get_db, lock_query
from app.core.financial import round2, round4
from app.core.security import enforce_rate_limit, get_client_ip, get_current_user, is_admin
from app.models.models import (
    ConfiguracionNegocio,
    CuentaPorCobrar,
    EnlacePagoWompi,
    Producto,
    Usuario,
)
from app.schemas.schemas import DetalleVentaIn, StrictInModel
from app.services.audit_service import registrar_auditoria
from app.services.wompi_service import (
    construir_url_whatsapp,
    consultar_estado_enlace_wompi,
    crear_enlace_pago_wompi,
)

router = APIRouter(prefix="/api/v1/pagos/wompi", tags=["Pagos Wompi El Salvador (POS y CxC)"])


class CrearEnlaceWompiPosIn(StrictInModel):
    items: list[DetalleVentaIn] | None = Field(default=None, max_length=200)
    descuento_global: Decimal = Field(default=Decimal("0.00"), ge=0, le=Decimal("1000000.00"))
    id_cxc: int | None = Field(default=None, ge=1)
    monto_abono_cxc: Decimal | None = Field(default=None, gt=0, le=Decimal("1000000.00"))
    id_cliente: int | None = Field(default=None, ge=1)
    telefono_whatsapp: str | None = Field(default=None, max_length=25)
    descripcion: str | None = Field(default=None, max_length=150)


@router.post("/enlace", status_code=201)
def crear_enlace_wompi_pos(
    payload: CrearEnlaceWompiPosIn,
    request: Request,
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_current_user),
):
    """
    Genera un Enlace de Pago oficial en Wompi El Salvador + QR + link WhatsApp para el POS o CxC.
    Zero Trust: el monto SIEMPRE se calcula en servidor desde precios de BD o saldo CxC real.
    """
    enforce_rate_limit(request, bucket=f"pos_wompi_link_{user.id_usuario}", max_requests=20, window_seconds=60)

    origen = "POS"
    if payload.id_cxc is not None:
        origen = "CXC"
        cxc = db.query(CuentaPorCobrar).filter(CuentaPorCobrar.id_cxc == payload.id_cxc).first()
        if not cxc or cxc.estado in ("Pagada", "Anulada"):
            raise HTTPException(status_code=404, detail="Cuenta por cobrar no disponible para cobro.")
        monto_final = round2(payload.monto_abono_cxc) if payload.monto_abono_cxc else round2(Decimal(cxc.saldo_pendiente))
        if monto_final > round2(Decimal(cxc.saldo_pendiente)):
            raise HTTPException(status_code=400, detail="El monto excede el saldo pendiente de la cuenta.")
        descripcion = payload.descripcion or f"Abono CxC #{cxc.id_cxc} - Ferretería La Carmenza"
        cliente_id = cxc.id_cliente
    elif payload.items and len(payload.items) > 0:
        total_sin_desc = Decimal("0.00")
        desc_lineas = Decimal("0.00")
        total_bruto = Decimal("0.00")

        for item in payload.items:
            prod = db.query(Producto).filter(Producto.id_producto == item.id_producto, Producto.estado == True).first()
            if not prod:
                raise HTTPException(status_code=404, detail=f"Producto ID {item.id_producto} no encontrado.")
            if item.presentacion == "Caja" and prod.cantidad_por_empaque and Decimal(prod.cantidad_por_empaque) > 0:
                factor = Decimal(prod.cantidad_por_empaque)
                precio_u = (
                    Decimal(prod.precio_caja)
                    if prod.precio_caja is not None and Decimal(prod.precio_caja) > 0
                    else round4(Decimal(prod.precio_detalle) * factor)
                )
            elif item.presentacion == "Mayoreo" and prod.precio_mayoreo is not None:
                precio_u = Decimal(prod.precio_mayoreo)
            else:
                precio_u = Decimal(prod.precio_detalle)

            linea_bruta = round2(Decimal(item.cantidad_vendida) * precio_u)
            desc_l = round2(Decimal(item.descuento))
            if desc_l > linea_bruta:
                raise HTTPException(status_code=400, detail=f"Descuento inválido en '{prod.nombre}'.")
            total_sin_desc += linea_bruta
            desc_lineas += desc_l
            total_bruto += round2(linea_bruta - desc_l)

        desc_global = round2(Decimal(payload.descuento_global))
        if desc_global > total_bruto:
            raise HTTPException(status_code=400, detail="El descuento global excede el subtotal.")

        descuento_total = round2(desc_lineas + desc_global)
        if total_sin_desc > 0 and descuento_total > 0 and not is_admin(user):
            cfg = db.query(ConfiguracionNegocio).filter(ConfiguracionNegocio.id_configuracion == 1).first()
            max_pct = Decimal(cfg.max_descuento_cajero_pct) if cfg else Decimal("10.00")
            if (descuento_total / total_sin_desc) * Decimal("100") > max_pct:
                raise HTTPException(status_code=403, detail=f"El descuento excede el máximo de cajero ({max_pct}%).")

        monto_final = round2(total_bruto - desc_global)
        if monto_final <= 0:
            raise HTTPException(status_code=400, detail="El monto a cobrar con Wompi debe ser mayor a $0.00.")
        descripcion = payload.descripcion or f"Compra POS ({len(payload.items)} artículo(s)) - Ferretería La Carmenza"
        cliente_id = payload.id_cliente
    else:
        raise HTTPException(status_code=400, detail="Debes enviar los artículos del carrito o un id_cxc válido.")

    hoy_str = datetime.now().strftime("%Y%m%d")
    referencia = f"{origen}-{hoy_str}-{secrets.token_hex(4).upper()}"

    wompi_res = crear_enlace_pago_wompi(
        referencia_comercio=referencia,
        monto=monto_final,
        nombre_producto=descripcion,
    )
    url_wa = construir_url_whatsapp(
        telefono=payload.telefono_whatsapp,
        monto=monto_final,
        referencia=referencia,
        url_enlace=wompi_res["url_enlace"],
    )

    enlace = EnlacePagoWompi(
        referencia_comercio=referencia,
        origen=origen,
        id_usuario=user.id_usuario,
        id_cliente=cliente_id,
        monto=monto_final,
        descripcion=descripcion,
        telefono_cliente=payload.telefono_whatsapp.strip() if payload.telefono_whatsapp else None,
        wompi_id_enlace=wompi_res["wompi_id_enlace"],
        url_enlace=wompi_res["url_enlace"],
        url_qr=wompi_res["url_qr"],
        url_whatsapp=url_wa,
        estado="Pendiente",
        esta_productivo=wompi_res["esta_productivo"],
    )
    db.add(enlace)
    db.flush()
    registrar_auditoria(
        db,
        user,
        "CREAR_ENLACE_WOMPI",
        "EnlacePagoWompi",
        enlace.id_enlace_local,
        {"referencia": referencia, "origen": origen, "monto": str(monto_final)},
        ip_origen=get_client_ip(request),
    )
    db.commit()
    db.refresh(enlace)

    return {
        "id_enlace_local": enlace.id_enlace_local,
        "referencia_comercio": enlace.referencia_comercio,
        "wompi_id_enlace": enlace.wompi_id_enlace,
        "monto": enlace.monto,
        "url_enlace": enlace.url_enlace,
        "url_qr": enlace.url_qr,
        "url_whatsapp": enlace.url_whatsapp,
        "estado": enlace.estado,
        "esta_productivo": enlace.esta_productivo,
    }


@router.get("/enlace/{referencia}")
def consultar_enlace_wompi_pos(
    referencia: str,
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
):
    """Consulta el estado del enlace local y sincroniza en vivo con Wompi si aún está pendiente."""
    enlace = (
        lock_query(
            db.query(EnlacePagoWompi).filter(EnlacePagoWompi.referencia_comercio == referencia.strip().upper()),
            db,
        )
        .first()
    )
    if not enlace:
        raise HTTPException(status_code=404, detail="Enlace de pago Wompi no encontrado.")

    if enlace.estado == "Pendiente" and enlace.wompi_id_enlace:
        remoto = consultar_estado_enlace_wompi(enlace.wompi_id_enlace)
        if remoto.get("pagado"):
            enlace.estado = "Pagado"
            enlace.wompi_id_transaccion = remoto.get("id_transaccion") or enlace.wompi_id_transaccion
            enlace.fecha_pago = datetime.now()
            db.commit()

    return {
        "referencia_comercio": enlace.referencia_comercio,
        "monto": enlace.monto,
        "estado": enlace.estado,
        "wompi_id_transaccion": enlace.wompi_id_transaccion,
        "url_enlace": enlace.url_enlace,
        "url_qr": enlace.url_qr,
        "url_whatsapp": enlace.url_whatsapp,
        "fecha_pago": enlace.fecha_pago,
    }
