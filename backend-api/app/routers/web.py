from datetime import datetime
from decimal import Decimal
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.financial import desglosar_iva_incluido, round2, round3, round4
from app.core.security import get_current_user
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
from app.routers.productos import map_producto
from app.schemas.schemas import ActualizarEstadoPedidoWebIn, CrearPedidoWebRequest

router = APIRouter(prefix="/api/v1", tags=["E-Commerce y Pedidos Web"])


@router.get("/web/config-publica")
def obtener_config_publica(db: Session = Depends(get_db)):
    cfg = db.query(ConfiguracionNegocio).filter(ConfiguracionNegocio.id_configuracion == 1).first()
    if not cfg:
        return {"nombre_comercial": "Ferretería La Carmenza"}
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


@router.get("/web/catalogo")
def catalogo_publico(
    q: str | None = Query(default=None),
    id_categoria: int | None = None,
    id_marca: int | None = None,
    destacados: bool = False,
    db: Session = Depends(get_db),
):
    query = db.query(Producto).filter(Producto.estado == True, Producto.visible_web == True)
    if q:
        like_term = f"%{q.strip()}%"
        query = query.filter(
            or_(
                Producto.nombre.ilike(like_term),
                Producto.descripcion.ilike(like_term),
                Producto.sku_interno.ilike(like_term),
            )
        )
    if id_categoria:
        query = query.filter(Producto.id_categoria == id_categoria)
    if id_marca:
        query = query.filter(Producto.id_marca == id_marca)
    if destacados:
        query = query.filter(Producto.es_destacado == True)

    items = query.order_by(Producto.es_destacado.desc(), Producto.nombre.asc()).limit(200).all()
    return [map_producto(p) for p in items]


@router.get("/web/productos/{slug}")
def detalle_producto_publico(slug: str, db: Session = Depends(get_db)):
    prod = (
        db.query(Producto)
        .filter(Producto.slug == slug, Producto.estado == True, Producto.visible_web == True)
        .first()
    )
    if not prod:
        raise HTTPException(status_code=404, detail="Producto no encontrado.")
    return map_producto(prod)


@router.post("/web/pedidos", status_code=201)
def crear_pedido_web(payload: CrearPedidoWebRequest, db: Session = Depends(get_db)):
    if payload.tipo_entrega == "EnvioDomicilio" and not (payload.direccion_entrega or "").strip():
        raise HTTPException(status_code=400, detail="Debe indicar la dirección de entrega para envío a domicilio.")

    cfg = db.query(ConfiguracionNegocio).filter(ConfiguracionNegocio.id_configuracion == 1).first()
    tarifa_envio = Decimal(cfg.tarifa_envio_local) if cfg else Decimal("0.00")
    umbral_gratis = Decimal(cfg.monto_envio_gratis) if (cfg and cfg.monto_envio_gratis is not None) else None

    lineas_prep = []
    subtotal = Decimal("0.00")

    for item in payload.items:
        q = db.query(Producto).filter(Producto.id_producto == item.id_producto, Producto.estado == True, Producto.visible_web == True)
        # Bloqueo pesimista en MySQL InnoDB para prevenir sobreventa concurrente
        if db.bind and db.bind.dialect.name != "sqlite":
            q = q.with_for_update()
        prod = q.first()
        if not prod:
            raise HTTPException(status_code=404, detail=f"Producto ID {item.id_producto} no disponible en tienda web.")

        if item.presentacion == "Caja" and prod.cantidad_por_empaque and Decimal(prod.cantidad_por_empaque) > 0:
            factor = Decimal(prod.cantidad_por_empaque)
            cant_base = round3(Decimal(item.cantidad) * factor)
            precio_unit = (
                Decimal(prod.precio_caja)
                if prod.precio_caja is not None and Decimal(prod.precio_caja) > 0
                else round4(Decimal(prod.precio_detalle) * factor)
            )
        else:
            cant_base = round3(item.cantidad)
            precio_unit = Decimal(prod.precio_detalle)

        stock_disp = round3(Decimal(prod.stock_actual) - Decimal(prod.stock_reservado_web))
        if stock_disp < cant_base:
            raise HTTPException(
                status_code=409,
                detail=f"Existencia insuficiente para '{prod.nombre}'. Disponible: {stock_disp}.",
            )

        sub_linea = round2(Decimal(item.cantidad) * precio_unit)
        subtotal += sub_linea
        lineas_prep.append((prod, item, cant_base, precio_unit, sub_linea))

    costo_envio = Decimal("0.00")
    if payload.tipo_entrega == "EnvioDomicilio":
        if umbral_gratis is not None and subtotal >= umbral_gratis:
            costo_envio = Decimal("0.00")
        else:
            costo_envio = round2(tarifa_envio)

    total = round2(subtotal + costo_envio)
    hoy_str = datetime.now().strftime("%Y%m%d")
    correlativo = (db.query(func.count(PedidoWeb.id_pedido_web)).scalar() or 0) + 1
    codigo = f"WEB-{hoy_str}-{correlativo:04d}"

    pedido = PedidoWeb(
        codigo_pedido=codigo,
        cliente_nombre=payload.cliente_nombre.strip(),
        cliente_telefono=payload.cliente_telefono.strip(),
        cliente_correo=payload.cliente_correo,
        tipo_entrega=payload.tipo_entrega,
        direccion_entrega=payload.direccion_entrega,
        referencia_ubicacion=payload.referencia_ubicacion,
        metodo_pago=payload.metodo_pago,
        subtotal=round2(subtotal),
        costo_envio=costo_envio,
        total=total,
        estado_pago="Pendiente",
        estado_pedido="Nuevo",
        notas_cliente=payload.notas_cliente,
    )
    db.add(pedido)
    db.flush()

    for prod, item, cant_base, precio_unit, sub_linea in lineas_prep:
        prod.stock_reservado_web = round3(Decimal(prod.stock_reservado_web) + cant_base)
        db.add(
            DetallePedidoWeb(
                id_pedido_web=pedido.id_pedido_web,
                id_producto=prod.id_producto,
                presentacion=item.presentacion,
                cantidad=round3(item.cantidad),
                cantidad_unidades_base=cant_base,
                precio_unitario=round4(precio_unit),
                subtotal=sub_linea,
            )
        )
        db.add(
            KardexInventario(
                id_producto=prod.id_producto,
                tipo_movimiento="RESERVA_WEB",
                referencia_documento=codigo,
                cantidad_movimiento=-cant_base,
                costo_unitario=round4(prod.precio_compra),
                saldo_anterior=Decimal(prod.stock_actual),
                saldo_resultante=Decimal(prod.stock_actual),
                observacion=f"Reserva por pedido web {codigo}",
            )
        )

    db.commit()
    return {
        "codigo_pedido": pedido.codigo_pedido,
        "subtotal": pedido.subtotal,
        "costo_envio": pedido.costo_envio,
        "total": pedido.total,
        "estado_pedido": pedido.estado_pedido,
        "estado_pago": pedido.estado_pago,
        "metodo_pago": pedido.metodo_pago,
    }


