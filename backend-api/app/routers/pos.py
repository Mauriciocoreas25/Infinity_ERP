from datetime import date, datetime, time, timedelta
from decimal import Decimal
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.financial import desglosar_iva_incluido, round2, round3, round4
from app.core.security import get_current_user, require_admin
from app.models.models import (
    AbonoCxc,
    Cliente,
    CorteCaja,
    CuentaPorCobrar,
    DetalleVenta,
    KardexInventario,
    MovimientoCaja,
    PedidoWeb,
    Producto,
    Usuario,
    Venta,
)
from app.routers.productos import map_producto
from app.schemas.schemas import (
    AbrirCajaRequest,
    AnularVentaRequest,
    CerrarCajaRequest,
    CrearVentaRequest,
    MovimientoCajaRequest,
)

router = APIRouter(prefix="/api/v1", tags=["POS, Caja y Sincronización Offline"])


def calcular_resumen_corte(db: Session, corte: CorteCaja) -> dict:
    ventas = (
        db.query(Venta)
        .filter(Venta.id_corte == corte.id_corte, Venta.estado.in_(["Completada", "Pendiente"]))
        .all()
    )
    ventas_ef = Decimal("0.00")
    ventas_tj = Decimal("0.00")
    ventas_tr = Decimal("0.00")

    for v in ventas:
        if v.tipo_comprobante == "Remision":
            continue
        # En Anticipo suma solo el dinero efectivamente recibido hoy; en Crédito sin prima suma 0
        if v.tipo_comprobante == "Anticipo":
            monto_caja = round2(min(Decimal(v.monto_pagado), Decimal(v.total)))
        elif v.metodo_pago == "Credito":
            monto_caja = Decimal("0.00")
        else:
            signo = Decimal("-1") if v.tipo_comprobante == "NotaCredito" else Decimal("1")
            monto_caja = round2(Decimal(v.total) * signo)

        if v.metodo_pago == "Efectivo":
            ventas_ef += monto_caja
        elif v.metodo_pago == "Tarjeta":
            ventas_tj += monto_caja
        elif v.metodo_pago == "Transferencia":
            ventas_tr += monto_caja
        elif v.metodo_pago == "Mixto" and isinstance(v.detalle_pagos_json, dict):
            ventas_ef += Decimal(str(v.detalle_pagos_json.get("efectivo", 0)))
            ventas_tj += Decimal(str(v.detalle_pagos_json.get("tarjeta", 0)))
            ventas_tr += Decimal(str(v.detalle_pagos_json.get("transferencia", 0)))

    movimientos = db.query(MovimientoCaja).filter(MovimientoCaja.id_corte == corte.id_corte).all()
    ingresos = sum((Decimal(m.monto) for m in movimientos if m.tipo == "Ingreso"), Decimal("0.00"))
    egresos = sum((Decimal(m.monto) for m in movimientos if m.tipo in ("Egreso", "Retiro", "Gasto")), Decimal("0.00"))

    # Regla Anti-Duplicación Coreas ERP: excluye abonos marcados como "Anticipo inicial" porque ya entraron arriba
    abonos_turno = (
        db.query(AbonoCxc)
        .filter(AbonoCxc.id_corte == corte.id_corte, AbonoCxc.metodo_pago == "Efectivo")
        .all()
    )
    abonos_ef = sum(
        (Decimal(a.monto) for a in abonos_turno if "Anticipo inicial" not in (a.notas or "")),
        Decimal("0.00"),
    )

    efectivo_esperado = round2(Decimal(corte.monto_inicial) + ventas_ef + abonos_ef + ingresos - egresos)
    return {
        "id_corte": corte.id_corte,
        "estado": corte.estado,
        "fecha_apertura": corte.fecha_apertura,
        "monto_inicial": round2(corte.monto_inicial),
        "cantidad_ventas": len(ventas),
        "total_ventas_efectivo": round2(ventas_ef),
        "total_ventas_tarjeta": round2(ventas_tj),
        "total_ventas_transferencia": round2(ventas_tr),
        "ingresos_manuales": round2(ingresos),
        "egresos_manuales": round2(egresos),
        "efectivo_esperado": efectivo_esperado,
    }


