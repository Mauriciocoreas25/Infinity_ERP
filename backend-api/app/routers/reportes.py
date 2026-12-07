from datetime import date, datetime, time, timedelta
from decimal import Decimal
import io

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.financial import round2, round3
from app.core.security import get_current_user, require_admin
from app.models.models import (
    CambioPrecio,
    Compra,
    CuentaPorCobrar,
    CuentaPorPagar,
    Merma,
    MovimientoCaja,
    PedidoWeb,
    Producto,
    Usuario,
    Venta,
)

router = APIRouter(prefix="/api/v1/reportes", tags=["Dashboard Financiero y Libros de IVA"])

HEADER_FILL = PatternFill(start_color="0F3D7A", end_color="0F3D7A", fill_type="solid")
HEADER_FONT = Font(color="FFFFFF", bold=True)
TOTAL_FILL = PatternFill(start_color="EFECE5", end_color="EFECE5", fill_type="solid")
TOTAL_FONT = Font(bold=True)


def _rango_fechas(desde: date | None, hasta: date | None) -> tuple[datetime, datetime]:
    hoy = date.today()
    d = desde or hoy.replace(day=1)
    h = hasta or hoy
    return datetime.combine(d, time.min), datetime.combine(h, time.max)


def _style_header(ws, headers: list[str]) -> None:
    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center")


