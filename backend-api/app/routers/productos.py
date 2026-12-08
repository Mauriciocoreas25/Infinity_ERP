from datetime import date, datetime, time
from decimal import Decimal
import urllib.error
import urllib.request
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.financial import round3
from app.core.security import get_current_user, require_admin
from app.models.models import Categoria, KardexInventario, Marca, Producto, UnidadMedida, Usuario
from app.schemas.schemas import CategoriaOut, MarcaOut, ProductoCreate, ProductoOut, UnidadMedidaOut
from app.services.seed_service import slugify

router = APIRouter(prefix="/api/v1", tags=["Catálogo e Inventario"])


def map_producto(p: Producto) -> ProductoOut:
    stock_disp = round3(Decimal(p.stock_actual) - Decimal(p.stock_reservado_web))
    if stock_disp <= 0:
        estado_stock = "AGOTADO"
    elif stock_disp <= Decimal(p.stock_minimo):
        estado_stock = "STOCK_BAJO"
    else:
        estado_stock = "NORMAL"

    return ProductoOut(
        id_producto=p.id_producto,
        sku_interno=p.sku_interno,
        codigo_barras=p.codigo_barras,
        nombre=p.nombre,
        slug=p.slug,
        descripcion=p.descripcion,
        especificaciones_tecnicas=p.especificaciones_tecnicas,
        id_categoria=p.id_categoria,
        categoria_nombre=p.categoria.nombre if p.categoria else "",
        id_marca=p.id_marca,
        marca_nombre=p.marca.nombre if p.marca else "Genérica",
        id_unidad_base=p.id_unidad_base,
        unidad_base_nombre=p.unidad_base.nombre if p.unidad_base else "Unidad",
        unidad_base_abrev=p.unidad_base.abreviatura if p.unidad_base else "UND",
        unidad_empaque_nombre=p.unidad_empaque.nombre if p.unidad_empaque else None,
        es_granel=p.es_granel,
        cantidad_por_empaque=p.cantidad_por_empaque,
        precio_compra=p.precio_compra,
        precio_detalle=p.precio_detalle,
        precio_caja=p.precio_caja,
        precio_mayoreo=p.precio_mayoreo,
        stock_actual=p.stock_actual,
        stock_reservado_web=p.stock_reservado_web,
        stock_disponible=stock_disp,
        stock_minimo=p.stock_minimo,
        estado_stock=estado_stock,
        imagen_principal_url=p.imagen_principal_url,
        es_destacado=p.es_destacado,
        visible_web=p.visible_web,
    )


def generar_siguiente_sku(db: Session) -> str:
    max_id = db.query(func.max(Producto.id_producto)).scalar() or 0
    return f"FLC-{max_id + 1:06d}"


@router.get("/categorias", response_model=list[CategoriaOut])
def listar_categorias(db: Session = Depends(get_db)):
    rows = db.query(Categoria).filter(Categoria.estado == True).order_by(Categoria.orden_web, Categoria.nombre).all()
    return [
        CategoriaOut(
            id_categoria=c.id_categoria,
            nombre=c.nombre,
            slug=c.slug,
            descripcion=c.descripcion,
            icono=c.icono,
            orden_web=c.orden_web,
        )
        for c in rows
    ]


@router.get("/marcas", response_model=list[MarcaOut])
def listar_marcas(db: Session = Depends(get_db)):
    rows = db.query(Marca).filter(Marca.estado == True).order_by(Marca.nombre).all()
    return [MarcaOut(id_marca=m.id_marca, nombre=m.nombre) for m in rows]


@router.get("/unidades-medida", response_model=list[UnidadMedidaOut])
def listar_unidades(db: Session = Depends(get_db)):
    rows = db.query(UnidadMedida).filter(UnidadMedida.estado == True).order_by(UnidadMedida.id_unidad).all()
    return [
        UnidadMedidaOut(
            id_unidad=u.id_unidad,
            nombre=u.nombre,
            abreviatura=u.abreviatura,
            permite_decimales=u.permite_decimales,
        )
        for u in rows
    ]


@router.get("/productos/generar-sku")
def obtener_sku_sugerido(db: Session = Depends(get_db), _: Usuario = Depends(get_current_user)):
    return {"sku_sugerido": generar_siguiente_sku(db)}


