using System.Text.Json.Serialization;
using FerreteriaLaCarmenza.Core.Helpers;

namespace FerreteriaLaCarmenza.Core.DTOs;

public sealed class LoginRequestDto
{
    [JsonPropertyName("usuario_nombre")] public string UsuarioNombre { get; set; } = string.Empty;
    [JsonPropertyName("clave")] public string Clave { get; set; } = string.Empty;
}

public sealed class UsuarioDto
{
    [JsonPropertyName("id_usuario")] public int IdUsuario { get; set; }
    [JsonPropertyName("nombre_completo")] public string NombreCompleto { get; set; } = string.Empty;
    [JsonPropertyName("usuario_nombre")] public string UsuarioNombre { get; set; } = string.Empty;
    [JsonPropertyName("rol")] public string Rol { get; set; } = "Cajero";
}

public sealed class LoginResponseDto
{
    [JsonPropertyName("access_token")] public string AccessToken { get; set; } = string.Empty;
    [JsonPropertyName("usuario")] public UsuarioDto Usuario { get; set; } = new();
}

public sealed class CategoriaDto
{
    [JsonPropertyName("id_categoria")] public int IdCategoria { get; set; }
    [JsonPropertyName("nombre")] public string Nombre { get; set; } = string.Empty;
    [JsonPropertyName("slug")] public string Slug { get; set; } = string.Empty;
}

public sealed class UnidadMedidaDto
{
    [JsonPropertyName("id_unidad")] public int IdUnidad { get; set; }
    [JsonPropertyName("nombre")] public string Nombre { get; set; } = string.Empty;
    [JsonPropertyName("abreviatura")] public string Abreviatura { get; set; } = string.Empty;
    [JsonPropertyName("permite_decimales")] public bool PermiteDecimales { get; set; }
}

public sealed class ProductoDto
{
    [JsonPropertyName("id_producto")] public int IdProducto { get; set; }
    [JsonPropertyName("sku_interno")] public string SkuInterno { get; set; } = string.Empty;
    [JsonPropertyName("codigo_barras")] public string? CodigoBarras { get; set; }
    [JsonPropertyName("nombre")] public string Nombre { get; set; } = string.Empty;
    [JsonPropertyName("categoria_nombre")] public string CategoriaNombre { get; set; } = string.Empty;
    [JsonPropertyName("marca_nombre")] public string? MarcaNombre { get; set; }
    [JsonPropertyName("unidad_base_nombre")] public string UnidadBaseNombre { get; set; } = "Unidad";
    [JsonPropertyName("unidad_base_abrev")] public string UnidadBaseAbrev { get; set; } = "UND";
    [JsonPropertyName("unidad_empaque_nombre")] public string? UnidadEmpaqueNombre { get; set; }
    [JsonPropertyName("es_granel")] public bool EsGranel { get; set; }
    [JsonPropertyName("cantidad_por_empaque")] public decimal? CantidadPorEmpaque { get; set; }
    [JsonPropertyName("precio_compra")] public decimal PrecioCompra { get; set; }
    [JsonPropertyName("precio_detalle")] public decimal PrecioDetalle { get; set; }
    [JsonPropertyName("precio_caja")] public decimal? PrecioCaja { get; set; }
    [JsonPropertyName("stock_actual")] public decimal StockActual { get; set; }
    [JsonPropertyName("stock_reservado_web")] public decimal StockReservadoWeb { get; set; }
    [JsonPropertyName("stock_disponible")] public decimal StockDisponible { get; set; }
    [JsonPropertyName("stock_minimo")] public decimal StockMinimo { get; set; }
    [JsonPropertyName("estado_stock")] public string EstadoStock { get; set; } = "NORMAL";
    [JsonPropertyName("imagen_principal_url")] public string? ImagenPrincipalUrl { get; set; }
    [JsonPropertyName("es_destacado")] public bool EsDestacado { get; set; }
    [JsonPropertyName("visible_web")] public bool VisibleWeb { get; set; }
    [JsonPropertyName("estado")] public bool Estado { get; set; } = true;

    public bool SoportaModoCaja => CantidadPorEmpaque.HasValue && CantidadPorEmpaque.Value > 1;
    public decimal PrecioCajaEfectivo =>
        PrecioCaja.HasValue && PrecioCaja.Value > 0
            ? PrecioCaja.Value
            : FinancialRoundingHelper.Round2(PrecioDetalle * (CantidadPorEmpaque ?? 1m));
}

public sealed class CartLineItem
{
    public ProductoDto Producto { get; set; } = new();
    public bool EsModoCaja { get; set; }
    public decimal Cantidad { get; set; } = 1m;
    public decimal Descuento { get; set; } = 0m;

    public string Presentacion => EsModoCaja ? "Caja" : "Detalle";
    public decimal PrecioUnitario => EsModoCaja ? Producto.PrecioCajaEfectivo : Producto.PrecioDetalle;
    public decimal CantidadUnidadesBase => EsModoCaja
        ? FinancialRoundingHelper.Round3(Cantidad * (Producto.CantidadPorEmpaque ?? 1m))
        : FinancialRoundingHelper.Round3(Cantidad);
    public decimal Subtotal => Math.Max(0m, FinancialRoundingHelper.Round2((Cantidad * PrecioUnitario) - Descuento));
}

public sealed class DetalleVentaRequestDto
{
    [JsonPropertyName("id_producto")] public int IdProducto { get; set; }
    [JsonPropertyName("presentacion")] public string Presentacion { get; set; } = "Detalle";
    [JsonPropertyName("cantidad_vendida")] public decimal CantidadVendida { get; set; }
    [JsonPropertyName("descuento")] public decimal Descuento { get; set; }
}

public sealed class CrearVentaRequestDto
{
    [JsonPropertyName("uuid_operacion")] public string UuidOperacion { get; set; } = Guid.NewGuid().ToString();
    [JsonPropertyName("origen")] public string Origen { get; set; } = "POS";
    [JsonPropertyName("tipo_comprobante")] public string TipoComprobante { get; set; } = "Ticket";
    [JsonPropertyName("metodo_pago")] public string MetodoPago { get; set; } = "Efectivo";
    [JsonPropertyName("id_cliente")] public int IdCliente { get; set; } = 1;
    [JsonPropertyName("descuento_global")] public decimal DescuentoGlobal { get; set; }
    [JsonPropertyName("monto_pagado")] public decimal MontoPagado { get; set; }
    [JsonPropertyName("id_venta_referencia")] public int? IdVentaReferencia { get; set; }
    [JsonPropertyName("bien_titulo_remision")] public string? BienTituloRemision { get; set; }
    [JsonPropertyName("id_cotizacion")] public int? IdCotizacion { get; set; }
    [JsonPropertyName("items")] public List<DetalleVentaRequestDto> Items { get; set; } = new();
}

public sealed class EmisorDteDto
{
    [JsonPropertyName("nombre_comercial")] public string NombreComercial { get; set; } = "Ferretería La Carmenza";
    [JsonPropertyName("razon_social")] public string RazonSocial { get; set; } = "Ferretería La Carmenza S.A. de C.V.";
    [JsonPropertyName("nit")] public string Nit { get; set; } = string.Empty;
    [JsonPropertyName("nrc")] public string Nrc { get; set; } = string.Empty;
    [JsonPropertyName("cod_actividad")] public string? CodActividad { get; set; }
    [JsonPropertyName("desc_actividad")] public string? DescActividad { get; set; }
    [JsonPropertyName("direccion")] public string? Direccion { get; set; }
    [JsonPropertyName("telefono")] public string? Telefono { get; set; }
    [JsonPropertyName("correo")] public string? Correo { get; set; }
    [JsonPropertyName("cod_establecimiento_mh")] public string? CodEstablecimientoMh { get; set; }
    [JsonPropertyName("cod_punto_venta_mh")] public string? CodPuntoVentaMh { get; set; }
}