@router.get("/caja/activa")
def obtener_caja_activa(db: Session = Depends(get_db), user: Usuario = Depends(get_current_user)):
    corte = (
        db.query(CorteCaja)
        .filter(CorteCaja.id_usuario == user.id_usuario, CorteCaja.estado == "Abierta")
        .first()
    )
    if not corte:
        return {"activa": False, "corte": None}
    return {"activa": True, "corte": calcular_resumen_corte(db, corte)}


@router.post("/caja/abrir", status_code=201)
def abrir_caja(
    payload: AbrirCajaRequest,
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_current_user),
):
    existente = (
        db.query(CorteCaja)
        .filter(CorteCaja.id_usuario == user.id_usuario, CorteCaja.estado == "Abierta")
        .first()
    )
    if existente:
        raise HTTPException(status_code=400, detail="Ya existe un turno de caja abierto para este usuario.")

    corte = CorteCaja(
        id_usuario=user.id_usuario,
        monto_inicial=round2(payload.monto_inicial),
        efectivo_esperado=round2(payload.monto_inicial),
        diferencia=Decimal("0.00"),
        estado="Abierta",
    )
    db.add(corte)
    db.commit()
    db.refresh(corte)
    return {"activa": True, "corte": calcular_resumen_corte(db, corte)}


@router.post("/caja/movimientos", status_code=201)
def registrar_movimiento_caja(
    payload: MovimientoCajaRequest,
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_current_user),
):
    corte = (
        db.query(CorteCaja)
        .filter(CorteCaja.id_usuario == user.id_usuario, CorteCaja.estado == "Abierta")
        .first()
    )
    if not corte:
        raise HTTPException(status_code=400, detail="Debe abrir caja antes de registrar movimientos.")

    mov = MovimientoCaja(
        id_corte=corte.id_corte,
        id_usuario=user.id_usuario,
        tipo=payload.tipo,
        monto=round2(payload.monto),
        motivo=payload.motivo.strip(),
    )
    db.add(mov)
    db.commit()
    return {"message": "Movimiento registrado.", "resumen": calcular_resumen_corte(db, corte)}


@router.get("/caja/resumen-x")
def obtener_corte_x(db: Session = Depends(get_db), user: Usuario = Depends(get_current_user)):
    corte = (
        db.query(CorteCaja)
        .filter(CorteCaja.id_usuario == user.id_usuario, CorteCaja.estado == "Abierta")
        .first()
    )
    if not corte:
        raise HTTPException(status_code=404, detail="No hay un turno de caja abierto.")
    return calcular_resumen_corte(db, corte)


@router.post("/caja/cerrar-z")
def cerrar_corte_z(
    payload: CerrarCajaRequest,
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_current_user),
):
    corte = (
        db.query(CorteCaja)
        .filter(CorteCaja.id_usuario == user.id_usuario, CorteCaja.estado == "Abierta")
        .first()
    )
    if not corte:
        raise HTTPException(status_code=404, detail="No hay un turno de caja abierto.")

    resumen = calcular_resumen_corte(db, corte)
    esperado = Decimal(str(resumen["efectivo_esperado"]))
    contado = round2(payload.monto_fisico_contado)
    diferencia = round2(contado - esperado)

    corte.total_ventas_efectivo = resumen["total_ventas_efectivo"]
    corte.total_ventas_tarjeta = resumen["total_ventas_tarjeta"]
    corte.total_ventas_transferencia = resumen["total_ventas_transferencia"]
    corte.efectivo_esperado = esperado
    corte.monto_fisico_contado = contado
    corte.diferencia = diferencia
    corte.detalle_arqueo_json = payload.detalle_arqueo_json
    corte.fecha_cierre = datetime.now()
    corte.estado = "Cerrada"
    db.commit()

    return {
        "message": "Corte Z cerrado correctamente.",
        "id_corte": corte.id_corte,
        "efectivo_esperado": esperado,
        "monto_fisico_contado": contado,
        "diferencia": diferencia,
    }


