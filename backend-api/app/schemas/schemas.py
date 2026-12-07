from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


# === AUTH ===
class LoginRequest(BaseModel):
    usuario_nombre: str
    clave: str


class UsuarioOut(BaseModel):
    id_usuario: int
    nombre_completo: str
    usuario_nombre: str
    rol: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    usuario: UsuarioOut


# === CATÁLOGO ===
class CategoriaOut(BaseModel):
    id_categoria: int
    nombre: str
    slug: str
    descripcion: str | None = None
    icono: str | None = None
    orden_web: int = 0


class MarcaOut(BaseModel):
    id_marca: int
    nombre: str


class UnidadMedidaOut(BaseModel):
    id_unidad: int
    nombre: str
    abreviatura: str
    permite_decimales: bool


class ProductoCreate(BaseModel):
    sku_interno: str | None = None
    codigo_barras: str | None = None
    nombre: str = Field(..., min_length=2, max_length=180)
    descripcion: str | None = None
    especificaciones_tecnicas: str | None = None
    id_categoria: int
    id_marca: int | None = None
    id_unidad_base: int
    id_unidad_empaque: int | None = None
    es_granel: bool = False
    cantidad_por_empaque: Decimal | None = None
    precio_compra: Decimal = Field(default=Decimal("0.0000"), ge=0)
    precio_detalle: Decimal = Field(..., ge=0)
    precio_caja: Decimal | None = Field(default=None, ge=0)
    precio_mayoreo: Decimal | None = Field(default=None, ge=0)
    stock_actual: Decimal = Field(default=Decimal("0.000"), ge=0)
    stock_minimo: Decimal = Field(default=Decimal("3.000"), ge=0)
    imagen_principal_url: str | None = None
    es_destacado: bool = False
    visible_web: bool = True


class ProductoOut(BaseModel):
    id_producto: int
    sku_interno: str
    codigo_barras: str | None
    nombre: str
    slug: str
    descripcion: str | None
    especificaciones_tecnicas: str | None
    id_categoria: int
    categoria_nombre: str
    id_marca: int | None
    marca_nombre: str | None
    id_unidad_base: int
    unidad_base_nombre: str
    unidad_base_abrev: str
    unidad_empaque_nombre: str | None = None
    es_granel: bool
    cantidad_por_empaque: Decimal | None
    precio_compra: Decimal
    precio_detalle: Decimal
    precio_caja: Decimal | None
    precio_mayoreo: Decimal | None
    stock_actual: Decimal
    stock_reservado_web: Decimal
    stock_disponible: Decimal
    stock_minimo: Decimal
    estado_stock: str
    imagen_principal_url: str | None
    es_destacado: bool
    visible_web: bool


# === POS & CAJA ===
class AbrirCajaRequest(BaseModel):
    monto_inicial: Decimal = Field(default=Decimal("50.00"), ge=0)


class MovimientoCajaRequest(BaseModel):
    tipo: Literal["Ingreso", "Egreso", "Retiro", "Gasto"]
    monto: Decimal = Field(..., gt=0)
    motivo: str = Field(..., min_length=3, max_length=300)


class CerrarCajaRequest(BaseModel):
    monto_fisico_contado: Decimal = Field(..., ge=0)
    detalle_arqueo_json: dict | None = None


class DetalleVentaIn(BaseModel):
    id_producto: int
    presentacion: Literal["Detalle", "Caja", "Mayoreo"] = "Detalle"
    cantidad_vendida: Decimal = Field(..., gt=0)
    descuento: Decimal = Field(default=Decimal("0.00"), ge=0)


class CrearVentaRequest(BaseModel):
    uuid_operacion: str | None = None
    origen: Literal["POS", "POS_OFFLINE", "WEB"] = "POS"
    tipo_comprobante: Literal[
        "Ticket", "NotaVenta", "Factura", "CCF",
        "NotaCredito", "NotaDebito", "Remision", "Anticipo"
    ] = "Ticket"
    metodo_pago: Literal["Efectivo", "Tarjeta", "Transferencia", "Mixto", "Credito", "Wompi"] = "Efectivo"
    detalle_pagos_json: dict | None = None
    id_cliente: int = 1
    descuento_global: Decimal = Field(default=Decimal("0.00"), ge=0)
    monto_pagado: Decimal = Field(default=Decimal("0.00"), ge=0)
    items: list[DetalleVentaIn] = Field(..., min_length=1)