public sealed class ReceptorDteDto
{
    [JsonPropertyName("id_cliente")] public int IdCliente { get; set; } = 1;
    [JsonPropertyName("nombre")] public string Nombre { get; set; } = "Consumidor Final";
    [JsonPropertyName("nombre_comercial")] public string? NombreComercial { get; set; }
    [JsonPropertyName("tipo_documento_mh")] public string? TipoDocumentoMh { get; set; }
    [JsonPropertyName("documento")] public string? Documento { get; set; }
    [JsonPropertyName("nrc")] public string? Nrc { get; set; }
    [JsonPropertyName("desc_actividad")] public string? DescActividad { get; set; }
    [JsonPropertyName("direccion")] public string? Direccion { get; set; }
    [JsonPropertyName("telefono")] public string? Telefono { get; set; }
    [JsonPropertyName("correo")] public string? Correo { get; set; }
}

public sealed class DocRelacionadoDteDto
{
    [JsonPropertyName("id_venta")] public int IdVenta { get; set; }
    [JsonPropertyName("num_comprobante")] public string NumComprobante { get; set; } = string.Empty;
    [JsonPropertyName("dte_tipo")] public string? DteTipo { get; set; }
    [JsonPropertyName("dte_codigo_generacion")] public string? DteCodigoGeneracion { get; set; }
    [JsonPropertyName("dte_numero_control")] public string? DteNumeroControl { get; set; }
    [JsonPropertyName("fecha_emision")] public string? FechaEmision { get; set; }
}

public sealed class VentaCreadaDto
{
    [JsonPropertyName("id_venta")] public int IdVenta { get; set; }
    [JsonPropertyName("uuid_operacion")] public string UuidOperacion { get; set; } = string.Empty;
    [JsonPropertyName("num_comprobante")] public string NumComprobante { get; set; } = string.Empty;
    [JsonPropertyName("tipo_comprobante")] public string TipoComprobante { get; set; } = "Ticket";
    [JsonPropertyName("metodo_pago")] public string MetodoPago { get; set; } = "Efectivo";
    [JsonPropertyName("subtotal")] public decimal Subtotal { get; set; }
    [JsonPropertyName("impuesto")] public decimal Impuesto { get; set; }
    [JsonPropertyName("descuento")] public decimal Descuento { get; set; }
    [JsonPropertyName("total")] public decimal Total { get; set; }
    [JsonPropertyName("monto_pagado")] public decimal MontoPagado { get; set; }
    [JsonPropertyName("monto_abonado")] public decimal MontoAbonado { get; set; }
    [JsonPropertyName("saldo_pendiente")] public decimal SaldoPendiente { get; set; }
    [JsonPropertyName("cambio")] public decimal Cambio { get; set; }
    [JsonPropertyName("dte_tipo")] public string? DteTipo { get; set; }
    [JsonPropertyName("dte_codigo_generacion")] public string? DteCodigoGeneracion { get; set; }
    [JsonPropertyName("dte_numero_control")] public string? DteNumeroControl { get; set; }
    [JsonPropertyName("dte_sello_recibido")] public string? DteSelloRecibido { get; set; }
    [JsonPropertyName("dte_estado")] public string? DteEstado { get; set; }
    [JsonPropertyName("dte_ambiente")] public string? DteAmbiente { get; set; }
    [JsonPropertyName("dte_qr_url")] public string? DteQrUrl { get; set; }
    [JsonPropertyName("dte_error")] public string? DteError { get; set; }
    [JsonPropertyName("dte_pdf_url")] public string? DtePdfUrl { get; set; }
    [JsonPropertyName("dte_ticket_url")] public string? DteTicketUrl { get; set; }
    [JsonPropertyName("dte_json_url")] public string? DteJsonUrl { get; set; }
    [JsonPropertyName("fecha_hora")] public DateTime? FechaHora { get; set; }
    [JsonPropertyName("emisor")] public EmisorDteDto? Emisor { get; set; }
    [JsonPropertyName("receptor")] public ReceptorDteDto? Receptor { get; set; }
    [JsonPropertyName("doc_relacionado")] public DocRelacionadoDteDto? DocRelacionado { get; set; }
    public bool EsOffline { get; set; }
}

public sealed class DashboardKpisDto
{
    [JsonPropertyName("ventas_hoy_cantidad")] public int VentasHoyCantidad { get; set; }
    [JsonPropertyName("ingresos_hoy")] public decimal IngresosHoy { get; set; }
    [JsonPropertyName("utilidad_bruta_hoy")] public decimal UtilidadBrutaHoy { get; set; }
    [JsonPropertyName("alertas_stock_bajo")] public int AlertasStockBajo { get; set; }
    [JsonPropertyName("pedidos_web_pendientes")] public int PedidosWebPendientes { get; set; }
}

public sealed class DesgloseDocumentoCorteDto
{
    [JsonPropertyName("tipo")] public string Tipo { get; set; } = string.Empty;
    [JsonPropertyName("etiqueta")] public string Etiqueta { get; set; } = string.Empty;
    [JsonPropertyName("cantidad")] public int Cantidad { get; set; }
    [JsonPropertyName("total")] public decimal Total { get; set; }
    [JsonPropertyName("rango_del")] public string? RangoDel { get; set; }
    [JsonPropertyName("rango_al")] public string? RangoAl { get; set; }
}

public sealed class DesgloseDteCorteDto
{
    [JsonPropertyName("procesados")] public int Procesados { get; set; }
    [JsonPropertyName("contingencia")] public int Contingencia { get; set; }
    [JsonPropertyName("rechazados")] public int Rechazados { get; set; }
    [JsonPropertyName("sin_dte")] public int SinDte { get; set; }
}

public sealed class MovimientoCajaDetalleDto
{
    [JsonPropertyName("id_movimiento")] public int IdMovimiento { get; set; }
    [JsonPropertyName("codigo")] public string Codigo { get; set; } = string.Empty;
    [JsonPropertyName("id_corte")] public int? IdCorte { get; set; }
    [JsonPropertyName("tipo")] public string Tipo { get; set; } = string.Empty;
    [JsonPropertyName("monto")] public decimal Monto { get; set; }
    [JsonPropertyName("motivo")] public string Motivo { get; set; } = string.Empty;
    [JsonPropertyName("cajero")] public string? Cajero { get; set; }
    [JsonPropertyName("fecha_hora")] public DateTime FechaHora { get; set; }
}