def _procesar_venta_interna(db: Session, payload: CrearVentaRequest, user: Usuario) -> Venta:
    op_uuid = payload.uuid_operacion or str(uuid.uuid4())
    # Idempotencia para sincronización de cola offline
    existente = db.query(Venta).filter(Venta.uuid_operacion == op_uuid).first()
    if existente:
        return existente

    corte = (
        db.query(CorteCaja)
        .filter(CorteCaja.id_usuario == user.id_usuario, CorteCaja.estado == "Abierta")
        .first()
    )
    if not corte and payload.origen == "POS":
        raise HTTPException(status_code=400, detail="Debe abrir un turno de caja antes de cobrar en POS.")

    detalles_preparados = []
    total_bruto = Decimal("0.00")

    for item in payload.items:
        prod = db.query(Producto).filter(Producto.id_producto == item.id_producto, Producto.estado == True).first()
        if not prod:
            raise HTTPException(status_code=404, detail=f"Producto ID {item.id_producto} no encontrado.")

        if item.presentacion == "Caja":
            if not prod.cantidad_por_empaque or Decimal(prod.cantidad_por_empaque) <= 0:
                raise HTTPException(
                    status_code=400,
                    detail=f"El producto '{prod.nombre}' no tiene configurada cantidad por caja/empaque.",
                )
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

        stock_disp = round3(Decimal(prod.stock_actual) - Decimal(prod.stock_reservado_web))
        if payload.origen == "POS" and stock_disp < cant_base:
            raise HTTPException(
                status_code=409,
                detail=f"Stock insuficiente para '{prod.nombre}'. Disponible: {stock_disp}, solicitado: {cant_base}.",
            )

        linea_sub = round2((Decimal(item.cantidad_vendida) * precio_unit) - Decimal(item.descuento))
        if linea_sub < 0:
            linea_sub = Decimal("0.00")
        total_bruto += linea_sub

        detalles_preparados.append((prod, item, cant_base, precio_unit, linea_sub))

    total_final = round2(max(Decimal("0.00"), total_bruto - Decimal(payload.descuento_global)))
    subtotal_neto, iva = desglosar_iva_incluido(total_final)

    es_anticipo = payload.tipo_comprobante == "Anticipo"
    if es_anticipo:
        monto_recibido = round2(max(Decimal("0.00"), Decimal(payload.monto_pagado)))
        monto_abonado = round2(min(monto_recibido, total_final))
        saldo_pendiente = round2(max(Decimal("0.00"), total_final - monto_abonado))
        cambio = round2(max(Decimal("0.00"), monto_recibido - total_final))
        monto_pagado_guardado = monto_recibido
        estado_venta = "Pendiente" if saldo_pendiente > 0 else "Completada"
    elif payload.metodo_pago == "Credito":
        monto_abonado = Decimal("0.00")
        saldo_pendiente = total_final
        cambio = Decimal("0.00")
        monto_pagado_guardado = Decimal("0.00")
        estado_venta = "Pendiente"
    else:
        monto_pagado_guardado = round2(payload.monto_pagado if payload.monto_pagado > 0 else total_final)
        monto_abonado = total_final
        saldo_pendiente = Decimal("0.00")
        cambio = round2(max(Decimal("0.00"), monto_pagado_guardado - total_final))
        estado_venta = "Completada"

    hoy_str = datetime.now().strftime("%Y%m%d")
    correlativo = (db.query(func.count(Venta.id_venta)).scalar() or 0) + 1
    prefijos = {
        "Ticket": "T",
        "NotaVenta": "NV",
        "Factura": "CF",
        "CCF": "CCF",
        "NotaCredito": "NC",
        "NotaDebito": "ND",
        "Remision": "NR",
        "Anticipo": "ANT",
    }
    prefijo = prefijos.get(payload.tipo_comprobante, "T")
    num_comp = f"{prefijo}-{hoy_str}-{correlativo:04d}"

    venta = Venta(
        uuid_operacion=op_uuid,
        num_comprobante=num_comp,
        origen=payload.origen,
        tipo_comprobante=payload.tipo_comprobante,
        metodo_pago=payload.metodo_pago,
        detalle_pagos_json=payload.detalle_pagos_json,
        id_corte=corte.id_corte if corte else None,
        id_usuario=user.id_usuario,
        id_cliente=payload.id_cliente,
        subtotal=subtotal_neto,
        impuesto=iva,
        descuento=round2(payload.descuento_global),
        total=total_final,
        monto_pagado=monto_pagado_guardado,
        cambio=cambio,
        estado=estado_venta,
    )
    db.add(venta)
    db.flush()

    if es_anticipo and saldo_pendiente > 0:
        cli = db.query(Cliente).filter(Cliente.id_cliente == payload.id_cliente, Cliente.estado == True).first()
        if not cli:
            raise HTTPException(status_code=404, detail="Cliente no encontrado para registrar el anticipo en CxC.")
        hoy = date.today()
        cxc = CuentaPorCobrar(
            id_venta=venta.id_venta,
            id_cliente=cli.id_cliente,
            monto_total=total_final,
            monto_pagado=monto_abonado,
            saldo_pendiente=saldo_pendiente,
            fecha_emision=hoy,
            fecha_vencimiento=hoy + timedelta(days=cli.dias_credito or 30),
            estado="Parcial" if monto_abonado > 0 else "Pendiente",
        )
        db.add(cxc)
        db.flush()
        if monto_abonado > 0:
            db.add(
                AbonoCxc(
                    id_cxc=cxc.id_cxc,
                    id_corte=corte.id_corte if corte else None,
                    id_usuario=user.id_usuario,
                    monto=monto_abonado,
                    metodo_pago=payload.metodo_pago if payload.metodo_pago in ("Efectivo", "Transferencia", "Tarjeta") else "Efectivo",
                    notas=f"Anticipo inicial en venta #{num_comp}",
                )
            )
    elif payload.metodo_pago == "Credito":
        cli = db.query(Cliente).filter(Cliente.id_cliente == payload.id_cliente, Cliente.estado == True).first()
        if not cli or not cli.permite_credito:
            raise HTTPException(status_code=400, detail="Este cliente no tiene crédito habilitado.")
        deuda_actual = sum(
            (Decimal(c.saldo_pendiente) for c in db.query(CuentaPorCobrar).filter(
                CuentaPorCobrar.id_cliente == cli.id_cliente,
                CuentaPorCobrar.estado.in_(["Pendiente", "Parcial"]),
            ).all()),
            Decimal("0.00"),
        )
        if deuda_actual + total_final > Decimal(cli.limite_credito):
            raise HTTPException(status_code=400, detail="El monto excede el límite de crédito autorizado del cliente.")
        hoy = date.today()
        db.add(
            CuentaPorCobrar(
                id_venta=venta.id_venta,
                id_cliente=cli.id_cliente,
                monto_total=total_final,
                monto_pagado=Decimal("0.00"),
                saldo_pendiente=total_final,
                fecha_emision=hoy,
                fecha_vencimiento=hoy + timedelta(days=cli.dias_credito or 30),
                estado="Pendiente",
            )
        )

    es_nota_credito = payload.tipo_comprobante == "NotaCredito"
    es_remision = payload.tipo_comprobante == "Remision"

    for prod, item, cant_base, precio_unit, linea_sub in detalles_preparados:
        saldo_ant = Decimal(prod.stock_actual)
        if es_nota_credito:
            saldo_nuevo = round3(saldo_ant + cant_base)
            cant_kardex = cant_base
            tipo_kardex = "ANULACION_VENTA"
        elif es_remision:
            saldo_nuevo = saldo_ant
            cant_kardex = Decimal("0.000")
            tipo_kardex = "AJUSTE_MANUAL"
        else:
            saldo_nuevo = round3(saldo_ant - cant_base)
            cant_kardex = -cant_base
            tipo_kardex = "VENTA_POS"

        prod.stock_actual = saldo_nuevo

        db.add(
            DetalleVenta(
                id_venta=venta.id_venta,
                id_producto=prod.id_producto,
                presentacion=item.presentacion,
                cantidad_vendida=round3(item.cantidad_vendida),
                cantidad_unidades_base=cant_base,
                precio_unitario=round4(precio_unit),
                costo_unitario_base=round4(prod.precio_compra),
                descuento=round2(item.descuento),
                subtotal=linea_sub,
            )
        )
        if not es_remision:
            db.add(
                KardexInventario(
                    id_producto=prod.id_producto,
                    id_usuario=user.id_usuario,
                    tipo_movimiento=tipo_kardex,
                    referencia_documento=num_comp,
                    cantidad_movimiento=cant_kardex,
                    costo_unitario=round4(prod.precio_compra),
                    saldo_anterior=saldo_ant,
                    saldo_resultante=saldo_nuevo,
                    observacion=f"{payload.tipo_comprobante} {payload.origen} ({item.presentacion})",
                )
            )

    db.commit()
    db.refresh(venta)
    return venta