@router.get("/web/pedidos/seguimiento/{codigo_pedido}")
def seguimiento_pedido(codigo_pedido: str, db: Session = Depends(get_db)):
    pedido = db.query(PedidoWeb).filter(PedidoWeb.codigo_pedido == codigo_pedido.strip().upper()).first()
    if not pedido:
        raise HTTPException(status_code=404, detail="No se encontró un pedido con ese código.")
    return {
        "codigo_pedido": pedido.codigo_pedido,
        "cliente_nombre": pedido.cliente_nombre,
        "tipo_entrega": pedido.tipo_entrega,
        "metodo_pago": pedido.metodo_pago,
        "subtotal": pedido.subtotal,
        "costo_envio": pedido.costo_envio,
        "total": pedido.total,
        "estado_pago": pedido.estado_pago,
        "estado_pedido": pedido.estado_pedido,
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


@router.get("/pedidos-web")
def listar_pedidos_web_internos(db: Session = Depends(get_db), _: Usuario = Depends(get_current_user)):
    rows = db.query(PedidoWeb).order_by(PedidoWeb.fecha_creacion.desc()).limit(100).all()
    return [
        {
            "id_pedido_web": p.id_pedido_web,
            "codigo_pedido": p.codigo_pedido,
            "cliente_nombre": p.cliente_nombre,
            "cliente_telefono": p.cliente_telefono,
            "tipo_entrega": p.tipo_entrega,
            "metodo_pago": p.metodo_pago,
            "total": p.total,
            "estado_pago": p.estado_pago,
            "estado_pedido": p.estado_pedido,
            "fecha_creacion": p.fecha_creacion,
        }
        for p in rows
    ]


@router.patch("/pedidos-web/{id_pedido}/estado")
def actualizar_estado_pedido_web(
    id_pedido: int,
    payload: ActualizarEstadoPedidoWebIn,
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_current_user),
):
    pedido = db.query(PedidoWeb).filter(PedidoWeb.id_pedido_web == id_pedido).first()
    if not pedido:
        raise HTTPException(status_code=404, detail="Pedido web no encontrado.")

    estado_anterior = pedido.estado_pedido
    pedido.estado_pedido = payload.estado_pedido
    if payload.estado_pago:
        pedido.estado_pago = payload.estado_pago

    # Cancelación -> liberar stock reservado
    if payload.estado_pedido == "Cancelado" and estado_anterior not in ("Entregado", "Cancelado"):
        for d in pedido.detalles:
            prod = d.producto
            prod.stock_reservado_web = round3(max(Decimal("0.000"), Decimal(prod.stock_reservado_web) - Decimal(d.cantidad_unidades_base)))
            db.add(
                KardexInventario(
                    id_producto=prod.id_producto,
                    id_usuario=user.id_usuario,
                    tipo_movimiento="LIBERACION_WEB",
                    referencia_documento=pedido.codigo_pedido,
                    cantidad_movimiento=Decimal(d.cantidad_unidades_base),
                    costo_unitario=round4(prod.precio_compra),
                    saldo_anterior=Decimal(prod.stock_actual),
                    saldo_resultante=Decimal(prod.stock_actual),
                    observacion=f"Liberación de reserva por cancelación de {pedido.codigo_pedido}",
                )
            )

    # Entrega -> consolidar venta formal y descontar stock físico
    if payload.estado_pedido == "Entregado" and pedido.id_venta is None:
        subtotal_neto, iva = desglosar_iva_incluido(Decimal(pedido.total))
        venta = Venta(
            uuid_operacion=str(uuid.uuid4()),
            num_comprobante=f"W-{pedido.codigo_pedido}",
            origen="WEB",
            tipo_comprobante="Ticket",
            metodo_pago="Wompi" if pedido.metodo_pago == "Wompi" else ("Transferencia" if pedido.metodo_pago == "Transferencia" else "Efectivo"),
            id_usuario=user.id_usuario,
            id_cliente=1,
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
        pedido.id_venta = venta.id_venta
        pedido.estado_pago = "Pagado"

        for d in pedido.detalles:
            prod = d.producto
            saldo_ant = Decimal(prod.stock_actual)
            saldo_nuevo = round3(saldo_ant - Decimal(d.cantidad_unidades_base))
            prod.stock_actual = saldo_nuevo
            prod.stock_reservado_web = round3(max(Decimal("0.000"), Decimal(prod.stock_reservado_web) - Decimal(d.cantidad_unidades_base)))
            db.add(
                DetalleVenta(
                    id_venta=venta.id_venta,
                    id_producto=prod.id_producto,
                    presentacion=d.presentacion,
                    cantidad_vendida=d.cantidad,
                    cantidad_unidades_base=d.cantidad_unidades_base,
                    precio_unitario=d.precio_unitario,
                    costo_unitario_base=round4(prod.precio_compra),
                    descuento=Decimal("0.00"),
                    subtotal=d.subtotal,
                )
            )
            db.add(
                KardexInventario(
                    id_producto=prod.id_producto,
                    id_usuario=user.id_usuario,
                    tipo_movimiento="VENTA_WEB",
                    referencia_documento=pedido.codigo_pedido,
                    cantidad_movimiento=-Decimal(d.cantidad_unidades_base),
                    costo_unitario=round4(prod.precio_compra),
                    saldo_anterior=saldo_ant,
                    saldo_resultante=saldo_nuevo,
                    observacion=f"Despacho pedido web {pedido.codigo_pedido}",
                )
            )

    db.commit()
    return {"id_pedido_web": pedido.id_pedido_web, "estado_pedido": pedido.estado_pedido, "estado_pago": pedido.estado_pago}


@router.post("/web/webhooks/wompi")
def webhook_wompi(payload: dict, db: Session = Depends(get_db)):
    """
    Adaptador Webhook para Wompi El Salvador (US-15).
    Recibe referencia (codigo_pedido) y resultado de transacción para confirmar el pago en tiempo real.
    """
    codigo = str(payload.get("codigo_pedido") or payload.get("identificadorEnlaceComercio") or "").strip().upper()
    resultado = str(payload.get("resultadoTransaccion") or payload.get("estado") or "").upper()
    trans_id = str(payload.get("idTransaccion") or payload.get("referencia") or "")

    pedido = db.query(PedidoWeb).filter(PedidoWeb.codigo_pedido == codigo).first()
    if not pedido:
        raise HTTPException(status_code=404, detail="Pedido referenciado por Wompi no encontrado.")

    if resultado in ("EXITOSAAPROBADA", "APROBADA", "PAGADO"):
        pedido.estado_pago = "Pagado"
        pedido.referencia_pago_pasarela = trans_id
        if pedido.estado_pedido == "Nuevo":
            pedido.estado_pedido = "Confirmado"
    elif resultado in ("RECHAZADA", "FALLIDA"):
        pedido.estado_pago = "Rechazado"

    db.commit()
    return {"codigo_pedido": pedido.codigo_pedido, "estado_pago": pedido.estado_pago, "estado_pedido": pedido.estado_pedido}
