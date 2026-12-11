from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class Rol(Base):
    __tablename__ = "roles"

    id_rol: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    nombre: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    descripcion: Mapped[str | None] = mapped_column(String(200), nullable=True)
    estado: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Usuario(Base):
    __tablename__ = "usuarios"

    id_usuario: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    nombre_completo: Mapped[str] = mapped_column(String(120), nullable=False)
    usuario_nombre: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    correo: Mapped[str | None] = mapped_column(String(150), unique=True, nullable=True)
    clave_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    id_rol: Mapped[int] = mapped_column(ForeignKey("roles.id_rol"), nullable=False)
    estado: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    token_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    fecha_creacion: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    ultimo_acceso: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    rol: Mapped[Rol] = relationship("Rol")


class ConfiguracionNegocio(Base):
    __tablename__ = "configuracion_negocio"

    id_configuracion: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    nombre_comercial: Mapped[str] = mapped_column(String(150), nullable=False)
    razon_social: Mapped[str] = mapped_column(String(150), nullable=False)
    nit: Mapped[str | None] = mapped_column(String(25), nullable=True)
    nrc: Mapped[str | None] = mapped_column(String(25), nullable=True)
    giro: Mapped[str | None] = mapped_column(String(200), nullable=True)
    cod_actividad: Mapped[str | None] = mapped_column(String(10), nullable=True)
    desc_actividad: Mapped[str | None] = mapped_column(String(200), nullable=True)
    cod_departamento: Mapped[str | None] = mapped_column(String(4), default="14", nullable=True)
    cod_municipio: Mapped[str | None] = mapped_column(String(4), default="20", nullable=True)
    cod_establecimiento_mh: Mapped[str] = mapped_column(String(10), default="M001", nullable=False)
    cod_punto_venta_mh: Mapped[str] = mapped_column(String(10), default="P001", nullable=False)
    dte_ambiente: Mapped[str] = mapped_column(String(4), default="00", nullable=False)
    direccion: Mapped[str] = mapped_column(String(300), nullable=False)
    telefono: Mapped[str | None] = mapped_column(String(25), nullable=True)
    whatsapp_pedidos: Mapped[str | None] = mapped_column(String(25), nullable=True)
    correo: Mapped[str | None] = mapped_column(String(150), nullable=True)
    horario_atencion: Mapped[str | None] = mapped_column(String(150), nullable=True)
    logo_url: Mapped[str | None] = mapped_column(String(500), nullable=True)

    simbolo_moneda: Mapped[str] = mapped_column(String(10), default="$", nullable=False)
    porcentaje_iva: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("13.00"), nullable=False)
    margen_ganancia_default: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("30.00"), nullable=False)
    fondo_inicial_default: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("50.00"), nullable=False)
    stock_minimo_default: Mapped[Decimal] = mapped_column(Numeric(18, 3), default=Decimal("3.000"), nullable=False)
    max_descuento_cajero_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("10.00"), nullable=False)
    dias_vigencia_cotizacion: Mapped[int] = mapped_column(Integer, default=7, nullable=False)
    habilitar_cxc: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    habilitar_dte: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    impresora_termica_nombre: Mapped[str | None] = mapped_column(String(150), nullable=True)
    ancho_ticket_mm: Mapped[int] = mapped_column(Integer, default=80, nullable=False)
    cortar_papel: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    abrir_gaveta: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    mensaje_pie_ticket: Mapped[str | None] = mapped_column(String(300), nullable=True)

    tarifa_envio_local: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"), nullable=False)
    monto_envio_gratis: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    tiempo_preparacion_pickup: Mapped[str | None] = mapped_column(String(100), nullable=True)
    banco_transferencia: Mapped[str | None] = mapped_column(String(100), nullable=True)
    numero_cuenta_banco: Mapped[str | None] = mapped_column(String(60), nullable=True)
    titular_cuenta_banco: Mapped[str | None] = mapped_column(String(150), nullable=True)
    wompi_habilitado: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    wompi_ambiente: Mapped[str] = mapped_column(String(20), default="PRUEBAS", nullable=False)