def _to_excel_response(wb: Workbook, filename: str) -> StreamingResponse:
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/dashboard-financiero")
def dashboard_financiero(
    desde: date | None = Query(default=None),
    hasta: date | None = Query(default=None),
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
):
    dt_desde, dt_hasta = _rango_fechas(desde, hasta)
    hoy = date.today()
    inicio_mes = datetime.combine(hoy.replace(day=1), time.min)

    # 1. Ventas del período seleccionado
    ventas_periodo = (
        db.query(Venta)
        .filter(
            Venta.fecha_hora >= dt_desde,
            Venta.fecha_hora <= dt_hasta,
            Venta.estado == "Completada",
            Venta.tipo_comprobante != "Remision",
        )
        .all()
    )

    ingresos_brutos = Decimal("0.00")
    ingresos_netos = Decimal("0.00")
    iva_debito = Decimal("0.00")
    costo_ventas = Decimal("0.00")
    ventas_pos_total = Decimal("0.00")
    ventas_web_total = Decimal("0.00")
    por_metodo: dict[str, Decimal] = {}
    top_map: dict[int, dict] = {}

    for v in ventas_periodo:
        signo = Decimal("-1") if v.tipo_comprobante == "NotaCredito" else Decimal("1")
        tot = Decimal(v.total) * signo
        ingresos_brutos += tot
        ingresos_netos += Decimal(v.subtotal) * signo
        iva_debito += Decimal(v.impuesto) * signo

        if v.origen == "WEB":
            ventas_web_total += tot
        else:
            ventas_pos_total += tot

        por_metodo[v.metodo_pago] = por_metodo.get(v.metodo_pago, Decimal("0.00")) + tot

        for d in v.detalles:
            c_linea = Decimal(d.cantidad_unidades_base) * Decimal(d.costo_unitario_base) * signo
            costo_ventas += c_linea
            if signo > 0 and d.producto:
                entry = top_map.setdefault(
                    d.id_producto,
                    {
                        "sku": d.producto.sku_interno,
                        "nombre": d.producto.nombre,
                        "unidades": Decimal("0.000"),
                        "total": Decimal("0.00"),
                    },
                )
                entry["unidades"] += Decimal(d.cantidad_unidades_base)
                entry["total"] += Decimal(d.subtotal)

    cant_ventas = len(ventas_periodo)
    ticket_promedio = round2(ingresos_brutos / cant_ventas) if cant_ventas > 0 else Decimal("0.00")

    # 2. Ventas del Mes Actual y Ventas Acumuladas Históricas
    ventas_mes_rows = (
        db.query(Venta)
        .filter(Venta.fecha_hora >= inicio_mes, Venta.estado == "Completada", Venta.tipo_comprobante != "Remision")
        .all()
    )
    ventas_mes = round2(
        sum(
            (Decimal(v.total) * (Decimal("-1") if v.tipo_comprobante == "NotaCredito" else Decimal("1")) for v in ventas_mes_rows),
            Decimal("0.00"),
        )
    )

    todas_ventas = (
        db.query(Venta)
        .filter(Venta.estado == "Completada", Venta.tipo_comprobante != "Remision")
        .all()
    )
    ventas_acumuladas = round2(
        sum(
            (Decimal(v.total) * (Decimal("-1") if v.tipo_comprobante == "NotaCredito" else Decimal("1")) for v in todas_ventas),
            Decimal("0.00"),
        )
    )

    # 3. Gastos de Caja, Mermas y Compras del período
    mermas_rows = db.query(Merma).filter(Merma.fecha_hora >= dt_desde, Merma.fecha_hora <= dt_hasta).all()
    total_mermas = round2(sum((Decimal(m.costo_total) for m in mermas_rows), Decimal("0.00")))

    gastos_rows = (
        db.query(MovimientoCaja)
        .filter(
            MovimientoCaja.fecha_hora >= dt_desde,
            MovimientoCaja.fecha_hora <= dt_hasta,
            MovimientoCaja.tipo.in_(["Gasto", "Egreso"]),
        )
        .all()
    )
    total_gastos_caja = round2(sum((Decimal(g.monto) for g in gastos_rows), Decimal("0.00")))

    compras_rows = (
        db.query(Compra)
        .filter(Compra.fecha_compra >= dt_desde, Compra.fecha_compra <= dt_hasta, Compra.estado == "Completada")
        .all()
    )
    total_compras = round2(sum((Decimal(c.total) for c in compras_rows), Decimal("0.00")))
    iva_credito = round2(sum((Decimal(c.iva) for c in compras_rows), Decimal("0.00")))

    # 4. Utilidad Bruta Real, Utilidad Neta Operativa y Margen %
    utilidad_bruta = round2(ingresos_brutos - costo_ventas - total_mermas)
    utilidad_neta = round2(utilidad_bruta - total_gastos_caja)
    margen_bruto_pct = round2((utilidad_bruta / ingresos_brutos) * Decimal("100")) if ingresos_brutos > 0 else Decimal("0.00")

    # 5. Saldos CxP, CxC y Alertas Operativas
    cxp_pendiente = round2(
        sum(
            (Decimal(c.saldo_pendiente) for c in db.query(CuentaPorPagar).filter(CuentaPorPagar.estado.in_(["Pendiente", "Parcial"])).all()),
            Decimal("0.00"),
        )
    )
    cxc_pendiente = round2(
        sum(
            (Decimal(c.saldo_pendiente) for c in db.query(CuentaPorCobrar).filter(CuentaPorCobrar.estado.in_(["Pendiente", "Parcial"])).all()),
            Decimal("0.00"),
        )
    )

    alertas_stock_bajo = (
        db.query(Producto)
        .filter(Producto.estado == True, (Producto.stock_actual - Producto.stock_reservado_web) <= Producto.stock_minimo)
        .count()
    )
    pedidos_web_pend = (
        db.query(PedidoWeb).filter(PedidoWeb.estado_pedido.notin_(["Entregado", "Cancelado"])).count()
    )
    cambios_precio_pend = db.query(CambioPrecio).filter(CambioPrecio.estado == "Pendiente").count()

    top_productos = sorted(top_map.values(), key=lambda x: x["total"], reverse=True)[:5]
    for tp in top_productos:
        tp["unidades"] = round3(tp["unidades"])
        tp["total"] = round2(tp["total"])

    return {
        "desde": dt_desde.date(),
        "hasta": dt_hasta.date(),
        "cantidad_ventas": cant_ventas,
        "ingresos_periodo": round2(ingresos_brutos),
        "ingresos_netos_periodo": round2(ingresos_netos),
        "iva_debito_periodo": round2(iva_debito),
        "iva_credito_periodo": iva_credito,
        "iva_por_pagar_estimado": round2(max(Decimal("0.00"), iva_debito - iva_credito)),
        "ventas_mes_actual": ventas_mes,
        "ventas_acumuladas": ventas_acumuladas,
        "costo_ventas_periodo": round2(costo_ventas),
        "total_mermas_periodo": total_mermas,
        "total_gastos_periodo": total_gastos_caja,
        "total_compras_periodo": total_compras,
        "utilidad_bruta_periodo": utilidad_bruta,
        "utilidad_neta_periodo": utilidad_neta,
        "margen_bruto_pct": margen_bruto_pct,
        "ticket_promedio": ticket_promedio,
        "ventas_pos_periodo": round2(ventas_pos_total),
        "ventas_web_periodo": round2(ventas_web_total),
        "cxp_pendiente": cxp_pendiente,
        "cxc_pendiente": cxc_pendiente,
        "alertas_stock_bajo": alertas_stock_bajo,
        "pedidos_web_pendientes": pedidos_web_pend,
        "cambios_precio_pendientes": cambios_precio_pend,
        "desglose_metodos": [
            {"metodo": k, "total": round2(val)} for k, val in sorted(por_metodo.items(), key=lambda x: x[1], reverse=True)
        ],
        "top_productos": top_productos,
    }