public sealed class ResumenCorteDto
{
    [JsonPropertyName("id_corte")] public int IdCorte { get; set; }
    [JsonPropertyName("estado")] public string Estado { get; set; } = string.Empty;
    [JsonPropertyName("cajero")] public string? Cajero { get; set; }
    [JsonPropertyName("fecha_apertura")] public DateTime? FechaApertura { get; set; }
    [JsonPropertyName("fecha_cierre")] public DateTime? FechaCierre { get; set; }
    [JsonPropertyName("monto_inicial")] public decimal MontoInicial { get; set; }
    [JsonPropertyName("cantidad_ventas")] public int CantidadVentas { get; set; }
    [JsonPropertyName("cantidad_anuladas")] public int CantidadAnuladas { get; set; }
    [JsonPropertyName("monto_anulado")] public decimal MontoAnulado { get; set; }
    [JsonPropertyName("total_ventas_bruto")] public decimal TotalVentasBruto { get; set; }
    [JsonPropertyName("total_devoluciones")] public decimal TotalDevoluciones { get; set; }
    [JsonPropertyName("total_ventas_neto")] public decimal TotalVentasNeto { get; set; }
    [JsonPropertyName("iva_total")] public decimal IvaTotal { get; set; }
    [JsonPropertyName("descuentos_total")] public decimal DescuentosTotal { get; set; }
    [JsonPropertyName("total_ventas_efectivo")] public decimal TotalVentasEfectivo { get; set; }
    [JsonPropertyName("total_ventas_tarjeta")] public decimal TotalVentasTarjeta { get; set; }
    [JsonPropertyName("total_ventas_transferencia")] public decimal TotalVentasTransferencia { get; set; }
    [JsonPropertyName("total_ventas_credito")] public decimal TotalVentasCredito { get; set; }
    [JsonPropertyName("abonos_cxc_cantidad")] public int AbonosCxcCantidad { get; set; }
    [JsonPropertyName("abonos_cxc_efectivo")] public decimal AbonosCxcEfectivo { get; set; }
    [JsonPropertyName("abonos_cxc_otros")] public decimal AbonosCxcOtros { get; set; }
    [JsonPropertyName("ingresos_manuales")] public decimal IngresosManuales { get; set; }
    [JsonPropertyName("retiros_total")] public decimal RetirosTotal { get; set; }
    [JsonPropertyName("gastos_total")] public decimal GastosTotal { get; set; }
    [JsonPropertyName("egresos_otros_total")] public decimal EgresosOtrosTotal { get; set; }
    [JsonPropertyName("egresos_manuales")] public decimal EgresosManuales { get; set; }
    [JsonPropertyName("cantidad_mermas_turno")] public int CantidadMermasTurno { get; set; }
    [JsonPropertyName("costo_mermas_turno")] public decimal CostoMermasTurno { get; set; }
    [JsonPropertyName("efectivo_esperado")] public decimal EfectivoEsperado { get; set; }
    [JsonPropertyName("monto_fisico_contado")] public decimal? MontoFisicoContado { get; set; }
    [JsonPropertyName("diferencia")] public decimal Diferencia { get; set; }
    [JsonPropertyName("detalle_arqueo_json")] public Dictionary<string, int>? DetalleArqueoJson { get; set; }
    [JsonPropertyName("desglose_documentos")] public List<DesgloseDocumentoCorteDto> DesgloseDocumentos { get; set; } = new();
    [JsonPropertyName("desglose_dte")] public DesgloseDteCorteDto? DesgloseDte { get; set; }
    [JsonPropertyName("movimientos_detalle")] public List<MovimientoCajaDetalleDto> MovimientosDetalle { get; set; } = new();
}

public sealed class MovimientoCajaRespuestaDto
{
    [JsonPropertyName("message")] public string Message { get; set; } = string.Empty;
    [JsonPropertyName("movimiento")] public MovimientoCajaDetalleDto? Movimiento { get; set; }
    [JsonPropertyName("resumen")] public ResumenCorteDto? Resumen { get; set; }
}

public sealed class CierreCorteZRespuestaDto
{
    [JsonPropertyName("message")] public string Message { get; set; } = string.Empty;
    [JsonPropertyName("id_corte")] public int IdCorte { get; set; }
    [JsonPropertyName("efectivo_esperado")] public decimal EfectivoEsperado { get; set; }
    [JsonPropertyName("monto_fisico_contado")] public decimal MontoFisicoContado { get; set; }
    [JsonPropertyName("diferencia")] public decimal Diferencia { get; set; }
    [JsonPropertyName("resumen")] public ResumenCorteDto? Resumen { get; set; }
}

public sealed class CajaActivaResponseDto
{
    [JsonPropertyName("activa")] public bool Activa { get; set; }
    [JsonPropertyName("corte")] public ResumenCorteDto? Corte { get; set; }
}

public sealed class PedidoWebResumenDto
{
    [JsonPropertyName("id_pedido_web")] public int IdPedidoWeb { get; set; }
    [JsonPropertyName("codigo_pedido")] public string CodigoPedido { get; set; } = string.Empty;
    [JsonPropertyName("cliente_nombre")] public string ClienteNombre { get; set; } = string.Empty;
    [JsonPropertyName("cliente_telefono")] public string ClienteTelefono { get; set; } = string.Empty;
    [JsonPropertyName("tipo_comprobante")] public string TipoComprobante { get; set; } = "Factura";
    [JsonPropertyName("tipo_entrega")] public string TipoEntrega { get; set; } = string.Empty;
    [JsonPropertyName("metodo_pago")] public string MetodoPago { get; set; } = string.Empty;
    [JsonPropertyName("total")] public decimal Total { get; set; }
    [JsonPropertyName("estado_pago")] public string EstadoPago { get; set; } = string.Empty;
    [JsonPropertyName("estado_pedido")] public string EstadoPedido { get; set; } = string.Empty;
    [JsonPropertyName("id_venta")] public int? IdVenta { get; set; }
    [JsonPropertyName("items_count")] public int ItemsCount { get; set; }
    [JsonPropertyName("preparado_por")] public string? PreparadoPor { get; set; }
    [JsonPropertyName("fecha_preparacion")] public DateTime? FechaPreparacion { get; set; }
    [JsonPropertyName("despachado_por")] public string? DespachadoPor { get; set; }
    [JsonPropertyName("fecha_despacho")] public DateTime? FechaDespacho { get; set; }
    [JsonPropertyName("entregado_por")] public string? EntregadoPor { get; set; }
    [JsonPropertyName("fecha_entrega")] public DateTime? FechaEntrega { get; set; }
    [JsonPropertyName("recibido_por")] public string? RecibidoPor { get; set; }
    [JsonPropertyName("fecha_creacion")] public DateTime FechaCreacion { get; set; }
    [JsonPropertyName("fecha_actualizacion")] public DateTime? FechaActualizacion { get; set; }
}

public sealed class PedidoWebItemDto
{
    [JsonPropertyName("id_producto")] public int IdProducto { get; set; }
    [JsonPropertyName("sku")] public string Sku { get; set; } = string.Empty;
    [JsonPropertyName("producto")] public string Producto { get; set; } = string.Empty;
    [JsonPropertyName("presentacion")] public string Presentacion { get; set; } = "Detalle";
    [JsonPropertyName("cantidad")] public decimal Cantidad { get; set; }
    [JsonPropertyName("precio_unitario")] public decimal PrecioUnitario { get; set; }
    [JsonPropertyName("subtotal")] public decimal Subtotal { get; set; }
}