class Categoria(Base):
    __tablename__ = "categorias"

    id_categoria: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    nombre: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    slug: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    descripcion: Mapped[str | None] = mapped_column(String(255), nullable=True)
    icono: Mapped[str | None] = mapped_column(String(60), nullable=True)
    orden_web: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    estado: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Marca(Base):
    __tablename__ = "marcas"

    id_marca: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    nombre: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    estado: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class UnidadMedida(Base):
    __tablename__ = "unidades_medida"

    id_unidad: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    nombre: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    abreviatura: Mapped[str] = mapped_column(String(15), unique=True, nullable=False)
    permite_decimales: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    estado: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Proveedor(Base):
    __tablename__ = "proveedores"

    id_proveedor: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    nombre: Mapped[str] = mapped_column(String(150), nullable=False)
    nit: Mapped[str | None] = mapped_column(String(25), nullable=True)
    nrc: Mapped[str | None] = mapped_column(String(25), nullable=True)
    contacto_nombre: Mapped[str | None] = mapped_column(String(120), nullable=True)
    telefono: Mapped[str | None] = mapped_column(String(25), nullable=True)
    correo: Mapped[str | None] = mapped_column(String(150), nullable=True)
    direccion: Mapped[str | None] = mapped_column(String(300), nullable=True)
    dias_credito: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    estado: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Producto(Base):
    __tablename__ = "productos"

    id_producto: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sku_interno: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    codigo_barras: Mapped[str | None] = mapped_column(String(50), unique=True, nullable=True)
    nombre: Mapped[str] = mapped_column(String(180), nullable=False)
    slug: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    descripcion: Mapped[str | None] = mapped_column(Text, nullable=True)
    especificaciones_tecnicas: Mapped[str | None] = mapped_column(Text, nullable=True)

    id_categoria: Mapped[int] = mapped_column(ForeignKey("categorias.id_categoria"), nullable=False)
    id_marca: Mapped[int | None] = mapped_column(ForeignKey("marcas.id_marca"), nullable=True)
    id_proveedor_principal: Mapped[int | None] = mapped_column(ForeignKey("proveedores.id_proveedor"), nullable=True)

    id_unidad_base: Mapped[int] = mapped_column(ForeignKey("unidades_medida.id_unidad"), nullable=False)
    id_unidad_empaque: Mapped[int | None] = mapped_column(ForeignKey("unidades_medida.id_unidad"), nullable=True)
    es_granel: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    cantidad_por_empaque: Mapped[Decimal | None] = mapped_column(Numeric(18, 3), nullable=True)

    precio_compra: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=Decimal("0.0000"), nullable=False)
    precio_detalle: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=Decimal("0.0000"), nullable=False)
    precio_caja: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    precio_mayoreo: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    cantidad_minima_mayoreo: Mapped[Decimal | None] = mapped_column(Numeric(18, 3), nullable=True)

    stock_actual: Mapped[Decimal] = mapped_column(Numeric(18, 3), default=Decimal("0.000"), nullable=False)
    stock_reservado_web: Mapped[Decimal] = mapped_column(Numeric(18, 3), default=Decimal("0.000"), nullable=False)
    stock_minimo: Mapped[Decimal] = mapped_column(Numeric(18, 3), default=Decimal("3.000"), nullable=False)

    imagen_principal_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    es_destacado: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    visible_web: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    estado: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    fecha_creacion: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    fecha_actualizacion: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )

    categoria: Mapped[Categoria] = relationship("Categoria")
    marca: Mapped[Marca | None] = relationship("Marca")
    unidad_base: Mapped[UnidadMedida] = relationship("UnidadMedida", foreign_keys=[id_unidad_base])
    unidad_empaque: Mapped[UnidadMedida | None] = relationship("UnidadMedida", foreign_keys=[id_unidad_empaque])


