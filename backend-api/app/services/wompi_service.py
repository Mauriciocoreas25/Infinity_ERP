"""
Servicio unificado de Wompi El Salvador (Banco Agrícola) — PCI-DSS SAQ-A.
Utiliza el mismo flujo oficial de Enlace de Pago (Payment Link + QR) tanto para
la Tienda E-Commerce como para el Punto de Venta POS (envío por WhatsApp o QR en caja),
sin que el ERP ni la web toquen o almacenen jamás datos de tarjetas bancarias.

Endpoints oficiales Wompi El Salvador:
- Auth OAuth2: POST https://id.wompi.sv/connect/token
- Crear enlace: POST https://api.wompi.sv/EnlacePago
- Consultar enlace: GET https://api.wompi.sv/EnlacePago/{id}
"""
from decimal import Decimal
import json
import logging
import re
from threading import Lock
import time
import urllib.error
import urllib.parse
import urllib.request

from fastapi import HTTPException

from app.core.config import settings
from app.core.financial import round2

logger = logging.getLogger("carmenza.wompi")

_token_lock = Lock()
_cached_token: str | None = None
_cached_token_expires_at: float = 0.0


def wompi_esta_configurado() -> bool:
    return bool(settings.WOMPI_CLIENT_ID.strip() and settings.WOMPI_CLIENT_SECRET.strip())


def _is_https_url(url: str | None) -> bool:
    if not url:
        return False
    parsed = urllib.parse.urlparse(url.strip())
    return parsed.scheme == "https" and bool(parsed.netloc)