public sealed class PedidoWebHistorialItemDto
{
    [JsonPropertyName("id_historial")] public int IdHistorial { get; set; }
    [JsonPropertyName("estado_anterior")] public string? EstadoAnterior { get; set; }
    [JsonPropertyName("estado_nuevo")] public string EstadoNuevo { get; set; } = string.Empty;
    [JsonPropertyName("usuario_nombre")] public string UsuarioNombre { get; set; } = string.Empty;
    [JsonPropertyName("rol_usuario")] public string? RolUsuario { get; set; }
    [JsonPropertyName("responsable_operativo")] public string? ResponsableOperativo { get; set; }
    [JsonPropertyName("observacion")] public string? Observacion { get; set; }
    [JsonPropertyName("fecha_hora")] public DateTime FechaHora { get; set; }
}

public sealed class PedidoWebDetalleDto
{
    [JsonPropertyName("id_pedido_web")] public int IdPedidoWeb { get; set; }
    [JsonPropertyName("codigo_pedido")] public string CodigoPedido { get; set; } = string.Empty;
    [JsonPropertyName("cliente_nombre")] public string ClienteNombre { get; set; } = string.Empty;
    [JsonPropertyName("cliente_telefono")] public string ClienteTelefono { get; set; } = string.Empty;
    [JsonPropertyName("cliente_correo")] public string? ClienteCorreo { get; set; }
    [JsonPropertyName("tipo_comprobante")] public string TipoComprobante { get; set; } = "Factura";
    [JsonPropertyName("tipo_entrega")] public string TipoEntrega { get; set; } = string.Empty;
    [JsonPropertyName("direccion_entrega")] public string? DireccionEntrega { get; set; }
    [JsonPropertyName("referencia_ubicacion")] public string? ReferenciaUbicacion { get; set; }
    [JsonPropertyName("metodo_pago")] public string MetodoPago { get; set; } = string.Empty;
    [JsonPropertyName("referencia_pago_pasarela")] public string? ReferenciaPagoPasarela { get; set; }
    [JsonPropertyName("estado_pago")] public string EstadoPago { get; set; } = string.Empty;
    [JsonPropertyName("estado_pedido")] public string EstadoPedido { get; set; } = string.Empty;
    [JsonPropertyName("subtotal")] public decimal Subtotal { get; set; }
    [JsonPropertyName("costo_envio")] public decimal CostoEnvio { get; set; }
    [JsonPropertyName("total")] public decimal Total { get; set; }
    [JsonPropertyName("notas_cliente")] public string? NotasCliente { get; set; }
    [JsonPropertyName("id_venta")] public int? IdVenta { get; set; }
    [JsonPropertyName("venta_num_comprobante")] public string? VentaNumComprobante { get; set; }
    [JsonPropertyName("dte_estado")] public string? DteEstado { get; set; }
    [JsonPropertyName("dte_numero_control")] public string? DteNumeroControl { get; set; }
    [JsonPropertyName("preparado_por")] public string? PreparadoPor { get; set; }
    [JsonPropertyName("fecha_preparacion")] public DateTime? FechaPreparacion { get; set; }
    [JsonPropertyName("despachado_por")] public string? DespachadoPor { get; set; }
    [JsonPropertyName("fecha_despacho")] public DateTime? FechaDespacho { get; set; }
    [JsonPropertyName("entregado_por")] public string? EntregadoPor { get; set; }
    [JsonPropertyName("fecha_entrega")] public DateTime? FechaEntrega { get; set; }
    [JsonPropertyName("recibido_por")] public string? RecibidoPor { get; set; }
    [JsonPropertyName("fecha_creacion")] public DateTime FechaCreacion { get; set; }
    [JsonPropertyName("fecha_actualizacion")] public DateTime? FechaActualizacion { get; set; }
    [JsonPropertyName("items")] public List<PedidoWebItemDto> Items { get; set; } = new();
    [JsonPropertyName("historial")] public List<PedidoWebHistorialItemDto> Historial { get; set; } = new();
}

public sealed class CambioPrecioDto
{
    [JsonPropertyName("id_cambio_precio")] public int IdCambioPrecio { get; set; }
    [JsonPropertyName("sku")] public string Sku { get; set; } = string.Empty;
    [JsonPropertyName("producto")] public string Producto { get; set; } = string.Empty;
    [JsonPropertyName("costo_anterior")] public decimal CostoAnterior { get; set; }
    [JsonPropertyName("costo_nuevo")] public decimal CostoNuevo { get; set; }
    [JsonPropertyName("precio_detalle_anterior")] public decimal PrecioDetalleAnterior { get; set; }
    [JsonPropertyName("precio_detalle_sugerido")] public decimal PrecioDetalleSugerido { get; set; }
    [JsonPropertyName("estado")] public string Estado { get; set; } = "Pendiente";
}

public sealed class MarcaDto
{
    [JsonPropertyName("id_marca")] public int IdMarca { get; set; }
    [JsonPropertyName("nombre")] public string Nombre { get; set; } = string.Empty;
}

public sealed class ProductoCreateDto
{
    [JsonPropertyName("sku_interno")] public string? SkuInterno { get; set; }
    [JsonPropertyName("codigo_barras")] public string? CodigoBarras { get; set; }
    [JsonPropertyName("nombre")] public string Nombre { get; set; } = string.Empty;
    [JsonPropertyName("descripcion")] public string? Descripcion { get; set; }
    [JsonPropertyName("id_categoria")] public int IdCategoria { get; set; } = 1;
    [JsonPropertyName("id_marca")] public int? IdMarca { get; set; }
    [JsonPropertyName("id_unidad_base")] public int IdUnidadBase { get; set; } = 1;
    [JsonPropertyName("id_unidad_empaque")] public int? IdUnidadEmpaque { get; set; }
    [JsonPropertyName("es_granel")] public bool EsGranel { get; set; }
    [JsonPropertyName("cantidad_por_empaque")] public decimal? CantidadPorEmpaque { get; set; }
    [JsonPropertyName("precio_compra")] public decimal PrecioCompra { get; set; }
    [JsonPropertyName("precio_detalle")] public decimal PrecioDetalle { get; set; }
    [JsonPropertyName("precio_caja")] public decimal? PrecioCaja { get; set; }
    [JsonPropertyName("stock_actual")] public decimal StockActual { get; set; }
    [JsonPropertyName("stock_minimo")] public decimal StockMinimo { get; set; } = 3m;
    [JsonPropertyName("imagen_principal_url")] public string? ImagenPrincipalUrl { get; set; }
    [JsonPropertyName("es_destacado")] public bool EsDestacado { get; set; }
    [JsonPropertyName("visible_web")] public bool VisibleWeb { get; set; } = true;
}

public sealed class ProveedorDto
{
    [JsonPropertyName("id_proveedor")] public int IdProveedor { get; set; }
    [JsonPropertyName("nombre")] public string Nombre { get; set; } = string.Empty;
    [JsonPropertyName("nit")] public string? Nit { get; set; }
    [JsonPropertyName("nrc")] public string? Nrc { get; set; }
    [JsonPropertyName("contacto_nombre")] public string? ContactoNombre { get; set; }
    [JsonPropertyName("telefono")] public string? Telefono { get; set; }
    [JsonPropertyName("correo")] public string? Correo { get; set; }
    [JsonPropertyName("direccion")] public string? Direccion { get; set; }
    [JsonPropertyName("dias_credito")] public int DiasCredito { get; set; }
    [JsonPropertyName("estado")] public bool Estado { get; set; } = true;
}

