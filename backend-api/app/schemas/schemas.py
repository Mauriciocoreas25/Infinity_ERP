from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrictInModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


# === AUTH ===
class LoginRequest(StrictInModel):
    usuario_nombre: str = Field(..., min_length=1, max_length=50)
    clave: str = Field(..., min_length=1, max_length=72)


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


class ProductoCreate(StrictInModel):
    sku_interno: str | None = Field(default=None, max_length=50)
    codigo_barras: str | None = Field(default=None, max_length=50)
    nombre: str = Field(..., min_length=2, max_length=180)
    descripcion: str | None = Field(default=None, max_length=2000)
    especificaciones_tecnicas: str | None = Field(default=None, max_length=2000)
    id_categoria: int = Field(..., ge=1)
    id_marca: int | None = Field(default=None, ge=1)
    id_unidad_base: int = Field(..., ge=1)
    id_unidad_empaque: int | None = Field(default=None, ge=1)
    es_granel: bool = False
    cantidad_por_empaque: Decimal | None = Field(default=None, gt=0)
    precio_compra: Decimal = Field(default=Decimal("0.0000"), ge=0)
    precio_detalle: Decimal = Field(..., ge=0)
    precio_caja: Decimal | None = Field(default=None, ge=0)
    precio_mayoreo: Decimal | None = Field(default=None, ge=0)
    stock_actual: Decimal = Field(default=Decimal("0.000"), ge=0)
    stock_minimo: Decimal = Field(default=Decimal("3.000"), ge=0)
    imagen_principal_url: str | None = Field(default=None, max_length=500)
    es_destacado: bool = False
    visible_web: bool = True

    @field_validator("imagen_principal_url")
    @classmethod
    def validate_image_url(cls, v: str | None) -> str | None:
        if v is None:
            return None
        clean = v.strip()
        if not clean:
            return None
        parsed = urlparse(clean)
        if parsed.scheme not in ("https", "http") or not parsed.netloc:
            raise ValueError("La URL de la imagen debe ser http:// o https:// válida.")
        return clean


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
    estado: bool = True


class CambiarEstadoIn(StrictInModel):
    estado: bool


class ProductoWebOut(BaseModel):
    """Esquema público para E-Commerce: nunca expone precio_compra, stock_actual, reservado ni mínimo."""
    id_producto: int
    sku_interno: str
    nombre: str
    slug: str
    descripcion: str | None
    especificaciones_tecnicas: str | None
    id_categoria: int
    categoria_nombre: str
    id_marca: int | None
    marca_nombre: str | None
    unidad_base_nombre: str
    unidad_base_abrev: str
    unidad_empaque_nombre: str | None = None
    es_granel: bool
    cantidad_por_empaque: Decimal | None
    precio_detalle: Decimal
    precio_caja: Decimal | None
    stock_disponible: Decimal
    estado_stock: str
    imagen_principal_url: str | None
    es_destacado: bool


# === POS & CAJA ===
class AbrirCajaRequest(StrictInModel):
    monto_inicial: Decimal = Field(default=Decimal("50.00"), ge=0, le=Decimal("100000.00"))


class MovimientoCajaRequest(StrictInModel):
    tipo: Literal["Ingreso", "Egreso", "Retiro", "Gasto"]
    monto: Decimal = Field(..., gt=0, le=Decimal("100000.00"))
    motivo: str = Field(..., min_length=3, max_length=300)


class CerrarCajaRequest(StrictInModel):
    monto_fisico_contado: Decimal = Field(..., ge=0, le=Decimal("1000000.00"))
    detalle_arqueo_json: dict[str, int] | None = None

    @field_validator("detalle_arqueo_json")
    @classmethod
    def validate_arqueo(cls, v: dict[str, int] | None) -> dict[str, int] | None:
        if v is None:
            return None
        if len(v) > 30:
            raise ValueError("Detalle de arqueo demasiado grande.")
        for k, qty in v.items():
            if len(k) > 20 or qty < 0 or qty > 100000:
                raise ValueError("Valores inválidos en detalle_arqueo_json.")
        return v


class DetallePagosMixto(StrictInModel):
    efectivo: Decimal = Field(default=Decimal("0.00"), ge=0, le=Decimal("1000000.00"))
    tarjeta: Decimal = Field(default=Decimal("0.00"), ge=0, le=Decimal("1000000.00"))
    transferencia: Decimal = Field(default=Decimal("0.00"), ge=0, le=Decimal("1000000.00"))


