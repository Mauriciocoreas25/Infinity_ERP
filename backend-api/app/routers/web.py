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
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.catalogos_mh import (
    ACTIVIDADES_ECONOMICAS_MH,
    DEPARTAMENTOS_MH,
    MUNICIPIOS_MH,
    TIPOS_DOCUMENTO_MH,
    get_desc_actividad,
    is_valid_depto_muni,
)
from app.core.config import settings
from app.core.database import get_db, lock_query
from app.core.financial import desglosar_iva_incluido, round2, round3, round4
from app.core.security import (
    create_access_token,
    enforce_rate_limit,
    get_client_ip,
    get_current_cliente,
    get_current_user,
    hash_password,
    is_admin,
    validate_password_strength,
    verify_password_constant_time,
)
from app.models.models import (
    Cliente,
    ConfiguracionNegocio,
    DetallePedidoWeb,
    DetalleVenta,
    EnlacePagoWompi,
    KardexInventario,
    PedidoWeb,
    PedidoWebHistorial,
    Producto,
    Usuario,
    Venta,
)
from app.routers.productos import map_producto_web
from app.schemas.schemas import (
    ActualizarEstadoPedidoWebIn,
    ClienteLoginWebIn,
    ClientePerfilUpdateIn,
    ClienteRegistroWebIn,
    CrearPedidoWebRequest,
    ProductoWebOut,
    WompiWebhookIn,
)
from app.services.audit_service import registrar_auditoria
from app.services.dte_service import preparar_dte_venta, transmitir_dte_si_habilitado
from app.services.wompi_service import (
    construir_url_whatsapp,
    crear_enlace_pago_wompi,
    wompi_esta_configurado,
)

router = APIRouter(prefix="/api/v1", tags=["E-Commerce, Cuentas de Cliente y Pedidos Web"])

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _only_digits(val: str | None) -> str:
    return re.sub(r"\D+", "", val or "")


def _mask_name(full_name: str) -> str:
    parts = [p for p in (full_name or "").strip().split() if p]
    if not parts:
        return "Cliente"
    masked = []
    for p in parts[:3]:
        masked.append(p[0].upper() + "***" if len(p) > 1 else p[0].upper() + "*")
    return " ".join(masked)


def _map_cliente_perfil(c: Cliente) -> dict:
    return {
        "id_cliente": c.id_cliente,
        "nombre": c.nombre,
        "nombre_comercial": c.nombre_comercial,
        "correo": c.correo,
        "telefono": c.telefono,
        "es_contribuyente": c.es_contribuyente,
        "tipo_documento_mh": c.tipo_documento_mh,
        "documento": c.documento,
        "nrc": c.nrc,
        "cod_actividad": c.cod_actividad,
        "desc_actividad": c.desc_actividad or c.giro,
        "cod_departamento": c.cod_departamento,
        "cod_municipio": c.cod_municipio,
        "direccion": c.direccion,
        "fecha_registro_web": c.fecha_registro_web,
    }


def _validar_datos_fiscales_mh(
    es_contribuyente: bool,
    tipo_doc_mh: str | None,
    documento: str | None,
    nrc: str | None,
    cod_actividad: str | None,
    cod_depto: str | None,
    cod_muni: str | None,
    direccion: str | None,
) -> None:
    if cod_depto or cod_muni:
        if not is_valid_depto_muni(cod_depto, cod_muni):
            raise HTTPException(
                status_code=400,
                detail="Departamento o municipio inválido según catálogo oficial de El Salvador (CAT-012/CAT-013).",
            )

    doc_digits = _only_digits(documento)
    if doc_digits and tipo_doc_mh == "13" and len(doc_digits) != 9:
        raise HTTPException(status_code=400, detail="El DUI debe contener exactamente 9 dígitos.")
    if doc_digits and tipo_doc_mh == "36" and len(doc_digits) not in (9, 14):
        raise HTTPException(status_code=400, detail="El NIT debe contener 9 o 14 dígitos.")

    if es_contribuyente:
        if not doc_digits or len(doc_digits) not in (9, 14):
            raise HTTPException(status_code=400, detail="Para Crédito Fiscal (CCF) debes ingresar un NIT o DUI homologado válido.")
        if not _only_digits(nrc):
            raise HTTPException(status_code=400, detail="Para Crédito Fiscal (CCF) el número de NRC es obligatorio.")
        if not (cod_actividad or "").strip():
            raise HTTPException(status_code=400, detail="Para Crédito Fiscal (CCF) debes seleccionar tu actividad económica (CAT-019).")
        if not is_valid_depto_muni(cod_depto, cod_muni) or not (direccion or "").strip():
            raise HTTPException(status_code=400, detail="Para Crédito Fiscal (CCF) debes completar departamento, municipio y dirección fiscal.")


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