public sealed class DetalleCompraItemDto
{
    [JsonPropertyName("id_producto")] public int IdProducto { get; set; }
    [JsonPropertyName("presentacion")] public string Presentacion { get; set; } = "Base";
    [JsonPropertyName("cantidad_ingresada")] public decimal CantidadIngresada { get; set; } = 1m;
    [JsonPropertyName("costo_unitario")] public decimal CostoUnitario { get; set; }
}

public sealed class CrearCompraRequestDto
{
    [JsonPropertyName("id_proveedor")] public int IdProveedor { get; set; }
    [JsonPropertyName("numero_factura")] public string NumeroFactura { get; set; } = string.Empty;
    [JsonPropertyName("tipo_documento")] public string TipoDocumento { get; set; } = "CCF";
    [JsonPropertyName("condicion_pago")] public string CondicionPago { get; set; } = "Contado";
    [JsonPropertyName("observaciones")] public string? Observaciones { get; set; }
    [JsonPropertyName("items")] public List<DetalleCompraItemDto> Items { get; set; } = new();
}

public sealed class CxpResumenDto
{
    [JsonPropertyName("id_cxp")] public int IdCxp { get; set; }
    [JsonPropertyName("numero_factura")] public string NumeroFactura { get; set; } = string.Empty;
    [JsonPropertyName("proveedor")] public string Proveedor { get; set; } = string.Empty;
    [JsonPropertyName("monto_total")] public decimal MontoTotal { get; set; }
    [JsonPropertyName("monto_pagado")] public decimal MontoPagado { get; set; }
    [JsonPropertyName("saldo_pendiente")] public decimal SaldoPendiente { get; set; }
    [JsonPropertyName("fecha_vencimiento")] public DateOnly FechaVencimiento { get; set; }
    [JsonPropertyName("estado")] public string Estado { get; set; } = "Pendiente";
}

public sealed class CotizacionResumenDto
{
    [JsonPropertyName("id_cotizacion")] public int IdCotizacion { get; set; }
    [JsonPropertyName("num_cotizacion")] public string NumCotizacion { get; set; } = string.Empty;
    [JsonPropertyName("cliente_nombre")] public string ClienteNombre { get; set; } = string.Empty;
    [JsonPropertyName("subtotal")] public decimal Subtotal { get; set; }
    [JsonPropertyName("descuento")] public decimal Descuento { get; set; }
    [JsonPropertyName("total")] public decimal Total { get; set; }
    [JsonPropertyName("fecha_vencimiento")] public DateOnly FechaVencimiento { get; set; }
    [JsonPropertyName("estado")] public string Estado { get; set; } = "Activa";
    [JsonPropertyName("items_count")] public int ItemsCount { get; set; }
}

public sealed class CotizacionDetalleLineaDto
{
    [JsonPropertyName("id_detalle_cot")] public int IdDetalleCot { get; set; }
    [JsonPropertyName("id_producto")] public int IdProducto { get; set; }
    [JsonPropertyName("sku_interno")] public string SkuInterno { get; set; } = string.Empty;
    [JsonPropertyName("codigo_barras")] public string? CodigoBarras { get; set; }
    [JsonPropertyName("nombre")] public string Nombre { get; set; } = string.Empty;
    [JsonPropertyName("presentacion")] public string Presentacion { get; set; } = "Detalle";
    [JsonPropertyName("cantidad_vendida")] public decimal CantidadVendida { get; set; }
    [JsonPropertyName("precio_unitario")] public decimal PrecioUnitario { get; set; }
    [JsonPropertyName("descuento")] public decimal Descuento { get; set; }
    [JsonPropertyName("subtotal")] public decimal Subtotal { get; set; }
    [JsonPropertyName("unidad_base_abrev")] public string UnidadBaseAbrev { get; set; } = "u";
    [JsonPropertyName("unidad_empaque_abrev")] public string? UnidadEmpaqueAbrev { get; set; }
    [JsonPropertyName("cantidad_por_empaque")] public decimal? CantidadPorEmpaque { get; set; }
    [JsonPropertyName("precio_detalle")] public decimal PrecioDetalle { get; set; }
    [JsonPropertyName("precio_caja")] public decimal? PrecioCaja { get; set; }
    [JsonPropertyName("stock_actual")] public decimal StockActual { get; set; }
    [JsonPropertyName("stock_disponible")] public decimal StockDisponible { get; set; }
}

public sealed class CotizacionDetalleDto
{
    [JsonPropertyName("id_cotizacion")] public int IdCotizacion { get; set; }
    [JsonPropertyName("num_cotizacion")] public string NumCotizacion { get; set; } = string.Empty;
    [JsonPropertyName("id_cliente")] public int IdCliente { get; set; } = 1;
    [JsonPropertyName("cliente_nombre")] public string ClienteNombre { get; set; } = "Consumidor Final";
    [JsonPropertyName("subtotal")] public decimal Subtotal { get; set; }
    [JsonPropertyName("descuento")] public decimal Descuento { get; set; }
    [JsonPropertyName("total")] public decimal Total { get; set; }
    [JsonPropertyName("fecha_emision")] public DateTime FechaEmision { get; set; }
    [JsonPropertyName("fecha_vencimiento")] public DateOnly FechaVencimiento { get; set; }
    [JsonPropertyName("estado")] public string Estado { get; set; } = "Activa";
    [JsonPropertyName("id_venta_generada")] public int? IdVentaGenerada { get; set; }
    [JsonPropertyName("observaciones")] public string? Observaciones { get; set; }
    [JsonPropertyName("detalles")] public List<CotizacionDetalleLineaDto> Detalles { get; set; } = new();
}

public sealed class CrearCotizacionRequestDto
{
    [JsonPropertyName("id_cliente")] public int? IdCliente { get; set; } = 1;
    [JsonPropertyName("cliente_nombre_libre")] public string? ClienteNombreLibre { get; set; }
    [JsonPropertyName("descuento_global")] public decimal DescuentoGlobal { get; set; }
    [JsonPropertyName("dias_vigencia")] public int DiasVigencia { get; set; } = 7;
    [JsonPropertyName("observaciones")] public string? Observaciones { get; set; }
    [JsonPropertyName("items")] public List<DetalleVentaRequestDto> Items { get; set; } = new();
}

public sealed class SesionConteoResumenDto
{
    [JsonPropertyName("id_sesion_conteo")] public int IdSesionConteo { get; set; }
    [JsonPropertyName("codigo_conteo")] public string CodigoConteo { get; set; } = string.Empty;
    [JsonPropertyName("descripcion")] public string Descripcion { get; set; } = string.Empty;
    [JsonPropertyName("categoria")] public string Categoria { get; set; } = string.Empty;
    [JsonPropertyName("estado")] public string Estado { get; set; } = "Abierta";
    [JsonPropertyName("total_items_auditados")] public int TotalItemsAuditados { get; set; }
    [JsonPropertyName("diferencia_neta_unidades")] public decimal DiferenciaNetaUnidades { get; set; }
    [JsonPropertyName("total_faltante_dinero")] public decimal TotalFaltanteDinero { get; set; }
    [JsonPropertyName("total_sobrante_dinero")] public decimal TotalSobranteDinero { get; set; }
}

