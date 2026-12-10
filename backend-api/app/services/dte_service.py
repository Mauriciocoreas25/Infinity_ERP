"""
Adaptador oficial FEL-SV (Normativa DTE 2.0 — API v2.1, según MANUAL_INTEGRACION_POS.md).

Responsabilidades:
1. Asigna codigoGeneracion (UUID v4) y numeroControl (31 chars) al registrar cada venta fiscal.
2. Construye el payload exacto para `POST /api/Dtes/emit` (incluyendo geocodificación `catMunicipio`
   de 4 dígitos, regla FE 01 < $25,000 con `receptor: null`, CCF 03 v4 con `nrc`, etc.).
3. Transmite, consulta, obtiene enlaces públicos firmados HMAC (`pdfUrl`, `jsonUrl`, `ticketUrl`),
   reenvía correos, gestiona contingencia e invalida DTEs (`POST /api/Invalidation` v3).
4. Nunca bloquea ni pierde una venta POS si la API FEL externa presenta latencia o caída temporal.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import logging
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import uuid

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.catalogos_mh import construir_direccion_dte20, validar_correo_dte
from app.core.config import settings
from app.core.financial import round2, round4
from app.models.models import ConfiguracionNegocio, Usuario, Venta

logger = logging.getLogger("carmenza.dte")

MAP_TIPO_COMPROBANTE_DTE: dict[str, str] = {
    "Ticket": "01",
    "Factura": "01",
    "Anticipo": "01",
    "CCF": "03",
    "Remision": "04",
    "NotaCredito": "05",
    "NotaDebito": "06",
}

MAP_METODO_PAGO_MH: dict[str, str] = {
    "Efectivo": "01",
    "Tarjeta": "03",
    "Transferencia": "05",
    "Wompi": "03",
    "Mixto": "99",
    "Credito": "99",
}


TZ_SV = timezone(timedelta(hours=-6))


def _solo_digitos(val: str | None) -> str:
    return re.sub(r"\D+", "", val or "")


def _fecha_sv(dt: datetime | None) -> datetime:
    """Convierte una fecha/hora a America/El_Salvador (UTC-6), incluso en Vercel Serverless (UTC)."""
    if dt is None:
        return datetime.now(TZ_SV)
    if dt.tzinfo is not None:
        return dt.astimezone(TZ_SV)
    if os.getenv("VERCEL") == "1":
        return dt.replace(tzinfo=timezone.utc).astimezone(TZ_SV)
    return dt.replace(tzinfo=TZ_SV)


def _is_valid_fel_base_url(url: str) -> bool:
    parsed = urllib.parse.urlparse(url.strip())
    if parsed.scheme == "https" and parsed.netloc:
        return True
    if not settings.is_production and parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1"):
        return True
    return False


def _resolve_public_url(base_url: str, maybe_relative: str | None) -> str | None:
    if not maybe_relative:
        return None
    raw = str(maybe_relative).strip()
    if not raw:
        return None
    joined = urllib.parse.urljoin(base_url.rstrip("/") + "/", raw)
    parsed = urllib.parse.urlparse(joined)
    if parsed.scheme in ("https", "http") and parsed.netloc:
        return joined
    return None


def fel_esta_configurado() -> bool:
    base = settings.FEL_API_BASE_URL.strip()
    return bool(
        settings.FEL_ENABLED
        and base
        and _is_valid_fel_base_url(base)
        and settings.FEL_TENANT_ID.strip()
    )


def _fel_headers(include_auth: bool = True) -> dict[str, str]:
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if include_auth:
        headers["X-Tenant-Id"] = settings.FEL_TENANT_ID.strip()
        if settings.FEL_API_KEY.strip():
            headers["X-API-Key"] = settings.FEL_API_KEY.strip()
    return headers


def _fel_request(method: str, path: str, body: dict | None = None, include_auth: bool = True) -> dict:
    base = settings.FEL_API_BASE_URL.strip().rstrip("/")
    if not base or not _is_valid_fel_base_url(base):
        raise HTTPException(
            status_code=503,
            detail="FEL_API_BASE_URL no configurada o insegura (requiere HTTPS en producción).",
        )
    if include_auth and not settings.FEL_TENANT_ID.strip():
        raise HTTPException(status_code=503, detail="FEL_TENANT_ID no está configurado en el servidor.")

    url = f"{base}/{path.lstrip('/')}"
    data_bytes = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data_bytes, method=method.upper(), headers=_fel_headers(include_auth))
    timeout = max(5, int(settings.FEL_TIMEOUT_SECONDS or 20))

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="ignore")
        logger.error("FEL-SV HTTPError method=%s path=%s status=%s body=%s", method, path, exc.code, err_body[:500])
        detail_msg = f"El proveedor FEL rechazó la operación (HTTP {exc.code})."
        try:
            parsed_err = json.loads(err_body)
            if isinstance(parsed_err, dict) and parsed_err.get("detail"):
                detail_msg = str(parsed_err["detail"])[:300]
            elif isinstance(parsed_err, dict) and parsed_err.get("message"):
                detail_msg = str(parsed_err["message"])[:300]
        except Exception:
            pass
        raise HTTPException(status_code=502, detail=detail_msg)
    except HTTPException:
        raise
    except Exception:
        logger.exception("Error de conexión hacia API FEL-SV path=%s", path)
        raise HTTPException(status_code=502, detail="No se pudo conectar con la API de Facturación Electrónica FEL-SV.")


def preparar_dte_venta(db: Session, venta: Venta) -> None:
    """
    Asigna identificadores oficiales DTE 2.0 (codigoGeneracion y numeroControl)
    justo después de `db.flush()` (cuando ya existe `venta.id_venta`).
    Regla DTE 2.0:
    - Devolución (NotaCredito) sobre FE (01), FEX (11) o FSE (14) -> Evento de Retorno ERET ("18", numeroControl=None).
    - Devolución (NotaCredito) sobre CCF (03) -> Nota de Crédito ("05", DTE-05-...).
    """
    dte_tipo = MAP_TIPO_COMPROBANTE_DTE.get(venta.tipo_comprobante)
    if not dte_tipo:
        venta.dte_tipo = None
        venta.dte_estado = "NO_APLICA"
        return

    if venta.tipo_comprobante == "NotaCredito" and venta.id_venta_referencia:
        venta_ref = db.query(Venta).filter(Venta.id_venta == venta.id_venta_referencia).first()
        if venta_ref:
            ref_tipo = venta_ref.dte_tipo or MAP_TIPO_COMPROBANTE_DTE.get(venta_ref.tipo_comprobante, "01")
            if ref_tipo in ("01", "11", "14"):
                dte_tipo = "18"  # Evento de Retorno (ERET v1 - fe-eret-v1.json)

    cfg = db.query(ConfiguracionNegocio).filter(ConfiguracionNegocio.id_configuracion == 1).first()
    estab = (cfg.cod_establecimiento_mh if cfg and cfg.cod_establecimiento_mh else "M001")[:4].upper().ljust(4, "0")
    pv = (cfg.cod_punto_venta_mh if cfg and cfg.cod_punto_venta_mh else "P001")[:4].upper().ljust(4, "0")

    venta.dte_tipo = dte_tipo
    venta.dte_codigo_generacion = str(uuid.uuid4()).upper()
    venta.dte_numero_control = None if dte_tipo == "18" else f"DTE-{dte_tipo}-{estab}{pv}-{venta.id_venta:015d}"
    venta.dte_estado = "PENDIENTE_TRANSMISION"


def _es_uuid_valido(val: str | None) -> bool:
    if not val:
        return False
    try:
        uuid.UUID(str(val).strip())
        return True
    except ValueError:
        return False


def construir_payload_fel_eret(db: Session, venta: Venta) -> dict:
    """
    Construye el payload exacto para `POST /api/Events/eret` (Evento de Retorno 18, v1 - fe-eret-v1.json)
    según MANUAL_INTEGRACION_POS.md Sec. 4.2.
    - `documentoReceptor` debe coincidir exactamente con el receptor de la Factura (01) original:
      si fue Consumidor Final sin documento -> `tipoDocumento: null`, `numDocumento: null` (nunca inventar "37"/"000000000").
    - `fechaEmision` siempre en zona horaria El Salvador (UTC-6).
    """
    if not venta.id_venta_referencia:
        raise HTTPException(
            status_code=400,
            detail="El Evento de Retorno (ERET 18) requiere seleccionar la Factura/Ticket (01) original.",
        )
    venta_ref = db.query(Venta).filter(Venta.id_venta == venta.id_venta_referencia).first()
    if not venta_ref:
        raise HTTPException(status_code=404, detail="La venta original referenciada para ERET no existe.")

    ref_tipo = venta_ref.dte_tipo or MAP_TIPO_COMPROBANTE_DTE.get(venta_ref.tipo_comprobante, "01")
    ref_cod_gen = venta_ref.dte_codigo_generacion or venta_ref.num_comprobante
    ref_fecha = _fecha_sv(venta_ref.fecha_hora).strftime("%Y-%m-%d")

    # Usar exactamente el mismo receptor con el que se emitió la Factura (01) original
    cli_ref = venta_ref.cliente or venta.cliente
    doc_digits = _solo_digitos(cli_ref.documento) if cli_ref else ""
    if not doc_digits:
        tipo_doc = None
        num_doc = None
    elif len(doc_digits) == 14:
        tipo_doc = "36"
        num_doc = doc_digits
    elif len(doc_digits) == 9:
        tipo_doc = cli_ref.tipo_documento_mh if (cli_ref and cli_ref.tipo_documento_mh in ("13", "36")) else "13"
        num_doc = doc_digits
    else:
        tipo_doc = cli_ref.tipo_documento_mh if (cli_ref and cli_ref.tipo_documento_mh in ("02", "03", "37")) else "37"
        num_doc = doc_digits

    correo_ok, correo_valido, _ = validar_correo_dte(cli_ref.correo if cli_ref else None)
    receptor_obj: dict = {
        "tipoDocumento": tipo_doc,
        "numDocumento": num_doc,
        "nombre": cli_ref.nombre if cli_ref else "Consumidor Final",
    }
    if correo_ok and correo_valido:
        receptor_obj["correo"] = correo_valido

    items = [
        {
            "tipoItem": 1,
            "descripcion": f"Devolución {d.producto.nombre if d.producto else 'Artículo'} ({d.presentacion})",
            "cantidad": float(d.cantidad_vendida),
            "precioUni": float(round4(Decimal(d.precio_unitario))),
        }
        for d in venta.detalles
    ]

    return {
        "documentosRelacionados": [
            {
                "tipoDocumento": ref_tipo,
                "codigoGeneracion": ref_cod_gen,
                "fechaEmision": ref_fecha,
            }
        ],
        "documentoReceptor": receptor_obj,
        "items": items,
    }


def construir_payload_fel_emit(db: Session, venta: Venta) -> dict:
    """
    Construye el payload exacto para `POST /api/Dtes/emit` según MANUAL_INTEGRACION_POS.md (Sec. 3 y 4.1).
    - Emisor inyectado automáticamente por FEL-SV desde el Tenant.
    - Dirección con `catMunicipio` de 4 dígitos (depto + municipio) y `texto`.
    - FE (01) < $25,000 sin documento del cliente -> `receptor: null` (Aviso Mandatario DGII).
    - CCF (03) envía `precioUni` con IVA incluido (FEL-SV lo convierte a neto / 1.13).
    """
    cfg = db.query(ConfiguracionNegocio).filter(ConfiguracionNegocio.id_configuracion == 1).first()
    dte_tipo = venta.dte_tipo or MAP_TIPO_COMPROBANTE_DTE.get(venta.tipo_comprobante, "01")
    es_ccf = dte_tipo == "03"
    es_nc_nd = dte_tipo in ("05", "06")
    es_remision = dte_tipo == "04"
    es_contribuyente_dte = es_ccf or es_nc_nd
    numero_control = venta.dte_numero_control or f"DTE-{dte_tipo}-M001P001-{venta.id_venta:015d}"
    codigo_generacion = venta.dte_codigo_generacion or str(uuid.uuid4()).upper()
    ambiente = cfg.dte_ambiente if cfg and cfg.dte_ambiente else "00"
    total_pagar = round2(Decimal(venta.total))

    cli = venta.cliente
    doc_digits = _solo_digitos(cli.documento) if cli else ""
    nrc_digits = _solo_digitos(cli.nrc) if cli else ""
    direccion_dte = construir_direccion_dte20(
        cli.cod_departamento if cli else None,
        cli.cod_municipio if cli else None,
        cli.direccion if cli else None,
    )

    correo_ok, correo_valido, correo_err = validar_correo_dte(cli.correo if cli else None)
    if not correo_ok:
        if es_contribuyente_dte:
            raise HTTPException(status_code=400, detail=correo_err or "Correo electrónico del receptor inválido para DTE.")
        correo_valido = None

    # Regla DTE 2.0 (Sec. 3.5): FE (01) < $25,000 sin documento/correo -> receptor = null
    if dte_tipo == "01" and total_pagar < Decimal("25000.00") and not doc_digits and not correo_valido:
        receptor = None
        receptor_doc = ""
        receptor_nombre = "Consumidor Final"
    else:
        # Normalización estricta MH CAT-022:
        # - 14 dígitos SIEMPRE es NIT ("36"), nunca DUI ("13")
        # - CCF (03) y NC/ND (05/06) sobre contribuyente siempre usan NIT ("36": 14 dígitos o DUI homologado de 9 dígitos)
        # - DUI ("13") solo es válido si tiene exactamente 9 dígitos
        if es_contribuyente_dte or len(doc_digits) == 14:
            tipo_doc = "36"
        elif len(doc_digits) == 9:
            tipo_doc = cli.tipo_documento_mh if (cli and cli.tipo_documento_mh in ("13", "36")) else "13"
        elif doc_digits:
            tipo_doc = cli.tipo_documento_mh if (cli and cli.tipo_documento_mh in ("02", "03", "37")) else "37"
        else:
            tipo_doc = None

        receptor_nombre = cli.nombre if cli else "Consumidor Final"
        receptor_doc = doc_digits
        receptor = {
            "tipoDocumento": tipo_doc,
            "numDocumento": doc_digits or None,
            "nombre": receptor_nombre,
            "direccion": direccion_dte,
        }
        if cli and cli.telefono:
            receptor["telefono"] = _solo_digitos(cli.telefono)
        if correo_valido:
            receptor["correo"] = correo_valido
        if es_contribuyente_dte:
            receptor["nit"] = doc_digits or None
            receptor["nrc"] = nrc_digits or None
            receptor["codActividad"] = cli.cod_actividad if cli and cli.cod_actividad else "10005"
            receptor["descActividad"] = (cli.desc_actividad or cli.giro or "Otros") if cli else "Otros"
            receptor["nombreComercial"] = (cli.nombre_comercial or cli.nombre) if cli else receptor_nombre
        if es_remision:
            receptor["bienTitulo"] = venta.bien_titulo_remision or "04"
            if nrc_digits:
                receptor["nrc"] = nrc_digits

    doc_relacionado_list = None
    ref_cod_gen: str | None = None
    if es_nc_nd and venta.id_venta_referencia:
        venta_ref = db.query(Venta).filter(Venta.id_venta == venta.id_venta_referencia).first()
        if venta_ref:
            ref_tipo = venta_ref.dte_tipo or MAP_TIPO_COMPROBANTE_DTE.get(venta_ref.tipo_comprobante, "03")
            ref_cod_gen = venta_ref.dte_codigo_generacion or venta_ref.num_comprobante
            ref_fecha = _fecha_sv(venta_ref.fecha_hora).strftime("%Y-%m-%d")
            doc_relacionado_list = [
                {
                    "tipoDocumento": ref_tipo,
                    "tipoGeneracion": 2 if _es_uuid_valido(ref_cod_gen) else 1,
                    "numeroDocumento": ref_cod_gen,
                    "fechaEmision": ref_fecha,
                }
            ]

    cuerpo = []
    for d in venta.detalles:
        item_obj = {
            "tipoItem": 1,
            "codigo": d.producto.sku_interno if d.producto else str(d.id_producto),
            "descripcion": f"{d.producto.nombre if d.producto else 'Artículo'} ({d.presentacion})",
            "cantidad": float(d.cantidad_vendida),
            "uniMedida": 59,
            "precioUni": float(round4(Decimal(d.precio_unitario))),
        }
        if Decimal(d.descuento) > 0:
            item_obj["montoDescu"] = float(round2(Decimal(d.descuento)))
        if es_nc_nd and ref_cod_gen:
            item_obj["numeroDocumento"] = ref_cod_gen
        cuerpo.append(item_obj)

    raw_dte = {
        "identificacion": {
            "ambiente": ambiente,
            "tipoDte": dte_tipo,
            "numeroControl": numero_control,
            "codigoGeneracion": codigo_generacion,
        },
        "receptor": receptor,
        "cuerpoDocumento": cuerpo,
        "resumen": {
            "condicionOperacion": 2 if venta.metodo_pago == "Credito" else 1,
            "formaPago": MAP_METODO_PAGO_MH.get(venta.metodo_pago, "01"),
        },
    }
    if doc_relacionado_list:
        raw_dte["documentoRelacionado"] = doc_relacionado_list

    return {
        "rawDteJson": json.dumps(raw_dte, ensure_ascii=False),
        "tipoDte": dte_tipo,
        "numeroControl": numero_control,
        "receptorDocumento": receptor_doc,
        "receptorNombre": receptor_nombre,
        "montoTotal": float(total_pagar),
    }


def construir_url_qr_mh(ambiente: str, codigo_generacion: str | None, fecha_hora: datetime | None) -> str | None:
    if not codigo_generacion:
        return None
    fecha_emi = _fecha_sv(fecha_hora).strftime("%Y-%m-%d")
    amb = (ambiente or "00").strip()
    return f"https://admin.factura.gob.sv/consultaPublica?ambiente={amb}&codGen={codigo_generacion}&fechaEmi={fecha_emi}"


def extraer_mensaje_error_dte(resp: dict | None) -> str | None:
    """Extrae el motivo exacto de error o rechazo MH (mensajeRespuesta / observaciones / descripcionMsg / detail)."""
    if not isinstance(resp, dict):
        return None
    partes: list[str] = []
    for k in ("mensajeRespuesta", "error", "detail", "descripcionMsg", "message"):
        v = resp.get(k)
        if v:
            partes.append(str(v).strip())
    obs = resp.get("observaciones")
    if isinstance(obs, list) and obs:
        partes.append("; ".join(str(x).strip() for x in obs if str(x).strip()))
    elif isinstance(obs, str) and obs.strip():
        partes.append(obs.strip())
    for nested_key in ("mhResponse", "mh_response", "respuestaMh", "response"):
        nested = resp.get(nested_key)
        if isinstance(nested, dict):
            sub_msg = extraer_mensaje_error_dte(nested)
            if sub_msg and sub_msg not in partes:
                partes.append(sub_msg)
    merged = " | ".join(p for p in partes if p)
    return merged[:450] if merged else None


def obtener_metadatos_impresion_dte(db: Session, venta: Venta) -> dict:
    """Devuelve emisor, receptor, QR oficial MH y detalle de error DTE para representación gráfica estándar."""
    cfg = db.query(ConfiguracionNegocio).filter(ConfiguracionNegocio.id_configuracion == 1).first()
    ambiente = (cfg.dte_ambiente if cfg and cfg.dte_ambiente else "00")
    cli = venta.cliente

    dte_error: str | None = None
    if venta.dte_estado in ("RECHAZADO", "ERROR_TRANSMISION"):
        dte_error = extraer_mensaje_error_dte(venta.dte_respuesta_json)

    doc_rel = None
    if venta.id_venta_referencia:
        v_ref = db.query(Venta).filter(Venta.id_venta == venta.id_venta_referencia).first()
        if v_ref:
            doc_rel = {
                "id_venta": v_ref.id_venta,
                "num_comprobante": v_ref.num_comprobante,
                "dte_tipo": v_ref.dte_tipo,
                "dte_codigo_generacion": v_ref.dte_codigo_generacion,
                "dte_numero_control": v_ref.dte_numero_control,
                "fecha_emision": (v_ref.fecha_hora or datetime.now()).strftime("%Y-%m-%d"),
            }

    return {
        "dte_ambiente": ambiente,
        "dte_qr_url": construir_url_qr_mh(ambiente, venta.dte_codigo_generacion, venta.fecha_hora),
        "dte_error": dte_error,
        "emisor": {
            "nombre_comercial": (cfg.nombre_comercial if cfg and cfg.nombre_comercial else "Ferretería La Carmenza"),
            "razon_social": (cfg.razon_social if cfg and cfg.razon_social else "Ferretería La Carmenza S.A. de C.V."),
            "nit": (cfg.nit if cfg and cfg.nit else "0000-000000-000-0"),
            "nrc": (cfg.nrc if cfg and cfg.nrc else "000000-0"),
            "cod_actividad": (cfg.cod_actividad if cfg and cfg.cod_actividad else "47520"),
            "desc_actividad": (
                cfg.desc_actividad
                if cfg and cfg.desc_actividad
                else "Venta al por menor de artículos de ferretería"
            ),
            "direccion": (cfg.direccion if cfg and cfg.direccion else "Carretera Ruta Militar, Ent. Col. La Carmenza"),
            "telefono": (cfg.telefono if cfg and cfg.telefono else ""),
            "correo": (cfg.correo if cfg and cfg.correo else ""),
            "cod_establecimiento_mh": (cfg.cod_establecimiento_mh if cfg and cfg.cod_establecimiento_mh else "M001"),
            "cod_punto_venta_mh": (cfg.cod_punto_venta_mh if cfg and cfg.cod_punto_venta_mh else "P001"),
        },
        "receptor": {
            "id_cliente": cli.id_cliente if cli else 1,
            "nombre": cli.nombre if cli else "Consumidor Final",
            "nombre_comercial": cli.nombre_comercial if cli else None,
            "tipo_documento_mh": cli.tipo_documento_mh if cli else None,
            "documento": cli.documento if cli else None,
            "nrc": cli.nrc if cli else None,
            "desc_actividad": (cli.desc_actividad or cli.giro) if cli else None,
            "direccion": cli.direccion if cli else None,
            "telefono": cli.telefono if cli else None,
            "correo": cli.correo if cli else None,
        },
        "doc_relacionado": doc_rel,
    }


def construir_json_dte(db: Session, venta: Venta) -> dict:
    """
    Devuelve la vista previa oficial completa del DTE (esquema MH + payload exacto FEL-SV v2.1).
    """
    cfg = db.query(ConfiguracionNegocio).filter(ConfiguracionNegocio.id_configuracion == 1).first()
    dte_tipo = venta.dte_tipo or MAP_TIPO_COMPROBANTE_DTE.get(venta.tipo_comprobante, "01")
    es_ccf = dte_tipo == "03"
    version = 4 if es_ccf else 2  # Normativa DTE 2.0 (fe-f-v2 / fe-ccf-v4)
    fecha_emision = (venta.fecha_hora or datetime.now()).strftime("%Y-%m-%d")
    hora_emision = (venta.fecha_hora or datetime.now()).strftime("%H:%M:%S")

    identificacion = {
        "version": version,
        "ambiente": (cfg.dte_ambiente if cfg else "00"),
        "tipoDte": dte_tipo,
        "numeroControl": venta.dte_numero_control or f"DTE-{dte_tipo}-M001P001-{venta.id_venta:015d}",
        "codigoGeneracion": venta.dte_codigo_generacion or str(uuid.uuid4()).upper(),
        "tipoModelo": 1,
        "tipoOperacion": 1,
        "fecEmi": fecha_emision,
        "horEmi": hora_emision,
        "tipoMoneda": "USD",
    }

    emisor = {
        "nit": _solo_digitos(cfg.nit if cfg else "") or "00000000000000",
        "nrc": _solo_digitos(cfg.nrc if cfg else "") or "0000000",
        "nombre": cfg.razon_social if cfg else "Ferretería La Carmenza",
        "codActividad": (cfg.cod_actividad if cfg and cfg.cod_actividad else "47520"),
        "descActividad": (
            cfg.desc_actividad
            if cfg and cfg.desc_actividad
            else "Venta al por menor de artículos de ferretería, pinturas y productos de vidrio"
        ),
        "nombreComercial": cfg.nombre_comercial if cfg else "Ferretería La Carmenza",
        "direccion": {
            "departamento": (cfg.cod_departamento if cfg and cfg.cod_departamento else "14"),
            "municipio": (cfg.cod_municipio if cfg and cfg.cod_municipio else "20"),
            "complemento": cfg.direccion if cfg else "Carretera Ruta Militar, La Carmenza",
        },
        "telefono": _solo_digitos(cfg.telefono if cfg else "") or "00000000",
        "correo": (cfg.correo if cfg and cfg.correo else "facturacion@ferreterialacarmenza.com"),
    }

    cli = venta.cliente
    doc_clean = _solo_digitos(cli.documento) if cli else ""
    if es_ccf:
        receptor = {
            "nit": doc_clean or None,
            "nrc": _solo_digitos(cli.nrc) if cli else None,
            "nombre": cli.nombre if cli else "Contribuyente",
            "codActividad": cli.cod_actividad if cli else None,
            "descActividad": (cli.desc_actividad or cli.giro) if cli else None,
            "nombreComercial": (cli.nombre_comercial or cli.nombre) if cli else None,
            "direccion": {
                "departamento": (cli.cod_departamento if cli and cli.cod_departamento else "14"),
                "municipio": (cli.cod_municipio if cli and cli.cod_municipio else "20"),
                "complemento": (cli.direccion if cli and cli.direccion else "El Salvador"),
            },
            "telefono": _solo_digitos(cli.telefono) if cli and cli.telefono else None,
            "correo": cli.correo if cli else None,
        }
    else:
        tipo_doc = (cli.tipo_documento_mh if cli and cli.tipo_documento_mh else ("13" if len(doc_clean) == 9 else ("36" if len(doc_clean) == 14 else None)))
        receptor = {
            "tipoDocumento": tipo_doc if doc_clean else None,
            "numDocumento": (cli.documento if cli and doc_clean else None),
            "nrc": _solo_digitos(cli.nrc) if cli and cli.nrc else None,
            "nombre": cli.nombre if cli else "Consumidor Final",
            "codActividad": cli.cod_actividad if cli else None,
            "descActividad": (cli.desc_actividad or cli.giro) if cli else None,
            "direccion": (
                {
                    "departamento": cli.cod_departamento,
                    "municipio": cli.cod_municipio,
                    "complemento": cli.direccion or "El Salvador",
                }
                if (cli and cli.cod_departamento and cli.cod_municipio)
                else None
            ),
            "telefono": _solo_digitos(cli.telefono) if cli and cli.telefono else None,
            "correo": cli.correo if cli else None,
        }

    total_pagar = round2(Decimal(venta.total))
    fel_payload = construir_payload_fel_eret(db, venta) if dte_tipo == "18" else construir_payload_fel_emit(db, venta)
    resumen = {
        "totalGravada": float(round2(Decimal(venta.subtotal) if es_ccf else total_pagar)),
        "tributos": (
            [{"codigo": "20", "descripcion": "Impuesto al Valor Agregado 13%", "valor": float(round2(Decimal(venta.impuesto)))}]
            if es_ccf
            else None
        ),
        "montoTotalOperacion": float(total_pagar),
        "totalPagar": float(total_pagar),
        "totalIva": float(round2(Decimal(venta.impuesto))) if not es_ccf else None,
        "condicionOperacion": 2 if venta.metodo_pago == "Credito" else 1,
    }

    return {
        "identificacion": identificacion,
        "emisor": emisor,
        "receptor": receptor,
        "resumen": resumen,
        "felEmitPayload": fel_payload,
    }


def obtener_enlaces_publicos_dte(db: Session, venta: Venta) -> dict:
    """Llama `GET /api/Dtes/{dteId}/public-link` y guarda pdfUrl, jsonUrl y ticketUrl firmados HMAC."""
    if not venta.dte_id_remoto:
        raise HTTPException(status_code=400, detail="Esta venta aún no tiene un dteId emitido en FEL-SV.")
    base = settings.FEL_API_BASE_URL.strip()
    data = _fel_request("GET", f"/api/Dtes/{urllib.parse.quote(venta.dte_id_remoto, safe='')}/public-link")

    pdf_url = _resolve_public_url(base, data.get("pdfUrl") or data.get("pdf_url"))
    json_url = _resolve_public_url(base, data.get("jsonUrl") or data.get("json_url"))
    ticket_url = _resolve_public_url(base, data.get("ticketUrl") or data.get("ticket_url"))

    if pdf_url:
        venta.dte_pdf_url = pdf_url
    if json_url:
        venta.dte_json_url = json_url
    if ticket_url:
        venta.dte_ticket_url = ticket_url

    return {
        "dte_id_remoto": venta.dte_id_remoto,
        "pdf_url": venta.dte_pdf_url,
        "json_url": venta.dte_json_url,
        "ticket_url": venta.dte_ticket_url,
    }


def emitir_dte_fel(db: Session, venta: Venta) -> dict:
    """
    Ejecuta transmisión oficial contra FEL-SV v2.1:
    - ERET (`18`): `POST /api/Events/eret` (Evento de Retorno para FE 01 / FEX 11 / FSE 14).
    - DTEs (`01`, `03`, `04`, `05`, `06`): `POST /api/Dtes/emit`.
    Actualiza la venta y obtiene enlaces públicos firmados HMAC.
    """
    if not venta.dte_tipo:
        preparar_dte_venta(db, venta)
    if not venta.dte_tipo:
        raise HTTPException(status_code=400, detail=f"El tipo '{venta.tipo_comprobante}' no genera DTE fiscal.")

    if venta.dte_tipo == "18":
        payload = construir_payload_fel_eret(db, venta)
        resp = _fel_request("POST", "/api/Events/eret", body=payload)
    else:
        payload = construir_payload_fel_emit(db, venta)
        resp = _fel_request("POST", "/api/Dtes/emit", body=payload)

    dte_id = str(resp.get("dteId") or resp.get("eventId") or resp.get("id") or resp.get("dte_id") or "").strip() or None
    sello = str(resp.get("selloRecepcion") or resp.get("selloRecibido") or resp.get("sello_recibido") or "").strip() or None
    cod_gen_remoto = str(resp.get("codigoGeneracion") or resp.get("codigo_generacion") or "").strip().upper() or None
    estado_remoto = str(resp.get("estado") or resp.get("status") or "").strip().upper()

    if dte_id:
        venta.dte_id_remoto = dte_id
    if sello:
        venta.dte_sello_recibido = sello
    if cod_gen_remoto and len(cod_gen_remoto) == 36:
        venta.dte_codigo_generacion = cod_gen_remoto

    if estado_remoto in ("PROCESADO", "PROCESSED", "ACEPTADO", "APROBADO") or sello:
        venta.dte_estado = "PROCESADO"
    elif "CONTING" in estado_remoto or estado_remoto in ("EN_COLA", "QUEUED", "PENDIENTE"):
        venta.dte_estado = "CONTINGENCIA"
    elif estado_remoto in ("RECHAZADO", "REJECTED", "ERROR"):
        venta.dte_estado = "RECHAZADO"
    else:
        venta.dte_estado = "PROCESADO" if dte_id else "PENDIENTE_TRANSMISION"

    venta.dte_fecha_procesamiento = datetime.now()
    venta.dte_respuesta_json = resp
    if venta.dte_estado == "RECHAZADO":
        logger.warning(
            "FEL-SV DTE RECHAZADO venta=%s tipo=%s motivo=%s",
            venta.id_venta,
            venta.dte_tipo,
            extraer_mensaje_error_dte(resp) or str(resp)[:350],
        )

    # Si tenemos dteId, solicitamos los enlaces firmados HMAC (PDF A4 / JSON / Ticket 80mm)
    if venta.dte_id_remoto:
        try:
            obtener_enlaces_publicos_dte(db, venta)
        except Exception:
            logger.warning("No se pudieron obtener enlaces públicos FEL para venta=%s", venta.id_venta)

    return {
        "id_venta": venta.id_venta,
        "dte_id_remoto": venta.dte_id_remoto,
        "dte_tipo": venta.dte_tipo,
        "dte_codigo_generacion": venta.dte_codigo_generacion,
        "dte_numero_control": venta.dte_numero_control,
        "dte_sello_recibido": venta.dte_sello_recibido,
        "dte_estado": venta.dte_estado,
        "dte_pdf_url": venta.dte_pdf_url,
        "dte_json_url": venta.dte_json_url,
        "dte_ticket_url": venta.dte_ticket_url,
    }


def transmitir_dte_si_habilitado(db: Session, venta: Venta) -> None:
    """
    Hook automático llamado al finalizar ventas POS o despachar Pedidos Web.
    Nunca lanza excepción no controlada para garantizar continuidad de caja.
    """
    if venta.dte_estado != "PENDIENTE_TRANSMISION":
        return
    if not fel_esta_configurado():
        return
    try:
        emitir_dte_fel(db, venta)
    except HTTPException as exc:
        venta.dte_estado = "ERROR_TRANSMISION"
        venta.dte_respuesta_json = {"error": exc.detail, "status_code": exc.status_code}
        logger.warning("Transmisión FEL fallida (venta=%s conservada para reintento): %s", venta.id_venta, exc.detail)
    except Exception:
        venta.dte_estado = "ERROR_TRANSMISION"
        logger.exception("Error inesperado en transmisión FEL automática para venta=%s", venta.id_venta)


def consultar_dte_fel(db: Session, venta: Venta) -> dict:
    """Consulta estado y Sello de Recepción en tiempo real ante MH (`POST /api/Dtes/consult`)."""
    if not venta.dte_tipo or not venta.dte_codigo_generacion:
        raise HTTPException(status_code=400, detail="Esta venta no posee código de generación DTE.")
    resp = _fel_request(
        "POST",
        "/api/Dtes/consult",
        body={"tipoDte": venta.dte_tipo, "codigoGeneracion": venta.dte_codigo_generacion},
    )
    sello = str(resp.get("selloRecibido") or resp.get("sello_recibido") or "").strip() or None
    estado_remoto = str(resp.get("estado") or resp.get("status") or "").strip().upper()
    if sello:
        venta.dte_sello_recibido = sello
        venta.dte_estado = "PROCESADO"
    elif estado_remoto in ("PROCESADO", "INVALIDADO", "RECHAZADO", "CONTINGENCIA"):
        venta.dte_estado = estado_remoto
    venta.dte_respuesta_json = resp
    return {
        "id_venta": venta.id_venta,
        "dte_estado": venta.dte_estado,
        "dte_sello_recibido": venta.dte_sello_recibido,
        "respuesta": resp,
    }


def enviar_correo_dte_fel(db: Session, venta: Venta, email_override: str | None = None) -> dict:
    """Reenvía `.json` oficial y `.pdf` A4 al correo del receptor (`POST /api/Dtes/{dteId}/send-email`)."""
    if not venta.dte_id_remoto:
        raise HTTPException(status_code=400, detail="La venta aún no ha sido emitida en FEL-SV.")
    body = {"email": email_override.strip()} if (email_override and email_override.strip()) else {}
    return _fel_request("POST", f"/api/Dtes/{urllib.parse.quote(venta.dte_id_remoto, safe='')}/send-email", body=body)


def invalidar_dte_fel(db: Session, venta: Venta, motivo: str, admin: Usuario) -> dict | None:
    """Emite Evento de Invalidación v3 (`POST /api/Invalidation`) cuando se anula una venta procesada."""
    if not fel_esta_configurado() or not venta.dte_id_remoto or venta.dte_estado not in ("PROCESADO", "CONTINGENCIA"):
        return None

    cfg = db.query(ConfiguracionNegocio).filter(ConfiguracionNegocio.id_configuracion == 1).first()
    cli = venta.cliente
    doc_resp = _solo_digitos(cfg.nit if cfg else "") or "00000000000000"
    doc_sol = _solo_digitos(cli.documento if cli else "") or "000000000"
    tip_doc_sol = (cli.tipo_documento_mh if cli and cli.tipo_documento_mh else ("36" if len(doc_sol) == 14 else "13"))

    body = {
        "dteId": venta.dte_id_remoto,
        "tipoAnulacion": 2,
        "motivoAnulacion": motivo.strip()[:250],
        "nombreResponsable": admin.nombre_completo,
        "tipDocResponsable": "36",
        "numDocResponsable": doc_resp,
        "nombreSolicita": cli.nombre if cli else "Consumidor Final",
        "tipDocSolicita": tip_doc_sol,
        "numDocSolicita": doc_sol,
        "codigoGeneracionR": None,
    }
    resp = _fel_request("POST", "/api/Invalidation", body=body)
    venta.dte_estado = "INVALIDADO"
    venta.dte_respuesta_json = resp
    return resp


def consultar_salud_y_contingencia_fel() -> dict:
    if not fel_esta_configurado():
        return {"habilitado": False, "salud": "NO_CONFIGURADO", "contingencia_activa": False}
    salud = _fel_request("GET", "/health", include_auth=False)
    cont = _fel_request("GET", "/api/Contingency/active", include_auth=True)
    return {
        "habilitado": True,
        "api_url": settings.FEL_API_BASE_URL.strip(),
        "salud": salud,
        "contingencia": cont,
    }


def iniciar_contingencia_fel(codigo_motivo: str, descripcion_motivo: str) -> dict:
    return _fel_request(
        "POST",
        "/api/Contingency/start",
        body={"codigoMotivo": codigo_motivo, "descripcionMotivo": descripcion_motivo.strip()},
    )


def detener_contingencia_fel() -> dict:
    return _fel_request("POST", "/api/Contingency/stop", body={})


def emitir_fse_fel(db: Session, datos: dict) -> dict:
    """
    Emite y transmite una Factura de Sujeto Excluido — FSE (`14`, v2 — fe-fse-v2.json)
    vía `POST /api/Dtes/emit` en FEL-SV (para compras o servicios a proveedores no contribuyentes).
    """
    if not fel_esta_configurado():
        raise HTTPException(status_code=503, detail="La integración FEL-SV no está habilitada en el servidor.")

    cfg = db.query(ConfiguracionNegocio).filter(ConfiguracionNegocio.id_configuracion == 1).first()
    ambiente = cfg.dte_ambiente if cfg and cfg.dte_ambiente else "00"
    estab = (cfg.cod_establecimiento_mh if cfg and cfg.cod_establecimiento_mh else "M001")[:4].upper().ljust(4, "0")
    pv = (cfg.cod_punto_venta_mh if cfg and cfg.cod_punto_venta_mh else "P001")[:4].upper().ljust(4, "0")

    seq_num = int(datetime.now().timestamp() * 1000) % 1_000_000_000_000_000
    numero_control = f"DTE-14-{estab}{pv}-{seq_num:015d}"
    codigo_generacion = str(uuid.uuid4()).upper()

    doc_digits = _solo_digitos(datos.get("num_documento"))
    tipo_doc = datos.get("tipo_documento_mh") or ("36" if len(doc_digits) == 14 else "13")
    if len(doc_digits) == 14:
        tipo_doc = "36"
    elif tipo_doc == "13" and len(doc_digits) != 9:
        raise HTTPException(
            status_code=400,
            detail=f"El DUI del sujeto excluido debe tener exactamente 9 dígitos (ingresado: '{doc_digits}').",
        )
    elif tipo_doc == "36" and len(doc_digits) not in (9, 14):
        raise HTTPException(
            status_code=400,
            detail="El NIT del sujeto excluido debe tener 14 dígitos o 9 dígitos de DUI homologado.",
        )

    correo_ok, correo_valido, correo_err = validar_correo_dte(datos.get("correo"))
    if not correo_ok:
        raise HTTPException(status_code=400, detail=correo_err)

    direccion_dte = construir_direccion_dte20(
        datos.get("cod_departamento") or "14",
        datos.get("cod_municipio") or "20",
        datos.get("direccion") or "La Unión, El Salvador",
    )

    sujeto = {
        "tipoDocumento": tipo_doc,
        "numDocumento": doc_digits,
        "nombre": datos["nombre"].strip(),
        "codActividad": (datos.get("cod_actividad") or "10005").strip(),
        "descActividad": (datos.get("desc_actividad") or "Otros").strip(),
        "direccion": direccion_dte,
    }
    tel = _solo_digitos(datos.get("telefono"))
    if tel:
        sujeto["telefono"] = tel
    if correo_valido:
        sujeto["correo"] = correo_valido

    cuerpo = []
    total_compra = Decimal("0.00")
    for idx, it in enumerate(datos["items"], start=1):
        cant = round2(Decimal(str(it["cantidad"])))
        p_uni = round4(Decimal(str(it["precio_uni"])))
        desc = round2(Decimal(str(it.get("descuento", 0))))
        sub_linea = round2(max(Decimal("0.00"), (cant * p_uni) - desc))
        total_compra += sub_linea
        item_obj = {
            "tipoItem": int(it.get("tipo_item", 1)),
            "codigo": f"FSE-{idx:03d}",
            "descripcion": str(it["descripcion"]).strip()[:200],
            "cantidad": float(cant),
            "uniMedida": 59 if int(it.get("tipo_item", 1)) == 1 else 99,
            "precioUni": float(p_uni),
        }
        if desc > 0:
            item_obj["montoDescu"] = float(desc)
        cuerpo.append(item_obj)

    ret_renta = round2(total_compra * Decimal("0.10")) if datos.get("aplicar_retencion_renta") else Decimal("0.00")
    total_pagar = round2(max(Decimal("0.00"), total_compra - ret_renta))

    raw_dte = {
        "identificacion": {
            "ambiente": ambiente,
            "tipoDte": "14",
            "numeroControl": numero_control,
            "codigoGeneracion": codigo_generacion,
        },
        "receptor": sujeto,
        "sujetoExcluido": sujeto,
        "cuerpoDocumento": cuerpo,
        "resumen": {
            "condicionOperacion": int(datos.get("condicion_operacion", 1)),
            "formaPago": datos.get("forma_pago") or "01",
            "reteRenta": float(ret_renta),
            "observaciones": (datos.get("observaciones") or "").strip() or None,
        },
    }

    payload = {
        "rawDteJson": json.dumps(raw_dte, ensure_ascii=False),
        "tipoDte": "14",
        "numeroControl": numero_control,
        "receptorDocumento": doc_digits,
        "receptorNombre": sujeto["nombre"],
        "montoTotal": float(total_pagar),
    }

    resp = _fel_request("POST", "/api/Dtes/emit", body=payload)
    dte_id = str(resp.get("dteId") or resp.get("id") or "").strip() or None
    sello = str(resp.get("selloRecepcion") or resp.get("selloRecibido") or resp.get("sello_recibido") or "").strip() or None
    cod_gen_remoto = str(resp.get("codigoGeneracion") or "").strip().upper() or codigo_generacion
    estado_raw = str(resp.get("estado") or resp.get("status") or "").strip().upper()
    if estado_raw in ("PROCESADO", "PROCESSED", "ACEPTADO", "APROBADO") or sello:
        estado = "PROCESADO"
    elif "CONTING" in estado_raw:
        estado = "CONTINGENCIA"
    elif estado_raw in ("RECHAZADO", "REJECTED", "ERROR"):
        estado = "RECHAZADO"
    else:
        estado = estado_raw or "PENDIENTE"

    pdf_url = json_url = ticket_url = None
    if dte_id and estado != "RECHAZADO":
        try:
            base = settings.FEL_API_BASE_URL.strip()
            links = _fel_request("GET", f"/api/Dtes/{urllib.parse.quote(dte_id, safe='')}/public-link")
            pdf_url = _resolve_public_url(base, links.get("pdfUrl") or links.get("pdf_url"))
            json_url = _resolve_public_url(base, links.get("jsonUrl") or links.get("json_url"))
            ticket_url = _resolve_public_url(base, links.get("ticketUrl") or links.get("ticket_url"))
        except Exception:
            logger.warning("No se pudieron obtener enlaces públicos FEL para FSE dte_id=%s", dte_id)

    err_msg = extraer_mensaje_error_dte(resp) if estado == "RECHAZADO" else None
    if estado == "RECHAZADO":
        logger.warning("FEL-SV FSE-14 RECHAZADO num=%s motivo=%s", numero_control, err_msg or str(resp)[:350])

    return {
        "dte_tipo": "14",
        "dte_id_remoto": dte_id,
        "codigo_generacion": cod_gen_remoto,
        "numero_control": numero_control,
        "sello_recibido": sello,
        "estado": estado,
        "mensaje_error": err_msg,
        "monto_compra": float(total_compra),
        "retencion_renta": float(ret_renta),
        "total_pagar": float(total_pagar),
        "pdf_url": pdf_url,
        "ticket_url": ticket_url,
        "json_url": json_url,
    }


def emitir_eop_fel(items_in: list[dict]) -> dict:
    """
    Emite y transmite un Evento de Operaciones Especiales — EOP (`17`, v1 — fe-eop-v1.json)
    vía `POST /api/Events/eop` según Normativa DTE 2.0 y MANUAL_INTEGRACION_POS.md Sec. 4.3.
    Regla MH (`fe-eop-v1.json`):
    - No mezclar `tipoDocumento` ("02" FVS y "97" Control Interno) en el mismo evento.
    - Cuando se declara por rango (`docDel`/`docAl`, obligatorio en "02" FVS),
      `fechaEmision` en `cuerpoDocumento` NO aplica y debe enviarse en `null` (evita
      `[cuerpoDocumento.item.N.fechaEmision] VALOR EN CAMPO NO APLICA`).
    - Solo en declaración individual sin rango (`97` uno a uno) aplica `fechaEmision` (UTC-6).
    """
    if not fel_esta_configurado():
        raise HTTPException(status_code=503, detail="La integración FEL-SV no está habilitada en el servidor.")

    tipos = {str(it.get("tipo_documento") or "").strip() for it in items_in}
    if len(tipos) > 1:
        raise HTTPException(
            status_code=400,
            detail="MH no permite mezclar documentos 02 (FVS) y 97 (Control Interno) en el mismo Evento EOP (17).",
        )

    hoy_sv = _fecha_sv(None).strftime("%Y-%m-%d")
    items_payload = []
    monto_total = Decimal("0.00")
    for idx, it in enumerate(items_in, start=1):
        tipo_doc = str(it["tipo_documento"]).strip()
        cant = int(it["cantidad"])
        p_uni = round4(Decimal(str(it["precio_uni"])))
        v_grav = (
            round2(Decimal(str(it["venta_gravada"])))
            if it.get("venta_gravada") is not None
            else round2(Decimal(cant) * p_uni)
        )
        monto_total += v_grav

        doc_del = str(it.get("doc_del") or "").strip()[:30] or None
        doc_al = str(it.get("doc_al") or "").strip()[:30] or None
        if tipo_doc == "02" and (not doc_del or not doc_al):
            raise HTTPException(
                status_code=400,
                detail=f"Fila {idx}: para FVS (02) debes indicar el rango correlativo Del y Al.",
            )
        if bool(doc_del) != bool(doc_al):
            raise HTTPException(
                status_code=400,
                detail=f"Fila {idx}: si usas rango debes completar tanto Del como Al.",
            )

        es_por_rango = bool(doc_del and doc_al) or tipo_doc == "02"
        if es_por_rango:
            # MH rechaza fechaEmision no nula cuando se declara por rango / FVS 02
            fec_str = None
        else:
            fec_raw = it.get("fecha_emision")
            fec_str = (
                fec_raw.isoformat()
                if hasattr(fec_raw, "isoformat")
                else (str(fec_raw).strip() if fec_raw else hoy_sv)
            )

        items_payload.append(
            {
                "tipoDocumento": tipo_doc,
                "fechaEmision": fec_str,
                "cantidad": cant,
                "descripcion": str(it["descripcion"]).strip()[:250],
                "docDel": doc_del,
                "docAl": doc_al,
                "precioUni": float(p_uni),
                "ventaGravada": float(v_grav),
            }
        )

    resp = _fel_request("POST", "/api/Events/eop", body={"items": items_payload})
    event_id = str(resp.get("eventId") or resp.get("dteId") or resp.get("id") or "").strip() or None
    sello = str(resp.get("selloRecepcion") or resp.get("selloRecibido") or resp.get("sello_recibido") or "").strip() or None
    cod_gen = str(resp.get("codigoGeneracion") or resp.get("codigo_generacion") or "").strip().upper() or None
    estado_raw = str(resp.get("estado") or resp.get("status") or "").strip().upper()
    if estado_raw in ("PROCESADO", "PROCESSED", "ACEPTADO", "APROBADO") or sello:
        estado = "PROCESADO"
    elif "CONTING" in estado_raw:
        estado = "CONTINGENCIA"
    elif estado_raw in ("RECHAZADO", "REJECTED", "ERROR"):
        estado = "RECHAZADO"
    else:
        estado = estado_raw or "PENDIENTE"

    err_msg = extraer_mensaje_error_dte(resp) if estado == "RECHAZADO" else None
    if estado == "RECHAZADO":
        logger.warning("FEL-SV EOP-17 RECHAZADO motivo=%s", err_msg or str(resp)[:350])

    return {
        "tipo_evento": "17",
        "event_id": event_id,
        "codigo_generacion": cod_gen,
        "sello_recibido": sello,
        "estado": estado,
        "mensaje_error": err_msg,
        "monto_total": float(round2(monto_total)),
        "items_enviados": len(items_payload),
    }


def listar_eventos_fel() -> list[dict]:
    """Consulta el historial de Eventos 17 (EOP) y 18 (ERET) registrados en FEL-SV (`GET /api/Events`)."""
    if not fel_esta_configurado():
        return []
    data = _fel_request("GET", "/api/Events")
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for k in ("items", "events", "eventos", "data"):
            if isinstance(data.get(k), list):
                return data[k]
    return []