class DetalleVentaIn(StrictInModel):
    id_producto: int = Field(..., ge=1)
    presentacion: Literal["Detalle", "Caja", "Mayoreo"] = "Detalle"
    cantidad_vendida: Decimal = Field(..., gt=0, le=Decimal("100000.000"))
    descuento: Decimal = Field(default=Decimal("0.00"), ge=0, le=Decimal("1000000.00"))


class CrearVentaRequest(StrictInModel):
    uuid_operacion: str | None = Field(default=None, max_length=36)
    origen: Literal["POS", "POS_OFFLINE", "WEB"] = "POS"
    tipo_comprobante: Literal[
        "Ticket", "NotaVenta", "Factura", "CCF",
        "NotaCredito", "NotaDebito", "Remision", "Anticipo"
    ] = "Ticket"
    metodo_pago: Literal["Efectivo", "Tarjeta", "Transferencia", "Mixto", "Credito", "Wompi"] = "Efectivo"
    detalle_pagos_json: DetallePagosMixto | None = None
    id_cliente: int = Field(default=1, ge=1)
    descuento_global: Decimal = Field(default=Decimal("0.00"), ge=0, le=Decimal("1000000.00"))
    monto_pagado: Decimal = Field(default=Decimal("0.00"), ge=0, le=Decimal("1000000.00"))
    id_venta_referencia: int | None = Field(default=None, ge=1)
    bien_titulo_remision: Literal["01", "02", "03", "04", "05"] | None = None
    id_cotizacion: int | None = Field(default=None, ge=1)
    items: list[DetalleVentaIn] = Field(..., min_length=1, max_length=200)


class AnularVentaRequest(StrictInModel):
    motivo: str = Field(..., min_length=3, max_length=300)


class CrearCotizacionRequest(StrictInModel):
    id_cliente: int | None = Field(default=1, ge=1)
    cliente_nombre_libre: str | None = Field(default=None, max_length=150)
    descuento_global: Decimal = Field(default=Decimal("0.00"), ge=0, le=Decimal("1000000.00"))
    dias_vigencia: int | None = Field(default=None, ge=1, le=90)
    observaciones: str | None = Field(default=None, max_length=300)
    items: list[DetalleVentaIn] = Field(..., min_length=1, max_length=200)


class ConvertirCotizacionRequest(StrictInModel):
    metodo_pago: Literal["Efectivo", "Tarjeta", "Transferencia", "Mixto"] = "Efectivo"
    monto_pagado: Decimal = Field(default=Decimal("0.00"), ge=0, le=Decimal("1000000.00"))


# === COMPRAS, CXP & CAMBIOS DE PRECIO ===
class ProveedorCreate(StrictInModel):
    nombre: str = Field(..., min_length=2, max_length=150)
    nit: str | None = Field(default=None, max_length=25)
    nrc: str | None = Field(default=None, max_length=25)
    contacto_nombre: str | None = Field(default=None, max_length=120)
    telefono: str | None = Field(default=None, max_length=25)
    correo: str | None = Field(default=None, max_length=150)
    direccion: str | None = Field(default=None, max_length=300)
    dias_credito: int = Field(default=0, ge=0, le=365)


class DetalleCompraIn(StrictInModel):
    id_producto: int = Field(..., ge=1)
    presentacion: Literal["Base", "Empaque"] = "Base"
    cantidad_ingresada: Decimal = Field(..., gt=0, le=Decimal("100000.000"))
    costo_unitario: Decimal = Field(..., gt=0, le=Decimal("1000000.0000"))


class CrearCompraRequest(StrictInModel):
    id_proveedor: int = Field(..., ge=1)
    numero_factura: str = Field(..., min_length=1, max_length=60)
    tipo_documento: Literal["CCF", "Factura", "Recibo"] = "CCF"
    condicion_pago: Literal["Contado", "Credito"] = "Contado"
    observaciones: str | None = Field(default=None, max_length=300)
    items: list[DetalleCompraIn] = Field(..., min_length=1, max_length=200)


class PagoProveedorIn(StrictInModel):
    monto: Decimal = Field(..., gt=0, le=Decimal("1000000.00"))
    metodo_pago: Literal["Efectivo", "Transferencia", "Cheque"] = "Transferencia"
    referencia: str | None = Field(default=None, max_length=100)
    notas: str | None = Field(default=None, max_length=300)