class KardexInventario(Base):
    __tablename__ = "kardex_inventario"

    id_kardex: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_producto: Mapped[int] = mapped_column(ForeignKey("productos.id_producto"), nullable=False)
    id_usuario: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id_usuario"), nullable=True)
    tipo_movimiento: Mapped[str] = mapped_column(String(30), nullable=False)
    referencia_documento: Mapped[str | None] = mapped_column(String(60), nullable=True)
    cantidad_movimiento: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    costo_unitario: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=Decimal("0.0000"), nullable=False)
    saldo_anterior: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    saldo_resultante: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    observacion: Mapped[str | None] = mapped_column(String(300), nullable=True)
    fecha_hora: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, server_default=func.now(), nullable=False)

    producto: Mapped[Producto] = relationship("Producto")


class Compra(Base):
    __tablename__ = "compras"

    id_compra: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_proveedor: Mapped[int] = mapped_column(ForeignKey("proveedores.id_proveedor"), nullable=False)
    id_usuario: Mapped[int] = mapped_column(ForeignKey("usuarios.id_usuario"), nullable=False)
    numero_factura: Mapped[str] = mapped_column(String(60), nullable=False)
    tipo_documento: Mapped[str] = mapped_column(String(20), default="CCF", nullable=False)
    condicion_pago: Mapped[str] = mapped_column(String(20), default="Contado", nullable=False)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"), nullable=False)
    iva: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"), nullable=False)
    total: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"), nullable=False)
    estado: Mapped[str] = mapped_column(String(20), default="Completada", nullable=False)
    observaciones: Mapped[str | None] = mapped_column(String(300), nullable=True)
    fecha_compra: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, server_default=func.now(), nullable=False)

    proveedor: Mapped[Proveedor] = relationship("Proveedor")
    detalles: Mapped[list["DetalleCompra"]] = relationship("DetalleCompra", back_populates="compra")


class DetalleCompra(Base):
    __tablename__ = "detalle_compras"

    id_detalle_compra: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_compra: Mapped[int] = mapped_column(ForeignKey("compras.id_compra"), nullable=False)
    id_producto: Mapped[int] = mapped_column(ForeignKey("productos.id_producto"), nullable=False)
    presentacion: Mapped[str] = mapped_column(String(20), default="Base", nullable=False)
    cantidad_ingresada: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    cantidad_unidades_base: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    costo_unitario_base: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)

    compra: Mapped[Compra] = relationship("Compra", back_populates="detalles")


class CuentaPorPagar(Base):
    __tablename__ = "cuentas_por_pagar"

    id_cxp: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_compra: Mapped[int] = mapped_column(ForeignKey("compras.id_compra"), unique=True, nullable=False)
    id_proveedor: Mapped[int] = mapped_column(ForeignKey("proveedores.id_proveedor"), nullable=False)
    monto_total: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    monto_pagado: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"), nullable=False)
    saldo_pendiente: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    fecha_emision: Mapped[date] = mapped_column(Date, nullable=False)
    fecha_vencimiento: Mapped[date] = mapped_column(Date, nullable=False)
    estado: Mapped[str] = mapped_column(String(20), default="Pendiente", nullable=False)

    proveedor: Mapped[Proveedor] = relationship("Proveedor")
    compra: Mapped[Compra] = relationship("Compra")


class PagoProveedor(Base):
    __tablename__ = "pagos_proveedores"

    id_pago_prov: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_cxp: Mapped[int] = mapped_column(ForeignKey("cuentas_por_pagar.id_cxp"), nullable=False)
    id_usuario: Mapped[int] = mapped_column(ForeignKey("usuarios.id_usuario"), nullable=False)
    monto: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    metodo_pago: Mapped[str] = mapped_column(String(30), default="Transferencia", nullable=False)
    referencia: Mapped[str | None] = mapped_column(String(100), nullable=True)
    notas: Mapped[str | None] = mapped_column(String(300), nullable=True)
    fecha_pago: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)