# =============================================================================
# LIBROS OFICIALES DE IVA (EL SALVADOR) Y REPORTES EXCEL (.xlsx)
# =============================================================================

@router.get("/iva/consumidor-final/excel")
def libro_iva_consumidor_final(
    desde: date | None = Query(default=None),
    hasta: date | None = Query(default=None),
    db: Session = Depends(get_db),
    _: Usuario = Depends(require_admin),
):
    dt_desde, dt_hasta = _rango_fechas(desde, hasta)
    wb = Workbook()
    ws = wb.active
    ws.title = "Libro Ventas Consumidor Final"

    _style_header(
        ws,
        [
            "Fecha",
            "Tipo Doc.",
            "N° Comprobante",
            "Cliente",
            "Ventas Exentas",
            "Ventas Gravadas Locales (Neto)",
            "IVA Débito Fiscal (13%)",
            "Venta Total",
        ],
    )

    ventas = (
        db.query(Venta)
        .filter(
            Venta.fecha_hora >= dt_desde,
            Venta.fecha_hora <= dt_hasta,
            Venta.estado == "Completada",
            Venta.tipo_comprobante.in_(["Ticket", "Factura", "NotaVenta", "Anticipo"]),
        )
        .order_by(Venta.fecha_hora.asc())
        .all()
    )

    tot_neto = Decimal("0.00")
    tot_iva = Decimal("0.00")
    tot_gen = Decimal("0.00")

    for v in ventas:
        tot_neto += Decimal(v.subtotal)
        tot_iva += Decimal(v.impuesto)
        tot_gen += Decimal(v.total)
        ws.append([
            v.fecha_hora.strftime("%d/%m/%Y"),
            v.tipo_comprobante,
            v.num_comprobante,
            v.cliente.nombre if v.cliente else "Consumidor Final",
            0.00,
            float(v.subtotal),
            float(v.impuesto),
            float(v.total),
        ])

    ws.append(["", "", "", "TOTALES DEL PERÍODO", 0.00, float(round2(tot_neto)), float(round2(tot_iva)), float(round2(tot_gen))])
    for col in range(1, 9):
        c = ws.cell(row=ws.max_row, column=col)
        c.fill = TOTAL_FILL
        c.font = TOTAL_FONT

    return _to_excel_response(wb, f"Libro_IVA_Consumidor_Final_{dt_desde.date()}_{dt_hasta.date()}.xlsx")


