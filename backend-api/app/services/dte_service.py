"""
Adaptador DTE (Documentos Tributarios Electrónicos) — Ministerio de Hacienda de El Salvador.

Deja 100% preparada la estructura oficial de DTE (FE 01, CCF 03, NRE 04, NCE 05, NDE 06):
- Asigna codigoGeneracion (UUID v4 mayúsculas) y numeroControl (31 chars) al registrar cada venta.
- Construye el JSON oficial listo para firmar y transmitir a Hacienda.
- Cuando se reciban las credenciales del API de Hacienda / firmador (variables de entorno MH_DTE_*),
  solo se conecta el cliente HTTP dentro de `transmitir_dte_si_habilitado` sin alterar BD ni POS/Web.
"""
from datetime import datetime
from decimal import Decimal
import logging
import re
import uuid

from sqlalchemy.orm import Session

from app.core.financial import round2, round4
from app.models.models import ConfiguracionNegocio, Venta

logger = logging.getLogger("carmenza.dte")

MAP_TIPO_COMPROBANTE_DTE: dict[str, str] = {
    "Factura": "01",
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


def _solo_digitos(val: str | None) -> str:
    return re.sub(r"\D+", "", val or "")


def preparar_dte_venta(db: Session, venta: Venta) -> None:
    """
    Asigna identificadores oficiales de Hacienda (codigoGeneracion y numeroControl) a la venta
    justo después de `db.flush()` (cuando ya existe `venta.id_venta`).
    """
    dte_tipo = MAP_TIPO_COMPROBANTE_DTE.get(venta.tipo_comprobante)
    if not dte_tipo:
        venta.dte_tipo = None
        venta.dte_estado = "NO_APLICA"
        return

    cfg = db.query(ConfiguracionNegocio).filter(ConfiguracionNegocio.id_configuracion == 1).first()
    estab = (cfg.cod_establecimiento_mh if cfg and cfg.cod_establecimiento_mh else "M001")[:4].upper().ljust(4, "0")
    pv = (cfg.cod_punto_venta_mh if cfg and cfg.cod_punto_venta_mh else "P001")[:4].upper().ljust(4, "0")

    venta.dte_tipo = dte_tipo
    venta.dte_codigo_generacion = str(uuid.uuid4()).upper()
    venta.dte_numero_control = f"DTE-{dte_tipo}-{estab}{pv}-{venta.id_venta:015d}"
    venta.dte_estado = "PENDIENTE_TRANSMISION"


def construir_json_dte(db: Session, venta: Venta) -> dict:
    """
    Construye el documento JSON siguiendo el esquema oficial del Ministerio de Hacienda SV
    para FE (01) y CCF (03), listo para firma JWS y transmisión al API de recepción.
    """
    cfg = db.query(ConfiguracionNegocio).filter(ConfiguracionNegocio.id_configuracion == 1).first()
    dte_tipo = venta.dte_tipo or MAP_TIPO_COMPROBANTE_DTE.get(venta.tipo_comprobante, "01")
    es_ccf = dte_tipo == "03"
    version = 3 if es_ccf else 1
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
        "tipoContingencia": None,
        "motivoContin": None,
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
        "tipoEstablecimiento": "01",
        "direccion": {
            "departamento": (cfg.cod_departamento if cfg and cfg.cod_departamento else "14"),
            "municipio": (cfg.cod_municipio if cfg and cfg.cod_municipio else "20"),
            "complemento": cfg.direccion if cfg else "Carretera Ruta Militar, La Carmenza",
        },
        "telefono": _solo_digitos(cfg.telefono if cfg else "") or "00000000",
        "correo": (cfg.correo if cfg and cfg.correo else "facturacion@ferreterialacarmenza.com"),
        "codEstableMH": (cfg.cod_establecimiento_mh if cfg else "M001"),
        "codPuntoVentaMH": (cfg.cod_punto_venta_mh if cfg else "P001"),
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

    cuerpo = []
    for idx, d in enumerate(venta.detalles, start=1):
        sub_total = round2(Decimal(d.subtotal))
        precio_u = round4(Decimal(d.precio_unitario))
        if es_ccf:
            venta_gravada = round2(sub_total / Decimal("1.13"))
            precio_u_neto = round4(precio_u / Decimal("1.13"))
            cuerpo.append({
                "numItem": idx,
                "tipoItem": 1,
                "cantidad": float(d.cantidad_vendida),
                "codigo": d.producto.sku_interno if d.producto else str(d.id_producto),
                "uniMedida": 59,  # Unidad (CAT-014)
                "descripcion": f"{d.producto.nombre if d.producto else 'Artículo'} ({d.presentacion})",
                "precioUni": float(precio_u_neto),
                "montoDescu": float(round2(Decimal(d.descuento))),
                "ventaNoSuj": 0.0,
                "ventaExenta": 0.0,
                "ventaGravada": float(venta_gravada),
                "tributos": ["20"],  # IVA 13%
            })
        else:
            iva_item = round2(sub_total - (sub_total / Decimal("1.13")))
            cuerpo.append({
                "numItem": idx,
                "tipoItem": 1,
                "cantidad": float(d.cantidad_vendida),
                "codigo": d.producto.sku_interno if d.producto else str(d.id_producto),
                "uniMedida": 59,
                "descripcion": f"{d.producto.nombre if d.producto else 'Artículo'} ({d.presentacion})",
                "precioUni": float(precio_u),
                "montoDescu": float(round2(Decimal(d.descuento))),
                "ventaNoSuj": 0.0,
                "ventaExenta": 0.0,
                "ventaGravada": float(sub_total),
                "tributos": None,
                "ivaItem": float(iva_item),
            })

    total_pagar = round2(Decimal(venta.total))
    resumen = {
        "totalNoSuj": 0.0,
        "totalExenta": 0.0,
        "totalGravada": float(round2(Decimal(venta.subtotal) if es_ccf else total_pagar)),
        "subTotalVentas": float(round2(Decimal(venta.subtotal) if es_ccf else total_pagar)),
        "descuNoSuj": 0.0,
        "descuExenta": 0.0,
        "descuGravada": float(round2(Decimal(venta.descuento))),
        "totalDescu": float(round2(Decimal(venta.descuento))),
        "tributos": (
            [{"codigo": "20", "descripcion": "Impuesto al Valor Agregado 13%", "valor": float(round2(Decimal(venta.impuesto)))}]
            if es_ccf
            else None
        ),
        "subTotal": float(round2(Decimal(venta.subtotal) if es_ccf else total_pagar)),
        "ivaRete1": 0.0,
        "reteRenta": 0.0,
        "montoTotalOperacion": float(total_pagar),
        "totalPagar": float(total_pagar),
        "totalIva": float(round2(Decimal(venta.impuesto))) if not es_ccf else None,
        "condicionOperacion": 2 if venta.metodo_pago == "Credito" else 1,
        "pagos": [
            {
                "codigo": MAP_METODO_PAGO_MH.get(venta.metodo_pago, "01"),
                "montoPago": float(total_pagar),
                "referencia": None,
                "plazo": "01" if venta.metodo_pago == "Credito" else None,
                "periodo": 30 if venta.metodo_pago == "Credito" else None,
            }
        ],
    }

    return {
        "identificacion": identificacion,
        "emisor": emisor,
        "receptor": receptor,
        "cuerpoDocumento": cuerpo,
        "resumen": resumen,
    }


def transmitir_dte_si_habilitado(db: Session, venta: Venta) -> None:
    """
    Punto único de integración futura con el API del Ministerio de Hacienda / Firmador.
    Mientras `habilitar_dte` sea False o no existan credenciales MH_DTE_*, deja el documento
    listo en `PENDIENTE_TRANSMISION` sin interrumpir el cobro POS ni el despacho Web.
    """
    if venta.dte_estado != "PENDIENTE_TRANSMISION":
        return
    cfg = db.query(ConfiguracionNegocio).filter(ConfiguracionNegocio.id_configuracion == 1).first()
    if not cfg or not cfg.habilitar_dte:
        return
    logger.info(
        "DTE listo para transmisión futura: venta=%s tipo=%s codigo=%s",
        venta.id_venta,
        venta.dte_tipo,
        venta.dte_codigo_generacion,
    )