class CambioPrecio(Base):
    __tablename__ = "cambios_precios"

    id_cambio_precio: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_producto: Mapped[int] = mapped_column(ForeignKey("productos.id_producto"), nullable=False)
    id_compra: Mapped[int | None] = mapped_column(ForeignKey("compras.id_compra"), nullable=True)
    id_usuario_solicita: Mapped[int] = mapped_column(ForeignKey("usuarios.id_usuario"), nullable=False)
    id_usuario_autoriza: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id_usuario"), nullable=True)
    costo_anterior: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    costo_nuevo: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    precio_detalle_anterior: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    precio_detalle_sugerido: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    precio_detalle_aprobado: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    precio_caja_anterior: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    precio_caja_aprobado: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    estado: Mapped[str] = mapped_column(String(20), default="Pendiente", nullable=False)
    motivo: Mapped[str | None] = mapped_column(String(300), nullable=True)
    fecha_solicitud: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    fecha_resolucion: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    producto: Mapped[Producto] = relationship("Producto")


class Cliente(Base):
    __tablename__ = "clientes"

    id_cliente: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    nombre: Mapped[str] = mapped_column(String(150), nullable=False)
    nombre_comercial: Mapped[str | None] = mapped_column(String(150), nullable=True)
    tipo_documento: Mapped[str] = mapped_column(String(25), default="ConsumidorFinal", nullable=False)
    # Catálogo CAT-022 Hacienda SV: 36=NIT, 13=DUI, 02=CarnetResidente, 03=Pasaporte, 37=Otro
    tipo_documento_mh: Mapped[str | None] = mapped_column(String(4), nullable=True)
    documento: Mapped[str | None] = mapped_column(String(30), nullable=True)
    nrc: Mapped[str | None] = mapped_column(String(25), nullable=True)
    giro: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # Catálogo CAT-019 (Actividad Económica) y CAT-012 / CAT-013 (Departamento / Municipio SV)
    cod_actividad: Mapped[str | None] = mapped_column(String(10), nullable=True)
    desc_actividad: Mapped[str | None] = mapped_column(String(200), nullable=True)
    cod_departamento: Mapped[str | None] = mapped_column(String(4), nullable=True)
    cod_municipio: Mapped[str | None] = mapped_column(String(4), nullable=True)
    es_contribuyente: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    telefono: Mapped[str | None] = mapped_column(String(25), nullable=True)
    correo: Mapped[str | None] = mapped_column(String(150), unique=True, nullable=True)
    direccion: Mapped[str | None] = mapped_column(String(300), nullable=True)
    # Cuenta E-Commerce (nulo para clientes creados únicamente en mostrador POS)
    clave_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    token_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    fecha_registro_web: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    permite_credito: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    limite_credito: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"), nullable=False)
    dias_credito: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    estado: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class CorteCaja(Base):
    __tablename__ = "cortes_caja"

    id_corte: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_usuario: Mapped[int] = mapped_column(ForeignKey("usuarios.id_usuario"), nullable=False)
    monto_inicial: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("50.00"), nullable=False)
    total_ventas_efectivo: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"), nullable=False)
    total_ventas_tarjeta: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"), nullable=False)
    total_ventas_transferencia: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"), nullable=False)
    efectivo_esperado: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"), nullable=False)
    monto_fisico_contado: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    diferencia: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"), nullable=False)
    detalle_arqueo_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    fecha_apertura: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    fecha_cierre: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    estado: Mapped[str] = mapped_column(String(20), default="Abierta", nullable=False)

    usuario: Mapped[Usuario] = relationship("Usuario")


class MovimientoCaja(Base):
    __tablename__ = "movimientos_caja"

    id_movimiento: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_corte: Mapped[int] = mapped_column(ForeignKey("cortes_caja.id_corte"), nullable=False)
    id_usuario: Mapped[int] = mapped_column(ForeignKey("usuarios.id_usuario"), nullable=False)
    id_usuario_autoriza: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id_usuario"), nullable=True)
    tipo: Mapped[str] = mapped_column(String(20), nullable=False)
    monto: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    motivo: Mapped[str] = mapped_column(String(300), nullable=False)
    fecha_hora: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, server_default=func.now(), nullable=False)


