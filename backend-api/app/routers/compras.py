from datetime import date, datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.database import get_db, lock_query
from app.core.financial import desglosar_iva_incluido, round2, round3, round4
from app.core.security import get_client_ip, get_current_user, require_admin
from app.models.models import (
    CambioPrecio,
    Compra,
    ConfiguracionNegocio,
    CuentaPorPagar,
    DetalleCompra,
    KardexInventario,
    PagoProveedor,
    Producto,
    Proveedor,
    Usuario,
)
from app.schemas.schemas import (
    CambiarEstadoIn,
    CrearCompraRequest,
    PagoProveedorIn,
    ProveedorCreate,
    ResolverCambioPrecioIn,
)
from app.services.audit_service import registrar_auditoria

router = APIRouter(prefix="/api/v1", tags=["Compras, Proveedores, CxP y Cambios de Precio"])


@router.get("/proveedores")
def listar_proveedores(
    incluir_inactivos: bool = False,
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_current_user),
):
    q = db.query(Proveedor)
    if not incluir_inactivos:
        q = q.filter(Proveedor.estado == True)
    rows = q.order_by(Proveedor.estado.desc(), Proveedor.nombre).all()
    return [
        {
            "id_proveedor": p.id_proveedor,
            "nombre": p.nombre,
            "nit": p.nit,
            "nrc": p.nrc,
            "contacto_nombre": p.contacto_nombre,
            "telefono": p.telefono,
            "correo": p.correo,
            "direccion": p.direccion,
            "dias_credito": p.dias_credito,
            "estado": p.estado,
        }
        for p in rows
    ]


@router.post("/proveedores", status_code=201)
def crear_proveedor(
    payload: ProveedorCreate,
    request: Request,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_admin),
):
    prov = Proveedor(**payload.model_dump(), estado=True)
    db.add(prov)
    db.flush()
    registrar_auditoria(
        db, admin, "CREAR_PROVEEDOR", "Proveedor", prov.id_proveedor, {"nombre": prov.nombre}, ip_origen=get_client_ip(request)
    )
    db.commit()
    db.refresh(prov)
    return {"id_proveedor": prov.id_proveedor, "nombre": prov.nombre}


@router.put("/proveedores/{id_proveedor}")
def actualizar_proveedor(
    id_proveedor: int,
    payload: ProveedorCreate,
    request: Request,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_admin),
):
    prov = lock_query(db.query(Proveedor).filter(Proveedor.id_proveedor == id_proveedor), db).first()
    if not prov:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado.")
    for field, val in payload.model_dump().items():
        setattr(prov, field, val.strip() if isinstance(val, str) else val)
    registrar_auditoria(
        db, admin, "ACTUALIZAR_PROVEEDOR", "Proveedor", prov.id_proveedor, {"nombre": prov.nombre}, ip_origen=get_client_ip(request)
    )
    db.commit()
    db.refresh(prov)
    return {"id_proveedor": prov.id_proveedor, "nombre": prov.nombre}


@router.patch("/proveedores/{id_proveedor}/estado")
def cambiar_estado_proveedor(
    id_proveedor: int,
    payload: CambiarEstadoIn,
    request: Request,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_admin),
):
    prov = lock_query(db.query(Proveedor).filter(Proveedor.id_proveedor == id_proveedor), db).first()
    if not prov:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado.")
    prov.estado = payload.estado
    registrar_auditoria(
        db,
        admin,
        "REACTIVAR_PROVEEDOR" if payload.estado else "DESACTIVAR_PROVEEDOR",
        "Proveedor",
        prov.id_proveedor,
        {"nombre": prov.nombre, "estado": payload.estado},
        ip_origen=get_client_ip(request),
    )
    db.commit()
    return {"id_proveedor": prov.id_proveedor, "estado": prov.estado}