@router.get("/iva/contribuyentes/excel")
def libro_iva_contribuyentes(
    desde: date | None = Query(default=None),
    hasta: date | None = Query(default=None),
    db: Session = Depends(get_db),
    _: Usuario = Depends(require_admin),
):
    dt_desde, dt_hasta = _rango_fechas(desde, hasta)
    wb = Workbook()
    ws = wb.active
    ws.title = "Libro Ventas Contribuyentes"

    _style_header(
        ws,
        [
            "Fecha",
            "Tipo Doc.",
            "N° Correlativo",
            "Contribuyente",
            "NIT / DUI",
            "NRC",
            "Venta Gravada Neta",
            "IVA Débito Fiscal (13%)",
            "Total Documento",
        ],
    )

    ventas = (
        db.query(Venta)
        .filter(
            Venta.fecha_hora >= dt_desde,
            Venta.fecha_hora <= dt_hasta,
            Venta.estado == "Completada",
            Venta.tipo_comprobante.in_(["CCF", "NotaCredito", "NotaDebito"]),
        )
        .order_by(Venta.fecha_hora.asc())
        .all()
    )

    tot_neto = Decimal("0.00")
    tot_iva = Decimal("0.00")
    tot_gen = Decimal("0.00")

    for v in ventas:
        signo = Decimal("-1") if v.tipo_comprobante == "NotaCredito" else Decimal("1")
        neto = Decimal(v.subtotal) * signo
        iva = Decimal(v.impuesto) * signo
        tot = Decimal(v.total) * signo
        tot_neto += neto
        tot_iva += iva
        tot_gen += tot
        ws.append([
            v.fecha_hora.strftime("%d/%m/%Y"),
            v.tipo_comprobante,
            v.num_comprobante,
            v.cliente.nombre if v.cliente else "Contribuyente",
            v.cliente.documento if v.cliente else "",
            v.cliente.nrc if v.cliente else "",
            float(neto),
            float(iva),
            float(tot),
        ])

    ws.append(["", "", "", "", "", "TOTALES", float(round2(tot_neto)), float(round2(tot_iva)), float(round2(tot_gen))])
    for col in range(1, 10):
        c = ws.cell(row=ws.max_row, column=col)
        c.fill = TOTAL_FILL
        c.font = TOTAL_FONT

    return _to_excel_response(wb, f"Libro_IVA_Contribuyentes_{dt_desde.date()}_{dt_hasta.date()}.xlsx")


@router.get("/iva/compras/excel")
def libro_iva_compras(
    desde: date | None = Query(default=None),
    hasta: date | None = Query(default=None),
    db: Session = Depends(get_db),
    _: Usuario = Depends(require_admin),
):
    dt_desde, dt_hasta = _rango_fechas(desde, hasta)
    wb = Workbook()
    ws = wb.active
    ws.title = "Libro de Compras IVA"

    _style_header(
        ws,
        [
            "Fecha",
            "Tipo Doc.",
            "N° Factura / CCF",
            "Proveedor",
            "NIT",
            "NRC",
            "Condición",
            "Compra Gravada Neta",
            "IVA Crédito Fiscal (13%)",
            "Total Compra",
        ],
    )

    compras = (
        db.query(Compra)
        .filter(Compra.fecha_compra >= dt_desde, Compra.fecha_compra <= dt_hasta, Compra.estado == "Completada")
        .order_by(Compra.fecha_compra.asc())
        .all()
    )

    tot_neto = Decimal("0.00")
    tot_iva = Decimal("0.00")
    tot_gen = Decimal("0.00")

    for c in compras:
        tot_neto += Decimal(c.subtotal)
        tot_iva += Decimal(c.iva)
        tot_gen += Decimal(c.total)
        ws.append([
            c.fecha_compra.strftime("%d/%m/%Y"),
            c.tipo_documento,
            c.numero_factura,
            c.proveedor.nombre if c.proveedor else "",
            c.proveedor.nit if c.proveedor else "",
            c.proveedor.nrc if c.proveedor else "",
            c.condicion_pago,
            float(c.subtotal),
            float(c.iva),
            float(c.total),
        ])

    ws.append(["", "", "", "", "", "", "TOTALES", float(round2(tot_neto)), float(round2(tot_iva)), float(round2(tot_gen))])
    for col in range(1, 11):
        cell = ws.cell(row=ws.max_row, column=col)
        cell.fill = TOTAL_FILL
        cell.font = TOTAL_FONT

    return _to_excel_response(wb, f"Libro_IVA_Compras_{dt_desde.date()}_{dt_hasta.date()}.xlsx")


