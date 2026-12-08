from decimal import Decimal
import re

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password
from app.models.models import (
    Categoria,
    Cliente,
    ConfiguracionNegocio,
    Marca,
    Producto,
    Proveedor,
    Rol,
    UnidadMedida,
    Usuario,
)


def slugify(text: str) -> str:
    s = text.lower().strip()
    replacements = {"á": "a", "é": "e", "í": "i", "ó": "o", "ú": "u", "ñ": "n"}
    for k, v in replacements.items():
        s = s.replace(k, v)
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s


def run_seed(db: Session) -> None:
    # 1. Roles
    roles_data = [
        (1, "Admin", "Administrador total del sistema"),
        (2, "Cajero", "Operación de caja POS y despacho"),
        (3, "Bodega", "Recepción y conteos de inventario"),
    ]
    for rid, nombre, desc in roles_data:
        if not db.query(Rol).filter(Rol.nombre == nombre).first():
            db.add(Rol(id_rol=rid, nombre=nombre, descripcion=desc, estado=True))
    db.flush()

    # 2. Usuarios iniciales (en producción solo si existe INITIAL_ADMIN_PASSWORD o ALLOW_DEFAULT_SEED)
    if not db.query(Usuario).filter(Usuario.usuario_nombre == "admin").first():
        admin_pwd = settings.INITIAL_ADMIN_PASSWORD.strip()
        if not admin_pwd and (not settings.is_production or settings.ALLOW_DEFAULT_SEED):
            admin_pwd = "Admin2026*"
        if admin_pwd:
            db.add(
                Usuario(
                    nombre_completo="Claudia Carolina Araujo Márquez",
                    usuario_nombre="admin",
                    correo="admin@ferreterialacarmenza.com",
                    clave_hash=hash_password(admin_pwd),
                    id_rol=1,
                    estado=True,
                )
            )
    if not settings.is_production and settings.ALLOW_DEFAULT_SEED:
        if not db.query(Usuario).filter(Usuario.usuario_nombre == "cajero").first():
            db.add(
                Usuario(
                    nombre_completo="Caja Mostrador Principal",
                    usuario_nombre="cajero",
                    correo="caja@ferreterialacarmenza.com",
                    clave_hash=hash_password("Cajero2026*"),
                    id_rol=2,
                    estado=True,
                )
            )

    # 3. Configuración Ferretería La Carmenza
    if not db.query(ConfiguracionNegocio).filter(ConfiguracionNegocio.id_configuracion == 1).first():
        db.add(
            ConfiguracionNegocio(
                id_configuracion=1,
                nombre_comercial="Ferretería La Carmenza",
                razon_social="Claudia Carolina Araujo Márquez",
                cod_actividad="47520",
                desc_actividad="Venta al por menor de artículos de ferretería, pinturas y productos de vidrio",
                cod_departamento="14",
                cod_municipio="20",
                cod_establecimiento_mh="M001",
                cod_punto_venta_mh="P001",
                dte_ambiente="00",
                direccion="Carretera Ruta Militar, Lote 1, Sección B, Entrada Colonia La Carmenza",
                horario_atencion="Lunes a Viernes: 7:00 AM - 5:00 PM | Sábados: 7:00 AM - 12:00 MD",
                whatsapp_pedidos="50300000000",
                simbolo_moneda="$",
                porcentaje_iva=Decimal("13.00"),
                margen_ganancia_default=Decimal("30.00"),
                fondo_inicial_default=Decimal("50.00"),
                stock_minimo_default=Decimal("3.000"),
                max_descuento_cajero_pct=Decimal("10.00"),
                dias_vigencia_cotizacion=7,
                habilitar_cxc=False,
                habilitar_dte=False,
                ancho_ticket_mm=80,
                mensaje_pie_ticket="¡Gracias por su compra en Ferretería La Carmenza!",
                tarifa_envio_local=Decimal("2.50"),
                monto_envio_gratis=Decimal("50.00"),
                tiempo_preparacion_pickup="1 a 2 horas hábiles",
                wompi_habilitado=False,
                wompi_ambiente="PRUEBAS",
            )
        )

    # 4. 13 Categorías Oficiales
    categorias_data = [
        ("Herramientas Manuales", "bi-wrench", 1),
        ("Herramientas Eléctricas e Inalámbricas", "bi-lightning-charge", 2),
        ("Pintura y Accesorios", "bi-brush", 3),
        ("PVC", "bi-diagram-3", 4),
        ("Cementos y Adhesivos", "bi-bricks", 5),
        ("Plásticos", "bi-box-seam", 6),
        ("Madera", "bi-tree", 7),
        ("Lámina", "bi-layers", 8),
        ("Estructuras Metálicas", "bi-grid-3x3", 9),
        ("Tornillería", "bi-nut", 10),
        ("Clavos", "bi-hammer", 11),
        ("Alambres", "bi-bezier2", 12),
        ("Grifería", "bi-droplet", 13),
    ]
    cat_map: dict[str, Categoria] = {}
    for nombre, icono, orden in categorias_data:
        cat = db.query(Categoria).filter(Categoria.nombre == nombre).first()
        if not cat:
            cat = Categoria(nombre=nombre, slug=slugify(nombre), icono=icono, orden_web=orden, estado=True)
            db.add(cat)
            db.flush()
        cat_map[nombre] = cat

    # 5. 8 Unidades Ferreteras
    unidades_data = [
        ("Unidad", "UND", False),
        ("Caja", "CAJ", False),
        ("Libra", "LB", True),
        ("Yarda", "YD", True),
        ("Vara", "VR", True),
        ("Metro", "M", True),
        ("Centímetro", "CM", True),
        ("Quintal", "QQ", True),
    ]
    und_map: dict[str, UnidadMedida] = {}
    for nombre, abrev, dec in unidades_data:
        u = db.query(UnidadMedida).filter(UnidadMedida.nombre == nombre).first()
        if not u:
            u = UnidadMedida(nombre=nombre, abreviatura=abrev, permite_decimales=dec, estado=True)
            db.add(u)
            db.flush()
        und_map[nombre] = u

    # 6. Marcas Base
    marcas_nombres = ["Genérica", "Truper", "Pretul", "Stanley", "DeWalt", "Sherwin-Williams", "Amanco", "Holcim"]
    marca_map: dict[str, Marca] = {}
    for mn in marcas_nombres:
        m = db.query(Marca).filter(Marca.nombre == mn).first()
        if not m:
            m = Marca(nombre=mn, estado=True)
            db.add(m)
            db.flush()
        marca_map[mn] = m

    # 7. Cliente Genérico
    if not db.query(Cliente).filter(Cliente.id_cliente == 1).first():
        db.add(Cliente(id_cliente=1, nombre="Consumidor Final", tipo_documento="ConsumidorFinal", permite_credito=False))

    # 8. Proveedor de ejemplo
    if not db.query(Proveedor).first():
        db.add(
            Proveedor(
                nombre="Distribuidora Ferretera Oriental S.A. de C.V.",
                contacto_nombre="Departamento de Ventas",
                telefono="2661-0000",
                dias_credito=30,
                estado=True,
            )
        )

    # 9. Productos ferreteros de demostración (si el catálogo está vacío)
    if db.query(Producto).count() == 0:
        ejemplos = [
            {
                "sku_interno": "FLC-000001",
                "codigo_barras": "FLC-000001",
                "nombre": 'Clavo Corriente 2 1/2" (Por Libra o Caja 50 lb)',
                "descripcion": "Clavo de acero pulido para carpintería y construcción general.",
                "id_categoria": cat_map["Clavos"].id_categoria,
                "id_marca": marca_map["Genérica"].id_marca,
                "id_unidad_base": und_map["Libra"].id_unidad,
                "id_unidad_empaque": und_map["Caja"].id_unidad,
                "es_granel": True,
                "cantidad_por_empaque": Decimal("50.000"),
                "precio_compra": Decimal("0.9500"),
                "precio_detalle": Decimal("1.3500"),
                "precio_caja": Decimal("62.0000"),
                "stock_actual": Decimal("125.000"),
                "stock_minimo": Decimal("10.000"),
                "es_destacado": True,
            },
            {
                "sku_interno": "FLC-000002",
                "codigo_barras": "FLC-000002",
                "nombre": "Martillo de Uña Curva 16 oz Mango Fibra de Vidrio",
                "descripcion": "Cabeza forjada en acero alto carbono con grip antiderrapante.",
                "id_categoria": cat_map["Herramientas Manuales"].id_categoria,
                "id_marca": marca_map["Truper"].id_marca,
                "id_unidad_base": und_map["Unidad"].id_unidad,
                "id_unidad_empaque": und_map["Caja"].id_unidad,
                "es_granel": False,
                "cantidad_por_empaque": Decimal("6.000"),
                "precio_compra": Decimal("6.2000"),
                "precio_detalle": Decimal("8.9500"),
                "precio_caja": Decimal("51.0000"),
                "stock_actual": Decimal("18.000"),
                "stock_minimo": Decimal("3.000"),
                "es_destacado": True,
            },
            {
                "sku_interno": "FLC-000003",
                "codigo_barras": "FLC-000003",
                "nombre": 'Tubo PVC Agua Potable 1/2" 315 PSI (Por Vara / Tramo)',
                "descripcion": "Tubería PVC hidráulica resistente a alta presión.",
                "id_categoria": cat_map["PVC"].id_categoria,
                "id_marca": marca_map["Amanco"].id_marca,
                "id_unidad_base": und_map["Metro"].id_unidad,
                "id_unidad_empaque": None,
                "es_granel": True,
                "cantidad_por_empaque": None,
                "precio_compra": Decimal("0.5500"),
                "precio_detalle": Decimal("0.8500"),
                "precio_caja": None,
                "stock_actual": Decimal("60.000"),
                "stock_minimo": Decimal("6.000"),
                "es_destacado": True,
            },
            {
                "sku_interno": "FLC-000004",
                "codigo_barras": "FLC-000004",
                "nombre": "Cemento Gris Uso General Bolsa 42.5 kg",
                "descripcion": "Cemento Portland de alta resistencia para obra gris y fundiciones.",
                "id_categoria": cat_map["Cementos y Adhesivos"].id_categoria,
                "id_marca": marca_map["Holcim"].id_marca,
                "id_unidad_base": und_map["Unidad"].id_unidad,
                "id_unidad_empaque": None,
                "es_granel": False,
                "cantidad_por_empaque": None,
                "precio_compra": Decimal("8.1000"),
                "precio_detalle": Decimal("9.5000"),
                "precio_caja": None,
                "stock_actual": Decimal("45.000"),
                "stock_minimo": Decimal("10.000"),
                "es_destacado": True,
            },
            {
                "sku_interno": "FLC-000005",
                "codigo_barras": "FLC-000005",
                "nombre": 'Taladro Percutor Inalámbrico 20V 1/2" + 2 Baterías',
                "descripcion": "Incluye cargador rápido y estuche rígido de transporte.",
                "id_categoria": cat_map["Herramientas Eléctricas e Inalámbricas"].id_categoria,
                "id_marca": marca_map["DeWalt"].id_marca,
                "id_unidad_base": und_map["Unidad"].id_unidad,
                "id_unidad_empaque": None,
                "es_granel": False,
                "cantidad_por_empaque": None,
                "precio_compra": Decimal("92.0000"),
                "precio_detalle": Decimal("129.9500"),
                "precio_caja": None,
                "stock_actual": Decimal("2.000"),
                "stock_minimo": Decimal("3.000"),
                "es_destacado": True,
            },
            {
                "sku_interno": "FLC-000006",
                "codigo_barras": "FLC-000006",
                "nombre": "Pintura Látex Acrílica Blanco Mate Galón",
                "descripcion": "Excelente cubrimiento interior y exterior de secado rápido.",
                "id_categoria": cat_map["Pintura y Accesorios"].id_categoria,
                "id_marca": marca_map["Sherwin-Williams"].id_marca,
                "id_unidad_base": und_map["Unidad"].id_unidad,
                "id_unidad_empaque": und_map["Caja"].id_unidad,
                "es_granel": False,
                "cantidad_por_empaque": Decimal("4.000"),
                "precio_compra": Decimal("14.5000"),
                "precio_detalle": Decimal("19.7500"),
                "precio_caja": Decimal("75.0000"),
                "stock_actual": Decimal("14.000"),
                "stock_minimo": Decimal("3.000"),
                "es_destacado": True,
            },
        ]
        for item in ejemplos:
            db.add(Producto(slug=slugify(item["nombre"]), visible_web=True, estado=True, **item))

    db.commit()