# =============================================================================
# CATÁLOGOS OFICIALES HACIENDA SV & CONFIGURACIÓN PÚBLICA
# =============================================================================
@router.get("/web/catalogos-mh")
def catalogos_hacienda():
    return {
        "departamentos": DEPARTAMENTOS_MH,
        "municipios": MUNICIPIOS_MH,
        "tipos_documento": TIPOS_DOCUMENTO_MH,
        "actividades_economicas": ACTIVIDADES_ECONOMICAS_MH,
    }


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


# =============================================================================
# AUTENTICACIÓN Y MI CUENTA DE CLIENTES E-COMMERCE (SCOPE='cliente')
# =============================================================================
@router.post("/web/auth/registro", status_code=201)
def registrar_cliente_web(
    payload: ClienteRegistroWebIn,
    request: Request,
    db: Session = Depends(get_db),
):
    enforce_rate_limit(request, bucket="web_client_register", max_requests=6, window_seconds=60)

    correo = payload.correo.strip().lower()
    if not EMAIL_REGEX.match(correo):
        raise HTTPException(status_code=400, detail="Ingresa un correo electrónico válido.")
    if len(_only_digits(payload.telefono)) < 7:
        raise HTTPException(status_code=400, detail="Ingresa un número de teléfono válido (al menos 7 dígitos).")

    validate_password_strength(payload.clave)

    if db.query(Cliente).filter(Cliente.correo == correo).first():
        raise HTTPException(status_code=409, detail="Ya existe una cuenta registrada con este correo electrónico.")

    tipo_doc_mh = payload.tipo_documento_mh or ("36" if payload.es_contribuyente else "13")
    _validar_datos_fiscales_mh(
        es_contribuyente=payload.es_contribuyente,
        tipo_doc_mh=tipo_doc_mh,
        documento=payload.documento,
        nrc=payload.nrc,
        cod_actividad=payload.cod_actividad,
        cod_depto=payload.cod_departamento,
        cod_muni=payload.cod_municipio,
        direccion=payload.direccion,
    )

    desc_act = get_desc_actividad(payload.cod_actividad, payload.desc_actividad)
    tipo_legacy = "NIT" if tipo_doc_mh == "36" else ("DUI" if tipo_doc_mh == "13" else "ConsumidorFinal")

    cli = Cliente(
        nombre=payload.nombre.strip(),
        nombre_comercial=payload.nombre_comercial.strip() if payload.nombre_comercial else None,
        tipo_documento=tipo_legacy,
        tipo_documento_mh=tipo_doc_mh if payload.documento else None,
        documento=payload.documento.strip() if payload.documento else None,
        nrc=payload.nrc.strip() if payload.nrc else None,
        giro=desc_act,
        cod_actividad=payload.cod_actividad.strip() if payload.cod_actividad else None,
        desc_actividad=desc_act,
        cod_departamento=payload.cod_departamento,
        cod_municipio=payload.cod_municipio,
        es_contribuyente=payload.es_contribuyente,
        telefono=payload.telefono.strip(),
        correo=correo,
        direccion=payload.direccion.strip() if payload.direccion else None,
        clave_hash=hash_password(payload.clave),
        token_version=1,
        fecha_registro_web=datetime.now(),
        permite_credito=False,
        limite_credito=Decimal("0.00"),
        estado=True,
    )
    db.add(cli)
    db.flush()
    registrar_auditoria(
        db,
        None,
        "REGISTRO_CLIENTE_WEB",
        "Cliente",
        cli.id_cliente,
        {"correo": cli.correo, "es_contribuyente": cli.es_contribuyente},
        ip_origen=get_client_ip(request),
    )
    db.commit()
    db.refresh(cli)

    token = create_access_token(
        {"sub": str(cli.id_cliente), "tv": int(cli.token_version), "scope": "cliente"}
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "cliente": _map_cliente_perfil(cli),
    }


