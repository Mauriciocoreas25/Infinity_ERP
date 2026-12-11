from datetime import date, datetime, time, timedelta
from decimal import Decimal
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.catalogos_mh import validar_correo_dte
from app.core.database import get_db, lock_query
from app.core.financial import desglosar_iva_incluido, round2, round3, round4
from app.core.security import get_client_ip, get_current_user, is_admin, require_admin
from app.models.models import (
    AbonoCxc,
    Cliente,
    ConfiguracionNegocio,
    CorteCaja,
    Cotizacion,
    CuentaPorCobrar,
    DetalleVenta,
    KardexInventario,
    Merma,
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
from app.services.audit_service import registrar_auditoria
from app.services.dte_service import (
    construir_json_dte,
    fel_esta_configurado,
    invalidar_dte_fel,
    obtener_metadatos_impresion_dte,
    preparar_dte_venta,
    transmitir_dte_si_habilitado,
)

router = APIRouter(prefix="/api/v1", tags=["POS, Caja y Sincronización Offline"])


_ETIQUETAS_DOCS_CORTE: list[tuple[str, str]] = [
    ("Ticket", "Tickets / Venta Simple (01)"),
    ("Factura", "Facturas Consumidor Final (01)"),
    ("CCF", "Crédito Fiscal CCF (03)"),
    ("NotaCredito", "Notas de Crédito / ERET (05/18)"),
    ("NotaDebito", "Notas de Débito (06)"),
    ("Remision", "Notas de Remisión (04)"),
    ("Anticipo", "Comprobantes de Anticipo"),
    ("NotaVenta", "Notas de Venta"),
]


def calcular_resumen_corte(db: Session, corte: CorteCaja) -> dict:
    ventas_todas = (
        db.query(Venta)
        .filter(Venta.id_corte == corte.id_corte)
        .order_by(Venta.id_venta.asc())
        .all()
    )
    ventas = [v for v in ventas_todas if v.estado in ("Completada", "Pendiente")]
    anuladas = [v for v in ventas_todas if v.estado == "Anulada"]

    ventas_ef = Decimal("0.00")
    ventas_tj = Decimal("0.00")
    ventas_tr = Decimal("0.00")
    ventas_credito = Decimal("0.00")
    descuentos_total = Decimal("0.00")
    iva_total = Decimal("0.00")
    total_bruto = Decimal("0.00")
    total_devoluciones = Decimal("0.00")

    dte_procesados = 0
    dte_contingencia = 0
    dte_rechazados = 0
    dte_sin_dte = 0

    por_tipo: dict[str, list[Venta]] = {}

    for v in ventas:
        por_tipo.setdefault(v.tipo_comprobante, []).append(v)
        descuentos_total += round2(Decimal(v.descuento or 0))
        if v.tipo_comprobante == "NotaCredito":
            total_devoluciones += round2(Decimal(v.total))
            iva_total -= round2(Decimal(v.impuesto or 0))
        elif v.tipo_comprobante != "Remision":
            total_bruto += round2(Decimal(v.total))
            iva_total += round2(Decimal(v.impuesto or 0))

        est_dte = (v.dte_estado or "NO_APLICA").upper()
        if est_dte == "PROCESADO":
            dte_procesados += 1
        elif est_dte == "CONTINGENCIA":
            dte_contingencia += 1
        elif est_dte == "RECHAZADO":
            dte_rechazados += 1
        else:
            dte_sin_dte += 1

        if v.tipo_comprobante == "Remision":
            continue
        if v.tipo_comprobante == "Anticipo":
            monto_caja = round2(min(Decimal(v.monto_pagado), Decimal(v.total)))
            saldo_cred = round2(max(Decimal("0.00"), Decimal(v.total) - monto_caja))
            ventas_credito += saldo_cred
        elif v.metodo_pago == "Credito":
            monto_caja = Decimal("0.00")
            ventas_credito += round2(Decimal(v.total))
        else:
            signo = Decimal("-1") if v.tipo_comprobante == "NotaCredito" else Decimal("1")
            monto_caja = round2(Decimal(v.total) * signo)

        if v.metodo_pago == "Efectivo":
            ventas_ef += monto_caja
        elif v.metodo_pago in ("Tarjeta", "Wompi"):
            ventas_tj += monto_caja
        elif v.metodo_pago == "Transferencia":
            ventas_tr += monto_caja
        elif v.metodo_pago == "Mixto" and isinstance(v.detalle_pagos_json, dict):
            ventas_ef += round2(max(Decimal("0.00"), Decimal(str(v.detalle_pagos_json.get("efectivo", 0)))))
            ventas_tj += round2(max(Decimal("0.00"), Decimal(str(v.detalle_pagos_json.get("tarjeta", 0)))))
            ventas_tr += round2(max(Decimal("0.00"), Decimal(str(v.detalle_pagos_json.get("transferencia", 0)))))

    desglose_documentos = []
    for tipo_cod, etiqueta in _ETIQUETAS_DOCS_CORTE:
        docs_tipo = por_tipo.get(tipo_cod, [])
        if docs_tipo or tipo_cod in ("Ticket", "Factura", "CCF", "NotaCredito", "NotaDebito", "Remision", "Anticipo"):
            desglose_documentos.append(
                {
                    "tipo": tipo_cod,
                    "etiqueta": etiqueta,
                    "cantidad": len(docs_tipo),
                    "total": round2(sum((Decimal(x.total) for x in docs_tipo), Decimal("0.00"))),
                    "rango_del": docs_tipo[0].num_comprobante if docs_tipo else None,
                    "rango_al": docs_tipo[-1].num_comprobante if docs_tipo else None,
                }
            )

    monto_anulado = round2(sum((Decimal(a.total) for a in anuladas), Decimal("0.00")))
    desglose_documentos.append(
        {
            "tipo": "Anulada",
            "etiqueta": "Documentos Anulados",
            "cantidad": len(anuladas),
            "total": monto_anulado,
            "rango_del": anuladas[0].num_comprobante if anuladas else None,
            "rango_al": anuladas[-1].num_comprobante if anuladas else None,
        }
    )

    movimientos = (
        db.query(MovimientoCaja)
        .filter(MovimientoCaja.id_corte == corte.id_corte)
        .order_by(MovimientoCaja.fecha_hora.asc())
        .all()
    )
    ingresos = sum((Decimal(m.monto) for m in movimientos if m.tipo == "Ingreso"), Decimal("0.00"))
    retiros_total = sum((Decimal(m.monto) for m in movimientos if m.tipo == "Retiro"), Decimal("0.00"))
    gastos_total = sum((Decimal(m.monto) for m in movimientos if m.tipo == "Gasto"), Decimal("0.00"))
    egresos_otros = sum((Decimal(m.monto) for m in movimientos if m.tipo == "Egreso"), Decimal("0.00"))
    egresos = round2(retiros_total + gastos_total + egresos_otros)

    movimientos_detalle = [
        {
            "id_movimiento": m.id_movimiento,
            "codigo": f"MOV-{m.id_movimiento:04d}",
            "tipo": m.tipo,
            "monto": round2(m.monto),
            "motivo": m.motivo,
            "fecha_hora": m.fecha_hora,
        }
        for m in movimientos
    ]

    # A-07: Regla Anti-Duplicación basada en bandera booleana es_anticipo_inicial controlada por el servidor
    abonos_turno_todos = (
        db.query(AbonoCxc)
        .filter(
            AbonoCxc.id_corte == corte.id_corte,
            AbonoCxc.es_anticipo_inicial == False,
        )
        .all()
    )
    abonos_ef = sum((Decimal(a.monto) for a in abonos_turno_todos if a.metodo_pago == "Efectivo"), Decimal("0.00"))
    abonos_otros = sum((Decimal(a.monto) for a in abonos_turno_todos if a.metodo_pago != "Efectivo"), Decimal("0.00"))

    # Mermas registradas durante la ventana del turno
    mermas_q = db.query(Merma)
    if corte.fecha_apertura:
        mermas_q = mermas_q.filter(Merma.fecha_hora >= corte.fecha_apertura)
    if corte.fecha_cierre:
        mermas_q = mermas_q.filter(Merma.fecha_hora <= corte.fecha_cierre)
    mermas_turno = mermas_q.all()
    costo_mermas_turno = round2(sum((Decimal(m.costo_total) for m in mermas_turno), Decimal("0.00")))

    cajero_obj = db.query(Usuario).filter(Usuario.id_usuario == corte.id_usuario).first()
    efectivo_esperado = round2(Decimal(corte.monto_inicial) + ventas_ef + abonos_ef + ingresos - egresos)

    return {
        "id_corte": corte.id_corte,
        "estado": corte.estado,
        "cajero": cajero_obj.nombre_completo if cajero_obj else f"Usuario #{corte.id_usuario}",
        "fecha_apertura": corte.fecha_apertura,
        "fecha_cierre": corte.fecha_cierre,
        "monto_inicial": round2(corte.monto_inicial),
        "cantidad_ventas": len(ventas),
        "cantidad_anuladas": len(anuladas),
        "monto_anulado": monto_anulado,
        "total_ventas_bruto": round2(total_bruto),
        "total_devoluciones": round2(total_devoluciones),
        "total_ventas_neto": round2(total_bruto - total_devoluciones),
        "iva_total": round2(iva_total),
        "descuentos_total": round2(descuentos_total),
        "total_ventas_efectivo": round2(ventas_ef),
        "total_ventas_tarjeta": round2(ventas_tj),
        "total_ventas_transferencia": round2(ventas_tr),
        "total_ventas_credito": round2(ventas_credito),
        "abonos_cxc_cantidad": len(abonos_turno_todos),
        "abonos_cxc_efectivo": round2(abonos_ef),
        "abonos_cxc_otros": round2(abonos_otros),
        "ingresos_manuales": round2(ingresos),
        "retiros_total": round2(retiros_total),
        "gastos_total": round2(gastos_total),
        "egresos_otros_total": round2(egresos_otros),
        "egresos_manuales": egresos,
        "cantidad_mermas_turno": len(mermas_turno),
        "costo_mermas_turno": costo_mermas_turno,
        "efectivo_esperado": efectivo_esperado,
        "monto_fisico_contado": round2(corte.monto_fisico_contado) if corte.monto_fisico_contado is not None else None,
        "diferencia": round2(corte.diferencia) if corte.diferencia is not None else Decimal("0.00"),
        "detalle_arqueo_json": corte.detalle_arqueo_json,
        "desglose_documentos": desglose_documentos,
        "desglose_dte": {
            "procesados": dte_procesados,
            "contingencia": dte_contingencia,
            "rechazados": dte_rechazados,
            "sin_dte": dte_sin_dte,
        },
        "movimientos_detalle": movimientos_detalle,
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
    request: Request,
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_current_user),
):
    existente = (
        lock_query(
            db.query(CorteCaja).filter(CorteCaja.id_usuario == user.id_usuario, CorteCaja.estado == "Abierta"),
            db,
        )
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
    db.flush()
    registrar_auditoria(
        db,
        user,
        "ABRIR_CAJA",
        "CorteCaja",
        corte.id_corte,
        {"monto_inicial": str(corte.monto_inicial)},
        ip_origen=get_client_ip(request),
    )
    db.commit()
    db.refresh(corte)
    return {"activa": True, "corte": calcular_resumen_corte(db, corte)}


@router.post("/caja/movimientos", status_code=201)
def registrar_movimiento_caja(
    payload: MovimientoCajaRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_current_user),
):
    corte = (
        lock_query(
            db.query(CorteCaja).filter(CorteCaja.id_usuario == user.id_usuario, CorteCaja.estado == "Abierta"),
            db,
        )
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
    db.flush()
    registrar_auditoria(
        db,
        user,
        "MOVIMIENTO_CAJA",
        "MovimientoCaja",
        mov.id_movimiento,
        {"tipo": mov.tipo, "monto": str(mov.monto), "motivo": mov.motivo},
        ip_origen=get_client_ip(request),
    )
    db.commit()
    db.refresh(mov)
    resumen = calcular_resumen_corte(db, corte)
    return {
        "message": "Movimiento registrado.",
        "movimiento": {
            "id_movimiento": mov.id_movimiento,
            "codigo": f"MOV-{mov.id_movimiento:04d}",
            "id_corte": corte.id_corte,
            "tipo": mov.tipo,
            "monto": round2(mov.monto),
            "motivo": mov.motivo,
            "cajero": user.nombre_completo,
            "fecha_hora": mov.fecha_hora,
        },
        "resumen": resumen,
    }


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
    request: Request,
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_current_user),
):
    corte = (
        lock_query(
            db.query(CorteCaja).filter(CorteCaja.id_usuario == user.id_usuario, CorteCaja.estado == "Abierta"),
            db,
        )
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
    registrar_auditoria(
        db,
        user,
        "CERRAR_CORTE_Z",
        "CorteCaja",
        corte.id_corte,
        {"efectivo_esperado": str(esperado), "contado": str(contado), "diferencia": str(diferencia)},
        ip_origen=get_client_ip(request),
    )
    db.commit()
    resumen_final = calcular_resumen_corte(db, corte)

    return {
        "message": "Corte Z cerrado correctamente.",
        "id_corte": corte.id_corte,
        "efectivo_esperado": esperado,
        "monto_fisico_contado": contado,
        "diferencia": diferencia,
        "resumen": resumen_final,
    }


def _procesar_venta_interna(
    db: Session,
    payload: CrearVentaRequest,
    user: Usuario,
    origen_forzado: str = "POS",
    ip_origen: str | None = None,
) -> Venta:
    op_uuid = payload.uuid_operacion or str(uuid.uuid4())
    existente = db.query(Venta).filter(Venta.uuid_operacion == op_uuid).first()
    if existente:
        return existente

    user_is_admin = is_admin(user)

    # C-03: Solo Admin puede emitir Notas de Crédito o Débito (alteran efectivo/stock a la inversa)
    if payload.tipo_comprobante in ("NotaCredito", "NotaDebito") and not user_is_admin:
        raise HTTPException(
            status_code=403,
            detail="Solo un Administrador puede emitir Notas de Crédito o Débito.",
        )

    # Validación fiscal previa DTE 2.0 (evita ventas CCF/NC/ND rechazadas por Hacienda)
    cli_venta = db.query(Cliente).filter(Cliente.id_cliente == payload.id_cliente, Cliente.estado == True).first()
    if not cli_venta:
        raise HTTPException(status_code=404, detail="El cliente seleccionado no existe o está inactivo.")

    if payload.tipo_comprobante == "CCF":
        doc_dig = "".join(ch for ch in (cli_venta.documento or "") if ch.isdigit())
        nrc_dig = "".join(ch for ch in (cli_venta.nrc or "") if ch.isdigit())
        if len(doc_dig) not in (9, 14) or not nrc_dig:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Para emitir Crédito Fiscal (CCF) el cliente '{cli_venta.nombre}' debe tener NIT (14 dígitos o DUI homologado de 9 dígitos) y NRC registrados."
                ),
            )
        correo_ok, _, correo_err = validar_correo_dte(cli_venta.correo)
        if not correo_ok:
            raise HTTPException(status_code=400, detail=correo_err)

    if payload.tipo_comprobante in ("NotaCredito", "NotaDebito"):
        if payload.id_venta_referencia is not None:
            v_ref = db.query(Venta).filter(Venta.id_venta == payload.id_venta_referencia).first()
            if not v_ref:
                raise HTTPException(status_code=404, detail="La venta de referencia seleccionada para NC/ND/ERET no existe.")
            if fel_esta_configurado():
                if v_ref.dte_estado != "PROCESADO" or not v_ref.dte_codigo_generacion:
                    raise HTTPException(
                        status_code=400,
                        detail=(
                            f"El documento original '{v_ref.num_comprobante}' no está transmitido/sellado en Hacienda "
                            f"(estado: {v_ref.dte_estado}). Selecciona un DTE procesado con sello de recepción."
                        ),
                    )
                if payload.tipo_comprobante == "NotaDebito" and v_ref.dte_tipo != "03":
                    raise HTTPException(
                        status_code=400,
                        detail="La Nota de Débito (06) solo puede referenciar un Comprobante de Crédito Fiscal (CCF 03) sellado en Hacienda.",
                    )
        elif fel_esta_configurado():
            raise HTTPException(
                status_code=400,
                detail="Hacienda DTE 2.0 exige seleccionar un documento original transmitido y sellado en Hacienda.",
            )

    corte = (
        db.query(CorteCaja)
        .filter(CorteCaja.id_usuario == user.id_usuario, CorteCaja.estado == "Abierta")
        .first()
    )
    if not corte and origen_forzado == "POS":
        raise HTTPException(status_code=400, detail="Debe abrir un turno de caja antes de cobrar en POS.")

    # M-04: Ordenamos por id_producto para evitar deadlocks y bloqueamos filas con FOR UPDATE
    items_ordenados = sorted(payload.items, key=lambda it: it.id_producto)
    prod_ids = sorted({it.id_producto for it in items_ordenados})
    prods_rows = (
        lock_query(
            db.query(Producto)
            .filter(Producto.id_producto.in_(prod_ids), Producto.estado == True)
            .order_by(Producto.id_producto.asc()),
            db,
        )
        .all()
    )
    prod_map = {p.id_producto: p for p in prods_rows}

    detalles_preparados = []
    total_bruto_con_desc_linea = Decimal("0.00")
    total_sin_descuentos = Decimal("0.00")
    descuento_lineas_total = Decimal("0.00")
    acumulado_base_por_prod: dict[int, Decimal] = {}

    for item in payload.items:
        prod = prod_map.get(item.id_producto)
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

        acumulado_base_por_prod[prod.id_producto] = (
            acumulado_base_por_prod.get(prod.id_producto, Decimal("0.000")) + cant_base
        )

        linea_bruta = round2(Decimal(item.cantidad_vendida) * precio_unit)
        desc_linea = round2(Decimal(item.descuento))
        if desc_linea > linea_bruta:
            raise HTTPException(status_code=400, detail=f"El descuento en '{prod.nombre}' excede el importe de la línea.")
        linea_sub = round2(linea_bruta - desc_linea)
        total_sin_descuentos += linea_bruta
        descuento_lineas_total += desc_linea
        total_bruto_con_desc_linea += linea_sub

        detalles_preparados.append((prod, item, cant_base, precio_unit, linea_sub))

    # Validación de stock acumulado (previene dividir un mismo producto en múltiples líneas)
    if origen_forzado == "POS" and payload.tipo_comprobante not in ("NotaCredito", "Remision"):
        for pid, total_solicitado in acumulado_base_por_prod.items():
            prod = prod_map[pid]
            stock_disp = round3(Decimal(prod.stock_actual) - Decimal(prod.stock_reservado_web))
            if stock_disp < total_solicitado:
                raise HTTPException(
                    status_code=409,
                    detail=f"Stock insuficiente para '{prod.nombre}'. Disponible: {stock_disp}, solicitado: {total_solicitado}.",
                )

    desc_global = round2(Decimal(payload.descuento_global))
    if desc_global > total_bruto_con_desc_linea:
        raise HTTPException(status_code=400, detail="El descuento global no puede exceder el subtotal de la venta.")

    # C-03: Control estricto de tope de descuento para cajeros en backend
    descuento_total = round2(descuento_lineas_total + desc_global)
    if total_sin_descuentos > 0 and descuento_total > 0 and not user_is_admin:
        cfg = db.query(ConfiguracionNegocio).filter(ConfiguracionNegocio.id_configuracion == 1).first()
        max_pct = Decimal(cfg.max_descuento_cajero_pct) if cfg else Decimal("10.00")
        pct_aplicado = (descuento_total / total_sin_descuentos) * Decimal("100")
        if pct_aplicado > max_pct:
            raise HTTPException(
                status_code=403,
                detail=f"El descuento ({pct_aplicado:.2f}%) supera el máximo permitido para cajero ({max_pct}%). Requiere Administrador.",
            )

    total_final = round2(total_bruto_con_desc_linea - desc_global)
    subtotal_neto, iva = desglosar_iva_incluido(total_final)

    detalle_pagos_dict: dict | None = None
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
    elif payload.metodo_pago == "Mixto":
        if payload.detalle_pagos_json is None:
            raise HTTPException(status_code=400, detail="Debe detallar los montos de pago mixto.")
        ef = round2(payload.detalle_pagos_json.efectivo)
        tj = round2(payload.detalle_pagos_json.tarjeta)
        tr = round2(payload.detalle_pagos_json.transferencia)
        suma_mixto = round2(ef + tj + tr)
        if suma_mixto < total_final:
            raise HTTPException(status_code=400, detail="La suma del pago mixto es menor al total de la venta.")
        detalle_pagos_dict = {"efectivo": str(ef), "tarjeta": str(tj), "transferencia": str(tr)}
        monto_pagado_guardado = suma_mixto
        monto_abonado = total_final
        saldo_pendiente = Decimal("0.00")
        cambio = round2(max(Decimal("0.00"), suma_mixto - total_final))
        estado_venta = "Completada"
    else:
        # C-03: En ventas de contado, si el cliente especifica monto_pagado > 0 debe cubrir total_final
        if payload.monto_pagado > 0 and round2(payload.monto_pagado) < total_final:
            raise HTTPException(
                status_code=400,
                detail=f"El monto pagado (${round2(payload.monto_pagado)}) es menor al total de la venta (${total_final}).",
            )
        monto_pagado_guardado = round2(payload.monto_pagado if payload.monto_pagado > 0 else total_final)
        monto_abonado = total_final
        saldo_pendiente = Decimal("0.00")
        cambio = round2(max(Decimal("0.00"), monto_pagado_guardado - total_final))
        estado_venta = "Completada"

    hoy_str = datetime.now().strftime("%Y%m%d")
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

    # M-04: Correlativo sin condición de carrera: primero insertamos con marcador único temporal y luego usamos id_venta
    venta = Venta(
        uuid_operacion=op_uuid,
        num_comprobante=f"TMP-{uuid.uuid4().hex[:16]}",
        origen=origen_forzado,
        tipo_comprobante=payload.tipo_comprobante,
        metodo_pago=payload.metodo_pago,
        detalle_pagos_json=detalle_pagos_dict,
        id_corte=corte.id_corte if corte else None,
        id_usuario=user.id_usuario,
        id_cliente=payload.id_cliente,
        subtotal=subtotal_neto,
        impuesto=iva,
        descuento=desc_global,
        total=total_final,
        monto_pagado=monto_pagado_guardado,
        cambio=cambio,
        estado=estado_venta,
        id_venta_referencia=payload.id_venta_referencia,
        bien_titulo_remision=payload.bien_titulo_remision if payload.tipo_comprobante == "Remision" else None,
    )
    db.add(venta)
    db.flush()
    num_comp = f"{prefijo}-{hoy_str}-{venta.id_venta:05d}"
    venta.num_comprobante = num_comp
    preparar_dte_venta(db, venta)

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
                    es_anticipo_inicial=True,
                )
            )
    elif payload.metodo_pago == "Credito":
        cli = (
            lock_query(db.query(Cliente).filter(Cliente.id_cliente == payload.id_cliente, Cliente.estado == True), db)
            .first()
        )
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
                    observacion=f"{payload.tipo_comprobante} {origen_forzado} ({item.presentacion})",
                )
            )

    if es_nota_credito or descuento_total > 0:
        registrar_auditoria(
            db,
            user,
            "VENTA_ESPECIAL",
            "Venta",
            venta.id_venta,
            {"num_comprobante": num_comp, "tipo": payload.tipo_comprobante, "descuento_total": str(descuento_total)},
            ip_origen=ip_origen,
        )

    if payload.id_cotizacion:
        cot = lock_query(
            db.query(Cotizacion).filter(Cotizacion.id_cotizacion == payload.id_cotizacion),
            db,
        ).first()
        if cot and cot.estado == "Activa":
            cot.estado = "Convertida"
            cot.id_venta_generada = venta.id_venta
            registrar_auditoria(
                db,
                user,
                "CONVERTIR_COTIZACION_POS",
                "Cotizacion",
                cot.id_cotizacion,
                {"num_cotizacion": cot.num_cotizacion, "id_venta": venta.id_venta, "num_comprobante": num_comp},
                ip_origen=ip_origen,
            )

    db.flush()
    transmitir_dte_si_habilitado(db, venta)
    db.commit()
    db.refresh(venta)
    return venta