def obtener_access_token_wompi() -> str:
    """Obtiene y cachea el token OAuth2 client_credentials desde id.wompi.sv."""
    global _cached_token, _cached_token_expires_at

    if not wompi_esta_configurado():
        raise HTTPException(
            status_code=503,
            detail="Wompi El Salvador no está configurado. Define WOMPI_CLIENT_ID y WOMPI_CLIENT_SECRET en el servidor.",
        )

    now = time.monotonic()
    with _token_lock:
        if _cached_token and now < _cached_token_expires_at:
            return _cached_token

        form_data = urllib.parse.urlencode({
            "grant_type": "client_credentials",
            "audience": "wompi_api",
            "client_id": settings.WOMPI_CLIENT_ID.strip(),
            "client_secret": settings.WOMPI_CLIENT_SECRET.strip(),
        }).encode("utf-8")

        req = urllib.request.Request(
            settings.WOMPI_AUTH_URL.strip(),
            data=form_data,
            method="POST",
            headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            logger.error("Wompi OAuth2 HTTPError status=%s", exc.code)
            raise HTTPException(status_code=502, detail="No se pudo autenticar con la pasarela Wompi El Salvador.")
        except Exception:
            logger.exception("Error de conexión autenticando con Wompi El Salvador")
            raise HTTPException(status_code=502, detail="Pasarela Wompi El Salvador temporalmente no disponible.")

        token = data.get("access_token")
        if not token:
            logger.error("Wompi OAuth2 respondió sin access_token")
            raise HTTPException(status_code=502, detail="Respuesta inválida de autenticación de Wompi.")

        expires_in = int(data.get("expires_in", 3600))
        _cached_token = str(token)
        _cached_token_expires_at = now + max(60, expires_in - 60)
        return _cached_token


def crear_enlace_pago_wompi(
    referencia_comercio: str,
    monto: Decimal,
    nombre_producto: str,
    url_redirect: str | None = None,
    url_webhook: str | None = None,
) -> dict:
    """
    Crea un Enlace de Pago oficial en Wompi El Salvador con monto y cantidad bloqueados
    para impedir manipulación por parte del cliente.
    """
    token = obtener_access_token_wompi()
    monto_exacto = float(round2(Decimal(monto)))
    if monto_exacto <= 0:
        raise HTTPException(status_code=400, detail="El monto del enlace de pago debe ser mayor a $0.00.")

    body: dict = {
        "identificadorEnlaceComercio": referencia_comercio[:60],
        "monto": monto_exacto,
        "nombreProducto": nombre_producto[:150],
        "formaPago": {
            "pagoConTarjetaCreditoDebido": True,
            "pagoConPuntoAgricola": False,
            "pagoConQr": True,
        },
        "configuracion": {
            "esMontoEditable": False,
            "esCantidadEditable": False,
            "cantidadPorDefecto": 1,
        },
    }
    if url_redirect and _is_https_url(url_redirect):
        body["configuracion"]["urlRedirect"] = url_redirect
    if url_webhook and _is_https_url(url_webhook):
        body["configuracion"]["urlWebhook"] = url_webhook

    api_url = f"{settings.WOMPI_API_BASE_URL.rstrip('/')}/EnlacePago"
    req = urllib.request.Request(
        api_url,
        data=json.dumps(body).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body_err = exc.read().decode("utf-8", errors="ignore")
        logger.error("Wompi EnlacePago HTTPError status=%s body=%s", exc.code, body_err[:400])
        raise HTTPException(status_code=502, detail="Wompi El Salvador rechazó la creación del enlace de pago.")
    except Exception:
        logger.exception("Error de conexión creando EnlacePago en Wompi El Salvador")
        raise HTTPException(status_code=502, detail="No se pudo conectar con Wompi El Salvador.")

    url_enlace = str(data.get("urlEnlace") or "").strip()
    url_qr = str(data.get("urlQrCodeEnlace") or "").strip() or None
    if not _is_https_url(url_enlace):
        logger.error("Wompi devolvió urlEnlace inválida: %s", url_enlace[:120])
        raise HTTPException(status_code=502, detail="Wompi devolvió un enlace de pago inválido.")

    return {
        "wompi_id_enlace": str(data.get("idEnlace") or ""),
        "url_enlace": url_enlace,
        "url_qr": url_qr if _is_https_url(url_qr) else None,
        "esta_productivo": bool(data.get("estaProductivo", False)),
    }


def consultar_estado_enlace_wompi(wompi_id_enlace: str) -> dict:
    """Consulta en vivo el estado de un Enlace de Pago en Wompi (GET /EnlacePago/{id})."""
    if not wompi_id_enlace or not wompi_esta_configurado():
        return {"pagado": False, "id_transaccion": None}

    token = obtener_access_token_wompi()
    safe_id = urllib.parse.quote(str(wompi_id_enlace).strip(), safe="")
    api_url = f"{settings.WOMPI_API_BASE_URL.rstrip('/')}/EnlacePago/{safe_id}"
    req = urllib.request.Request(
        api_url,
        method="GET",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        logger.warning("No se pudo consultar estado en vivo del enlace Wompi id=%s", wompi_id_enlace)
        return {"pagado": False, "id_transaccion": None}

    # Wompi puede devolver transacciones dentro de "transacciones" o un estado directo según versión
    transacciones = data.get("transacciones") or data.get("Transacciones") or []
    for tx in transacciones:
        res = str(tx.get("resultadoTransaccion") or tx.get("estado") or "").upper()
        if res in ("EXITOSAAPROBADA", "APPROVED", "APROBADA", "PAGADO"):
            return {
                "pagado": True,
                "id_transaccion": str(tx.get("idTransaccion") or tx.get("id") or "") or None,
            }
    estado_directo = str(data.get("resultadoTransaccion") or data.get("estado") or "").upper()
    if estado_directo in ("EXITOSAAPROBADA", "APPROVED", "APROBADA", "PAGADO"):
        return {"pagado": True, "id_transaccion": str(data.get("idTransaccion") or "") or None}
    return {"pagado": False, "id_transaccion": None}


def construir_url_whatsapp(
    telefono: str | None,
    monto: Decimal,
    referencia: str,
    url_enlace: str,
) -> str:
    """Construye un enlace oficial wa.me listo para enviar el link de Wompi al WhatsApp del cliente."""
    digits = re.sub(r"\D+", "", telefono or "")
    if len(digits) == 8:
        digits = "503" + digits

    mensaje = (
        f"Hola, gracias por su compra en Ferreteria La Carmenza. "
        f"Ref: {referencia} | Total: ${round2(Decimal(monto)):.2f}. "
        f"Puede realizar su pago seguro con tarjeta directamente en Wompi El Salvador aqui: {url_enlace}"
    )
    qs = urllib.parse.urlencode({"text": mensaje})
    if len(digits) >= 10:
        return f"https://wa.me/{digits}?{qs}"
    return f"https://wa.me/?{qs}"
