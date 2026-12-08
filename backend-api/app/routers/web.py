from datetime import datetime, timedelta
from decimal import Decimal
import hashlib
import hmac
import json
import re
import secrets
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import ValidationError
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db, lock_query
from app.core.financial import desglosar_iva_incluido, round2, round3, round4
from app.core.security import enforce_rate_limit, get_client_ip, get_current_user, is_admin
from app.models.models import (
    ConfiguracionNegocio,
    DetallePedidoWeb,
    DetalleVenta,
    KardexInventario,
    PedidoWeb,
    Producto,
    Usuario,
    Venta,
)
from app.routers.productos import map_producto_web
from app.schemas.schemas import (
    ActualizarEstadoPedidoWebIn,
    CrearPedidoWebRequest,
    ProductoWebOut,
    WompiWebhookIn,
)
from app.services.audit_service import registrar_auditoria

router = APIRouter(prefix="/api/v1", tags=["E-Commerce y Pedidos Web"])


def _only_digits(val: str) -> str:
    return re.sub(r"\D+", "", val or "")


def _mask_name(full_name: str) -> str:
    parts = [p for p in (full_name or "").strip().split() if p]
    if not parts:
        return "Cliente"
    masked = []
    for p in parts[:3]:
        masked.append(p[0].upper() + "***" if len(p) > 1 else p[0].upper() + "*")
    return " ".join(masked)


def _liberar_reservas_vencidas(db: Session) -> int:
    """Libera stock_reservado_web de pedidos impagos cuya reserva expiró (protección Anti-Denial of Inventory)."""
    ahora = datetime.now()
    vencidos = (
        lock_query(
            db.query(PedidoWeb).filter(
                PedidoWeb.estado_pedido == "Nuevo",
                PedidoWeb.estado_pago == "Pendiente",
                PedidoWeb.reserva_expira_en.isnot(None),
                PedidoWeb.reserva_expira_en < ahora,
            ),
            db,
        )
        .limit(20)
        .all()
    )
    if not vencidos:
        return 0

    for pedido in vencidos:
        prod_ids = sorted({d.id_producto for d in pedido.detalles})
        prods = (
            lock_query(
                db.query(Producto).filter(Producto.id_producto.in_(prod_ids)).order_by(Producto.id_producto.asc()),
                db,
            )
            .all()
        )
        pmap = {p.id_producto: p for p in prods}
        for det in pedido.detalles:
            prod = pmap.get(det.id_producto)
            if not prod:
                continue
            prod.stock_reservado_web = max(
                Decimal("0.000"),
                round3(Decimal(prod.stock_reservado_web) - Decimal(det.cantidad_unidades_base)),
            )
        pedido.estado_pedido = "Cancelado"
    db.flush()
    return len(vencidos)


@router.get("/web/config-publica")
def config_publica(db: Session = Depends(get_db)):
    cfg = db.query(ConfiguracionNegocio).filter(ConfiguracionNegocio.id_configuracion == 1).first()
    if not cfg:
        return {}
    return {
        "nombre_comercial": cfg.nombre_comercial,
        "direccion": cfg.direccion,
        "horario_atencion": cfg.horario_atencion,
        "whatsapp_pedidos": cfg.whatsapp_pedidos,
        "simbolo_moneda": cfg.simbolo_moneda,
        "tarifa_envio_local": cfg.tarifa_envio_local,
        "monto_envio_gratis": cfg.monto_envio_gratis,
        "tiempo_preparacion_pickup": cfg.tiempo_preparacion_pickup,
        "banco_transferencia": cfg.banco_transferencia,
        "numero_cuenta_banco": cfg.numero_cuenta_banco,
        "titular_cuenta_banco": cfg.titular_cuenta_banco,
        "wompi_habilitado": cfg.wompi_habilitado,
    }


@router.get("/web/catalogo", response_model=list[ProductoWebOut])
def catalogo_web(
    q: str | None = Query(default=None, max_length=120),
    id_categoria: int | None = None,
    id_marca: int | None = None,
    destacados: bool = False,
    db: Session = Depends(get_db),
):
    query = db.query(Producto).filter(Producto.estado == True, Producto.visible_web == True)
    if q:
        like_term = f"%{q.strip()}%"
        query = query.filter(or_(Producto.nombre.ilike(like_term), Producto.sku_interno.ilike(like_term)))
    if id_categoria:
        query = query.filter(Producto.id_categoria == id_categoria)
    if id_marca:
        query = query.filter(Producto.id_marca == id_marca)
    if destacados:
        query = query.filter(Producto.es_destacado == True)

    rows = query.order_by(Producto.es_destacado.desc(), Producto.nombre.asc()).limit(200).all()
    return [map_producto_web(p) for p in rows]