@router.post("/ventas", status_code=201)
def crear_venta(
    payload: CrearVentaRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_current_user),
):
    # C-03: Siempre forzamos origen='POS' en este endpoint para impedir evasión de caja/stock
    venta = _procesar_venta_interna(db, payload, user, origen_forzado="POS", ip_origen=get_client_ip(request))
    monto_abonado = (
        round2(min(Decimal(venta.monto_pagado), Decimal(venta.total)))
        if venta.tipo_comprobante == "Anticipo"
        else (Decimal("0.00") if venta.metodo_pago == "Credito" else Decimal(venta.total))
    )
    saldo_pendiente = round2(max(Decimal("0.00"), Decimal(venta.total) - monto_abonado))
    meta_dte = obtener_metadatos_impresion_dte(db, venta)
    return {
        "id_venta": venta.id_venta,
        "uuid_operacion": venta.uuid_operacion,
        "num_comprobante": venta.num_comprobante,
        "tipo_comprobante": venta.tipo_comprobante,
        "metodo_pago": venta.metodo_pago,
        "subtotal": venta.subtotal,
        "impuesto": venta.impuesto,
        "descuento": venta.descuento,
        "total": venta.total,
        "monto_pagado": venta.monto_pagado,
        "monto_abonado": monto_abonado,
        "saldo_pendiente": saldo_pendiente,
        "cambio": venta.cambio,
        "dte_tipo": venta.dte_tipo,
        "dte_id_remoto": venta.dte_id_remoto,
        "dte_codigo_generacion": venta.dte_codigo_generacion,
        "dte_numero_control": venta.dte_numero_control,
        "dte_sello_recibido": venta.dte_sello_recibido,
        "dte_estado": venta.dte_estado,
        "dte_pdf_url": venta.dte_pdf_url,
        "dte_ticket_url": venta.dte_ticket_url,
        "dte_json_url": venta.dte_json_url,
        "fecha_hora": venta.fecha_hora,
        **meta_dte,
    }