class Venta(Base):
    __tablename__ = "ventas"

    id_venta: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    uuid_operacion: Mapped[str] = mapped_column(String(36), unique=True, nullable=False)
    num_comprobante: Mapped[str] = mapped_column(String(35), unique=True, nullable=False)
    origen: Mapped[str] = mapped_column(String(20), default="POS", nullable=False)
    tipo_comprobante: Mapped[str] = mapped_column(String(20), default="Ticket", nullable=False)
    metodo_pago: Mapped[str] = mapped_column(String(25), default="Efectivo", nullable=False)
    detalle_pagos_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    id_corte: Mapped[int | None] = mapped_column(ForeignKey("cortes_caja.id_corte"), nullable=True)
    id_usuario: Mapped[int] = mapped_column(ForeignKey("usuarios.id_usuario"), nullable=False)
    id_cliente: Mapped[int] = mapped_column(ForeignKey("clientes.id_cliente"), default=1, nullable=False)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"), nullable=False)
    impuesto: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"), nullable=False)
    descuento: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"), nullable=False)
    total: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"), nullable=False)
    monto_pagado: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"), nullable=False)
    cambio: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"), nullable=False)
    estado: Mapped[str] = mapped_column(String(20), default="Completada", nullable=False)
    motivo_anulacion: Mapped[str | None] = mapped_column(String(300), nullable=True)
    id_usuario_anula: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id_usuario"), nullable=True)
    # Trazabilidad Facturación Electrónica DTE (Ministerio de Hacienda El Salvador / API FEL-SV 2.0)
    dte_tipo: Mapped[str | None] = mapped_column(String(4), nullable=True)
    dte_id_remoto: Mapped[str | None] = mapped_column(String(64), nullable=True)
    dte_codigo_generacion: Mapped[str | None] = mapped_column(String(36), unique=True, nullable=True)
    dte_numero_control: Mapped[str | None] = mapped_column(String(40), unique=True, nullable=True)
    dte_sello_recibido: Mapped[str | None] = mapped_column(String(80), nullable=True)
    dte_estado: Mapped[str] = mapped_column(String(30), default="NO_APLICA", nullable=False)
    dte_pdf_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    dte_json_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    dte_ticket_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    dte_fecha_procesamiento: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    dte_respuesta_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    id_venta_referencia: Mapped[int | None] = mapped_column(ForeignKey("ventas.id_venta"), nullable=True)
    bien_titulo_remision: Mapped[str | None] = mapped_column(String(4), nullable=True)
    fecha_hora: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, server_default=func.now(), nullable=False)

    detalles: Mapped[list["DetalleVenta"]] = relationship("DetalleVenta", back_populates="venta")
    cliente: Mapped[Cliente] = relationship("Cliente")


class DetalleVenta(Base):
    __tablename__ = "detalle_ventas"

    id_detalle: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_venta: Mapped[int] = mapped_column(ForeignKey("ventas.id_venta"), nullable=False)
    id_producto: Mapped[int] = mapped_column(ForeignKey("productos.id_producto"), nullable=False)
    presentacion: Mapped[str] = mapped_column(String(20), default="Detalle", nullable=False)
    cantidad_vendida: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    cantidad_unidades_base: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    precio_unitario: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    costo_unitario_base: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=Decimal("0.0000"), nullable=False)
    descuento: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"), nullable=False)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)

    venta: Mapped[Venta] = relationship("Venta", back_populates="detalles")
    producto: Mapped[Producto] = relationship("Producto")


class Cotizacion(Base):
    __tablename__ = "cotizaciones"

    id_cotizacion: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    num_cotizacion: Mapped[str] = mapped_column(String(35), unique=True, nullable=False)
    id_usuario: Mapped[int] = mapped_column(ForeignKey("usuarios.id_usuario"), nullable=False)
    id_cliente: Mapped[int | None] = mapped_column(ForeignKey("clientes.id_cliente"), nullable=True)
    cliente_nombre_libre: Mapped[str | None] = mapped_column(String(150), nullable=True)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"), nullable=False)
    descuento: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"), nullable=False)
    total: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"), nullable=False)
    fecha_emision: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    fecha_vencimiento: Mapped[date] = mapped_column(Date, nullable=False)
    estado: Mapped[str] = mapped_column(String(20), default="Activa", nullable=False)
    id_venta_generada: Mapped[int | None] = mapped_column(ForeignKey("ventas.id_venta"), nullable=True)
    observaciones: Mapped[str | None] = mapped_column(String(300), nullable=True)

    detalles: Mapped[list["DetalleCotizacion"]] = relationship("DetalleCotizacion", back_populates="cotizacion")