@router.post("/web/auth/login")
def login_cliente_web(
    payload: ClienteLoginWebIn,
    request: Request,
    db: Session = Depends(get_db),
):
    enforce_rate_limit(request, bucket="web_client_login", max_requests=12, window_seconds=60)

    correo = payload.correo.strip().lower()
    cli = db.query(Cliente).filter(Cliente.correo == correo, Cliente.clave_hash.isnot(None)).first()
    clave_ok = verify_password_constant_time(payload.clave, cli.clave_hash if cli else None)
    if not cli or not cli.estado or not clave_ok:
        raise HTTPException(status_code=401, detail="Correo o contraseña incorrectos.")

    token = create_access_token(
        {"sub": str(cli.id_cliente), "tv": int(cli.token_version), "scope": "cliente"}
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "cliente": _map_cliente_perfil(cli),
    }


@router.post("/web/auth/logout")
def logout_cliente_web(
    db: Session = Depends(get_db),
    cliente: Cliente = Depends(get_current_cliente),
):
    cliente.token_version = int(cliente.token_version) + 1
    db.commit()
    return {"message": "Sesión de cliente cerrada correctamente."}


@router.get("/web/mi-cuenta/perfil")
def obtener_perfil_cliente(cliente: Cliente = Depends(get_current_cliente)):
    return _map_cliente_perfil(cliente)


@router.put("/web/mi-cuenta/perfil")
def actualizar_perfil_cliente(
    payload: ClientePerfilUpdateIn,
    db: Session = Depends(get_db),
    cliente: Cliente = Depends(get_current_cliente),
):
    es_contrib = payload.es_contribuyente if payload.es_contribuyente is not None else cliente.es_contribuyente
    tipo_doc = payload.tipo_documento_mh if payload.tipo_documento_mh is not None else cliente.tipo_documento_mh
    documento = payload.documento.strip() if payload.documento is not None else cliente.documento
    nrc = payload.nrc.strip() if payload.nrc is not None else cliente.nrc
    cod_act = payload.cod_actividad.strip() if payload.cod_actividad is not None else cliente.cod_actividad
    cod_depto = payload.cod_departamento if payload.cod_departamento is not None else cliente.cod_departamento
    cod_muni = payload.cod_municipio if payload.cod_municipio is not None else cliente.cod_municipio
    direccion = payload.direccion.strip() if payload.direccion is not None else cliente.direccion

    _validar_datos_fiscales_mh(
        es_contribuyente=es_contrib,
        tipo_doc_mh=tipo_doc,
        documento=documento,
        nrc=nrc,
        cod_actividad=cod_act,
        cod_depto=cod_depto,
        cod_muni=cod_muni,
        direccion=direccion,
    )

    if payload.nombre is not None:
        cliente.nombre = payload.nombre.strip()
    if payload.nombre_comercial is not None:
        cliente.nombre_comercial = payload.nombre_comercial.strip() or None
    if payload.telefono is not None:
        if len(_only_digits(payload.telefono)) < 7:
            raise HTTPException(status_code=400, detail="Teléfono inválido.")
        cliente.telefono = payload.telefono.strip()

    cliente.es_contribuyente = es_contrib
    cliente.tipo_documento_mh = tipo_doc if documento else None
    cliente.tipo_documento = "NIT" if tipo_doc == "36" else ("DUI" if tipo_doc == "13" else "ConsumidorFinal")
    cliente.documento = documento or None
    cliente.nrc = nrc or None
    cliente.cod_actividad = cod_act or None
    desc_act = get_desc_actividad(cod_act, payload.desc_actividad if payload.desc_actividad is not None else cliente.desc_actividad)
    cliente.desc_actividad = desc_act
    cliente.giro = desc_act
    cliente.cod_departamento = cod_depto
    cliente.cod_municipio = cod_muni
    cliente.direccion = direccion or None

    if payload.nueva_clave:
        if not payload.clave_actual or not verify_password_constant_time(payload.clave_actual, cliente.clave_hash):
            raise HTTPException(status_code=400, detail="La contraseña actual es incorrecta.")
        validate_password_strength(payload.nueva_clave)
        cliente.clave_hash = hash_password(payload.nueva_clave)
        cliente.token_version = int(cliente.token_version) + 1

    db.commit()
    db.refresh(cliente)
    return {"message": "Perfil actualizado correctamente.", "cliente": _map_cliente_perfil(cliente)}