@router.get("/ventas")
def listar_ventas(
    desde: date | None = Query(default=None),
    hasta: date | None = Query(default=None),
    tipo_comprobante: str | None = Query(default=None),
    estado: str | None = Query(default=None),
    q: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=200, ge=1, le=500),
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
):
    query = db.query(Venta).options(joinedload(Venta.cliente), selectinload(Venta.detalles))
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
            "dte_tipo": v.dte_tipo,
            "dte_estado": v.dte_estado,
            "dte_numero_control": v.dte_numero_control,
            "dte_sello_recibido": v.dte_sello_recibido,
            "dte_pdf_url": v.dte_pdf_url,
            "dte_ticket_url": v.dte_ticket_url,
            "dte_json_url": v.dte_json_url,
            "fecha_hora": v.fecha_hora,
            "items_count": len(v.detalles),
        }
        for v in rows
    ]


@router.get("/ventas/{id_venta}")
def obtener_detalle_venta(id_venta: int, db: Session = Depends(get_db), _: Usuario = Depends(get_current_user)):
    v = (
        db.query(Venta)
        .options(
            joinedload(Venta.cliente),
            selectinload(Venta.detalles).joinedload(DetalleVenta.producto),
        )
        .filter(Venta.id_venta == id_venta)
        .first()
    )
    if not v:
        raise HTTPException(status_code=404, detail="Venta no encontrada.")
    meta_dte = obtener_metadatos_impresion_dte(db, v)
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
        "dte_tipo": v.dte_tipo,
        "dte_id_remoto": v.dte_id_remoto,
        "dte_codigo_generacion": v.dte_codigo_generacion,
        "dte_numero_control": v.dte_numero_control,
        "dte_estado": v.dte_estado,
        "dte_sello_recibido": v.dte_sello_recibido,
        "dte_pdf_url": v.dte_pdf_url,
        "dte_ticket_url": v.dte_ticket_url,
        "dte_json_url": v.dte_json_url,
        "fecha_hora": v.fecha_hora,
        **meta_dte,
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