class DetalleCotizacion(Base):
    __tablename__ = "detalle_cotizaciones"

    id_detalle_cot: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_cotizacion: Mapped[int] = mapped_column(ForeignKey("cotizaciones.id_cotizacion"), nullable=False)
    id_producto: Mapped[int] = mapped_column(ForeignKey("productos.id_producto"), nullable=False)
    presentacion: Mapped[str] = mapped_column(String(20), default="Detalle", nullable=False)
    cantidad_vendida: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    cantidad_unidades_base: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    precio_unitario: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    descuento: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"), nullable=False)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)

    cotizacion: Mapped[Cotizacion] = relationship("Cotizacion", back_populates="detalles")
    producto: Mapped[Producto] = relationship("Producto")


class PedidoWeb(Base):
    __tablename__ = "pedidos_web"

    id_pedido_web: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    codigo_pedido: Mapped[str] = mapped_column(String(35), unique=True, nullable=False)
    id_cliente: Mapped[int | None] = mapped_column(ForeignKey("clientes.id_cliente"), nullable=True)
    cliente_nombre: Mapped[str] = mapped_column(String(150), nullable=False)
    cliente_telefono: Mapped[str] = mapped_column(String(25), nullable=False)
    cliente_correo: Mapped[str | None] = mapped_column(String(150), nullable=True)
    tipo_entrega: Mapped[str] = mapped_column(String(25), default="RetiroTienda", nullable=False)
    tipo_comprobante: Mapped[str] = mapped_column(String(20), default="Factura", nullable=False)
    direccion_entrega: Mapped[str | None] = mapped_column(String(300), nullable=True)
    referencia_ubicacion: Mapped[str | None] = mapped_column(String(250), nullable=True)
    metodo_pago: Mapped[str] = mapped_column(String(25), default="ContraEntrega", nullable=False)
    referencia_pago_pasarela: Mapped[str | None] = mapped_column(String(120), nullable=True)
    url_pago_wompi: Mapped[str | None] = mapped_column(String(500), nullable=True)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"), nullable=False)
    costo_envio: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"), nullable=False)
    total: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"), nullable=False)
    estado_pago: Mapped[str] = mapped_column(String(20), default="Pendiente", nullable=False)
    estado_pedido: Mapped[str] = mapped_column(String(20), default="Nuevo", nullable=False)
    id_venta: Mapped[int | None] = mapped_column(ForeignKey("ventas.id_venta"), nullable=True)
    notas_cliente: Mapped[str | None] = mapped_column(String(400), nullable=True)
    reserva_expira_en: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    preparado_por: Mapped[str | None] = mapped_column(String(120), nullable=True)
    fecha_preparacion: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    despachado_por: Mapped[str | None] = mapped_column(String(120), nullable=True)
    fecha_despacho: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    entregado_por: Mapped[str | None] = mapped_column(String(120), nullable=True)
    fecha_entrega: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    recibido_por: Mapped[str | None] = mapped_column(String(120), nullable=True)
    fecha_creacion: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, server_default=func.now(), nullable=False)
    fecha_actualizacion: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )

    detalles: Mapped[list["DetallePedidoWeb"]] = relationship("DetallePedidoWeb", back_populates="pedido")
    historial: Mapped[list["PedidoWebHistorial"]] = relationship(
        "PedidoWebHistorial",
        back_populates="pedido",
        order_by="PedidoWebHistorial.fecha_hora.asc()",
    )