@router.get("/web/mi-cuenta/pedidos")
def listar_mis_pedidos_web(
    db: Session = Depends(get_db),
    cliente: Cliente = Depends(get_current_cliente),
):
    """Anti-IDOR estricto: devuelve únicamente los pedidos pertenecientes al cliente autenticado."""
    rows = (
        db.query(PedidoWeb)
        .filter(PedidoWeb.id_cliente == cliente.id_cliente)
        .order_by(PedidoWeb.fecha_creacion.desc())
        .limit(100)
        .all()
    )
    venta_ids = [p.id_venta for p in rows if p.id_venta]
    ventas_map = (
        {v.id_venta: v for v in db.query(Venta).filter(Venta.id_venta.in_(venta_ids)).all()}
        if venta_ids
        else {}
    )
    resultado = []
    for p in rows:
        v = ventas_map.get(p.id_venta) if p.id_venta else None
        resultado.append(
            {
                "id_pedido_web": p.id_pedido_web,
                "codigo_pedido": p.codigo_pedido,
                "tipo_comprobante": p.tipo_comprobante,
                "tipo_entrega": p.tipo_entrega,
                "direccion_entrega": p.direccion_entrega,
                "metodo_pago": p.metodo_pago,
                "estado_pago": p.estado_pago,
                "estado_pedido": p.estado_pedido,
                "url_pago_wompi": p.url_pago_wompi,
                "dte_estado": v.dte_estado if v else None,
                "dte_numero_control": v.dte_numero_control if v else None,
                "dte_sello_recibido": v.dte_sello_recibido if v else None,
                "dte_pdf_url": v.dte_pdf_url if v else None,
                "dte_json_url": v.dte_json_url if v else None,
                "subtotal": p.subtotal,
                "costo_envio": p.costo_envio,
                "total": p.total,
                "fecha_creacion": p.fecha_creacion,
                "items": [
                    {
                        "producto": d.producto.nombre if d.producto else "",
                        "presentacion": d.presentacion,
                        "cantidad": d.cantidad,
                        "subtotal": d.subtotal,
                    }
                    for d in p.detalles
                ],
            }
        )
    return resultado