@router.post("/compras", status_code=201)
def registrar_compra(
    payload: CrearCompraRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_admin),
):
    prov = db.query(Proveedor).filter(Proveedor.id_proveedor == payload.id_proveedor, Proveedor.estado == True).first()
    if not prov:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado.")

    cfg = db.query(ConfiguracionNegocio).filter(ConfiguracionNegocio.id_configuracion == 1).first()
    margen_default = Decimal(cfg.margen_ganancia_default) if cfg else Decimal("30.00")

    prod_ids = sorted({it.id_producto for it in payload.items})
    prods = (
        lock_query(
            db.query(Producto)
            .filter(Producto.id_producto.in_(prod_ids), Producto.estado == True)
            .order_by(Producto.id_producto.asc()),
            db,
        )
        .all()
    )
    pmap = {p.id_producto: p for p in prods}

    total_compra = Decimal("0.00")
    lineas_prep = []
    for item in payload.items:
        prod = pmap.get(item.id_producto)
        if not prod:
            raise HTTPException(status_code=404, detail=f"Producto ID {item.id_producto} no encontrado.")

        if item.presentacion == "Empaque" and prod.cantidad_por_empaque and Decimal(prod.cantidad_por_empaque) > 0:
            factor = Decimal(prod.cantidad_por_empaque)
            cant_base = round3(Decimal(item.cantidad_ingresada) * factor)
            costo_base = round4(Decimal(item.costo_unitario) / factor)
        else:
            cant_base = round3(item.cantidad_ingresada)
            costo_base = round4(item.costo_unitario)

        sub = round2(Decimal(item.cantidad_ingresada) * Decimal(item.costo_unitario))
        total_compra += sub
        lineas_prep.append((prod, item, cant_base, costo_base, sub))

    subtotal_neto, iva = desglosar_iva_incluido(total_compra)
    compra = Compra(
        id_proveedor=prov.id_proveedor,
        id_usuario=admin.id_usuario,
        numero_factura=payload.numero_factura.strip(),
        tipo_documento=payload.tipo_documento,
        condicion_pago=payload.condicion_pago,
        subtotal=subtotal_neto,
        iva=iva,
        total=round2(total_compra),
        estado="Completada",
        observaciones=payload.observaciones,
    )
    db.add(compra)
    db.flush()

    alertas_precio = 0
    for prod, item, cant_base, costo_base, sub in lineas_prep:
        saldo_ant = Decimal(prod.stock_actual)
        saldo_nuevo = round3(saldo_ant + cant_base)
        costo_ant = Decimal(prod.precio_compra)

        db.add(
            DetalleCompra(
                id_compra=compra.id_compra,
                id_producto=prod.id_producto,
                presentacion=item.presentacion,
                cantidad_ingresada=round3(item.cantidad_ingresada),
                cantidad_unidades_base=cant_base,
                costo_unitario_base=costo_base,
                subtotal=sub,
            )
        )
        prod.stock_actual = saldo_nuevo
        prod.precio_compra = costo_base

        db.add(
            KardexInventario(
                id_producto=prod.id_producto,
                id_usuario=admin.id_usuario,
                tipo_movimiento="COMPRA",
                referencia_documento=compra.numero_factura,
                cantidad_movimiento=cant_base,
                costo_unitario=costo_base,
                saldo_anterior=saldo_ant,
                saldo_resultante=saldo_nuevo,
                observacion=f"Compra a {prov.nombre}",
            )
        )

        if abs(costo_base - costo_ant) >= Decimal("0.0001"):
            # Preserva exactamente el margen actual del producto (precio_detalle / costo_anterior).
            # Solo usa margen_default si el producto no tenía costo previo (> 0).
            precio_det_ant = Decimal(prod.precio_detalle)
            if costo_ant > Decimal("0.0000") and precio_det_ant > Decimal("0.0000"):
                factor_margen = precio_det_ant / costo_ant
                sugerido = round2(costo_base * factor_margen)
                margen_pct = round2((factor_margen - Decimal("1")) * Decimal("100"))
                motivo_cp = (
                    f"Variación de costo en factura #{compra.numero_factura} "
                    f"(mantiene margen actual del artículo: {margen_pct}%)"
                )
            else:
                sugerido = round2(costo_base * (Decimal("1") + (margen_default / Decimal("100"))))
                motivo_cp = (
                    f"Nuevo costo en factura #{compra.numero_factura} "
                    f"(margen base configurado: {margen_default}%)"
                )

            db.add(
                CambioPrecio(
                    id_producto=prod.id_producto,
                    id_compra=compra.id_compra,
                    id_usuario_solicita=admin.id_usuario,
                    costo_anterior=costo_ant,
                    costo_nuevo=costo_base,
                    precio_detalle_anterior=prod.precio_detalle,
                    precio_detalle_sugerido=sugerido,
                    precio_caja_anterior=prod.precio_caja,
                    estado="Pendiente",
                    motivo=motivo_cp,
                )
            )
            alertas_precio += 1

    if payload.condicion_pago == "Credito":
        hoy = date.today()
        venc = hoy + timedelta(days=prov.dias_credito or 30)
        db.add(
            CuentaPorPagar(
                id_compra=compra.id_compra,
                id_proveedor=prov.id_proveedor,
                monto_total=compra.total,
                monto_pagado=Decimal("0.00"),
                saldo_pendiente=compra.total,
                fecha_emision=hoy,
                fecha_vencimiento=venc,
                estado="Pendiente",
            )
        )

    registrar_auditoria(
        db,
        admin,
        "REGISTRAR_COMPRA",
        "Compra",
        compra.id_compra,
        {"factura": compra.numero_factura, "total": str(compra.total), "condicion": compra.condicion_pago},
        ip_origen=get_client_ip(request),
    )
    db.commit()
    return {
        "id_compra": compra.id_compra,
        "total": compra.total,
        "condicion_pago": compra.condicion_pago,
        "alertas_cambio_precio": alertas_precio,
    }


@router.get("/cxp")
def listar_cxp(db: Session = Depends(get_db), _: Usuario = Depends(require_admin)):
    rows = db.query(CuentaPorPagar).order_by(CuentaPorPagar.fecha_vencimiento.asc()).all()
    return [
        {
            "id_cxp": c.id_cxp,
            "id_compra": c.id_compra,
            "numero_factura": c.compra.numero_factura if c.compra else "",
            "proveedor": c.proveedor.nombre if c.proveedor else "",
            "monto_total": c.monto_total,
            "monto_pagado": c.monto_pagado,
            "saldo_pendiente": c.saldo_pendiente,
            "fecha_vencimiento": c.fecha_vencimiento,
            "estado": c.estado,
        }
        for c in rows
    ]