@router.get("/utilidades-mermas/excel")
def reporte_consolidado_utilidades_mermas(
    desde: date | None = Query(default=None),
    hasta: date | None = Query(default=None),
    db: Session = Depends(get_db),
    _: Usuario = Depends(require_admin),
):
    dt_desde, dt_hasta = _rango_fechas(desde, hasta)
    wb = Workbook()

    # Hoja 1: Ventas y Utilidad Bruta
    ws1 = wb.active
    ws1.title = "Ventas y Utilidades"
    _style_header(ws1, ["Fecha", "Comprobante", "Tipo", "Método Pago", "Total", "Costo Real", "Utilidad Bruta"])

    ventas = (
        db.query(Venta)
        .filter(Venta.fecha_hora >= dt_desde, Venta.fecha_hora <= dt_hasta, Venta.estado == "Completada")
        .order_by(Venta.fecha_hora.desc())
        .all()
    )
    for v in ventas:
        costo = round2(sum((Decimal(d.cantidad_unidades_base) * Decimal(d.costo_unitario_base) for d in v.detalles), Decimal("0.00")))
        ws1.append([
            v.fecha_hora.strftime("%d/%m/%Y %H:%M"),
            v.num_comprobante,
            v.tipo_comprobante,
            v.metodo_pago,
            float(v.total),
            float(costo),
            float(round2(Decimal(v.total) - costo)),
        ])

    # Hoja 2: Mermas y Gastos Operativos
    ws2 = wb.create_sheet("Mermas y Gastos")
    _style_header(ws2, ["Fecha", "Categoría", "Detalle / Producto", "Motivo", "Monto ($)"])

    for m in db.query(Merma).filter(Merma.fecha_hora >= dt_desde, Merma.fecha_hora <= dt_hasta).all():
        ws2.append([
            m.fecha_hora.strftime("%d/%m/%Y %H:%M"),
            f"Merma ({m.tipo})",
            m.producto.nombre if m.producto else "",
            m.motivo,
            float(m.costo_total),
        ])
    for g in db.query(MovimientoCaja).filter(
        MovimientoCaja.fecha_hora >= dt_desde,
        MovimientoCaja.fecha_hora <= dt_hasta,
        MovimientoCaja.tipo.in_(["Gasto", "Egreso"]),
    ).all():
        ws2.append([
            g.fecha_hora.strftime("%d/%m/%Y %H:%M"),
            f"Caja ({g.tipo})",
            "Movimiento de Caja",
            g.motivo,
            float(g.monto),
        ])

    return _to_excel_response(wb, f"Consolidado_Utilidades_Mermas_{dt_desde.date()}_{dt_hasta.date()}.xlsx")


@router.get("/ventas/excel")
def exportar_ventas_excel(db: Session = Depends(get_db), _: Usuario = Depends(require_admin)):
    wb = Workbook()
    ws = wb.active
    ws.title = "Ventas y Utilidad"
    _style_header(ws, ["Fecha", "Comprobante", "Origen", "Método Pago", "Estado", "Subtotal Neto", "IVA 13%", "Total", "Costo Real", "Utilidad Bruta"])

    for v in db.query(Venta).order_by(Venta.fecha_hora.desc()).limit(1000).all():
        costo_total = round2(sum((Decimal(d.cantidad_unidades_base) * Decimal(d.costo_unitario_base) for d in v.detalles), Decimal("0.00")))
        utilidad = round2(Decimal(v.total) - costo_total) if v.estado == "Completada" else Decimal("0.00")
        ws.append([
            v.fecha_hora.strftime("%Y-%m-%d %H:%M"),
            v.num_comprobante,
            v.origen,
            v.metodo_pago,
            v.estado,
            float(v.subtotal),
            float(v.impuesto),
            float(v.total),
            float(costo_total),
            float(utilidad),
        ])

    return _to_excel_response(wb, "Reporte_Ventas_La_Carmenza.xlsx")


@router.get("/inventario/excel")
def exportar_inventario_excel(db: Session = Depends(get_db), _: Usuario = Depends(require_admin)):
    wb = Workbook()
    ws = wb.active
    ws.title = "Inventario Valorizado"
    _style_header(ws, ["SKU", "Producto", "Categoría", "Unidad", "Stock Físico", "Reservado Web", "Disponible", "Mínimo", "Costo Unit.", "Precio Detalle", "Valor Costo"])

    for p in db.query(Producto).filter(Producto.estado == True).order_by(Producto.nombre).all():
        disp = round3(Decimal(p.stock_actual) - Decimal(p.stock_reservado_web))
        valor_costo = round2(Decimal(p.stock_actual) * Decimal(p.precio_compra))
        ws.append([
            p.sku_interno,
            p.nombre,
            p.categoria.nombre if p.categoria else "",
            p.unidad_base.abreviatura if p.unidad_base else "UND",
            float(p.stock_actual),
            float(p.stock_reservado_web),
            float(disp),
            float(p.stock_minimo),
            float(p.precio_compra),
            float(p.precio_detalle),
            float(valor_costo),
        ])

    return _to_excel_response(wb, "Inventario_Valorizado_La_Carmenza.xlsx")