@router.post("/ventas", status_code=201)
def crear_venta(
    payload: CrearVentaRequest,
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_current_user),
):
    venta = _procesar_venta_interna(db, payload, user)
    monto_abonado = round2(min(Decimal(venta.monto_pagado), Decimal(venta.total))) if venta.tipo_comprobante == "Anticipo" else (Decimal("0.00") if venta.metodo_pago == "Credito" else Decimal(venta.total))
    saldo_pendiente = round2(max(Decimal("0.00"), Decimal(venta.total) - monto_abonado))
    return {
        "id_venta": venta.id_venta,
        "uuid_operacion": venta.uuid_operacion,
        "num_comprobante": venta.num_comprobante,
        "subtotal": venta.subtotal,
        "impuesto": venta.impuesto,
        "descuento": venta.descuento,
        "total": venta.total,
        "monto_pagado": venta.monto_pagado,
        "monto_abonado": monto_abonado,
        "saldo_pendiente": saldo_pendiente,
        "cambio": venta.cambio,
        "fecha_hora": venta.fecha_hora,
    }


@router.get("/ventas")
def listar_ventas(
    desde: date | None = Query(default=None),
    hasta: date | None = Query(default=None),
    tipo_comprobante: str | None = Query(default=None),
    estado: str | None = Query(default=None),
    q: str | None = Query(default=None),
    limit: int = Query(default=200, le=500),
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
):
    query = db.query(Venta)
    if desde:
        query = query.filter(Venta.fecha_hora >= datetime.combine(desde, time.min))
    if hasta:
        query = query.filter(Venta.fecha_hora <= datetime.combine(hasta, time.max))
    if tipo_comprobante:
        query = query.filter(Venta.tipo_comprobante == tipo_comprobante)
    if estado:
        query = query.filter(Venta.estado == estado)
    if q:
        like_term = f"%{q.strip()}%"
        query = query.outerjoin(Cliente, Venta.id_cliente == Cliente.id_cliente).filter(
            or_(Venta.num_comprobante.ilike(like_term), Cliente.nombre.ilike(like_term))
        )

    rows = query.order_by(Venta.fecha_hora.desc()).limit(limit).all()
    return [
        {
            "id_venta": v.id_venta,
            "num_comprobante": v.num_comprobante,
            "tipo_comprobante": v.tipo_comprobante,
            "origen": v.origen,
            "cliente": v.cliente.nombre if v.cliente else "Consumidor Final",
            "metodo_pago": v.metodo_pago,
            "subtotal": v.subtotal,
            "impuesto": v.impuesto,
            "descuento": v.descuento,
            "total": v.total,
            "monto_pagado": v.monto_pagado,
            "cambio": v.cambio,
            "estado": v.estado,
            "fecha_hora": v.fecha_hora,
            "items_count": len(v.detalles),
        }
        for v in rows
    ]