@router.get("/web/productos/{slug}", response_model=ProductoWebOut)
def detalle_producto_web(slug: str, db: Session = Depends(get_db)):
    prod = (
        db.query(Producto)
        .filter(Producto.slug == slug, Producto.estado == True, Producto.visible_web == True)
        .first()
    )
    if not prod:
        raise HTTPException(status_code=404, detail="Producto no disponible en la tienda.")
    return map_producto_web(prod)


@router.post("/web/pedidos", status_code=201)
def crear_pedido_web(
    payload: CrearPedidoWebRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Crea un pedido online, valida teléfono, aplica rate limiting y reserva stock con expiración (TTL)."""
    enforce_rate_limit(request, bucket="web_create_order", max_requests=8, window_seconds=60)

    if len(_only_digits(payload.cliente_telefono)) < 7:
        raise HTTPException(status_code=400, detail="Ingresa un número de teléfono válido (al menos 7 dígitos).")

    if payload.tipo_entrega == "EnvioDomicilio" and not (payload.direccion_entrega or "").strip():
        raise HTTPException(status_code=400, detail="Para envío a domicilio debes indicar la dirección exacta.")

    _liberar_reservas_vencidas(db)

    cfg = db.query(ConfiguracionNegocio).filter(ConfiguracionNegocio.id_configuracion == 1).first()

    # M-04: Bloqueo de filas de productos en orden ascendente por id para evitar condiciones de carrera
    prod_ids = sorted({it.id_producto for it in payload.items})
    prods_rows = (
        lock_query(
            db.query(Producto)
            .filter(Producto.id_producto.in_(prod_ids), Producto.estado == True, Producto.visible_web == True)
            .order_by(Producto.id_producto.asc()),
            db,
        )
        .all()
    )
    prod_map = {p.id_producto: p for p in prods_rows}

    subtotal = Decimal("0.00")
    detalles_prep = []
    acumulado_por_prod: dict[int, Decimal] = {}

    for item in payload.items:
        prod = prod_map.get(item.id_producto)
        if not prod:
            raise HTTPException(status_code=404, detail=f"Producto ID {item.id_producto} no disponible.")

        if item.presentacion == "Caja":
            if not prod.cantidad_por_empaque or Decimal(prod.cantidad_por_empaque) <= 0:
                raise HTTPException(status_code=400, detail=f"'{prod.nombre}' no tiene presentación por caja.")
            factor = Decimal(prod.cantidad_por_empaque)
            precio_u = (
                Decimal(prod.precio_caja)
                if prod.precio_caja is not None and Decimal(prod.precio_caja) > 0
                else round4(Decimal(prod.precio_detalle) * factor)
            )
            cant_base = round3(Decimal(item.cantidad) * factor)
        else:
            precio_u = Decimal(prod.precio_detalle)
            cant_base = round3(item.cantidad)

        acumulado_por_prod[prod.id_producto] = acumulado_por_prod.get(prod.id_producto, Decimal("0.000")) + cant_base
        sub_linea = round2(Decimal(item.cantidad) * precio_u)
        subtotal += sub_linea
        detalles_prep.append((prod, item, cant_base, precio_u, sub_linea))

    for pid, total_req in acumulado_por_prod.items():
        prod = prod_map[pid]
        disponible = round3(Decimal(prod.stock_actual) - Decimal(prod.stock_reservado_web))
        if disponible < total_req:
            raise HTTPException(
                status_code=409,
                detail=f"Stock insuficiente para '{prod.nombre}'. Disponible: {disponible}.",
            )

    costo_envio = Decimal("0.00")
    if payload.tipo_entrega == "EnvioDomicilio" and cfg:
        if cfg.monto_envio_gratis and subtotal >= Decimal(cfg.monto_envio_gratis):
            costo_envio = Decimal("0.00")
        else:
            costo_envio = round2(cfg.tarifa_envio_local)

    total = round2(subtotal + costo_envio)

    # A-05 & M-04: Código impredecible criptográfico y libre de colisiones
    hoy_str = datetime.now().strftime("%Y%m%d")
    codigo = f"WEB-{hoy_str}-{secrets.token_hex(4).upper()}"
    expira_en = datetime.now() + timedelta(hours=settings.WEB_ORDER_RESERVATION_HOURS)

    pedido = PedidoWeb(
        codigo_pedido=codigo,
        cliente_nombre=payload.cliente_nombre.strip(),
        cliente_telefono=payload.cliente_telefono.strip(),
        cliente_correo=payload.cliente_correo.strip() if payload.cliente_correo else None,
        tipo_entrega=payload.tipo_entrega,
        direccion_entrega=payload.direccion_entrega.strip() if payload.direccion_entrega else None,
        referencia_ubicacion=payload.referencia_ubicacion.strip() if payload.referencia_ubicacion else None,
        metodo_pago=payload.metodo_pago,
        subtotal=round2(subtotal),
        costo_envio=costo_envio,
        total=total,
        estado_pago="Pendiente",
        estado_pedido="Nuevo",
        notas_cliente=payload.notas_cliente.strip() if payload.notas_cliente else None,
        reserva_expira_en=expira_en,
    )
    db.add(pedido)
    db.flush()

    for prod, item, cant_base, precio_u, sub_linea in detalles_prep:
        prod.stock_reservado_web = round3(Decimal(prod.stock_reservado_web) + cant_base)
        db.add(
            DetallePedidoWeb(
                id_pedido_web=pedido.id_pedido_web,
                id_producto=prod.id_producto,
                presentacion=item.presentacion,
                cantidad=round3(item.cantidad),
                cantidad_unidades_base=cant_base,
                precio_unitario=round4(precio_u),
                subtotal=sub_linea,
            )
        )

    db.commit()
    db.refresh(pedido)
    return {
        "id_pedido_web": pedido.id_pedido_web,
        "codigo_pedido": pedido.codigo_pedido,
        "subtotal": pedido.subtotal,
        "costo_envio": pedido.costo_envio,
        "total": pedido.total,
        "estado_pedido": pedido.estado_pedido,
        "estado_pago": pedido.estado_pago,
        "reserva_expira_en": pedido.reserva_expira_en,
    }


@router.get("/web/pedidos/seguimiento/{codigo_pedido}")
def seguimiento_pedido_web(
    codigo_pedido: str,
    request: Request,
    telefono_ult4: str = Query(..., min_length=4, max_length=4, pattern=r"^\d{4}$"),
    db: Session = Depends(get_db),
):
    """A-05: Exige últimos 4 dígitos del teléfono del comprador y enmascara el nombre para prevenir IDOR/PII leak."""
    enforce_rate_limit(request, bucket="web_tracking", max_requests=20, window_seconds=60)

    pedido = db.query(PedidoWeb).filter(PedidoWeb.codigo_pedido == codigo_pedido.strip().upper()).first()
    if not pedido:
        raise HTTPException(status_code=404, detail="Pedido no encontrado o datos de verificación incorrectos.")

    digitos = _only_digits(pedido.cliente_telefono)
    if len(digitos) < 4 or not hmac.compare_digest(digitos[-4:], telefono_ult4):
        raise HTTPException(status_code=404, detail="Pedido no encontrado o datos de verificación incorrectos.")

    return {
        "codigo_pedido": pedido.codigo_pedido,
        "cliente_nombre": _mask_name(pedido.cliente_nombre),
        "tipo_entrega": pedido.tipo_entrega,
        "metodo_pago": pedido.metodo_pago,
        "estado_pago": pedido.estado_pago,
        "estado_pedido": pedido.estado_pedido,
        "subtotal": pedido.subtotal,
        "costo_envio": pedido.costo_envio,
        "total": pedido.total,
        "fecha_creacion": pedido.fecha_creacion,
        "items": [
            {
                "producto": d.producto.nombre if d.producto else "",
                "presentacion": d.presentacion,
                "cantidad": d.cantidad,
                "subtotal": d.subtotal,
            }
            for d in pedido.detalles
        ],
    }


# === GESTIÓN INTERNA DE PEDIDOS WEB DESDE DESKTOP ERP ===
@router.get("/pedidos-web")
def listar_pedidos_web(db: Session = Depends(get_db), _: Usuario = Depends(get_current_user)):
    liberados = _liberar_reservas_vencidas(db)
    if liberados > 0:
        db.commit()
    rows = db.query(PedidoWeb).order_by(PedidoWeb.fecha_creacion.desc()).limit(100).all()
    return [
        {
            "id_pedido_web": p.id_pedido_web,
            "codigo_pedido": p.codigo_pedido,
            "cliente_nombre": p.cliente_nombre,
            "cliente_telefono": p.cliente_telefono,
            "tipo_entrega": p.tipo_entrega,
            "metodo_pago": p.metodo_pago,
            "estado_pago": p.estado_pago,
            "estado_pedido": p.estado_pedido,
            "total": p.total,
            "fecha_creacion": p.fecha_creacion,
        }
        for p in rows
    ]


@router.patch("/pedidos-web/{id_pedido}/estado")
def actualizar_estado_pedido_web(
    id_pedido: int,
    payload: ActualizarEstadoPedidoWebIn,
    request: Request,
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_current_user),
):
    pedido = lock_query(db.query(PedidoWeb).filter(PedidoWeb.id_pedido_web == id_pedido), db).first()
    if not pedido:
        raise HTTPException(status_code=404, detail="Pedido web no encontrado.")

    estado_anterior = pedido.estado_pedido
    if estado_anterior in ("Entregado", "Cancelado"):
        raise HTTPException(status_code=400, detail=f"El pedido ya está en estado final '{estado_anterior}'.")

    # A-06: Solo Admin puede modificar manualmente el estado_pago (ej. confirmar transferencia o reembolso)
    if payload.estado_pago is not None and payload.estado_pago != pedido.estado_pago:
        if not is_admin(user):
            raise HTTPException(
                status_code=403,
                detail="Solo un Administrador puede modificar manualmente el estado de pago.",
            )
        pedido.estado_pago = payload.estado_pago

    prod_ids = sorted({d.id_producto for d in pedido.detalles})
    prods = (
        lock_query(
            db.query(Producto).filter(Producto.id_producto.in_(prod_ids)).order_by(Producto.id_producto.asc()),
            db,
        )
        .all()
        if prod_ids
        else []
    )
    pmap = {p.id_producto: p for p in prods}

    # Cancelación -> libera stock reservado
    if payload.estado_pedido == "Cancelado":
        for det in pedido.detalles:
            prod = pmap.get(det.id_producto)
            if not prod:
                continue
            prod.stock_reservado_web = max(
                Decimal("0.000"),
                round3(Decimal(prod.stock_reservado_web) - Decimal(det.cantidad_unidades_base)),
            )
        pedido.estado_pedido = "Cancelado"

    # Entregado -> consolida venta oficial, descuenta stock_actual y libera stock_reservado_web
    elif payload.estado_pedido == "Entregado":
        subtotal_neto, iva = desglosar_iva_incluido(Decimal(pedido.total))
        hoy_str = datetime.now().strftime("%Y%m%d")

        venta = Venta(
            uuid_operacion=str(uuid.uuid4()),
            num_comprobante=f"TMP-{uuid.uuid4().hex[:16]}",
            origen="WEB",
            tipo_comprobante="Ticket",
            metodo_pago="Transferencia" if pedido.metodo_pago == "Transferencia" else (
                "Wompi" if pedido.metodo_pago == "Wompi" else "Efectivo"
            ),
            id_usuario=user.id_usuario,
            id_cliente=pedido.id_cliente or 1,
            subtotal=subtotal_neto,
            impuesto=iva,
            descuento=Decimal("0.00"),
            total=pedido.total,
            monto_pagado=pedido.total,
            cambio=Decimal("0.00"),
            estado="Completada",
        )
        db.add(venta)
        db.flush()
        num_comp = f"WEB-{hoy_str}-{venta.id_venta:05d}"
        venta.num_comprobante = num_comp

        for det in pedido.detalles:
            prod = pmap.get(det.id_producto)
            if not prod:
                continue
            saldo_ant = Decimal(prod.stock_actual)
            saldo_nuevo = round3(saldo_ant - Decimal(det.cantidad_unidades_base))
            prod.stock_actual = saldo_nuevo
            prod.stock_reservado_web = max(
                Decimal("0.000"),
                round3(Decimal(prod.stock_reservado_web) - Decimal(det.cantidad_unidades_base)),
            )

            db.add(
                DetalleVenta(
                    id_venta=venta.id_venta,
                    id_producto=prod.id_producto,
                    presentacion=det.presentacion,
                    cantidad_vendida=det.cantidad,
                    cantidad_unidades_base=det.cantidad_unidades_base,
                    precio_unitario=det.precio_unitario,
                    costo_unitario_base=prod.precio_compra,
                    descuento=Decimal("0.00"),
                    subtotal=det.subtotal,
                )
            )
            db.add(
                KardexInventario(
                    id_producto=prod.id_producto,
                    id_usuario=user.id_usuario,
                    tipo_movimiento="VENTA_WEB",
                    referencia_documento=pedido.codigo_pedido,
                    cantidad_movimiento=-Decimal(det.cantidad_unidades_base),
                    costo_unitario=prod.precio_compra,
                    saldo_anterior=saldo_ant,
                    saldo_resultante=saldo_nuevo,
                    observacion=f"Despacho pedido web {pedido.codigo_pedido}",
                )
            )

        pedido.id_venta = venta.id_venta
        pedido.estado_pedido = "Entregado"
        pedido.estado_pago = "Pagado"
    else:
        pedido.estado_pedido = payload.estado_pedido

    registrar_auditoria(
        db,
        user,
        "ACTUALIZAR_PEDIDO_WEB",
        "PedidoWeb",
        pedido.id_pedido_web,
        {"codigo": pedido.codigo_pedido, "estado_anterior": estado_anterior, "estado_nuevo": pedido.estado_pedido, "estado_pago": pedido.estado_pago},
        ip_origen=get_client_ip(request),
    )
    db.commit()
    return {
        "id_pedido_web": pedido.id_pedido_web,
        "codigo_pedido": pedido.codigo_pedido,
        "estado_pedido": pedido.estado_pedido,
        "estado_pago": pedido.estado_pago,
        "id_venta": pedido.id_venta,
    }


@router.post("/web/webhooks/wompi")
async def webhook_wompi(
    request: Request,
    x_wompi_signature: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    """
    C-01: Webhook Wompi El Salvador autenticado con firma HMAC-SHA256 sobre el payload crudo.
    """
    enforce_rate_limit(request, bucket="wompi_webhook", max_requests=30, window_seconds=60)

    secret = settings.WOMPI_WEBHOOK_SECRET.strip()
    if not secret:
        raise HTTPException(status_code=503, detail="Webhook Wompi no configurado en el servidor.")

    raw_body = await request.body()
    expected_sig = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    provided_sig = (x_wompi_signature or "").strip()
    if provided_sig.lower().startswith("sha256="):
        provided_sig = provided_sig[7:].strip()

    if not provided_sig or not hmac.compare_digest(expected_sig.lower(), provided_sig.lower()):
        raise HTTPException(status_code=401, detail="Firma criptográfica de webhook inválida.")

    try:
        parsed_json = json.loads(raw_body.decode("utf-8"))
        payload = WompiWebhookIn.model_validate(parsed_json)
    except (UnicodeDecodeError, json.JSONDecodeError, ValidationError):
        raise HTTPException(status_code=400, detail="Payload de webhook malformado.")

    codigo = (payload.codigo_pedido or payload.referencia or "").strip().upper()
    if not codigo:
        raise HTTPException(status_code=400, detail="Falta codigo_pedido o referencia.")

    pedido = lock_query(db.query(PedidoWeb).filter(PedidoWeb.codigo_pedido == codigo), db).first()
    if not pedido:
        raise HTTPException(status_code=404, detail="Pedido web no encontrado.")

    if payload.monto is not None and round2(payload.monto) != round2(Decimal(pedido.total)):
        raise HTTPException(status_code=400, detail="El monto reportado no coincide con el total del pedido.")

    if payload.resultadoTransaccion.upper() in ("EXITOSAAPROBADA", "APPROVED", "APROBADA"):
        pedido.estado_pago = "Pagado"
        if pedido.estado_pedido == "Nuevo":
            pedido.estado_pedido = "Confirmado"
        pedido.referencia_pago_pasarela = payload.idTransaccion or pedido.referencia_pago_pasarela
    else:
        pedido.estado_pago = "Rechazado"

    registrar_auditoria(
        db,
        None,
        "WEBHOOK_WOMPI",
        "PedidoWeb",
        pedido.id_pedido_web,
        {"codigo": pedido.codigo_pedido, "estado_pago": pedido.estado_pago, "ref": pedido.referencia_pago_pasarela},
        ip_origen=get_client_ip(request),
    )
    db.commit()
    return {
        "ok": True,
        "codigo_pedido": pedido.codigo_pedido,
        "estado_pago": pedido.estado_pago,
        "estado_pedido": pedido.estado_pedido,
    }