class PedidoWebHistorial(Base):
    """Bitácora auditable de cada transición de estado de un Pedido Web (quién preparó, despachó, entregó)."""
    __tablename__ = "pedidos_web_historial"

    id_historial: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_pedido_web: Mapped[int] = mapped_column(ForeignKey("pedidos_web.id_pedido_web"), nullable=False, index=True)
    estado_anterior: Mapped[str | None] = mapped_column(String(25), nullable=True)
    estado_nuevo: Mapped[str] = mapped_column(String(25), nullable=False)
    id_usuario: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id_usuario"), nullable=True)
    usuario_nombre: Mapped[str] = mapped_column(String(120), nullable=False)
    rol_usuario: Mapped[str | None] = mapped_column(String(40), nullable=True)
    responsable_operativo: Mapped[str | None] = mapped_column(String(120), nullable=True)
    observacion: Mapped[str | None] = mapped_column(String(350), nullable=True)
    fecha_hora: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, server_default=func.now(), nullable=False)

    pedido: Mapped[PedidoWeb] = relationship("PedidoWeb", back_populates="historial")


class DetallePedidoWeb(Base):
    __tablename__ = "detalle_pedidos_web"

    id_detalle_web: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_pedido_web: Mapped[int] = mapped_column(ForeignKey("pedidos_web.id_pedido_web"), nullable=False)
    id_producto: Mapped[int] = mapped_column(ForeignKey("productos.id_producto"), nullable=False)
    presentacion: Mapped[str] = mapped_column(String(20), default="Detalle", nullable=False)
    cantidad: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    cantidad_unidades_base: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    precio_unitario: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)

    pedido: Mapped[PedidoWeb] = relationship("PedidoWeb", back_populates="detalles")
    producto: Mapped[Producto] = relationship("Producto")


class SesionConteo(Base):
    __tablename__ = "sesiones_conteo"

    id_sesion_conteo: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    codigo_conteo: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    descripcion: Mapped[str] = mapped_column(String(200), nullable=False)
    id_usuario_responsable: Mapped[int] = mapped_column(ForeignKey("usuarios.id_usuario"), nullable=False)
    id_usuario_admin_aprueba: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id_usuario"), nullable=True)
    id_categoria_filtro: Mapped[int | None] = mapped_column(ForeignKey("categorias.id_categoria"), nullable=True)
    estado: Mapped[str] = mapped_column(String(20), default="Abierta", nullable=False)
    total_items_auditados: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    diferencia_neta_unidades: Mapped[Decimal] = mapped_column(Numeric(18, 3), default=Decimal("0.000"), nullable=False)
    total_faltante_dinero: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=Decimal("0.0000"), nullable=False)
    total_sobrante_dinero: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=Decimal("0.0000"), nullable=False)
    observaciones: Mapped[str | None] = mapped_column(String(500), nullable=True)
    fecha_inicio: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    fecha_cierre: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    fecha_aplicacion: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    detalles: Mapped[list["DetalleConteo"]] = relationship("DetalleConteo", back_populates="sesion")
    categoria: Mapped[Categoria | None] = relationship("Categoria")


class DetalleConteo(Base):
    __tablename__ = "detalle_conteos"

    id_detalle_conteo: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_sesion_conteo: Mapped[int] = mapped_column(ForeignKey("sesiones_conteo.id_sesion_conteo"), nullable=False)
    id_producto: Mapped[int] = mapped_column(ForeignKey("productos.id_producto"), nullable=False)
    stock_sistema: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    cantidad_fisica: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    diferencia_unidades: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    costo_unitario: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    diferencia_monetaria: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    estado_item: Mapped[str] = mapped_column(String(20), nullable=False)
    observacion: Mapped[str | None] = mapped_column(String(300), nullable=True)
    fecha_hora_registro: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    sesion: Mapped[SesionConteo] = relationship("SesionConteo", back_populates="detalles")
    producto: Mapped[Producto] = relationship("Producto")


class Merma(Base):
    __tablename__ = "mermas"

    id_merma: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_producto: Mapped[int] = mapped_column(ForeignKey("productos.id_producto"), nullable=False)
    id_usuario_autoriza: Mapped[int] = mapped_column(ForeignKey("usuarios.id_usuario"), nullable=False)
    id_usuario_registra: Mapped[int] = mapped_column(ForeignKey("usuarios.id_usuario"), nullable=False)
    cantidad: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    costo_unitario: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    costo_total: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    tipo: Mapped[str] = mapped_column(String(30), default="Averia", nullable=False)
    motivo: Mapped[str] = mapped_column(String(300), nullable=False)
    fecha_hora: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, server_default=func.now(), nullable=False)

    producto: Mapped[Producto] = relationship("Producto")


