from datetime import date, datetime, timedelta
from decimal import Decimal
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.database import get_db, lock_query
from app.core.financial import round2, round3, round4
from app.core.security import get_client_ip, get_current_user
from app.models.models import (
    ConfiguracionNegocio,
    Cotizacion,
    DetalleCotizacion,
    Producto,
    Usuario,
)
from app.routers.pos import _procesar_venta_interna
from app.schemas.schemas import (
    ConvertirCotizacionRequest,
    CrearCotizacionRequest,
    CrearVentaRequest,
    DetalleVentaIn,
)

router = APIRouter(prefix="/api/v1/cotizaciones", tags=["Cotizaciones (RF-05)"])


@router.get("")
def listar_cotizaciones(
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
):
    rows = (
        db.query(Cotizacion)
        .options(selectinload(Cotizacion.detalles))
        .order_by(Cotizacion.fecha_emision.desc())
        .limit(limit)
        .all()
    )
    hoy = date.today()
    resultado = []
    for c in rows:
        estado_efectivo = "Vencida" if (c.estado == "Activa" and c.fecha_vencimiento < hoy) else c.estado
        resultado.append(
            {
                "id_cotizacion": c.id_cotizacion,
                "num_cotizacion": c.num_cotizacion,
                "cliente_nombre": c.cliente_nombre_libre or "Consumidor Final",
                "subtotal": c.subtotal,
                "descuento": c.descuento,
                "total": c.total,
                "fecha_emision": c.fecha_emision,
                "fecha_vencimiento": c.fecha_vencimiento,
                "estado": estado_efectivo,
                "id_venta_generada": c.id_venta_generada,
                "observaciones": c.observaciones,
                "items_count": len(c.detalles),
            }
        )
    return resultado


@router.get("/{id_cotizacion}")
def obtener_detalle_cotizacion(
    id_cotizacion: int,
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
):
    """Devuelve el detalle completo de la cotización para cargarla directamente en el Punto de Venta."""
    c = (
        db.query(Cotizacion)
        .options(
            selectinload(Cotizacion.detalles)
            .joinedload(DetalleCotizacion.producto)
            .joinedload(Producto.unidad_base),
            selectinload(Cotizacion.detalles)
            .joinedload(DetalleCotizacion.producto)
            .joinedload(Producto.unidad_empaque),
        )
        .filter(Cotizacion.id_cotizacion == id_cotizacion)
        .first()
    )
    if not c:
        raise HTTPException(status_code=404, detail="Cotización no encontrada.")
    hoy = date.today()
    estado_efectivo = "Vencida" if (c.estado == "Activa" and c.fecha_vencimiento < hoy) else c.estado

    lineas = []
    for d in c.detalles:
        p = d.producto
        stock_disp = (
            round3(Decimal(p.stock_actual) - Decimal(p.stock_reservado_web))
            if p
            else Decimal("0.000")
        )
        lineas.append(
            {
                "id_detalle_cot": d.id_detalle_cot,
                "id_producto": d.id_producto,
                "sku_interno": p.sku_interno if p else "",
                "codigo_barras": p.codigo_barras if p else None,
                "nombre": p.nombre if p else f"Producto #{d.id_producto}",
                "presentacion": d.presentacion,
                "cantidad_vendida": d.cantidad_vendida,
                "precio_unitario": d.precio_unitario,
                "descuento": d.descuento,
                "subtotal": d.subtotal,
                "unidad_base_abrev": p.unidad_base.abreviatura if (p and p.unidad_base) else "u",
                "unidad_empaque_abrev": p.unidad_empaque.abreviatura if (p and p.unidad_empaque) else None,
                "cantidad_por_empaque": p.cantidad_por_empaque if p else None,
                "precio_detalle": p.precio_detalle if p else d.precio_unitario,
                "precio_caja": p.precio_caja if p else None,
                "stock_actual": p.stock_actual if p else Decimal("0.000"),
                "stock_disponible": stock_disp,
            }
        )

    return {
        "id_cotizacion": c.id_cotizacion,
        "num_cotizacion": c.num_cotizacion,
        "id_cliente": c.id_cliente or 1,
        "cliente_nombre": c.cliente_nombre_libre or "Consumidor Final",
        "subtotal": c.subtotal,
        "descuento": c.descuento,
        "total": c.total,
        "fecha_emision": c.fecha_emision,
        "fecha_vencimiento": c.fecha_vencimiento,
        "estado": estado_efectivo,
        "id_venta_generada": c.id_venta_generada,
        "observaciones": c.observaciones,
        "detalles": lineas,
    }