@router.get("/productos", response_model=list[ProductoOut])
def listar_productos(
    q: str | None = Query(default=None),
    id_categoria: int | None = None,
    stock_bajo: bool = False,
    destacados: bool = False,
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
):
    query = db.query(Producto).filter(Producto.estado == True)
    if q:
        like_term = f"%{q.strip()}%"
        query = query.filter(
            or_(
                Producto.nombre.ilike(like_term),
                Producto.sku_interno.ilike(like_term),
                Producto.codigo_barras.ilike(like_term),
            )
        )
    if id_categoria:
        query = query.filter(Producto.id_categoria == id_categoria)
    if destacados:
        query = query.filter(Producto.es_destacado == True)
    if stock_bajo:
        query = query.filter((Producto.stock_actual - Producto.stock_reservado_web) <= Producto.stock_minimo)

    items = query.order_by(Producto.nombre).limit(300).all()
    return [map_producto(p) for p in items]


@router.get("/productos/buscar-codigo/{codigo}", response_model=ProductoOut)
def buscar_por_codigo(codigo: str, db: Session = Depends(get_db), _: Usuario = Depends(get_current_user)):
    code = codigo.strip()
    prod = (
        db.query(Producto)
        .filter(
            Producto.estado == True,
            or_(Producto.codigo_barras == code, Producto.sku_interno == code),
        )
        .first()
    )
    if not prod:
        raise HTTPException(status_code=404, detail="Producto no encontrado por código.")
    return map_producto(prod)


@router.post("/productos", response_model=ProductoOut, status_code=201)
def crear_producto(
    payload: ProductoCreate,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_admin),
):
    sku = (payload.sku_interno or "").strip() or generar_siguiente_sku(db)
    barcode = (payload.codigo_barras or "").strip() or sku
    base_slug = slugify(payload.nombre)
    slug = base_slug
    if db.query(Producto).filter(Producto.slug == slug).first():
        slug = f"{base_slug}-{sku.lower()}"

    prod = Producto(
        sku_interno=sku,
        codigo_barras=barcode,
        nombre=payload.nombre.strip(),
        slug=slug,
        descripcion=payload.descripcion,
        especificaciones_tecnicas=payload.especificaciones_tecnicas,
        id_categoria=payload.id_categoria,
        id_marca=payload.id_marca,
        id_unidad_base=payload.id_unidad_base,
        id_unidad_empaque=payload.id_unidad_empaque,
        es_granel=payload.es_granel,
        cantidad_por_empaque=payload.cantidad_por_empaque,
        precio_compra=payload.precio_compra,
        precio_detalle=payload.precio_detalle,
        precio_caja=payload.precio_caja,
        precio_mayoreo=payload.precio_mayoreo,
        stock_actual=round3(payload.stock_actual),
        stock_minimo=round3(payload.stock_minimo),
        imagen_principal_url=payload.imagen_principal_url,
        es_destacado=payload.es_destacado,
        visible_web=payload.visible_web,
        estado=True,
    )
    db.add(prod)
    db.flush()

    if prod.stock_actual > 0:
        db.add(
            KardexInventario(
                id_producto=prod.id_producto,
                id_usuario=admin.id_usuario,
                tipo_movimiento="AJUSTE_MANUAL",
                referencia_documento="ALTA-INICIAL",
                cantidad_movimiento=prod.stock_actual,
                costo_unitario=prod.precio_compra,
                saldo_anterior=Decimal("0.000"),
                saldo_resultante=prod.stock_actual,
                observacion="Inventario inicial al crear producto",
            )
        )

    db.commit()
    db.refresh(prod)
    return map_producto(prod)


@router.put("/productos/{id_producto}", response_model=ProductoOut)
def actualizar_producto(
    id_producto: int,
    payload: ProductoCreate,
    db: Session = Depends(get_db),
    _: Usuario = Depends(require_admin),
):
    prod = db.query(Producto).filter(Producto.id_producto == id_producto, Producto.estado == True).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Producto no encontrado.")

    prod.nombre = payload.nombre.strip()
    prod.descripcion = payload.descripcion
    prod.especificaciones_tecnicas = payload.especificaciones_tecnicas
    prod.id_categoria = payload.id_categoria
    prod.id_marca = payload.id_marca
    prod.id_unidad_base = payload.id_unidad_base
    prod.id_unidad_empaque = payload.id_unidad_empaque
    prod.es_granel = payload.es_granel
    prod.cantidad_por_empaque = payload.cantidad_por_empaque
    prod.precio_compra = payload.precio_compra
    prod.precio_detalle = payload.precio_detalle
    prod.precio_caja = payload.precio_caja
    prod.precio_mayoreo = payload.precio_mayoreo
    prod.stock_minimo = round3(payload.stock_minimo)
    prod.imagen_principal_url = payload.imagen_principal_url
    prod.es_destacado = payload.es_destacado
    prod.visible_web = payload.visible_web

    db.commit()
    db.refresh(prod)
    return map_producto(prod)