class ResolverCambioPrecioIn(StrictInModel):
    aprobar: bool
    precio_detalle_aprobado: Decimal | None = Field(default=None, gt=0)
    precio_caja_aprobado: Decimal | None = Field(default=None, gt=0)
    motivo: str | None = Field(default=None, max_length=300)


# === E-COMMERCE CUENTA DE CLIENTE (DTE-READY) Y PEDIDOS WEB ===
class ClienteRegistroWebIn(StrictInModel):
    nombre: str = Field(..., min_length=3, max_length=150)
    nombre_comercial: str | None = Field(default=None, max_length=150)
    correo: str = Field(..., min_length=5, max_length=150)
    clave: str = Field(..., min_length=10, max_length=72)
    telefono: str = Field(..., min_length=7, max_length=25)
    es_contribuyente: bool = False
    tipo_documento_mh: Literal["13", "36", "02", "03", "37"] | None = "13"
    documento: str | None = Field(default=None, max_length=30)
    nrc: str | None = Field(default=None, max_length=25)
    cod_actividad: str | None = Field(default=None, max_length=10)
    desc_actividad: str | None = Field(default=None, max_length=200)
    cod_departamento: str | None = Field(default="14", max_length=4)
    cod_municipio: str | None = Field(default="20", max_length=4)
    direccion: str | None = Field(default=None, max_length=300)


class ClienteLoginWebIn(StrictInModel):
    correo: str = Field(..., min_length=5, max_length=150)
    clave: str = Field(..., min_length=1, max_length=72)


class ClientePerfilUpdateIn(StrictInModel):
    nombre: str | None = Field(default=None, min_length=3, max_length=150)
    nombre_comercial: str | None = Field(default=None, max_length=150)
    telefono: str | None = Field(default=None, min_length=7, max_length=25)
    es_contribuyente: bool | None = None
    tipo_documento_mh: Literal["13", "36", "02", "03", "37"] | None = None
    documento: str | None = Field(default=None, max_length=30)
    nrc: str | None = Field(default=None, max_length=25)
    cod_actividad: str | None = Field(default=None, max_length=10)
    desc_actividad: str | None = Field(default=None, max_length=200)
    cod_departamento: str | None = Field(default=None, max_length=4)
    cod_municipio: str | None = Field(default=None, max_length=4)
    direccion: str | None = Field(default=None, max_length=300)
    clave_actual: str | None = Field(default=None, max_length=72)
    nueva_clave: str | None = Field(default=None, min_length=10, max_length=72)


class ItemPedidoWebIn(StrictInModel):
    id_producto: int = Field(..., ge=1)
    presentacion: Literal["Detalle", "Caja"] = "Detalle"
    cantidad: Decimal = Field(..., gt=0, le=Decimal("500.000"))


class CrearPedidoWebRequest(StrictInModel):
    cliente_nombre: str | None = Field(default=None, min_length=2, max_length=150)
    cliente_telefono: str | None = Field(default=None, min_length=7, max_length=25)
    cliente_correo: str | None = Field(default=None, max_length=150)
    tipo_comprobante: Literal["Factura", "CCF"] = "Factura"
    tipo_entrega: Literal["RetiroTienda", "EnvioDomicilio"] = "RetiroTienda"
    direccion_entrega: str | None = Field(default=None, max_length=300)
    referencia_ubicacion: str | None = Field(default=None, max_length=250)
    metodo_pago: Literal["ContraEntrega", "Transferencia", "Wompi"] = "ContraEntrega"
    notas_cliente: str | None = Field(default=None, max_length=400)
    items: list[ItemPedidoWebIn] = Field(..., min_length=1, max_length=50)


class ActualizarEstadoPedidoWebIn(StrictInModel):
    estado_pedido: Literal["Nuevo", "Confirmado", "Preparando", "ListoRetiro", "EnRuta", "Entregado", "Cancelado"]
    estado_pago: Literal["Pendiente", "Pagado", "Rechazado", "Reembolsado"] | None = None
    observacion: str | None = Field(default=None, max_length=350)
    responsable_operativo: str | None = Field(default=None, max_length=120)
    recibido_por: str | None = Field(default=None, max_length=120)


class WompiWebhookIn(StrictInModel):
    codigo_pedido: str | None = Field(default=None, max_length=40)
    referencia: str | None = Field(default=None, max_length=40)
    resultadoTransaccion: str = Field(..., min_length=2, max_length=60)
    idTransaccion: str | None = Field(default=None, max_length=120)
    monto: Decimal | None = Field(default=None, gt=0)