@router.get("/ventas/{id_venta}")
def obtener_detalle_venta(id_venta: int, db: Session = Depends(get_db), _: Usuario = Depends(get_current_user)):
    v = db.query(Venta).filter(Venta.id_venta == id_venta).first()
    if not v:
        raise HTTPException(status_code=404, detail="Venta no encontrada.")
    return {
        "id_venta": v.id_venta,
        "num_comprobante": v.num_comprobante,
        "tipo_comprobante": v.tipo_comprobante,
        "origen": v.origen,
        "cliente": v.cliente.nombre if v.cliente else "Consumidor Final",
        "metodo_pago": v.metodo_pago,
        "subtotal": v.subtotal,
        "impuesto": v.impuesto,
        "descuento": v.descuento,
        "total": v.total,
        "monto_pagado": v.monto_pagado,
        "cambio": v.cambio,
        "estado": v.estado,
        "motivo_anulacion": v.motivo_anulacion,
        "fecha_hora": v.fecha_hora,
        "detalles": [
            {
                "id_producto": d.id_producto,
                "sku": d.producto.sku_interno if d.producto else "",
                "producto": d.producto.nombre if d.producto else "",
                "presentacion": d.presentacion,
                "cantidad_vendida": d.cantidad_vendida,
                "cantidad_unidades_base": d.cantidad_unidades_base,
                "precio_unitario": d.precio_unitario,
                "descuento": d.descuento,
                "subtotal": d.subtotal,
            }
            for d in v.detalles
        ],
    }