@router.get("/ventas/{id_venta}/dte-preview")
def previsualizar_dte_venta(
    id_venta: int,
    db: Session = Depends(get_db),
    _: Usuario = Depends(require_admin),
):
    """Devuelve el JSON oficial del Ministerio de Hacienda SV listo para firma y transmisión."""
    v = db.query(Venta).filter(Venta.id_venta == id_venta).first()
    if not v:
        raise HTTPException(status_code=404, detail="Venta no encontrada.")
    return construir_json_dte(db, v)


@router.post("/ventas/{id_venta}/anular")
def anular_venta(
    id_venta: int,
    payload: AnularVentaRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_admin),
):
    venta = lock_query(db.query(Venta).filter(Venta.id_venta == id_venta), db).first()
    if not venta:
        raise HTTPException(status_code=404, detail="Venta no encontrada.")
    if venta.estado == "Anulada":
        raise HTTPException(status_code=400, detail="La venta ya fue anulada.")
    if venta.tipo_comprobante == "NotaCredito":
        raise HTTPException(status_code=400, detail="Las Notas de Crédito no pueden anularse directamente.")

    venta.estado = "Anulada"
    venta.motivo_anulacion = payload.motivo.strip()
    venta.id_usuario_anula = admin.id_usuario

    # Invalidación v3 automática en FEL-SV si la venta ya tenía DTE procesado en Hacienda
    dte_invalidado = False
    try:
        inv_res = invalidar_dte_fel(db, venta, payload.motivo.strip(), admin)
        dte_invalidado = inv_res is not None
    except HTTPException as exc:
        venta.dte_respuesta_json = {"error_invalidacion": exc.detail}

    # Integridad: cancelar CuentaPorCobrar vinculada (si la venta fue a crédito o anticipo)
    cxc = lock_query(db.query(CuentaPorCobrar).filter(CuentaPorCobrar.id_venta == venta.id_venta), db).first()
    if cxc and cxc.estado != "Anulada":
        cxc.estado = "Anulada"
        cxc.saldo_pendiente = Decimal("0.00")

    # Solo reintegrar stock si el comprobante realmente descontó inventario (Remision nunca descontó)
    if venta.tipo_comprobante != "Remision":
        prod_ids = sorted({d.id_producto for d in venta.detalles})
        prods = (
            lock_query(
                db.query(Producto).filter(Producto.id_producto.in_(prod_ids)).order_by(Producto.id_producto.asc()),
                db,
            )
            .all()
        )
        pmap = {p.id_producto: p for p in prods}
        for det in venta.detalles:
            prod = pmap.get(det.id_producto)
            if not prod:
                continue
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
                    observacion=f"Reintegro por anulación: {payload.motivo.strip()}",
                )
            )

    registrar_auditoria(
        db,
        admin,
        "ANULAR_VENTA",
        "Venta",
        venta.id_venta,
        {
            "num_comprobante": venta.num_comprobante,
            "motivo": payload.motivo.strip(),
            "cxc_anulada": bool(cxc),
            "dte_invalidado": dte_invalidado,
        },
        ip_origen=get_client_ip(request),
    )
    db.commit()
    return {
        "message": f"Venta {venta.num_comprobante} anulada y stock reintegrado.",
        "dte_estado": venta.dte_estado,
        "dte_invalidado": dte_invalidado,
    }