@router.post("", status_code=201)
def crear_cotizacion(
    payload: CrearCotizacionRequest,
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_current_user),
):
    cfg = db.query(ConfiguracionNegocio).filter(ConfiguracionNegocio.id_configuracion == 1).first()
    dias_vig = payload.dias_vigencia or (cfg.dias_vigencia_cotizacion if cfg else 7)

    detalles_prep = []
    subtotal_bruto = Decimal("0.00")

    for item in payload.items:
        prod = db.query(Producto).filter(Producto.id_producto == item.id_producto, Producto.estado == True).first()
        if not prod:
            raise HTTPException(status_code=404, detail=f"Producto ID {item.id_producto} no encontrado.")

        if item.presentacion == "Caja" and prod.cantidad_por_empaque and Decimal(prod.cantidad_por_empaque) > 0:
            factor = Decimal(prod.cantidad_por_empaque)
            precio_unit = (
                Decimal(prod.precio_caja)
                if prod.precio_caja is not None and Decimal(prod.precio_caja) > 0
                else round4(Decimal(prod.precio_detalle) * factor)
            )
            cant_base = round3(Decimal(item.cantidad_vendida) * factor)
        elif item.presentacion == "Mayoreo" and prod.precio_mayoreo is not None:
            precio_unit = Decimal(prod.precio_mayoreo)
            cant_base = round3(item.cantidad_vendida)
        else:
            precio_unit = Decimal(prod.precio_detalle)
            cant_base = round3(item.cantidad_vendida)

        linea_sub = round2(max(Decimal("0.00"), (Decimal(item.cantidad_vendida) * precio_unit) - Decimal(item.descuento)))
        subtotal_bruto += linea_sub
        detalles_prep.append((prod, item, cant_base, precio_unit, linea_sub))

    total_final = round2(max(Decimal("0.00"), subtotal_bruto - Decimal(payload.descuento_global)))
    hoy_str = datetime.now().strftime("%Y%m%d")

    cot = Cotizacion(
        num_cotizacion=f"TMP-{uuid.uuid4().hex[:16]}",
        id_usuario=user.id_usuario,
        id_cliente=payload.id_cliente,
        cliente_nombre_libre=(payload.cliente_nombre_libre or "Consumidor Final").strip(),
        subtotal=round2(subtotal_bruto),
        descuento=round2(payload.descuento_global),
        total=total_final,
        fecha_vencimiento=date.today() + timedelta(days=dias_vig),
        estado="Activa",
        observaciones=payload.observaciones,
    )
    db.add(cot)
    db.flush()
    cot.num_cotizacion = f"COT-{hoy_str}-{cot.id_cotizacion:05d}"

    for prod, item, cant_base, precio_unit, linea_sub in detalles_prep:
        db.add(
            DetalleCotizacion(
                id_cotizacion=cot.id_cotizacion,
                id_producto=prod.id_producto,
                presentacion=item.presentacion,
                cantidad_vendida=round3(item.cantidad_vendida),
                cantidad_unidades_base=cant_base,
                precio_unitario=round4(precio_unit),
                descuento=round2(item.descuento),
                subtotal=linea_sub,
            )
        )

    db.commit()
    db.refresh(cot)
    return {
        "id_cotizacion": cot.id_cotizacion,
        "num_cotizacion": cot.num_cotizacion,
        "total": cot.total,
        "fecha_vencimiento": cot.fecha_vencimiento,
        "estado": cot.estado,
    }


@router.post("/{id_cotizacion}/convertir-venta", status_code=201)
def convertir_cotizacion_a_venta(
    id_cotizacion: int,
    payload: ConvertirCotizacionRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_current_user),
):
    cot = lock_query(db.query(Cotizacion).filter(Cotizacion.id_cotizacion == id_cotizacion), db).first()
    if not cot:
        raise HTTPException(status_code=404, detail="Cotización no encontrada.")
    if cot.estado != "Activa":
        raise HTTPException(status_code=400, detail=f"La cotización está en estado '{cot.estado}' y no puede convertirse.")
    if cot.fecha_vencimiento < date.today():
        cot.estado = "Vencida"
        db.commit()
        raise HTTPException(status_code=400, detail="La cotización ha expirado.")

    venta_req = CrearVentaRequest(
        origen="POS",
        tipo_comprobante="Ticket",
        metodo_pago=payload.metodo_pago,
        id_cliente=cot.id_cliente or 1,
        descuento_global=Decimal(cot.descuento),
        monto_pagado=payload.monto_pagado if payload.monto_pagado > 0 else Decimal(cot.total),
        items=[
            DetalleVentaIn(
                id_producto=d.id_producto,
                presentacion=d.presentacion,
                cantidad_vendida=Decimal(d.cantidad_vendida),
                descuento=Decimal(d.descuento),
            )
            for d in cot.detalles
        ],
    )

    venta = _procesar_venta_interna(db, venta_req, user, origen_forzado="POS", ip_origen=get_client_ip(request))
    cot.estado = "Convertida"
    cot.id_venta_generada = venta.id_venta
    db.commit()

    return {
        "message": f"Cotización {cot.num_cotizacion} convertida a venta {venta.num_comprobante}.",
        "id_venta": venta.id_venta,
        "num_comprobante": venta.num_comprobante,
        "total": venta.total,
        "cambio": venta.cambio,
    }