class AnularVentaRequest(BaseModel):
    motivo: str = Field(..., min_length=3, max_length=300)


class CrearCotizacionRequest(BaseModel):
    id_cliente: int | None = 1
    cliente_nombre_libre: str | None = None
    descuento_global: Decimal = Field(default=Decimal("0.00"), ge=0)
    dias_vigencia: int | None = Field(default=None, ge=1, le=90)
    observaciones: str | None = None
    items: list[DetalleVentaIn] = Field(..., min_length=1)


class ConvertirCotizacionRequest(BaseModel):
    metodo_pago: Literal["Efectivo", "Tarjeta", "Transferencia", "Mixto"] = "Efectivo"
    monto_pagado: Decimal = Field(default=Decimal("0.00"), ge=0)


# === COMPRAS, CXP & CAMBIOS DE PRECIO ===
class ProveedorCreate(BaseModel):
    nombre: str = Field(..., min_length=2, max_length=150)
    nit: str | None = None
    nrc: str | None = None
    contacto_nombre: str | None = None
    telefono: str | None = None
    correo: str | None = None
    direccion: str | None = None
    dias_credito: int = Field(default=0, ge=0)


class DetalleCompraIn(BaseModel):
    id_producto: int
    presentacion: Literal["Base", "Empaque"] = "Base"
    cantidad_ingresada: Decimal = Field(..., gt=0)
    costo_unitario: Decimal = Field(..., gt=0)


class CrearCompraRequest(BaseModel):
    id_proveedor: int
    numero_factura: str = Field(..., min_length=1, max_length=60)
    tipo_documento: Literal["CCF", "Factura", "Recibo"] = "CCF"
    condicion_pago: Literal["Contado", "Credito"] = "Contado"
    observaciones: str | None = None
    items: list[DetalleCompraIn] = Field(..., min_length=1)


class PagoProveedorIn(BaseModel):
    monto: Decimal = Field(..., gt=0)
    metodo_pago: Literal["Efectivo", "Transferencia", "Cheque"] = "Transferencia"
    referencia: str | None = None
    notas: str | None = None


class ResolverCambioPrecioIn(BaseModel):
    aprobar: bool
    precio_detalle_aprobado: Decimal | None = Field(default=None, gt=0)
    precio_caja_aprobado: Decimal | None = Field(default=None, gt=0)
    motivo: str | None = None


# === E-COMMERCE PEDIDOS WEB ===
class ItemPedidoWebIn(BaseModel):
    id_producto: int
    presentacion: Literal["Detalle", "Caja"] = "Detalle"
    cantidad: Decimal = Field(..., gt=0)


class CrearPedidoWebRequest(BaseModel):
    cliente_nombre: str = Field(..., min_length=2, max_length=150)
    cliente_telefono: str = Field(..., min_length=7, max_length=25)
    cliente_correo: str | None = None
    tipo_entrega: Literal["RetiroTienda", "EnvioDomicilio"] = "RetiroTienda"
    direccion_entrega: str | None = None
    referencia_ubicacion: str | None = None
    metodo_pago: Literal["ContraEntrega", "Transferencia", "Wompi"] = "ContraEntrega"
    notas_cliente: str | None = None
    items: list[ItemPedidoWebIn] = Field(..., min_length=1)


class ActualizarEstadoPedidoWebIn(BaseModel):
    estado_pedido: Literal["Nuevo", "Confirmado", "Preparando", "ListoRetiro", "EnRuta", "Entregado", "Cancelado"]
    estado_pago: Literal["Pendiente", "Pagado", "Rechazado", "Reembolsado"] | None = None