public sealed class MermaResumenDto
{
    [JsonPropertyName("id_merma")] public int IdMerma { get; set; }
    [JsonPropertyName("codigo_merma")] public string? CodigoMerma { get; set; }
    [JsonPropertyName("sku")] public string Sku { get; set; } = string.Empty;
    [JsonPropertyName("producto")] public string Producto { get; set; } = string.Empty;
    [JsonPropertyName("unidad_abrev")] public string? UnidadAbrev { get; set; }
    [JsonPropertyName("cantidad")] public decimal Cantidad { get; set; }
    [JsonPropertyName("costo_unitario")] public decimal CostoUnitario { get; set; }
    [JsonPropertyName("costo_total")] public decimal CostoTotal { get; set; }
    [JsonPropertyName("tipo")] public string Tipo { get; set; } = string.Empty;
    [JsonPropertyName("motivo")] public string Motivo { get; set; } = string.Empty;
    [JsonPropertyName("stock_anterior")] public decimal? StockAnterior { get; set; }
    [JsonPropertyName("stock_restante")] public decimal? StockRestante { get; set; }
    [JsonPropertyName("usuario")] public string? Usuario { get; set; }
    [JsonPropertyName("fecha_hora")] public DateTime FechaHora { get; set; }
}

public sealed class ClienteDto
{
    [JsonPropertyName("id_cliente")] public int IdCliente { get; set; }
    [JsonPropertyName("nombre")] public string Nombre { get; set; } = string.Empty;
    [JsonPropertyName("nombre_comercial")] public string? NombreComercial { get; set; }
    [JsonPropertyName("tipo_documento")] public string TipoDocumento { get; set; } = "DUI";
    [JsonPropertyName("tipo_documento_mh")] public string? TipoDocumentoMh { get; set; } = "13";
    [JsonPropertyName("documento")] public string? Documento { get; set; }
    [JsonPropertyName("nrc")] public string? Nrc { get; set; }
    [JsonPropertyName("cod_actividad")] public string? CodActividad { get; set; }
    [JsonPropertyName("desc_actividad")] public string? DescActividad { get; set; }
    [JsonPropertyName("cod_departamento")] public string? CodDepartamento { get; set; } = "14";
    [JsonPropertyName("cod_municipio")] public string? CodMunicipio { get; set; } = "20";
    [JsonPropertyName("es_contribuyente")] public bool EsContribuyente { get; set; }
    [JsonPropertyName("telefono")] public string? Telefono { get; set; }
    [JsonPropertyName("correo")] public string? Correo { get; set; }
    [JsonPropertyName("direccion")] public string? Direccion { get; set; }
    [JsonPropertyName("tiene_cuenta_web")] public bool TieneCuentaWeb { get; set; }
    [JsonPropertyName("permite_credito")] public bool PermiteCredito { get; set; }
    [JsonPropertyName("limite_credito")] public decimal LimiteCredito { get; set; }
    [JsonPropertyName("dias_credito")] public int DiasCredito { get; set; } = 30;
}

public sealed class CatalogoMhItemDto
{
    [JsonPropertyName("codigo")] public string Codigo { get; set; } = string.Empty;
    [JsonPropertyName("nombre")] public string Nombre { get; set; } = string.Empty;
}

public sealed class CatalogosMhDto
{
    [JsonPropertyName("departamentos")] public List<CatalogoMhItemDto> Departamentos { get; set; } = new();
    [JsonPropertyName("municipios")] public Dictionary<string, List<CatalogoMhItemDto>> Municipios { get; set; } = new();
    [JsonPropertyName("tipos_documento")] public List<CatalogoMhItemDto> TiposDocumento { get; set; } = new();
    [JsonPropertyName("actividades_economicas")] public List<CatalogoMhItemDto> ActividadesEconomicas { get; set; } = new();
}

public sealed class EnlaceWompiDto
{
    [JsonPropertyName("id_enlace_local")] public int IdEnlaceLocal { get; set; }
    [JsonPropertyName("referencia_comercio")] public string ReferenciaComercio { get; set; } = string.Empty;
    [JsonPropertyName("wompi_id_enlace")] public string? WompiIdEnlace { get; set; }
    [JsonPropertyName("monto")] public decimal Monto { get; set; }
    [JsonPropertyName("url_enlace")] public string UrlEnlace { get; set; } = string.Empty;
    [JsonPropertyName("url_qr")] public string? UrlQr { get; set; }
    [JsonPropertyName("url_whatsapp")] public string? UrlWhatsapp { get; set; }
    [JsonPropertyName("estado")] public string Estado { get; set; } = "Pendiente";
    [JsonPropertyName("wompi_id_transaccion")] public string? WompiIdTransaccion { get; set; }
    [JsonPropertyName("esta_productivo")] public bool EstaProductivo { get; set; }
}

public sealed class CxcResumenDto
{
    [JsonPropertyName("id_cxc")] public int IdCxc { get; set; }
    [JsonPropertyName("num_comprobante")] public string NumComprobante { get; set; } = string.Empty;
    [JsonPropertyName("cliente")] public string Cliente { get; set; } = string.Empty;
    [JsonPropertyName("monto_total")] public decimal MontoTotal { get; set; }
    [JsonPropertyName("saldo_pendiente")] public decimal SaldoPendiente { get; set; }
    [JsonPropertyName("fecha_vencimiento")] public DateOnly FechaVencimiento { get; set; }
    [JsonPropertyName("estado")] public string Estado { get; set; } = "Pendiente";
}

public sealed class KardexItemDto
{
    [JsonPropertyName("id_kardex")] public int IdKardex { get; set; }
    [JsonPropertyName("id_producto")] public int IdProducto { get; set; }
    [JsonPropertyName("sku")] public string Sku { get; set; } = string.Empty;
    [JsonPropertyName("producto")] public string Producto { get; set; } = string.Empty;
    [JsonPropertyName("unidad")] public string Unidad { get; set; } = "UND";
    [JsonPropertyName("tipo_movimiento")] public string TipoMovimiento { get; set; } = string.Empty;
    [JsonPropertyName("referencia_documento")] public string? ReferenciaDocumento { get; set; }
    [JsonPropertyName("cantidad_movimiento")] public decimal CantidadMovimiento { get; set; }
    [JsonPropertyName("costo_unitario")] public decimal CostoUnitario { get; set; }
    [JsonPropertyName("saldo_anterior")] public decimal SaldoAnterior { get; set; }
    [JsonPropertyName("saldo_resultante")] public decimal SaldoResultante { get; set; }
    [JsonPropertyName("observacion")] public string? Observacion { get; set; }
    [JsonPropertyName("fecha_hora")] public DateTime FechaHora { get; set; }
}

public sealed class VentaHistorialDto
{
    [JsonPropertyName("id_venta")] public int IdVenta { get; set; }
    [JsonPropertyName("num_comprobante")] public string NumComprobante { get; set; } = string.Empty;
    [JsonPropertyName("tipo_comprobante")] public string TipoComprobante { get; set; } = "Ticket";
    [JsonPropertyName("origen")] public string Origen { get; set; } = "POS";
    [JsonPropertyName("cliente")] public string Cliente { get; set; } = "Consumidor Final";
    [JsonPropertyName("metodo_pago")] public string MetodoPago { get; set; } = "Efectivo";
    [JsonPropertyName("subtotal")] public decimal Subtotal { get; set; }
    [JsonPropertyName("impuesto")] public decimal Impuesto { get; set; }
    [JsonPropertyName("descuento")] public decimal Descuento { get; set; }
    [JsonPropertyName("total")] public decimal Total { get; set; }
    [JsonPropertyName("monto_pagado")] public decimal MontoPagado { get; set; }
    [JsonPropertyName("cambio")] public decimal Cambio { get; set; }
    [JsonPropertyName("estado")] public string Estado { get; set; } = "Completada";
    [JsonPropertyName("dte_tipo")] public string? DteTipo { get; set; }
    [JsonPropertyName("dte_estado")] public string? DteEstado { get; set; }
    [JsonPropertyName("dte_numero_control")] public string? DteNumeroControl { get; set; }
    [JsonPropertyName("dte_sello_recibido")] public string? DteSelloRecibido { get; set; }
    [JsonPropertyName("dte_pdf_url")] public string? DtePdfUrl { get; set; }
    [JsonPropertyName("dte_ticket_url")] public string? DteTicketUrl { get; set; }
    [JsonPropertyName("dte_json_url")] public string? DteJsonUrl { get; set; }
    [JsonPropertyName("fecha_hora")] public DateTime FechaHora { get; set; }
    [JsonPropertyName("items_count")] public int ItemsCount { get; set; }
}