# =============================================================================
# CATÁLOGO PÚBLICO Y PEDIDOS WEB AUTENTICADOS
# =============================================================================
@router.get("/web/catalogo", response_model=list[ProductoWebOut])
def catalogo_web(
    q: str | None = Query(default=None, max_length=120),
    id_categoria: int | None = None,
    id_marca: int | None = None,
    destacados: bool = False,
    db: Session = Depends(get_db),
):
    query = (
        db.query(Producto)
        .options(
            joinedload(Producto.categoria),
            joinedload(Producto.marca),
            joinedload(Producto.unidad_base),
            joinedload(Producto.unidad_empaque),
        )
        .filter(Producto.estado == True, Producto.visible_web == True)
    )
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
        .options(
            joinedload(Producto.categoria),
            joinedload(Producto.marca),
            joinedload(Producto.unidad_base),
            joinedload(Producto.unidad_empaque),
        )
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
    cliente: Cliente = Depends(get_current_cliente),
):
    """
    Opción 1 (Máxima seguridad): Exige cuenta de cliente autenticada para evitar pedidos falsos
    y vincular el expediente fiscal DTE (Factura 01 o CCF 03) desde el momento de la compra.
    """
    enforce_rate_limit(request, bucket=f"web_create_order_{cliente.id_cliente}", max_requests=8, window_seconds=60)

    nombre_final = (payload.cliente_nombre or cliente.nombre).strip()
    telefono_final = (payload.cliente_telefono or cliente.telefono or "").strip()
    correo_final = (payload.cliente_correo or cliente.correo or "").strip().lower() or None
    direccion_final = (payload.direccion_entrega or cliente.direccion or "").strip() or None

    if len(_only_digits(telefono_final)) < 7:
        raise HTTPException(status_code=400, detail="Actualiza tu teléfono (mínimo 7 dígitos) para confirmar el pedido.")

    if payload.tipo_entrega == "EnvioDomicilio" and not direccion_final:
        raise HTTPException(status_code=400, detail="Para envío a domicilio debes indicar la dirección exacta.")

    if payload.tipo_comprobante == "CCF":
        if not cliente.es_contribuyente or not cliente.nrc or not cliente.documento or not cliente.cod_actividad:
            raise HTTPException(
                status_code=400,
                detail="Para solicitar Crédito Fiscal (CCF) completa tus datos de contribuyente (NIT, NRC y actividad económica) en Mi Cuenta.",
            )

    _liberar_reservas_vencidas(db)

    cfg = db.query(ConfiguracionNegocio).filter(ConfiguracionNegocio.id_configuracion == 1).first()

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

    hoy_str = datetime.now().strftime("%Y%m%d")
    codigo = f"WEB-{hoy_str}-{secrets.token_hex(4).upper()}"
    expira_en = datetime.now() + timedelta(hours=settings.WEB_ORDER_RESERVATION_HOURS)

    pedido = PedidoWeb(
        codigo_pedido=codigo,
        id_cliente=cliente.id_cliente,
        cliente_nombre=nombre_final,
        cliente_telefono=telefono_final,
        cliente_correo=correo_final,
        tipo_entrega=payload.tipo_entrega,
        tipo_comprobante=payload.tipo_comprobante,
        direccion_entrega=direccion_final,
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
    db.add(
        PedidoWebHistorial(
            id_pedido_web=pedido.id_pedido_web,
            estado_anterior=None,
            estado_nuevo="Nuevo",
            id_usuario=None,
            usuario_nombre=f"Cliente Web ({cliente.nombre[:60]})",
            rol_usuario="ClienteWeb",
            responsable_operativo=None,
            observacion=f"Pedido creado desde Tienda en Línea ({payload.tipo_entrega} / {payload.metodo_pago})",
        )
    )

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

    url_pago_wompi: str | None = None
    url_qr_wompi: str | None = None
    wompi_pendiente_config = False

    if payload.metodo_pago == "Wompi":
        if wompi_esta_configurado():
            redirect_url = f"{settings.ECOMMERCE_PUBLIC_URL.rstrip('/')}/cuenta.html#pedidos"
            wompi_res = crear_enlace_pago_wompi(
                referencia_comercio=pedido.codigo_pedido,
                monto=total,
                nombre_producto=f"Pedido {pedido.codigo_pedido} - Ferretería La Carmenza",
                url_redirect=redirect_url,
            )
            url_pago_wompi = wompi_res["url_enlace"]
            url_qr_wompi = wompi_res["url_qr"]
            pedido.url_pago_wompi = url_pago_wompi
            db.add(
                EnlacePagoWompi(
                    referencia_comercio=pedido.codigo_pedido,
                    origen="WEB",
                    id_pedido_web=pedido.id_pedido_web,
                    id_cliente=cliente.id_cliente,
                    monto=total,
                    descripcion=f"Pedido Web {pedido.codigo_pedido}",
                    telefono_cliente=telefono_final,
                    wompi_id_enlace=wompi_res["wompi_id_enlace"],
                    url_enlace=url_pago_wompi,
                    url_qr=url_qr_wompi,
                    url_whatsapp=construir_url_whatsapp(telefono_final, total, pedido.codigo_pedido, url_pago_wompi),
                    estado="Pendiente",
                    esta_productivo=wompi_res["esta_productivo"],
                )
            )
        else:
            wompi_pendiente_config = True

    db.commit()
    db.refresh(pedido)
    return {
        "id_pedido_web": pedido.id_pedido_web,
        "codigo_pedido": pedido.codigo_pedido,
        "tipo_comprobante": pedido.tipo_comprobante,
        "subtotal": pedido.subtotal,
        "costo_envio": pedido.costo_envio,
        "total": pedido.total,
        "estado_pedido": pedido.estado_pedido,
        "estado_pago": pedido.estado_pago,
        "url_pago_wompi": url_pago_wompi,
        "url_qr_wompi": url_qr_wompi,
        "wompi_pendiente_config": wompi_pendiente_config,
        "reserva_expira_en": pedido.reserva_expira_en,
    }


@router.get("/web/pedidos/seguimiento/{codigo_pedido}")
def seguimiento_pedido_web(
    codigo_pedido: str,
    request: Request,
    telefono_ult4: str = Query(..., min_length=4, max_length=4, pattern=r"^\d{4}$"),
    db: Session = Depends(get_db),
):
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
        "tipo_comprobante": pedido.tipo_comprobante,
        "tipo_entrega": pedido.tipo_entrega,
        "metodo_pago": pedido.metodo_pago,
        "estado_pago": pedido.estado_pago,
        "estado_pedido": pedido.estado_pedido,
        "subtotal": pedido.subtotal,
        "costo_envio": pedido.costo_envio,
        "total": pedido.total,
        "fecha_creacion": pedido.fecha_creacion,
        "historial": [
            {
                "estado": h.estado_nuevo,
                "fecha_hora": h.fecha_hora,
                "nota": h.observacion,
            }
            for h in pedido.historial
        ],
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


def _registrar_evento_pedido(
    db: Session,
    pedido: PedidoWeb,
    estado_anterior: str | None,
    estado_nuevo: str,
    user: Usuario | None = None,
    responsable_operativo: str | None = None,
    observacion: str | None = None,
) -> None:
    db.add(
        PedidoWebHistorial(
            id_pedido_web=pedido.id_pedido_web,
            estado_anterior=estado_anterior,
            estado_nuevo=estado_nuevo,
            id_usuario=user.id_usuario if user else None,
            usuario_nombre=user.nombre_completo if user else "Sistema",
            rol_usuario=(user.rol.nombre if (user and user.rol) else ("Sistema" if not user else "Staff")),
            responsable_operativo=(responsable_operativo or "").strip()[:120] or None,
            observacion=(observacion or "").strip()[:350] or None,
        )
    )


# === GESTIÓN INTERNA DE PEDIDOS WEB DESDE DESKTOP ERP ===
@router.get("/pedidos-web")
def listar_pedidos_web(
    estado: str | None = Query(default=None, max_length=25),
    q: str | None = Query(default=None, max_length=80),
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
):
    liberados = _liberar_reservas_vencidas(db)
    if liberados > 0:
        db.commit()
    qry = db.query(PedidoWeb).options(selectinload(PedidoWeb.detalles))
    if estado and estado.strip():
        qry = qry.filter(PedidoWeb.estado_pedido == estado.strip())
    if q and q.strip():
        term = f"%{q.strip()}%"
        qry = qry.filter(
            or_(
                PedidoWeb.codigo_pedido.ilike(term),
                PedidoWeb.cliente_nombre.ilike(term),
                PedidoWeb.cliente_telefono.ilike(term),
            )
        )
    rows = qry.order_by(PedidoWeb.fecha_creacion.desc()).limit(150).all()
    return [
        {
            "id_pedido_web": p.id_pedido_web,
            "codigo_pedido": p.codigo_pedido,
            "cliente_nombre": p.cliente_nombre,
            "cliente_telefono": p.cliente_telefono,
            "tipo_comprobante": p.tipo_comprobante,
            "tipo_entrega": p.tipo_entrega,
            "metodo_pago": p.metodo_pago,
            "estado_pago": p.estado_pago,
            "estado_pedido": p.estado_pedido,
            "total": p.total,
            "id_venta": p.id_venta,
            "items_count": len(p.detalles),
            "preparado_por": p.preparado_por,
            "fecha_preparacion": p.fecha_preparacion,
            "despachado_por": p.despachado_por,
            "fecha_despacho": p.fecha_despacho,
            "entregado_por": p.entregado_por,
            "fecha_entrega": p.fecha_entrega,
            "recibido_por": p.recibido_por,
            "fecha_creacion": p.fecha_creacion,
            "fecha_actualizacion": p.fecha_actualizacion,
        }
        for p in rows
    ]


@router.get("/pedidos-web/{id_pedido}")
def detalle_pedido_web(
    id_pedido: int,
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
):
    """Devuelve detalle completo, artículos de alistado, DTE vinculado y bitácora auditable de trazabilidad."""
    p = (
        db.query(PedidoWeb)
        .options(
            selectinload(PedidoWeb.detalles).joinedload(DetallePedidoWeb.producto),
            selectinload(PedidoWeb.historial),
        )
        .filter(PedidoWeb.id_pedido_web == id_pedido)
        .first()
    )
    if not p:
        raise HTTPException(status_code=404, detail="Pedido web no encontrado.")

    venta = db.query(Venta).filter(Venta.id_venta == p.id_venta).first() if p.id_venta else None

    return {
        "id_pedido_web": p.id_pedido_web,
        "codigo_pedido": p.codigo_pedido,
        "cliente_nombre": p.cliente_nombre,
        "cliente_telefono": p.cliente_telefono,
        "cliente_correo": p.cliente_correo,
        "tipo_comprobante": p.tipo_comprobante,
        "tipo_entrega": p.tipo_entrega,
        "direccion_entrega": p.direccion_entrega,
        "referencia_ubicacion": p.referencia_ubicacion,
        "metodo_pago": p.metodo_pago,
        "referencia_pago_pasarela": p.referencia_pago_pasarela,
        "estado_pago": p.estado_pago,
        "estado_pedido": p.estado_pedido,
        "subtotal": p.subtotal,
        "costo_envio": p.costo_envio,
        "total": p.total,
        "notas_cliente": p.notas_cliente,
        "id_venta": p.id_venta,
        "venta_num_comprobante": venta.num_comprobante if venta else None,
        "dte_estado": venta.dte_estado if venta else None,
        "dte_numero_control": venta.dte_numero_control if venta else None,
        "preparado_por": p.preparado_por,
        "fecha_preparacion": p.fecha_preparacion,
        "despachado_por": p.despachado_por,
        "fecha_despacho": p.fecha_despacho,
        "entregado_por": p.entregado_por,
        "fecha_entrega": p.fecha_entrega,
        "recibido_por": p.recibido_por,
        "fecha_creacion": p.fecha_creacion,
        "fecha_actualizacion": p.fecha_actualizacion,
        "items": [
            {
                "id_producto": d.id_producto,
                "sku": d.producto.sku_interno if d.producto else "",
                "producto": d.producto.nombre if d.producto else f"Producto #{d.id_producto}",
                "presentacion": d.presentacion,
                "cantidad": d.cantidad,
                "precio_unitario": d.precio_unitario,
                "subtotal": d.subtotal,
            }
            for d in p.detalles
        ],
        "historial": [
            {
                "id_historial": h.id_historial,
                "estado_anterior": h.estado_anterior,
                "estado_nuevo": h.estado_nuevo,
                "usuario_nombre": h.usuario_nombre,
                "rol_usuario": h.rol_usuario,
                "responsable_operativo": h.responsable_operativo,
                "observacion": h.observacion,
                "fecha_hora": h.fecha_hora,
            }
            for h in p.historial
        ],
    }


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
    ahora = datetime.now()
    obs_limpia = (payload.observacion or "").strip()[:350] or None
    resp_op = (payload.responsable_operativo or "").strip()[:120] or None
    recibido = (payload.recibido_por or "").strip()[:120] or None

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

    elif payload.estado_pedido == "Entregado":
        subtotal_neto, iva = desglosar_iva_incluido(Decimal(pedido.total))
        hoy_str = ahora.strftime("%Y%m%d")
        tipo_doc = pedido.tipo_comprobante if pedido.tipo_comprobante in ("Factura", "CCF") else "Factura"

        venta = Venta(
            uuid_operacion=str(uuid.uuid4()),
            num_comprobante=f"TMP-{uuid.uuid4().hex[:16]}",
            origen="WEB",
            tipo_comprobante=tipo_doc,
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
        venta.num_comprobante = f"WEB-{hoy_str}-{venta.id_venta:05d}"
        preparar_dte_venta(db, venta)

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

        db.flush()
        transmitir_dte_si_habilitado(db, venta)
        pedido.id_venta = venta.id_venta
        pedido.estado_pedido = "Entregado"
        pedido.estado_pago = "Pagado"
        pedido.entregado_por = user.nombre_completo
        pedido.fecha_entrega = ahora
        pedido.recibido_por = recibido or pedido.cliente_nombre
    else:
        pedido.estado_pedido = payload.estado_pedido
        if payload.estado_pedido == "Preparando":
            pedido.preparado_por = resp_op or user.nombre_completo
            pedido.fecha_preparacion = ahora
        elif payload.estado_pedido in ("ListoRetiro", "EnRuta"):
            pedido.despachado_por = resp_op or user.nombre_completo
            pedido.fecha_despacho = ahora

    _registrar_evento_pedido(
        db,
        pedido,
        estado_anterior=estado_anterior,
        estado_nuevo=pedido.estado_pedido,
        user=user,
        responsable_operativo=recibido if payload.estado_pedido == "Entregado" else resp_op,
        observacion=obs_limpia,
    )

    registrar_auditoria(
        db,
        user,
        "ACTUALIZAR_PEDIDO_WEB",
        "PedidoWeb",
        pedido.id_pedido_web,
        {
            "codigo": pedido.codigo_pedido,
            "estado_anterior": estado_anterior,
            "estado_nuevo": pedido.estado_pedido,
            "estado_pago": pedido.estado_pago,
            "responsable": resp_op,
            "recibido_por": recibido,
            "observacion": obs_limpia,
        },
        ip_origen=get_client_ip(request),
    )
    db.commit()
    return {
        "id_pedido_web": pedido.id_pedido_web,
        "codigo_pedido": pedido.codigo_pedido,
        "estado_pedido": pedido.estado_pedido,
        "estado_pago": pedido.estado_pago,
        "id_venta": pedido.id_venta,
        "preparado_por": pedido.preparado_por,
        "despachado_por": pedido.despachado_por,
        "entregado_por": pedido.entregado_por,
        "recibido_por": pedido.recibido_por,
    }


@router.post("/web/webhooks/wompi")
async def webhook_wompi(
    request: Request,
    x_wompi_signature: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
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
    enlace = lock_query(db.query(EnlacePagoWompi).filter(EnlacePagoWompi.referencia_comercio == codigo), db).first()
    if not pedido and not enlace:
        raise HTTPException(status_code=404, detail="Referencia de pago Wompi no encontrada.")

    monto_esperado = Decimal(pedido.total) if pedido else Decimal(enlace.monto)
    if payload.monto is not None and round2(payload.monto) != round2(monto_esperado):
        raise HTTPException(status_code=400, detail="El monto reportado no coincide con el total esperado.")

    aprobada = payload.resultadoTransaccion.upper() in ("EXITOSAAPROBADA", "APPROVED", "APROBADA")
    nuevo_estado_pago = "Pagado" if aprobada else "Rechazado"

    if pedido:
        est_ant = pedido.estado_pedido
        pedido.estado_pago = nuevo_estado_pago
        if aprobada and pedido.estado_pedido == "Nuevo":
            pedido.estado_pedido = "Confirmado"
        if payload.idTransaccion:
            pedido.referencia_pago_pasarela = payload.idTransaccion
        _registrar_evento_pedido(
            db,
            pedido,
            estado_anterior=est_ant,
            estado_nuevo=pedido.estado_pedido,
            user=None,
            responsable_operativo="Pasarela Wompi",
            observacion=f"Pago {nuevo_estado_pago} vía Wompi" + (f" (Tx: {payload.idTransaccion})" if payload.idTransaccion else ""),
        )

    if enlace:
        enlace.estado = nuevo_estado_pago
        if aprobada:
            enlace.fecha_pago = datetime.now()
        if payload.idTransaccion:
            enlace.wompi_id_transaccion = payload.idTransaccion

    registrar_auditoria(
        db,
        None,
        "WEBHOOK_WOMPI",
        "PedidoWeb" if pedido else "EnlacePagoWompi",
        pedido.id_pedido_web if pedido else enlace.id_enlace_local,
        {"referencia": codigo, "estado_pago": nuevo_estado_pago, "tx": payload.idTransaccion},
        ip_origen=get_client_ip(request),
    )
    db.commit()
    return {
        "ok": True,
        "codigo_pedido": codigo,
        "estado_pago": nuevo_estado_pago,
        "estado_pedido": pedido.estado_pedido if pedido else nuevo_estado_pago,
    }
