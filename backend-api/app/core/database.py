import os
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Query, Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.core.config import settings


def _normalize_database_url(raw_url: str) -> str:
    url = raw_url.strip()
    if url.startswith("postgres://"):
        url = "postgresql+psycopg2://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg2://" + url[len("postgresql://"):]

    # En Supabase exigimos SSL si no viene explícito en la cadena
    if "supabase." in url and "sslmode=" not in url:
        parsed = urlparse(url)
        query = dict(parse_qsl(parsed.query))
        query["sslmode"] = "require"
        url = urlunparse(parsed._replace(query=urlencode(query)))
    return url


DB_URL = _normalize_database_url(settings.DATABASE_URL)
connect_args: dict = {}
engine_kwargs: dict = {"pool_pre_ping": True}

if DB_URL.startswith("sqlite"):
    connect_args = {"check_same_thread": False}
elif os.getenv("VERCEL") == "1":
    # En Vercel Serverless + Supabase Transaction Pooler (puerto 6543) evitamos mantener conexiones abiertas
    engine_kwargs["poolclass"] = NullPool
else:
    engine_kwargs["pool_recycle"] = 1800

engine = create_engine(DB_URL, connect_args=connect_args, **engine_kwargs)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def ensure_schema_upgrades() -> None:
    """Agrega de forma idempotente columnas de seguridad en bases ya desplegadas (Supabase/Postgres y SQLite)."""
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    dialect = engine.dialect.name

    upgrades: list[tuple[str, str, str, str]] = [
        ("usuarios", "token_version", "INTEGER NOT NULL DEFAULT 1", "INTEGER NOT NULL DEFAULT 1"),
        ("abonos_cxc", "es_anticipo_inicial", "BOOLEAN NOT NULL DEFAULT FALSE", "BOOLEAN NOT NULL DEFAULT 0"),
        ("pedidos_web", "reserva_expira_en", "TIMESTAMP NULL", "DATETIME NULL"),
        ("pedidos_web", "tipo_comprobante", "VARCHAR(20) NOT NULL DEFAULT 'Factura'", "VARCHAR(20) NOT NULL DEFAULT 'Factura'"),
        ("pedidos_web", "url_pago_wompi", "VARCHAR(500) NULL", "VARCHAR(500) NULL"),
        ("pedidos_web", "preparado_por", "VARCHAR(120) NULL", "VARCHAR(120) NULL"),
        ("pedidos_web", "fecha_preparacion", "TIMESTAMP NULL", "DATETIME NULL"),
        ("pedidos_web", "despachado_por", "VARCHAR(120) NULL", "VARCHAR(120) NULL"),
        ("pedidos_web", "fecha_despacho", "TIMESTAMP NULL", "DATETIME NULL"),
        ("pedidos_web", "entregado_por", "VARCHAR(120) NULL", "VARCHAR(120) NULL"),
        ("pedidos_web", "fecha_entrega", "TIMESTAMP NULL", "DATETIME NULL"),
        ("pedidos_web", "recibido_por", "VARCHAR(120) NULL", "VARCHAR(120) NULL"),
        # Emisor DTE Ministerio de Hacienda El Salvador
        ("configuracion_negocio", "cod_actividad", "VARCHAR(10) NULL", "VARCHAR(10) NULL"),
        ("configuracion_negocio", "desc_actividad", "VARCHAR(200) NULL", "VARCHAR(200) NULL"),
        ("configuracion_negocio", "cod_departamento", "VARCHAR(4) NULL DEFAULT '14'", "VARCHAR(4) NULL DEFAULT '14'"),
        ("configuracion_negocio", "cod_municipio", "VARCHAR(4) NULL DEFAULT '20'", "VARCHAR(4) NULL DEFAULT '20'"),
        ("configuracion_negocio", "cod_establecimiento_mh", "VARCHAR(10) NOT NULL DEFAULT 'M001'", "VARCHAR(10) NOT NULL DEFAULT 'M001'"),
        ("configuracion_negocio", "cod_punto_venta_mh", "VARCHAR(10) NOT NULL DEFAULT 'P001'", "VARCHAR(10) NOT NULL DEFAULT 'P001'"),
        ("configuracion_negocio", "dte_ambiente", "VARCHAR(4) NOT NULL DEFAULT '00'", "VARCHAR(4) NOT NULL DEFAULT '00'"),
        # Receptor DTE + Cuenta Web de Clientes
        ("clientes", "nombre_comercial", "VARCHAR(150) NULL", "VARCHAR(150) NULL"),
        ("clientes", "tipo_documento_mh", "VARCHAR(4) NULL", "VARCHAR(4) NULL"),
        ("clientes", "cod_actividad", "VARCHAR(10) NULL", "VARCHAR(10) NULL"),
        ("clientes", "desc_actividad", "VARCHAR(200) NULL", "VARCHAR(200) NULL"),
        ("clientes", "cod_departamento", "VARCHAR(4) NULL", "VARCHAR(4) NULL"),
        ("clientes", "cod_municipio", "VARCHAR(4) NULL", "VARCHAR(4) NULL"),
        ("clientes", "es_contribuyente", "BOOLEAN NOT NULL DEFAULT FALSE", "BOOLEAN NOT NULL DEFAULT 0"),
        ("clientes", "clave_hash", "VARCHAR(255) NULL", "VARCHAR(255) NULL"),
        ("clientes", "token_version", "INTEGER NOT NULL DEFAULT 1", "INTEGER NOT NULL DEFAULT 1"),
        ("clientes", "fecha_registro_web", "TIMESTAMP NULL", "DATETIME NULL"),
        # Trazabilidad DTE en Ventas (FEL-SV 2.0)
        ("ventas", "dte_tipo", "VARCHAR(4) NULL", "VARCHAR(4) NULL"),
        ("ventas", "dte_id_remoto", "VARCHAR(64) NULL", "VARCHAR(64) NULL"),
        ("ventas", "dte_codigo_generacion", "VARCHAR(36) NULL", "VARCHAR(36) NULL"),
        ("ventas", "dte_numero_control", "VARCHAR(40) NULL", "VARCHAR(40) NULL"),
        ("ventas", "dte_sello_recibido", "VARCHAR(80) NULL", "VARCHAR(80) NULL"),
        ("ventas", "dte_estado", "VARCHAR(30) NOT NULL DEFAULT 'NO_APLICA'", "VARCHAR(30) NOT NULL DEFAULT 'NO_APLICA'"),
        ("ventas", "dte_pdf_url", "VARCHAR(500) NULL", "VARCHAR(500) NULL"),
        ("ventas", "dte_json_url", "VARCHAR(500) NULL", "VARCHAR(500) NULL"),
        ("ventas", "dte_ticket_url", "VARCHAR(500) NULL", "VARCHAR(500) NULL"),
        ("ventas", "dte_fecha_procesamiento", "TIMESTAMP NULL", "DATETIME NULL"),
        ("ventas", "dte_respuesta_json", "JSON NULL", "JSON NULL"),
        ("ventas", "id_venta_referencia", "INTEGER NULL", "INTEGER NULL"),
        ("ventas", "bien_titulo_remision", "VARCHAR(4) NULL", "VARCHAR(4) NULL"),
    ]

    indexes: list[tuple[str, str, str]] = [
        ("idx_productos_estado_nombre", "productos", "(estado, nombre)"),
        ("idx_productos_categoria", "productos", "(id_categoria)"),
        ("idx_productos_codigo_barras", "productos", "(codigo_barras)"),
        ("idx_productos_web_visible", "productos", "(estado, visible_web, es_destacado)"),
        ("idx_ventas_fecha_estado", "ventas", "(fecha_hora DESC, estado)"),
        ("idx_ventas_corte_estado", "ventas", "(id_corte, estado)"),
        ("idx_ventas_cliente", "ventas", "(id_cliente)"),
        ("idx_ventas_dte_estado", "ventas", "(dte_estado, dte_tipo)"),
        ("idx_detalle_ventas_venta", "detalle_ventas", "(id_venta)"),
        ("idx_detalle_ventas_producto", "detalle_ventas", "(id_producto)"),
        ("idx_kardex_prod_fecha", "kardex_inventario", "(id_producto, fecha_hora DESC)"),
        ("idx_mov_caja_corte", "movimientos_caja", "(id_corte, fecha_hora)"),
        ("idx_abonos_cxc_corte", "abonos_cxc", "(id_corte, metodo_pago)"),
        ("idx_cxc_estado", "cuentas_por_cobrar", "(estado)"),
        ("idx_cxp_estado", "cuentas_por_pagar", "(estado)"),
        ("idx_pedidos_web_cliente_fecha", "pedidos_web", "(id_cliente, fecha_creacion DESC)"),
        ("idx_pedidos_web_estado", "pedidos_web", "(estado_pedido, fecha_creacion DESC)"),
        ("idx_cotizaciones_fecha", "cotizaciones", "(fecha_emision DESC)"),
        ("idx_bitacora_fecha", "bitacora_auditoria", "(fecha_hora DESC)"),
    ]

    cols_cache: dict[str, set[str]] = {}
    with engine.begin() as conn:
        for table_name, col_name, pg_def, sqlite_def in upgrades:
            if table_name not in tables:
                continue
            if table_name not in cols_cache:
                cols_cache[table_name] = {c["name"] for c in inspector.get_columns(table_name)}
            if col_name in cols_cache[table_name]:
                continue
            if dialect == "postgresql":
                conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN IF NOT EXISTS {col_name} {pg_def}"))
            else:
                conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {sqlite_def}"))
            cols_cache[table_name].add(col_name)

        # Crea índices B-Tree idempotentes para mantener lecturas < 5ms incluso en Supabase Free Tier
        for idx_name, table_name, cols_expr in indexes:
            if table_name not in tables:
                continue
            try:
                with conn.begin_nested():
                    conn.execute(text(f"CREATE INDEX IF NOT EXISTS {idx_name} ON {table_name} {cols_expr}"))
            except Exception:
                pass

        # Sincroniza secuencias SERIAL en PostgreSQL usando la PK real introspeccionada (evita UniqueViolation)
        if dialect == "postgresql":
            for table_name in sorted(tables):
                pk_info = inspector.get_pk_constraint(table_name) or {}
                pk_cols = pk_info.get("constrained_columns") or []
                if len(pk_cols) != 1:
                    continue
                pk_col = pk_cols[0]
                if not table_name.replace("_", "").isalnum() or not pk_col.replace("_", "").isalnum():
                    continue
                try:
                    with conn.begin_nested():
                        seq_name = conn.execute(
                            text("SELECT pg_get_serial_sequence(:tbl, :col)"),
                            {"tbl": table_name, "col": pk_col},
                        ).scalar()
                        if seq_name:
                            conn.execute(
                                text(
                                    f'SELECT setval(:seq, '
                                    f'COALESCE((SELECT MAX("{pk_col}") FROM "{table_name}"), 1), '
                                    f'(SELECT COUNT(*) > 0 FROM "{table_name}"))'
                                ),
                                {"seq": seq_name},
                            )
                except Exception:
                    # Nunca abortar el arranque del servidor por una tabla sin secuencia estándar
                    pass


def lock_query(query: Query, db: Session) -> Query:
    """Aplica SELECT ... FOR UPDATE en motores que lo soportan (PostgreSQL/MySQL) para evitar race conditions."""
    bind = db.get_bind()
    if bind is not None and bind.dialect.name != "sqlite":
        return query.with_for_update()
    return query


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