public sealed class VentaDetalleLineaDto
{
    [JsonPropertyName("id_producto")] public int IdProducto { get; set; }
    [JsonPropertyName("sku")] public string Sku { get; set; } = string.Empty;
    [JsonPropertyName("producto")] public string Producto { get; set; } = string.Empty;
    [JsonPropertyName("presentacion")] public string Presentacion { get; set; } = "Detalle";
    [JsonPropertyName("cantidad_vendida")] public decimal CantidadVendida { get; set; }
    [JsonPropertyName("cantidad_unidades_base")] public decimal CantidadUnidadesBase { get; set; }
    [JsonPropertyName("precio_unitario")] public decimal PrecioUnitario { get; set; }
    [JsonPropertyName("descuento")] public decimal Descuento { get; set; }
    [JsonPropertyName("subtotal")] public decimal Subtotal { get; set; }
}

public sealed class VentaDetalleCompletoDto
{
    [JsonPropertyName("id_venta")] public int IdVenta { get; set; }
    [JsonPropertyName("num_comprobante")] public string NumComprobante { get; set; } = string.Empty;
    [JsonPropertyName("tipo_comprobante")] public string TipoComprobante { get; set; } = "Ticket";
    [JsonPropertyName("origen")] public string Origen { get; set; } = "POS";
    [JsonPropertyName("cliente")] public string Cliente { get; set; } = "Consumidor Final";
    [JsonPropertyName("metodo_pago")] public string MetodoPago { get; set; } = "Efectivo";
    [JsonPropertyName("subtotal")] public decimal Subtotal { get; set; }
    [JsonPropertyName("impuesto")] public decimal Impuesto { get; set; }
    [JsonPropertyName("descuento")] public decimal Descuento { get; set; }
    [JsonPropertyName("total")] public decimal Total { get; set; }
    [JsonPropertyName("monto_pagado")] public decimal MontoPagado { get; set; }
    [JsonPropertyName("cambio")] public decimal Cambio { get; set; }
    [JsonPropertyName("estado")] public string Estado { get; set; } = "Completada";
    [JsonPropertyName("motivo_anulacion")] public string? MotivoAnulacion { get; set; }
    [JsonPropertyName("dte_tipo")] public string? DteTipo { get; set; }
    [JsonPropertyName("dte_codigo_generacion")] public string? DteCodigoGeneracion { get; set; }
    [JsonPropertyName("dte_numero_control")] public string? DteNumeroControl { get; set; }
    [JsonPropertyName("dte_sello_recibido")] public string? DteSelloRecibido { get; set; }
    [JsonPropertyName("dte_estado")] public string? DteEstado { get; set; }
    [JsonPropertyName("dte_pdf_url")] public string? DtePdfUrl { get; set; }
    [JsonPropertyName("dte_ticket_url")] public string? DteTicketUrl { get; set; }
    [JsonPropertyName("dte_json_url")] public string? DteJsonUrl { get; set; }
    [JsonPropertyName("dte_ambiente")] public string? DteAmbiente { get; set; }
    [JsonPropertyName("dte_qr_url")] public string? DteQrUrl { get; set; }
    [JsonPropertyName("dte_error")] public string? DteError { get; set; }
    [JsonPropertyName("emisor")] public EmisorDteDto? Emisor { get; set; }
    [JsonPropertyName("receptor")] public ReceptorDteDto? Receptor { get; set; }
    [JsonPropertyName("doc_relacionado")] public DocRelacionadoDteDto? DocRelacionado { get; set; }
    [JsonPropertyName("fecha_hora")] public DateTime FechaHora { get; set; }
    [JsonPropertyName("detalles")] public List<VentaDetalleLineaDto> Detalles { get; set; } = new();
}

public sealed class ItemFseRequestDto
{
    [JsonPropertyName("tipo_item")] public int TipoItem { get; set; } = 1;
    [JsonPropertyName("descripcion")] public string Descripcion { get; set; } = string.Empty;
    [JsonPropertyName("cantidad")] public decimal Cantidad { get; set; } = 1m;
    [JsonPropertyName("precio_uni")] public decimal PrecioUni { get; set; }
    [JsonPropertyName("descuento")] public decimal Descuento { get; set; }
}

public sealed class EmitirFseRequestDto
{
    [JsonPropertyName("nombre")] public string Nombre { get; set; } = string.Empty;
    [JsonPropertyName("tipo_documento_mh")] public string TipoDocumentoMh { get; set; } = "13";
    [JsonPropertyName("num_documento")] public string NumDocumento { get; set; } = string.Empty;
    [JsonPropertyName("cod_departamento")] public string CodDepartamento { get; set; } = "14";
    [JsonPropertyName("cod_municipio")] public string CodMunicipio { get; set; } = "20";
    [JsonPropertyName("direccion")] public string Direccion { get; set; } = string.Empty;
    [JsonPropertyName("telefono")] public string? Telefono { get; set; }
    [JsonPropertyName("correo")] public string? Correo { get; set; }
    [JsonPropertyName("cod_actividad")] public string? CodActividad { get; set; } = "10005";
    [JsonPropertyName("desc_actividad")] public string? DescActividad { get; set; } = "Otros";
    [JsonPropertyName("condicion_operacion")] public int CondicionOperacion { get; set; } = 1;
    [JsonPropertyName("forma_pago")] public string FormaPago { get; set; } = "01";
    [JsonPropertyName("aplicar_retencion_renta")] public bool AplicarRetencionRenta { get; set; }
    [JsonPropertyName("observaciones")] public string? Observaciones { get; set; }
    [JsonPropertyName("items")] public List<ItemFseRequestDto> Items { get; set; } = new();
}

public sealed class FseResultadoDto
{
    [JsonPropertyName("dte_tipo")] public string DteTipo { get; set; } = "14";
    [JsonPropertyName("dte_id_remoto")] public string? DteIdRemoto { get; set; }
    [JsonPropertyName("codigo_generacion")] public string? CodigoGeneracion { get; set; }
    [JsonPropertyName("numero_control")] public string? NumeroControl { get; set; }
    [JsonPropertyName("sello_recibido")] public string? SelloRecibido { get; set; }
    [JsonPropertyName("estado")] public string Estado { get; set; } = string.Empty;
    [JsonPropertyName("mensaje_error")] public string? MensajeError { get; set; }
    [JsonPropertyName("monto_compra")] public decimal MontoCompra { get; set; }
    [JsonPropertyName("retencion_renta")] public decimal RetencionRenta { get; set; }
    [JsonPropertyName("total_pagar")] public decimal TotalPagar { get; set; }
    [JsonPropertyName("pdf_url")] public string? PdfUrl { get; set; }
    [JsonPropertyName("ticket_url")] public string? TicketUrl { get; set; }
    [JsonPropertyName("json_url")] public string? JsonUrl { get; set; }
}