@router.get("/sync/catalogo")
def sync_catalogo_offline(db: Session = Depends(get_db), user: Usuario = Depends(get_current_user)):
    prods = db.query(Producto).filter(Producto.estado == True).all()
    show_cost = is_admin(user)
    return {
        "timestamp": datetime.now(),
        "total": len(prods),
        "productos": [map_producto(p, include_cost=show_cost) for p in prods],
    }


@router.post("/sync/ventas-offline")
def sync_ventas_offline(
    lote: list[CrearVentaRequest],
    request: Request,
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_current_user),
):
    if len(lote) > 100:
        raise HTTPException(status_code=400, detail="Máximo 100 ventas por lote de sincronización.")
    resultados = []
    ip = get_client_ip(request)
    for req in lote:
        v = _procesar_venta_interna(db, req, user, origen_forzado="POS_OFFLINE", ip_origen=ip)
        resultados.append({"uuid_operacion": v.uuid_operacion, "num_comprobante": v.num_comprobante, "id_venta": v.id_venta})
    return {"sincronizadas": len(resultados), "resultados": resultados}


@router.get("/reportes/dashboard")
def dashboard_kpis(db: Session = Depends(get_db), user: Usuario = Depends(get_current_user)):
    hoy_inicio = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    ventas_hoy = (
        db.query(Venta)
        .filter(Venta.fecha_hora >= hoy_inicio, Venta.estado == "Completada")
        .all()
    )
    ingresos_hoy = sum((Decimal(v.total) for v in ventas_hoy), Decimal("0.00"))
    utilidad_hoy = Decimal("0.00")
    if is_admin(user):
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