class CuentaPorCobrar(Base):
    __tablename__ = "cuentas_por_cobrar"

    id_cxc: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_venta: Mapped[int] = mapped_column(ForeignKey("ventas.id_venta"), unique=True, nullable=False)
    id_cliente: Mapped[int] = mapped_column(ForeignKey("clientes.id_cliente"), nullable=False)
    monto_total: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    monto_pagado: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"), nullable=False)
    saldo_pendiente: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    fecha_emision: Mapped[date] = mapped_column(Date, nullable=False)
    fecha_vencimiento: Mapped[date] = mapped_column(Date, nullable=False)
    estado: Mapped[str] = mapped_column(String(20), default="Pendiente", nullable=False)

    cliente: Mapped[Cliente] = relationship("Cliente")
    venta: Mapped[Venta] = relationship("Venta")


class AbonoCxc(Base):
    __tablename__ = "abonos_cxc"

    id_abono: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_cxc: Mapped[int] = mapped_column(ForeignKey("cuentas_por_cobrar.id_cxc"), nullable=False)
    id_corte: Mapped[int | None] = mapped_column(ForeignKey("cortes_caja.id_corte"), nullable=True)
    id_usuario: Mapped[int] = mapped_column(ForeignKey("usuarios.id_usuario"), nullable=False)
    monto: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    metodo_pago: Mapped[str] = mapped_column(String(25), default="Efectivo", nullable=False)
    referencia: Mapped[str | None] = mapped_column(String(100), nullable=True)
    notas: Mapped[str | None] = mapped_column(String(300), nullable=True)
    es_anticipo_inicial: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    fecha_hora: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)


class BitacoraAuditoria(Base):
    __tablename__ = "bitacora_auditoria"

    id_bitacora: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_usuario: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id_usuario"), nullable=True)
    usuario_nombre: Mapped[str] = mapped_column(String(80), nullable=False)
    accion: Mapped[str] = mapped_column(String(60), nullable=False)
    entidad: Mapped[str] = mapped_column(String(60), nullable=False)
    id_entidad: Mapped[str | None] = mapped_column(String(60), nullable=True)
    detalle_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ip_origen: Mapped[str | None] = mapped_column(String(64), nullable=True)
    fecha_hora: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)


class EnlacePagoWompi(Base):
    """Registro unificado de Enlaces de Pago Wompi El Salvador (Web, POS mostrador y abonos CxC)."""
    __tablename__ = "enlaces_pago_wompi"

    id_enlace_local: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    referencia_comercio: Mapped[str] = mapped_column(String(60), unique=True, nullable=False)
    origen: Mapped[str] = mapped_column(String(15), default="POS", nullable=False)
    id_pedido_web: Mapped[int | None] = mapped_column(ForeignKey("pedidos_web.id_pedido_web"), nullable=True)
    id_venta: Mapped[int | None] = mapped_column(ForeignKey("ventas.id_venta"), nullable=True)
    id_usuario: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id_usuario"), nullable=True)
    id_cliente: Mapped[int | None] = mapped_column(ForeignKey("clientes.id_cliente"), nullable=True)
    monto: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    descripcion: Mapped[str] = mapped_column(String(200), nullable=False)
    telefono_cliente: Mapped[str | None] = mapped_column(String(25), nullable=True)
    wompi_id_enlace: Mapped[str | None] = mapped_column(String(60), nullable=True)
    url_enlace: Mapped[str] = mapped_column(String(500), nullable=False)
    url_qr: Mapped[str | None] = mapped_column(String(500), nullable=True)
    url_whatsapp: Mapped[str | None] = mapped_column(String(700), nullable=True)
    estado: Mapped[str] = mapped_column(String(20), default="Pendiente", nullable=False)
    wompi_id_transaccion: Mapped[str | None] = mapped_column(String(120), nullable=True)
    esta_productivo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    fecha_creacion: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, server_default=func.now(), nullable=False)
    fecha_pago: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