@router.post("/cxp/{id_cxp}/pagos", status_code=201)
def registrar_pago_proveedor(
    id_cxp: int,
    payload: PagoProveedorIn,
    request: Request,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_admin),
):
    cxp = lock_query(db.query(CuentaPorPagar).filter(CuentaPorPagar.id_cxp == id_cxp), db).first()
    if not cxp:
        raise HTTPException(status_code=404, detail="Cuenta por pagar no encontrada.")
    if cxp.estado == "Pagada":
        raise HTTPException(status_code=400, detail="Esta cuenta ya está liquidada.")

    monto = round2(payload.monto)
    if monto > Decimal(cxp.saldo_pendiente):
        raise HTTPException(status_code=400, detail="El monto excede el saldo pendiente.")

    db.add(
        PagoProveedor(
            id_cxp=cxp.id_cxp,
            id_usuario=admin.id_usuario,
            monto=monto,
            metodo_pago=payload.metodo_pago,
            referencia=payload.referencia,
            notas=payload.notas,
        )
    )
    cxp.monto_pagado = round2(Decimal(cxp.monto_pagado) + monto)
    cxp.saldo_pendiente = round2(Decimal(cxp.monto_total) - Decimal(cxp.monto_pagado))
    cxp.estado = "Pagada" if cxp.saldo_pendiente == 0 else "Parcial"
    registrar_auditoria(
        db,
        admin,
        "PAGO_PROVEEDOR",
        "CuentaPorPagar",
        cxp.id_cxp,
        {"monto": str(monto), "saldo_pendiente": str(cxp.saldo_pendiente)},
        ip_origen=get_client_ip(request),
    )
    db.commit()
    return {"id_cxp": cxp.id_cxp, "saldo_pendiente": cxp.saldo_pendiente, "estado": cxp.estado}


@router.get("/cambios-precio")
def listar_cambios_precio(estado: str = "Pendiente", db: Session = Depends(get_db), _: Usuario = Depends(require_admin)):
    rows = (
        db.query(CambioPrecio)
        .filter(CambioPrecio.estado == estado)
        .order_by(CambioPrecio.fecha_solicitud.desc())
        .all()
    )
    return [
        {
            "id_cambio_precio": cp.id_cambio_precio,
            "id_producto": cp.id_producto,
            "sku": cp.producto.sku_interno if cp.producto else "",
            "producto": cp.producto.nombre if cp.producto else "",
            "costo_anterior": cp.costo_anterior,
            "costo_nuevo": cp.costo_nuevo,
            "precio_detalle_anterior": cp.precio_detalle_anterior,
            "precio_detalle_sugerido": cp.precio_detalle_sugerido,
            "precio_caja_anterior": cp.precio_caja_anterior,
            "estado": cp.estado,
            "motivo": cp.motivo,
            "fecha_solicitud": cp.fecha_solicitud,
        }
        for cp in rows
    ]


@router.post("/cambios-precio/{id_cambio}/resolver")
def resolver_cambio_precio(
    id_cambio: int,
    payload: ResolverCambioPrecioIn,
    request: Request,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_admin),
):
    cp = lock_query(db.query(CambioPrecio).filter(CambioPrecio.id_cambio_precio == id_cambio), db).first()
    if not cp:
        raise HTTPException(status_code=404, detail="Solicitud de cambio de precio no encontrada.")
    if cp.estado != "Pendiente":
        raise HTTPException(status_code=400, detail="La solicitud ya fue resuelta.")

    cp.id_usuario_autoriza = admin.id_usuario
    cp.fecha_resolucion = datetime.now()

    if payload.aprobar:
        prod = lock_query(db.query(Producto).filter(Producto.id_producto == cp.id_producto), db).first()
        nuevo_detalle = round4(payload.precio_detalle_aprobado or cp.precio_detalle_sugerido)
        cp.precio_detalle_aprobado = nuevo_detalle
        if prod:
            prod.precio_detalle = nuevo_detalle
            if payload.precio_caja_aprobado is not None:
                cp.precio_caja_aprobado = round4(payload.precio_caja_aprobado)
                prod.precio_caja = cp.precio_caja_aprobado
        cp.estado = "Aprobado"
    else:
        cp.estado = "Rechazado"

    if payload.motivo:
        cp.motivo = payload.motivo

    registrar_auditoria(
        db,
        admin,
        "RESOLVER_CAMBIO_PRECIO",
        "CambioPrecio",
        cp.id_cambio_precio,
        {"estado": cp.estado, "precio_aprobado": str(cp.precio_detalle_aprobado)},
        ip_origen=get_client_ip(request),
    )
    db.commit()
    return {"id_cambio_precio": cp.id_cambio_precio, "estado": cp.estado}