public sealed class ItemEopRequestDto
{
    [JsonPropertyName("tipo_documento")] public string TipoDocumento { get; set; } = "02";
    [JsonPropertyName("fecha_emision")] public string? FechaEmision { get; set; }
    [JsonPropertyName("cantidad")] public int Cantidad { get; set; } = 1;
    [JsonPropertyName("descripcion")] public string Descripcion { get; set; } = "Resumen diario de Facturas de Venta Simplificada";
    [JsonPropertyName("doc_del")] public string? DocDel { get; set; } = "00001";
    [JsonPropertyName("doc_al")] public string? DocAl { get; set; } = "00001";
    [JsonPropertyName("precio_uni")] public decimal PrecioUni { get; set; } = 1.00m;
    [JsonPropertyName("venta_gravada")] public decimal? VentaGravada { get; set; }
}

public sealed class EopResultadoDto
{
    [JsonPropertyName("tipo_evento")] public string TipoEvento { get; set; } = "17";
    [JsonPropertyName("event_id")] public string? EventId { get; set; }
    [JsonPropertyName("codigo_generacion")] public string? CodigoGeneracion { get; set; }
    [JsonPropertyName("sello_recibido")] public string? SelloRecibido { get; set; }
    [JsonPropertyName("estado")] public string Estado { get; set; } = string.Empty;
    [JsonPropertyName("mensaje_error")] public string? MensajeError { get; set; }
    [JsonPropertyName("monto_total")] public decimal MontoTotal { get; set; }
    [JsonPropertyName("items_enviados")] public int ItemsEnviados { get; set; }
}

public sealed class EventoFelItemDto
{
    [JsonPropertyName("id")] public string? Id { get; set; }
    [JsonPropertyName("eventId")] public string? EventId { get; set; }
    [JsonPropertyName("tipoEvento")] public string? TipoEvento { get; set; }
    [JsonPropertyName("tipoDte")] public string? TipoDte { get; set; }
    [JsonPropertyName("codigoGeneracion")] public string? CodigoGeneracion { get; set; }
    [JsonPropertyName("estado")] public string? Estado { get; set; }
    [JsonPropertyName("selloRecepcion")] public string? SelloRecepcion { get; set; }
    [JsonPropertyName("selloRecibido")] public string? SelloRecibido { get; set; }
    [JsonPropertyName("montoTotal")] public object? MontoTotal { get; set; }
    [JsonPropertyName("fechaEmision")] public string? FechaEmision { get; set; }
    [JsonPropertyName("createdAt")] public string? CreatedAt { get; set; }
    [JsonPropertyName("mensajeRespuesta")] public string? MensajeRespuesta { get; set; }
}

public sealed class RolDto
{
    [JsonPropertyName("id_rol")] public int IdRol { get; set; }
    [JsonPropertyName("nombre")] public string Nombre { get; set; } = string.Empty;
    [JsonPropertyName("descripcion")] public string? Descripcion { get; set; }
}

public sealed class UsuarioGestionDto
{
    [JsonPropertyName("id_usuario")] public int IdUsuario { get; set; }
    [JsonPropertyName("nombre_completo")] public string NombreCompleto { get; set; } = string.Empty;
    [JsonPropertyName("usuario_nombre")] public string UsuarioNombre { get; set; } = string.Empty;
    [JsonPropertyName("correo")] public string? Correo { get; set; }
    [JsonPropertyName("id_rol")] public int IdRol { get; set; } = 2;
    [JsonPropertyName("rol")] public string Rol { get; set; } = "Cajero";
    [JsonPropertyName("estado")] public bool Estado { get; set; } = true;
    [JsonPropertyName("ultimo_acceso")] public DateTime? UltimoAcceso { get; set; }
}

public sealed class MetodoPagoResumenDto
{
    [JsonPropertyName("metodo")] public string Metodo { get; set; } = string.Empty;
    [JsonPropertyName("total")] public decimal Total { get; set; }
}

public sealed class TopProductoDto
{
    [JsonPropertyName("sku")] public string Sku { get; set; } = string.Empty;
    [JsonPropertyName("nombre")] public string Nombre { get; set; } = string.Empty;
    [JsonPropertyName("unidades")] public decimal Unidades { get; set; }
    [JsonPropertyName("total")] public decimal Total { get; set; }
}

public sealed class DashboardFinancieroDto
{
    [JsonPropertyName("cantidad_ventas")] public int CantidadVentas { get; set; }
    [JsonPropertyName("ingresos_periodo")] public decimal IngresosPeriodo { get; set; }
    [JsonPropertyName("ingresos_netos_periodo")] public decimal IngresosNetosPeriodo { get; set; }
    [JsonPropertyName("iva_debito_periodo")] public decimal IvaDebitoPeriodo { get; set; }
    [JsonPropertyName("iva_credito_periodo")] public decimal IvaCreditoPeriodo { get; set; }
    [JsonPropertyName("iva_por_pagar_estimado")] public decimal IvaPorPagarEstimado { get; set; }
    [JsonPropertyName("ventas_mes_actual")] public decimal VentasMesActual { get; set; }
    [JsonPropertyName("ventas_acumuladas")] public decimal VentasAcumuladas { get; set; }
    [JsonPropertyName("costo_ventas_periodo")] public decimal CostoVentasPeriodo { get; set; }
    [JsonPropertyName("total_mermas_periodo")] public decimal TotalMermasPeriodo { get; set; }
    [JsonPropertyName("total_gastos_periodo")] public decimal TotalGastosPeriodo { get; set; }
    [JsonPropertyName("total_compras_periodo")] public decimal TotalComprasPeriodo { get; set; }
    [JsonPropertyName("utilidad_bruta_periodo")] public decimal UtilidadBrutaPeriodo { get; set; }
    [JsonPropertyName("utilidad_neta_periodo")] public decimal UtilidadNetaPeriodo { get; set; }
    [JsonPropertyName("margen_bruto_pct")] public decimal MargenBrutoPct { get; set; }
    [JsonPropertyName("ticket_promedio")] public decimal TicketPromedio { get; set; }
    [JsonPropertyName("ventas_pos_periodo")] public decimal VentasPosPeriodo { get; set; }
    [JsonPropertyName("ventas_web_periodo")] public decimal VentasWebPeriodo { get; set; }
    [JsonPropertyName("cxp_pendiente")] public decimal CxpPendiente { get; set; }
    [JsonPropertyName("cxc_pendiente")] public decimal CxcPendiente { get; set; }
    [JsonPropertyName("alertas_stock_bajo")] public int AlertasStockBajo { get; set; }
    [JsonPropertyName("pedidos_web_pendientes")] public int PedidosWebPendientes { get; set; }
    [JsonPropertyName("cambios_precio_pendientes")] public int CambiosPrecioPendientes { get; set; }
    [JsonPropertyName("desglose_metodos")] public List<MetodoPagoResumenDto> DesgloseMetodos { get; set; } = new();
    [JsonPropertyName("top_productos")] public List<TopProductoDto> TopProductos { get; set; } = new();
}