@router.post("/productos/{id_producto}/imagen")
async def subir_imagen_producto(
    id_producto: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    _: Usuario = Depends(require_admin),
):
    """Sube la fotografía del artículo al bucket público de Supabase Storage y actualiza imagen_principal_url."""
    prod = db.query(Producto).filter(Producto.id_producto == id_producto, Producto.estado == True).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Producto no encontrado.")

    allowed = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
    content_type = (file.content_type or "").lower()
    if content_type not in allowed:
        raise HTTPException(status_code=400, detail="Formato no soportado. Usa JPG, PNG o WebP.")

    data = await file.read()
    if len(data) == 0 or len(data) > 4 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="La imagen debe pesar entre 1 byte y 4 MB.")

    if not settings.SUPABASE_URL or not settings.SUPABASE_SERVICE_ROLE_KEY:
        raise HTTPException(
            status_code=503,
            detail="Configura SUPABASE_URL y SUPABASE_SERVICE_ROLE_KEY en Vercel para subir fotos a Supabase Storage.",
        )

    ext = allowed[content_type]
    object_name = f"{prod.sku_interno}_{uuid.uuid4().hex[:8]}.{ext}"
    bucket = settings.SUPABASE_STORAGE_BUCKET.strip() or "productos"
    base_url = settings.SUPABASE_URL.rstrip("/")
    upload_url = f"{base_url}/storage/v1/object/{bucket}/{object_name}"

    req = urllib.request.Request(
        upload_url,
        data=data,
        method="POST",
        headers={
            "Authorization": f"Bearer {settings.SUPABASE_SERVICE_ROLE_KEY}",
            "apikey": settings.SUPABASE_SERVICE_ROLE_KEY,
            "Content-Type": content_type,
            "x-upsert": "true",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            if resp.status not in (200, 201):
                raise HTTPException(status_code=502, detail="Supabase Storage rechazó la imagen.")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")
        raise HTTPException(status_code=502, detail=f"Error Supabase Storage ({exc.code}): {body}")
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"No se pudo conectar con Supabase Storage: {exc}")

    public_url = f"{base_url}/storage/v1/object/public/{bucket}/{object_name}"
    prod.imagen_principal_url = public_url
    db.commit()
    return {"id_producto": prod.id_producto, "imagen_principal_url": public_url}


@router.get("/kardex")
def listar_kardex(
    id_producto: int | None = None,
    desde: date | None = None,
    hasta: date | None = None,
    tipo_movimiento: str | None = None,
    limit: int = Query(default=200, le=500),
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
):
    q = db.query(KardexInventario)
    if id_producto:
        q = q.filter(KardexInventario.id_producto == id_producto)
    if desde:
        q = q.filter(KardexInventario.fecha_hora >= datetime.combine(desde, time.min))
    if hasta:
        q = q.filter(KardexInventario.fecha_hora <= datetime.combine(hasta, time.max))
    if tipo_movimiento:
        q = q.filter(KardexInventario.tipo_movimiento == tipo_movimiento)

    rows = q.order_by(KardexInventario.fecha_hora.desc(), KardexInventario.id_kardex.desc()).limit(limit).all()
    return [
        {
            "id_kardex": r.id_kardex,
            "id_producto": r.id_producto,
            "sku": r.producto.sku_interno if r.producto else "",
            "producto": r.producto.nombre if r.producto else "",
            "unidad": r.producto.unidad_base.abreviatura if (r.producto and r.producto.unidad_base) else "UND",
            "tipo_movimiento": r.tipo_movimiento,
            "referencia_documento": r.referencia_documento,
            "cantidad_movimiento": r.cantidad_movimiento,
            "costo_unitario": r.costo_unitario,
            "saldo_anterior": r.saldo_anterior,
            "saldo_resultante": r.saldo_resultante,
            "observacion": r.observacion,
            "fecha_hora": r.fecha_hora,
        }
        for r in rows
    ]