@router.post("/ventas/{id_venta}/anular")
def anular_venta(
    id_venta: int,
    payload: AnularVentaRequest,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_admin),
):
    venta = db.query(Venta).filter(Venta.id_venta == id_venta).first()
    if not venta:
        raise HTTPException(status_code=404, detail="Venta no encontrada.")
    if venta.estado == "Anulada":
        raise HTTPException(status_code=400, detail="La venta ya fue anulada.")

    venta.estado = "Anulada"
    venta.motivo_anulacion = payload.motivo.strip()
    venta.id_usuario_anula = admin.id_usuario

    for det in venta.detalles:
        prod = det.producto
        saldo_ant = Decimal(prod.stock_actual)
        saldo_nuevo = round3(saldo_ant + Decimal(det.cantidad_unidades_base))
        prod.stock_actual = saldo_nuevo
        db.add(
            KardexInventario(
                id_producto=prod.id_producto,
                id_usuario=admin.id_usuario,
                tipo_movimiento="ANULACION_VENTA",
                referencia_documento=venta.num_comprobante,
                cantidad_movimiento=Decimal(det.cantidad_unidades_base),
                costo_unitario=det.costo_unitario_base,
                saldo_anterior=saldo_ant,
                saldo_resultante=saldo_nuevo,
                observacion=f"Reintegro por anulación: {payload.motivo}",
            )
        )

    db.commit()
    return {"message": f"Venta {venta.num_comprobante} anulada y stock reintegrado."}


@router.get("/sync/catalogo")
def sync_catalogo_offline(db: Session = Depends(get_db), _: Usuario = Depends(get_current_user)):
    prods = db.query(Producto).filter(Producto.estado == True).all()
    return {
        "timestamp": datetime.now(),
        "total": len(prods),
        "productos": [map_producto(p) for p in prods],
    }


@router.post("/sync/ventas-offline")
def sync_ventas_offline(
    lote: list[CrearVentaRequest],
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_current_user),
):
    resultados = []
    for req in lote:
        req.origen = "POS_OFFLINE"
        v = _procesar_venta_interna(db, req, user)
        resultados.append({"uuid_operacion": v.uuid_operacion, "num_comprobante": v.num_comprobante, "id_venta": v.id_venta})
    return {"sincronizadas": len(resultados), "resultados": resultados}


@router.get("/reportes/dashboard")
def dashboard_kpis(db: Session = Depends(get_db), _: Usuario = Depends(get_current_user)):
    hoy_inicio = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    ventas_hoy = (
        db.query(Venta)
        .filter(Venta.fecha_hora >= hoy_inicio, Venta.estado == "Completada")
        .all()
    )
    ingresos_hoy = sum((Decimal(v.total) for v in ventas_hoy), Decimal("0.00"))
    costo_hoy = Decimal("0.00")
    for v in ventas_hoy:
        for d in v.detalles:
            costo_hoy += Decimal(d.cantidad_unidades_base) * Decimal(d.costo_unitario_base)
    utilidad_hoy = round2(ingresos_hoy - costo_hoy)

    stock_bajo = (
        db.query(Producto)
        .filter(Producto.estado == True, (Producto.stock_actual - Producto.stock_reservado_web) <= Producto.stock_minimo)
        .count()
    )
    pedidos_web_pend = (
        db.query(PedidoWeb)
        .filter(PedidoWeb.estado_pedido.notin_(["Entregado", "Cancelado"]))
        .count()
    )
    return {
        "ventas_hoy_cantidad": len(ventas_hoy),
        "ingresos_hoy": round2(ingresos_hoy),
        "utilidad_bruta_hoy": utilidad_hoy,
        "alertas_stock_bajo": stock_bajo,
        "pedidos_web_pendientes": pedidos_web_pend,
    }
