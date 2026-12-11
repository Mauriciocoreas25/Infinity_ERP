using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Text.Json;
using FerreteriaLaCarmenza.Core.DTOs;
using FerreteriaLaCarmenza.Core.Helpers;
using FerreteriaLaCarmenza.Infrastructure.Offline;

namespace FerreteriaLaCarmenza.Infrastructure.Services;

public sealed class ApiClientService : IDisposable
{
    private readonly HttpClient _http;
    private readonly OfflineSyncDatabase _offlineDb;
    private string _baseUrl = "https://infinity-erp-kohl.vercel.app";

    public string BaseUrl
    {
        get => _baseUrl;
        set
        {
            var candidate = (value ?? string.Empty).Trim().TrimEnd('/');
            if (IsValidServerUrl(candidate))
            {
                _baseUrl = candidate;
            }
        }
    }

    public string? AccessToken { get; private set; }
    public UsuarioDto? CurrentUser { get; private set; }
    public bool IsOnline { get; private set; } = true;
    public int VentasOfflinePendientes => _offlineDb.ContarPendientes();

    public ApiClientService(OfflineSyncDatabase offlineDb)
    {
        _offlineDb = offlineDb;
        _http = new HttpClient { Timeout = TimeSpan.FromSeconds(15) };
    }

    public bool IsAuthenticated => !string.IsNullOrWhiteSpace(AccessToken) && CurrentUser is not null;

    /// <summary>
    /// M-07: Exige HTTPS para cualquier servidor remoto; permite HTTP únicamente en loopback local.
    /// </summary>
    public static bool IsValidServerUrl(string url)
    {
        if (!Uri.TryCreate(url, UriKind.Absolute, out var uri)) return false;
        if (uri.Scheme == Uri.UriSchemeHttps) return true;
        if (uri.Scheme == Uri.UriSchemeHttp && uri.IsLoopback) return true;
        return false;
    }

    private async Task<string> ExtractErrorAsync(HttpResponseMessage resp, string fallback = "Operación rechazada por el servidor.")
    {
        if (resp.StatusCode == HttpStatusCode.Unauthorized)
        {
            ClearSessionLocal();
            return "Tu sesión expiró o fue revocada. Inicia sesión nuevamente.";
        }
        try
        {
            var raw = await resp.Content.ReadAsStringAsync();
            if (string.IsNullOrWhiteSpace(raw)) return fallback;
            using var doc = JsonDocument.Parse(raw);
            if (doc.RootElement.TryGetProperty("detail", out var det))
            {
                if (det.ValueKind == JsonValueKind.String)
                    return det.GetString() ?? fallback;
                if (det.ValueKind == JsonValueKind.Array && det.GetArrayLength() > 0)
                {
                    var first = det[0];
                    if (first.TryGetProperty("msg", out var msg))
                        return msg.GetString() ?? fallback;
                }
            }
        }
        catch
        {
            // No exponer HTML ni trazas crudas al usuario
        }
        return $"{fallback} (HTTP {(int)resp.StatusCode})";
    }

    private void ClearSessionLocal()
    {
        AccessToken = null;
        CurrentUser = null;
        _http.DefaultRequestHeaders.Authorization = null;
    }

    public async Task<(bool Ok, string Error)> LoginAsync(string usuario, string clave)
    {
        if (!IsValidServerUrl(BaseUrl))
            return (false, "Dirección de servidor inválida. Solo se permite HTTPS (o localhost en desarrollo).");

        try
        {
            var resp = await _http.PostAsJsonAsync($"{BaseUrl}/api/v1/auth/login", new LoginRequestDto
            {
                UsuarioNombre = usuario,
                Clave = clave
            });

            if (!resp.IsSuccessStatusCode)
            {
                if (resp.StatusCode == HttpStatusCode.TooManyRequests)
                    return (false, "Demasiados intentos de inicio de sesión. Espera un minuto.");
                return (false, "Usuario o contraseña incorrectos.");
            }

            var data = await resp.Content.ReadFromJsonAsync<LoginResponseDto>();
            if (data is null) return (false, "Respuesta inválida del servidor.");

            AccessToken = data.AccessToken;
            CurrentUser = data.Usuario;
            _http.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", AccessToken);
            IsOnline = true;

            _ = SincronizarCatalogoLocalAsync();
            return (true, string.Empty);
        }
        catch
        {
            IsOnline = false;
            return (false, "No se pudo conectar con el servidor. Verifica tu conexión a Internet.");
        }
    }

    public void Logout()
    {
        ClearSessionLocal();
    }

    public async Task LogoutAsync()
    {
        try
        {
            if (IsAuthenticated)
            {
                await _http.PostAsync($"{BaseUrl}/api/v1/auth/logout", null);
            }
        }
        catch
        {
            // Si está sin red igual limpiamos la sesión local
        }
        finally
        {
            ClearSessionLocal();
        }
    }

    public async Task SincronizarCatalogoLocalAsync()
    {
        try
        {
            var productos = await _http.GetFromJsonAsync<List<ProductoDto>>($"{BaseUrl}/api/v1/productos");
            if (productos is not null)
            {
                var incluirCosto = string.Equals(CurrentUser?.Rol, "Admin", StringComparison.OrdinalIgnoreCase);
                _offlineDb.GuardarEspejoCatalogo(productos, incluirCosto);
                IsOnline = true;
            }
        }
        catch
        {
            IsOnline = false;
        }
    }

    public async Task<List<ProductoDto>> BuscarProductosAsync(
        string? q = null,
        bool stockBajo = false,
        bool incluirInactivos = false,
        bool soloConStock = false)
    {
        try
        {
            var query = $"{BaseUrl}/api/v1/productos?stock_bajo={stockBajo.ToString().ToLowerInvariant()}&incluir_inactivos={incluirInactivos.ToString().ToLowerInvariant()}&solo_con_stock={soloConStock.ToString().ToLowerInvariant()}";
            if (!string.IsNullOrWhiteSpace(q)) query += $"&q={Uri.EscapeDataString(q)}";
            var resp = await _http.GetAsync(query);
            if (resp.StatusCode == HttpStatusCode.Unauthorized) { ClearSessionLocal(); return new(); }
            resp.EnsureSuccessStatusCode();
            var data = await resp.Content.ReadFromJsonAsync<List<ProductoDto>>() ?? new();
            IsOnline = true;
            return data;
        }
        catch
        {
            IsOnline = false;
            var local = _offlineDb.BuscarCatalogoLocal(q);
            return soloConStock ? local.Where(p => p.StockDisponible > 0).ToList() : local;
        }
    }

    public async Task<ProductoDto?> BuscarPorCodigoAsync(string codigo)
    {
        try
        {
            var resp = await _http.GetAsync($"{BaseUrl}/api/v1/productos/buscar-codigo/{Uri.EscapeDataString(codigo.Trim())}");
            if (resp.StatusCode == HttpStatusCode.Unauthorized) { ClearSessionLocal(); return null; }
            IsOnline = true;
            if (!resp.IsSuccessStatusCode) return null;
            return await resp.Content.ReadFromJsonAsync<ProductoDto>();
        }
        catch
        {
            IsOnline = false;
            return _offlineDb.BuscarCatalogoLocal(codigo)
                .FirstOrDefault(p =>
                    string.Equals(p.SkuInterno, codigo.Trim(), StringComparison.OrdinalIgnoreCase) ||
                    string.Equals(p.CodigoBarras, codigo.Trim(), StringComparison.OrdinalIgnoreCase));
        }
    }

    public async Task<DashboardKpisDto> ObtenerDashboardAsync()
    {
        try
        {
            var resp = await _http.GetAsync($"{BaseUrl}/api/v1/reportes/dashboard");
            if (resp.StatusCode == HttpStatusCode.Unauthorized) { ClearSessionLocal(); return new(); }
            if (!resp.IsSuccessStatusCode) return new();
            var dto = await resp.Content.ReadFromJsonAsync<DashboardKpisDto>() ?? new();
            IsOnline = true;
            return dto;
        }
        catch
        {
            IsOnline = false;
            return new DashboardKpisDto();
        }
    }

    public async Task<DashboardFinancieroDto> ObtenerDashboardFinancieroAsync(DateOnly desde, DateOnly hasta)
    {
        try
        {
            var url = $"{BaseUrl}/api/v1/reportes/dashboard-financiero?desde={desde:yyyy-MM-dd}&hasta={hasta:yyyy-MM-dd}";
            var resp = await _http.GetAsync(url);
            if (resp.StatusCode == HttpStatusCode.Unauthorized) { ClearSessionLocal(); return new(); }
            if (!resp.IsSuccessStatusCode) return new();
            var dto = await resp.Content.ReadFromJsonAsync<DashboardFinancieroDto>() ?? new();
            IsOnline = true;
            return dto;
        }
        catch
        {
            IsOnline = false;
            return new DashboardFinancieroDto();
        }
    }

    public async Task<CajaActivaResponseDto> ObtenerCajaActivaAsync()
    {
        try
        {
            var resp = await _http.GetAsync($"{BaseUrl}/api/v1/caja/activa");
            if (resp.StatusCode == HttpStatusCode.Unauthorized) { ClearSessionLocal(); return new() { Activa = false }; }
            if (!resp.IsSuccessStatusCode) return new() { Activa = false };
            var dto = await resp.Content.ReadFromJsonAsync<CajaActivaResponseDto>() ?? new();
            IsOnline = true;
            return dto;
        }
        catch
        {
            IsOnline = false;
            return new CajaActivaResponseDto { Activa = false };
        }
    }

    public async Task<(bool Ok, ResumenCorteDto? Corte, string Message)> AbrirCajaAsync(decimal montoInicial)
    {
        try
        {
            var resp = await _http.PostAsJsonAsync($"{BaseUrl}/api/v1/caja/abrir", new { monto_inicial = montoInicial });
            if (!resp.IsSuccessStatusCode) return (false, null, await ExtractErrorAsync(resp));
            var data = await resp.Content.ReadFromJsonAsync<CajaActivaResponseDto>();
            return (true, data?.Corte, "Turno de caja abierto.");
        }
        catch
        {
            return (false, null, "Sin conexión con el servidor.");
        }
    }

    public async Task<(bool Ok, CierreCorteZRespuestaDto? Cierre, string Message)> CerrarCajaZAsync(decimal montoFisico, Dictionary<string, int>? arqueo = null)
    {
        try
        {
            var resp = await _http.PostAsJsonAsync($"{BaseUrl}/api/v1/caja/cerrar-z", new
            {
                monto_fisico_contado = montoFisico,
                detalle_arqueo_json = arqueo
            });
            if (!resp.IsSuccessStatusCode) return (false, null, await ExtractErrorAsync(resp));
            var data = await resp.Content.ReadFromJsonAsync<CierreCorteZRespuestaDto>();
            return (true, data, "Corte Z completado.");
        }
        catch
        {
            return (false, null, "Sin conexión con el servidor.");
        }
    }

    public async Task<(bool Ok, MovimientoCajaRespuestaDto? Data, string Message)> RegistrarMovimientoCajaAsync(string tipo, decimal monto, string motivo)
    {
        try
        {
            var resp = await _http.PostAsJsonAsync($"{BaseUrl}/api/v1/caja/movimientos", new
            {
                tipo,
                monto,
                motivo
            });
            if (!resp.IsSuccessStatusCode) return (false, null, await ExtractErrorAsync(resp));
            var data = await resp.Content.ReadFromJsonAsync<MovimientoCajaRespuestaDto>();
            return (true, data, $"{tipo} de ${monto:0.00} registrado.");
        }
        catch
        {
            return (false, null, "Sin conexión con el servidor.");
        }
    }

    public async Task<(bool Ok, VentaCreadaDto? Venta, string Error)> RegistrarVentaConRespaldoOfflineAsync(
        CrearVentaRequestDto request,
        decimal totalCalculado)
    {
        try
        {
            var resp = await _http.PostAsJsonAsync($"{BaseUrl}/api/v1/ventas", request);
            IsOnline = true;
            if (!resp.IsSuccessStatusCode)
            {
                return (false, null, await ExtractErrorAsync(resp, "No se pudo registrar la venta."));
            }
            var created = await resp.Content.ReadFromJsonAsync<VentaCreadaDto>();
            return (true, created, string.Empty);
        }
        catch
        {
            IsOnline = false;
            request.Origen = "POS_OFFLINE";
            var ticketLocal = _offlineDb.EncolarVentaOffline(request);
            var (sub, iva) = FinancialRoundingHelper.DesglosarIva13(totalCalculado);
            var cambio = Math.Max(0m, FinancialRoundingHelper.Round2(request.MontoPagado - totalCalculado));
            return (true, new VentaCreadaDto
            {
                UuidOperacion = request.UuidOperacion,
                NumComprobante = ticketLocal,
                Subtotal = sub,
                Impuesto = iva,
                Total = totalCalculado,
                MontoPagado = request.MontoPagado,
                Cambio = cambio,
                EsOffline = true
            }, "Venta guardada en cola offline local.");
        }
    }

    public async Task<int> SincronizarColaOfflineAsync()
    {
        var pendientes = _offlineDb.ObtenerVentasPendientes();
        if (pendientes.Count == 0) return 0;

        try
        {
            var resp = await _http.PostAsJsonAsync($"{BaseUrl}/api/v1/sync/ventas-offline", pendientes);
            if (resp.StatusCode == HttpStatusCode.Unauthorized) { ClearSessionLocal(); return 0; }
            if (!resp.IsSuccessStatusCode) return 0;

            foreach (var v in pendientes)
            {
                _offlineDb.MarcarSincronizada(v.UuidOperacion);
            }
            IsOnline = true;
            return pendientes.Count;
        }
        catch
        {
            IsOnline = false;
            return 0;
        }
    }

    public async Task<List<PedidoWebResumenDto>> ObtenerPedidosWebAsync(string? estado = null, string? q = null)
    {
        try
        {
            var qs = new List<string>();
            if (!string.IsNullOrWhiteSpace(estado)) qs.Add($"estado={Uri.EscapeDataString(estado.Trim())}");
            if (!string.IsNullOrWhiteSpace(q)) qs.Add($"q={Uri.EscapeDataString(q.Trim())}");
            var suffix = qs.Count > 0 ? "?" + string.Join("&", qs) : "";
            return await _http.GetFromJsonAsync<List<PedidoWebResumenDto>>($"{BaseUrl}/api/v1/pedidos-web{suffix}") ?? new();
        }
        catch { return new(); }
    }

    public async Task<PedidoWebDetalleDto?> ObtenerDetallePedidoWebAsync(int idPedido)
    {
        try { return await _http.GetFromJsonAsync<PedidoWebDetalleDto>($"{BaseUrl}/api/v1/pedidos-web/{idPedido}"); }
        catch { return null; }
    }

    public async Task<(bool Ok, string Message)> ActualizarEstadoPedidoWebAsync(
        int idPedido,
        string nuevoEstado,
        string? estadoPago = null,
        string? observacion = null,
        string? responsableOperativo = null,
        string? recibidoPor = null)
    {
        try
        {
            var resp = await _http.PatchAsJsonAsync($"{BaseUrl}/api/v1/pedidos-web/{idPedido}/estado", new
            {
                estado_pedido = nuevoEstado,
                estado_pago = string.IsNullOrWhiteSpace(estadoPago) ? null : estadoPago,
                observacion = string.IsNullOrWhiteSpace(observacion) ? null : observacion.Trim(),
                responsable_operativo = string.IsNullOrWhiteSpace(responsableOperativo) ? null : responsableOperativo.Trim(),
                recibido_por = string.IsNullOrWhiteSpace(recibidoPor) ? null : recibidoPor.Trim()
            });
            if (!resp.IsSuccessStatusCode) return (false, await ExtractErrorAsync(resp));
            return (true, $"Pedido actualizado a '{nuevoEstado}'.");
        }
        catch { return (false, "Sin conexión con el servidor."); }
    }

    public async Task<List<CambioPrecioDto>> ObtenerCambiosPrecioPendientesAsync()
    {
        try { return await _http.GetFromJsonAsync<List<CambioPrecioDto>>($"{BaseUrl}/api/v1/cambios-precio?estado=Pendiente") ?? new(); }
        catch { return new(); }
    }

    public async Task<bool> ResolverCambioPrecioAsync(int idCambio, bool aprobar, decimal? precioAprobado = null)
    {
        try
        {
            var resp = await _http.PostAsJsonAsync($"{BaseUrl}/api/v1/cambios-precio/{idCambio}/resolver", new
            {
                aprobar,
                precio_detalle_aprobado = precioAprobado
            });
            return resp.IsSuccessStatusCode;
        }
        catch { return false; }
    }

    // === CATÁLOGO CRUD ===
    public async Task<List<CategoriaDto>> ObtenerCategoriasAsync()
    {
        try { return await _http.GetFromJsonAsync<List<CategoriaDto>>($"{BaseUrl}/api/v1/categorias") ?? new(); }
        catch { return new(); }
    }

    public async Task<List<MarcaDto>> ObtenerMarcasAsync()
    {
        try { return await _http.GetFromJsonAsync<List<MarcaDto>>($"{BaseUrl}/api/v1/marcas") ?? new(); }
        catch { return new(); }
    }

    public async Task<List<UnidadMedidaDto>> ObtenerUnidadesAsync()
    {
        try { return await _http.GetFromJsonAsync<List<UnidadMedidaDto>>($"{BaseUrl}/api/v1/unidades-medida") ?? new(); }
        catch { return new(); }
    }

    public async Task<string> GenerarSkuSugeridoAsync()
    {
        try
        {
            var doc = await _http.GetFromJsonAsync<JsonElement>($"{BaseUrl}/api/v1/productos/generar-sku");
            return doc.TryGetProperty("sku_sugerido", out var prop) ? (prop.GetString() ?? "FLC-000001") : "FLC-000001";
        }
        catch { return $"FLC-{DateTime.Now:HHmmss}"; }
    }

    public async Task<(bool Ok, string Error)> CrearProductoAsync(ProductoCreateDto dto)
    {
        try
        {
            var resp = await _http.PostAsJsonAsync($"{BaseUrl}/api/v1/productos", dto);
            return resp.IsSuccessStatusCode ? (true, string.Empty) : (false, await ExtractErrorAsync(resp));
        }
        catch { return (false, "Sin conexión con el servidor."); }
    }

    public async Task<(bool Ok, string Error)> ActualizarProductoAsync(int idProducto, ProductoCreateDto dto)
    {
        try
        {
            var resp = await _http.PutAsJsonAsync($"{BaseUrl}/api/v1/productos/{idProducto}", dto);
            return resp.IsSuccessStatusCode ? (true, string.Empty) : (false, await ExtractErrorAsync(resp));
        }
        catch { return (false, "Sin conexión con el servidor."); }
    }

    public async Task<(bool Ok, string UrlOrError)> SubirImagenProductoAsync(int idProducto, Stream stream, string fileName, string contentType)
    {
        try
        {
            using var content = new MultipartFormDataContent();
            using var fileContent = new StreamContent(stream);
            fileContent.Headers.ContentType = new MediaTypeHeaderValue(string.IsNullOrWhiteSpace(contentType) ? "image/jpeg" : contentType);
            content.Add(fileContent, "file", Path.GetFileName(fileName));

            var resp = await _http.PostAsync($"{BaseUrl}/api/v1/productos/{idProducto}/imagen", content);
            if (!resp.IsSuccessStatusCode) return (false, await ExtractErrorAsync(resp, "No se pudo subir la imagen."));
            var doc = await resp.Content.ReadFromJsonAsync<JsonElement>();
            var url = doc.TryGetProperty("imagen_principal_url", out var u) ? (u.GetString() ?? string.Empty) : string.Empty;
            return (true, url);
        }
        catch { return (false, "Sin conexión con el servidor."); }
    }

    // === COMPRAS & CXP ===
    public async Task<List<ProveedorDto>> ObtenerProveedoresAsync(bool incluirInactivos = false)
    {
        try { return await _http.GetFromJsonAsync<List<ProveedorDto>>($"{BaseUrl}/api/v1/proveedores?incluir_inactivos={incluirInactivos.ToString().ToLowerInvariant()}") ?? new(); }
        catch { return new(); }
    }

    public async Task<(bool Ok, string Message)> CrearProveedorAsync(ProveedorDto dto)
    {
        try
        {
            var resp = await _http.PostAsJsonAsync($"{BaseUrl}/api/v1/proveedores", new
            {
                nombre = dto.Nombre.Trim(),
                nit = string.IsNullOrWhiteSpace(dto.Nit) ? null : dto.Nit.Trim(),
                nrc = string.IsNullOrWhiteSpace(dto.Nrc) ? null : dto.Nrc.Trim(),
                contacto_nombre = string.IsNullOrWhiteSpace(dto.ContactoNombre) ? null : dto.ContactoNombre.Trim(),
                telefono = string.IsNullOrWhiteSpace(dto.Telefono) ? null : dto.Telefono.Trim(),
                correo = string.IsNullOrWhiteSpace(dto.Correo) ? null : dto.Correo.Trim(),
                direccion = string.IsNullOrWhiteSpace(dto.Direccion) ? null : dto.Direccion.Trim(),
                dias_credito = dto.DiasCredito
            });
            return resp.IsSuccessStatusCode ? (true, "Proveedor creado correctamente.") : (false, await ExtractErrorAsync(resp));
        }
        catch { return (false, "Sin conexión con el servidor."); }
    }

    public async Task<(bool Ok, string Message)> ActualizarProveedorAsync(int idProveedor, ProveedorDto dto)
    {
        try
        {
            var resp = await _http.PutAsJsonAsync($"{BaseUrl}/api/v1/proveedores/{idProveedor}", new
            {
                nombre = dto.Nombre.Trim(),
                nit = string.IsNullOrWhiteSpace(dto.Nit) ? null : dto.Nit.Trim(),
                nrc = string.IsNullOrWhiteSpace(dto.Nrc) ? null : dto.Nrc.Trim(),
                contacto_nombre = string.IsNullOrWhiteSpace(dto.ContactoNombre) ? null : dto.ContactoNombre.Trim(),
                telefono = string.IsNullOrWhiteSpace(dto.Telefono) ? null : dto.Telefono.Trim(),
                correo = string.IsNullOrWhiteSpace(dto.Correo) ? null : dto.Correo.Trim(),
                direccion = string.IsNullOrWhiteSpace(dto.Direccion) ? null : dto.Direccion.Trim(),
                dias_credito = dto.DiasCredito
            });
            return resp.IsSuccessStatusCode ? (true, $"Proveedor #{idProveedor} actualizado.") : (false, await ExtractErrorAsync(resp));
        }
        catch { return (false, "Sin conexión con el servidor."); }
    }

    public async Task<(bool Ok, string Message)> CambiarEstadoProveedorAsync(int idProveedor, bool estado)
    {
        try
        {
            var resp = await _http.PatchAsJsonAsync($"{BaseUrl}/api/v1/proveedores/{idProveedor}/estado", new { estado });
            return resp.IsSuccessStatusCode
                ? (true, estado ? "Proveedor reactivado." : "Proveedor desactivado.")
                : (false, await ExtractErrorAsync(resp));
        }
        catch { return (false, "Sin conexión con el servidor."); }
    }

    public async Task<(bool Ok, string Message)> CambiarEstadoProductoAsync(int idProducto, bool estado)
    {
        try
        {
            var resp = await _http.PatchAsJsonAsync($"{BaseUrl}/api/v1/productos/{idProducto}/estado", new { estado });
            return resp.IsSuccessStatusCode
                ? (true, estado ? "Producto reactivado y disponible en catálogo/POS." : "Producto desactivado (preservado en historial y Kardex).")
                : (false, await ExtractErrorAsync(resp));
        }
        catch { return (false, "Sin conexión con el servidor."); }
    }

    public async Task<(bool Ok, string Message, int AlertasPrecio)> RegistrarCompraDetalladaAsync(CrearCompraRequestDto dto)
    {
        try
        {
            var resp = await _http.PostAsJsonAsync($"{BaseUrl}/api/v1/compras", dto);
            if (!resp.IsSuccessStatusCode) return (false, await ExtractErrorAsync(resp), 0);
            var doc = await resp.Content.ReadFromJsonAsync<JsonElement>();
            var alertas = doc.TryGetProperty("alertas_cambio_precio", out var a) ? a.GetInt32() : 0;
            var msg = alertas > 0
                ? $"Compra registrada. Se enviaron {alertas} producto(s) a Cambios de Precio para autorización (manteniendo margen actual)."
                : "Compra registrada e inventario actualizado sin variación de costos.";
            return (true, msg, alertas);
        }
        catch { return (false, "Sin conexión con el servidor.", 0); }
    }

    public async Task<(bool Ok, string Message)> RegistrarCompraAsync(CrearCompraRequestDto dto)
    {
        var (ok, msg, _) = await RegistrarCompraDetalladaAsync(dto);
        return (ok, msg);
    }

    public async Task<List<CxpResumenDto>> ObtenerCxpAsync()
    {
        try { return await _http.GetFromJsonAsync<List<CxpResumenDto>>($"{BaseUrl}/api/v1/cxp") ?? new(); }
        catch { return new(); }
    }

    public async Task<(bool Ok, string Error)> RegistrarPagoProveedorAsync(int idCxp, decimal monto, string metodo, string? referencia)
    {
        try
        {
            var resp = await _http.PostAsJsonAsync($"{BaseUrl}/api/v1/cxp/{idCxp}/pagos", new
            {
                monto,
                metodo_pago = metodo,
                referencia
            });
            return resp.IsSuccessStatusCode ? (true, string.Empty) : (false, await ExtractErrorAsync(resp));
        }
        catch { return (false, "Sin conexión con el servidor."); }
    }

    // === COTIZACIONES (RF-05) ===
    public async Task<List<CotizacionResumenDto>> ObtenerCotizacionesAsync()
    {
        try { return await _http.GetFromJsonAsync<List<CotizacionResumenDto>>($"{BaseUrl}/api/v1/cotizaciones") ?? new(); }
        catch { return new(); }
    }

    public async Task<CotizacionDetalleDto?> ObtenerDetalleCotizacionAsync(int idCotizacion)
    {
        try { return await _http.GetFromJsonAsync<CotizacionDetalleDto>($"{BaseUrl}/api/v1/cotizaciones/{idCotizacion}"); }
        catch { return null; }
    }

    public async Task<(bool Ok, string Message)> CrearCotizacionAsync(CrearCotizacionRequestDto dto)
    {
        try
        {
            var resp = await _http.PostAsJsonAsync($"{BaseUrl}/api/v1/cotizaciones", dto);
            if (!resp.IsSuccessStatusCode) return (false, await ExtractErrorAsync(resp));
            var doc = await resp.Content.ReadFromJsonAsync<JsonElement>();
            var num = doc.TryGetProperty("num_cotizacion", out var p) ? p.GetString() : "COT";
            return (true, $"Cotización {num} creada con éxito.");
        }
        catch { return (false, "Sin conexión con el servidor."); }
    }

    public async Task<(bool Ok, string Message)> ConvertirCotizacionAsync(int idCotizacion, string metodoPago, decimal montoPagado)
    {
        try
        {
            var resp = await _http.PostAsJsonAsync($"{BaseUrl}/api/v1/cotizaciones/{idCotizacion}/convertir-venta", new
            {
                metodo_pago = metodoPago,
                monto_pagado = montoPagado
            });
            if (!resp.IsSuccessStatusCode) return (false, await ExtractErrorAsync(resp));
            var doc = await resp.Content.ReadFromJsonAsync<JsonElement>();
            return (true, doc.TryGetProperty("message", out var m) ? (m.GetString() ?? "Convertida.") : "Convertida.");
        }
        catch { return (false, "Sin conexión con el servidor."); }
    }

    // === CONTEOS FÍSICOS & MERMAS (RF-03) ===
    public async Task<List<SesionConteoResumenDto>> ObtenerConteosAsync()
    {
        try { return await _http.GetFromJsonAsync<List<SesionConteoResumenDto>>($"{BaseUrl}/api/v1/conteos") ?? new(); }
        catch { return new(); }
    }

    public async Task<(bool Ok, string Message)> IniciarConteoAsync(string descripcion, int? idCategoria)
    {
        try
        {
            var resp = await _http.PostAsJsonAsync($"{BaseUrl}/api/v1/conteos/iniciar", new
            {
                descripcion,
                id_categoria_filtro = idCategoria
            });
            return resp.IsSuccessStatusCode ? (true, "Sesión de conteo iniciada.") : (false, await ExtractErrorAsync(resp));
        }
        catch { return (false, "Sin conexión con el servidor."); }
    }

    public async Task<(bool Ok, string Message)> EscanearConteoAsync(int idSesion, string codigo, decimal cantidad, bool acumular)
    {
        try
        {
            var resp = await _http.PostAsJsonAsync($"{BaseUrl}/api/v1/conteos/{idSesion}/escanear", new
            {
                codigo,
                cantidad,
                modo_acumular = acumular
            });
            return resp.IsSuccessStatusCode ? (true, $"Escaneo registrado para {codigo}.") : (false, await ExtractErrorAsync(resp));
        }
        catch { return (false, "Sin conexión con el servidor."); }
    }

    public async Task<(bool Ok, string Message)> AplicarAjusteConteoAsync(int idSesion)
    {
        try
        {
            var resp = await _http.PostAsync($"{BaseUrl}/api/v1/conteos/{idSesion}/aplicar-ajuste", null);
            return resp.IsSuccessStatusCode ? (true, "Ajuste perpetuo aplicado al inventario y Kardex.") : (false, await ExtractErrorAsync(resp));
        }
        catch { return (false, "Sin conexión con el servidor."); }
    }

    public async Task<List<MermaResumenDto>> ObtenerMermasAsync()
    {
        try { return await _http.GetFromJsonAsync<List<MermaResumenDto>>($"{BaseUrl}/api/v1/mermas") ?? new(); }
        catch { return new(); }
    }

    public async Task<(bool Ok, MermaResumenDto? Merma, string Message)> RegistrarMermaAsync(int idProducto, decimal cantidad, string tipo, string motivo)
    {
        try
        {
            var resp = await _http.PostAsJsonAsync($"{BaseUrl}/api/v1/mermas", new
            {
                id_producto = idProducto,
                cantidad,
                tipo,
                motivo
            });
            if (!resp.IsSuccessStatusCode) return (false, null, await ExtractErrorAsync(resp));
            var merma = await resp.Content.ReadFromJsonAsync<MermaResumenDto>();
            return (true, merma, "Merma registrada y descontada del Kardex.");
        }
        catch { return (false, null, "Sin conexión con el servidor."); }
    }

    // === CLIENTES & CXC (RF-07 + DTE HACIENDA SV) ===
    public async Task<CatalogosMhDto> ObtenerCatalogosMhAsync()
    {
        try { return await _http.GetFromJsonAsync<CatalogosMhDto>($"{BaseUrl}/api/v1/web/catalogos-mh") ?? new(); }
        catch { return new(); }
    }

    public async Task<List<ClienteDto>> ObtenerClientesAsync()
    {
        try { return await _http.GetFromJsonAsync<List<ClienteDto>>($"{BaseUrl}/api/v1/clientes") ?? new(); }
        catch { return new(); }
    }

    private static object BuildClientePayload(ClienteDto dto) => new
    {
        nombre = dto.Nombre,
        nombre_comercial = string.IsNullOrWhiteSpace(dto.NombreComercial) ? null : dto.NombreComercial.Trim(),
        tipo_documento = dto.TipoDocumentoMh == "36" ? "NIT" : (dto.TipoDocumentoMh == "13" ? "DUI" : "ConsumidorFinal"),
        tipo_documento_mh = string.IsNullOrWhiteSpace(dto.Documento) ? null : (dto.TipoDocumentoMh ?? "13"),
        documento = string.IsNullOrWhiteSpace(dto.Documento) ? null : dto.Documento.Trim(),
        nrc = string.IsNullOrWhiteSpace(dto.Nrc) ? null : dto.Nrc.Trim(),
        cod_actividad = string.IsNullOrWhiteSpace(dto.CodActividad) ? null : dto.CodActividad.Trim(),
        desc_actividad = string.IsNullOrWhiteSpace(dto.DescActividad) ? null : dto.DescActividad.Trim(),
        cod_departamento = string.IsNullOrWhiteSpace(dto.CodDepartamento) ? null : dto.CodDepartamento.Trim(),
        cod_municipio = string.IsNullOrWhiteSpace(dto.CodMunicipio) ? null : dto.CodMunicipio.Trim(),
        es_contribuyente = dto.EsContribuyente,
        telefono = string.IsNullOrWhiteSpace(dto.Telefono) ? null : dto.Telefono.Trim(),
        correo = string.IsNullOrWhiteSpace(dto.Correo) ? null : dto.Correo.Trim(),
        direccion = string.IsNullOrWhiteSpace(dto.Direccion) ? null : dto.Direccion.Trim(),
        permite_credito = dto.PermiteCredito,
        limite_credito = dto.LimiteCredito,
        dias_credito = dto.DiasCredito
    };

    public async Task<(bool Ok, string Message)> CrearClienteAsync(ClienteDto dto)
    {
        try
        {
            var resp = await _http.PostAsJsonAsync($"{BaseUrl}/api/v1/clientes", BuildClientePayload(dto));
            return resp.IsSuccessStatusCode ? (true, "Cliente guardado con datos fiscales DTE.") : (false, await ExtractErrorAsync(resp));
        }
        catch { return (false, "Sin conexión con el servidor."); }
    }

    public async Task<(bool Ok, string Message)> ActualizarClienteAsync(int idCliente, ClienteDto dto)
    {
        try
        {
            var resp = await _http.PutAsJsonAsync($"{BaseUrl}/api/v1/clientes/{idCliente}", BuildClientePayload(dto));
            return resp.IsSuccessStatusCode ? (true, $"Cliente #{idCliente} actualizado correctamente.") : (false, await ExtractErrorAsync(resp));
        }
        catch { return (false, "Sin conexión con el servidor."); }
    }

    public async Task<(bool Ok, string Message)> EliminarClienteAsync(int idCliente)
    {
        try
        {
            var resp = await _http.DeleteAsync($"{BaseUrl}/api/v1/clientes/{idCliente}");
            return resp.IsSuccessStatusCode ? (true, $"Cliente #{idCliente} eliminado correctamente.") : (false, await ExtractErrorAsync(resp));
        }
        catch { return (false, "Sin conexión con el servidor."); }
    }

    public async Task<List<CxcResumenDto>> ObtenerCxcAsync()
    {
        try { return await _http.GetFromJsonAsync<List<CxcResumenDto>>($"{BaseUrl}/api/v1/cxc") ?? new(); }
        catch { return new(); }
    }

    public async Task<(bool Ok, string Message)> RegistrarAbonoCxcAsync(int idCxc, decimal monto, string metodo)
    {
        try
        {
            var resp = await _http.PostAsJsonAsync($"{BaseUrl}/api/v1/cxc/{idCxc}/abonos", new
            {
                monto,
                metodo_pago = metodo
            });
            return resp.IsSuccessStatusCode ? (true, "Abono registrado.") : (false, await ExtractErrorAsync(resp));
        }
        catch { return (false, "Sin conexión con el servidor."); }
    }

    // === HISTORIAL DE VENTAS, KARDEX POR PRODUCTO & REPORTES ===
    public async Task<List<VentaHistorialDto>> ObtenerHistorialVentasAsync(
        DateOnly? desde = null,
        DateOnly? hasta = null,
        string? tipoComprobante = null,
        string? estado = null,
        string? q = null)
    {
        try
        {
            var qs = new List<string> { "limit=300" };
            if (desde.HasValue) qs.Add($"desde={desde.Value:yyyy-MM-dd}");
            if (hasta.HasValue) qs.Add($"hasta={hasta.Value:yyyy-MM-dd}");
            if (!string.IsNullOrWhiteSpace(tipoComprobante)) qs.Add($"tipo_comprobante={Uri.EscapeDataString(tipoComprobante)}");
            if (!string.IsNullOrWhiteSpace(estado)) qs.Add($"estado={Uri.EscapeDataString(estado)}");
            if (!string.IsNullOrWhiteSpace(q)) qs.Add($"q={Uri.EscapeDataString(q.Trim())}");
            return await _http.GetFromJsonAsync<List<VentaHistorialDto>>($"{BaseUrl}/api/v1/ventas?{string.Join("&", qs)}") ?? new();
        }
        catch { return new(); }
    }

    public async Task<VentaDetalleCompletoDto?> ObtenerDetalleVentaAsync(int idVenta)
    {
        try { return await _http.GetFromJsonAsync<VentaDetalleCompletoDto>($"{BaseUrl}/api/v1/ventas/{idVenta}"); }
        catch { return null; }
    }

    public async Task<(bool Ok, string Message)> AnularVentaAsync(int idVenta, string motivo)
    {
        try
        {
            var resp = await _http.PostAsJsonAsync($"{BaseUrl}/api/v1/ventas/{idVenta}/anular", new { motivo });
            return resp.IsSuccessStatusCode ? (true, "Venta anulada y stock reintegrado al inventario.") : (false, await ExtractErrorAsync(resp));
        }
        catch { return (false, "Sin conexión con el servidor."); }
    }

    public async Task<List<KardexItemDto>> ObtenerKardexAsync(
        int? idProducto = null,
        DateOnly? desde = null,
        DateOnly? hasta = null,
        string? tipoMovimiento = null)
    {
        try
        {
            var qs = new List<string> { "limit=300" };
            if (idProducto.HasValue && idProducto.Value > 0) qs.Add($"id_producto={idProducto.Value}");
            if (desde.HasValue) qs.Add($"desde={desde.Value:yyyy-MM-dd}");
            if (hasta.HasValue) qs.Add($"hasta={hasta.Value:yyyy-MM-dd}");
            if (!string.IsNullOrWhiteSpace(tipoMovimiento)) qs.Add($"tipo_movimiento={Uri.EscapeDataString(tipoMovimiento)}");
            return await _http.GetFromJsonAsync<List<KardexItemDto>>($"{BaseUrl}/api/v1/kardex?{string.Join("&", qs)}") ?? new();
        }
        catch { return new(); }
    }

    public async Task<(bool Ok, string RutaArchivo)> DescargarReporteExcelAsync(string endpointRelativo, string nombreArchivo)
    {
        try
        {
            var resp = await _http.GetAsync($"{BaseUrl}{endpointRelativo}");
            if (!resp.IsSuccessStatusCode) return (false, await ExtractErrorAsync(resp, "No se pudo descargar el reporte."));
            var bytes = await resp.Content.ReadAsByteArrayAsync();
            var folder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments), "FerreteriaLaCarmenza", "Reportes");
            Directory.CreateDirectory(folder);
            var safeFile = Path.GetFileName(nombreArchivo);
            var fullPath = Path.Combine(folder, $"{DateTime.Now:yyyyMMdd_HHmm}_{safeFile}");
            await File.WriteAllBytesAsync(fullPath, bytes);
            return (true, fullPath);
        }
        catch { return (false, "Sin conexión con el servidor."); }
    }

    // === PAGOS WOMPI EL SALVADOR (ENLACE / QR / WHATSAPP DESDE POS) ===
    public async Task<(bool Ok, EnlaceWompiDto? Enlace, string Error)> CrearEnlaceWompiPosAsync(
        List<DetalleVentaRequestDto> items,
        decimal descuentoGlobal,
        int? idCliente,
        string? telefonoWhatsapp)
    {
        try
        {
            var resp = await _http.PostAsJsonAsync($"{BaseUrl}/api/v1/pagos/wompi/enlace", new
            {
                items,
                descuento_global = descuentoGlobal,
                id_cliente = idCliente > 0 ? idCliente : null,
                telefono_whatsapp = string.IsNullOrWhiteSpace(telefonoWhatsapp) ? null : telefonoWhatsapp.Trim()
            });
            if (!resp.IsSuccessStatusCode)
                return (false, null, await ExtractErrorAsync(resp, "No se pudo generar el enlace de pago Wompi."));
            var dto = await resp.Content.ReadFromJsonAsync<EnlaceWompiDto>();
            return (dto is not null, dto, dto is null ? "Respuesta inválida de Wompi." : string.Empty);
        }
        catch
        {
            return (false, null, "Sin conexión con el servidor para generar el enlace Wompi.");
        }
    }

    public async Task<(bool Ok, EnlaceWompiDto? Enlace, string Error)> ConsultarEnlaceWompiAsync(string referencia)
    {
        try
        {
            var resp = await _http.GetAsync($"{BaseUrl}/api/v1/pagos/wompi/enlace/{Uri.EscapeDataString(referencia)}");
            if (!resp.IsSuccessStatusCode)
                return (false, null, await ExtractErrorAsync(resp, "No se pudo consultar el estado del pago."));
            var dto = await resp.Content.ReadFromJsonAsync<EnlaceWompiDto>();
            return (dto is not null, dto, string.Empty);
        }
        catch
        {
            return (false, null, "Sin conexión con el servidor.");
        }
    }

    // === FACTURACIÓN ELECTRÓNICA FEL-SV (DTE 2.0) ===
    public async Task<(bool Ok, string Message)> EmitirDteVentaAsync(int idVenta)
    {
        try
        {
            var resp = await _http.PostAsync($"{BaseUrl}/api/v1/fel/ventas/{idVenta}/emitir", null);
            if (!resp.IsSuccessStatusCode) return (false, await ExtractErrorAsync(resp, "No se pudo emitir el DTE."));
            var doc = await resp.Content.ReadFromJsonAsync<JsonElement>();
            var est = doc.TryGetProperty("dte_estado", out var e) ? e.GetString() : "PROCESADO";
            var sello = doc.TryGetProperty("dte_sello_recibido", out var s) ? s.GetString() : null;
            return (true, string.IsNullOrWhiteSpace(sello) ? $"DTE enviado ({est})." : $"DTE {est} · Sello MH: {sello}");
        }
        catch { return (false, "Sin conexión con el servidor para emitir DTE."); }
    }

    public async Task<(bool Ok, string Message)> EnviarCorreoDteVentaAsync(int idVenta, string? email = null)
    {
        try
        {
            var resp = await _http.PostAsJsonAsync($"{BaseUrl}/api/v1/fel/ventas/{idVenta}/enviar-correo", new { email });
            return resp.IsSuccessStatusCode ? (true, "DTE (PDF + JSON) enviado al correo del cliente.") : (false, await ExtractErrorAsync(resp));
        }
        catch { return (false, "Sin conexión con el servidor."); }
    }

    public async Task<(bool Ok, FseResultadoDto? Resultado, string Error)> EmitirFseAsync(EmitirFseRequestDto dto)
    {
        try
        {
            var resp = await _http.PostAsJsonAsync($"{BaseUrl}/api/v1/fel/fse", dto);
            if (!resp.IsSuccessStatusCode)
                return (false, null, await ExtractErrorAsync(resp, "No se pudo emitir la Factura de Sujeto Excluido (FSE 14)."));
            var res = await resp.Content.ReadFromJsonAsync<FseResultadoDto>();
            return (res is not null, res, res is null ? "Respuesta inválida del servidor FEL." : string.Empty);
        }
        catch { return (false, null, "Sin conexión con el servidor para emitir FSE (14)."); }
    }

    public async Task<(bool Ok, EopResultadoDto? Resultado, string Error)> EmitirEopAsync(List<ItemEopRequestDto> items)
    {
        try
        {
            var resp = await _http.PostAsJsonAsync($"{BaseUrl}/api/v1/fel/eventos/eop", new { items });
            if (!resp.IsSuccessStatusCode)
                return (false, null, await ExtractErrorAsync(resp, "No se pudo emitir el Evento de Operaciones Especiales (EOP 17)."));
            var res = await resp.Content.ReadFromJsonAsync<EopResultadoDto>();
            return (res is not null, res, res is null ? "Respuesta inválida del servidor FEL." : string.Empty);
        }
        catch { return (false, null, "Sin conexión con el servidor para emitir EOP (17)."); }
    }

    public async Task<List<EventoFelItemDto>> ObtenerEventosFelAsync()
    {
        try { return await _http.GetFromJsonAsync<List<EventoFelItemDto>>($"{BaseUrl}/api/v1/fel/eventos") ?? new(); }
        catch { return new(); }
    }

    // === USUARIOS Y ROLES (ADMIN) ===
    public async Task<List<RolDto>> ObtenerRolesAsync()
    {
        try { return await _http.GetFromJsonAsync<List<RolDto>>($"{BaseUrl}/api/v1/roles") ?? new(); }
        catch { return new(); }
    }

    public async Task<List<UsuarioGestionDto>> ObtenerUsuariosAsync()
    {
        try { return await _http.GetFromJsonAsync<List<UsuarioGestionDto>>($"{BaseUrl}/api/v1/usuarios") ?? new(); }
        catch { return new(); }
    }

    public async Task<(bool Ok, string Message)> CrearUsuarioAsync(string nombre, string usuario, string? correo, string clave, int idRol)
    {
        try
        {
            var resp = await _http.PostAsJsonAsync($"{BaseUrl}/api/v1/usuarios", new
            {
                nombre_completo = nombre,
                usuario_nombre = usuario,
                correo,
                clave,
                id_rol = idRol
            });
            return resp.IsSuccessStatusCode ? (true, $"Usuario '{usuario}' creado.") : (false, await ExtractErrorAsync(resp));
        }
        catch { return (false, "Sin conexión con el servidor."); }
    }

    public async Task<(bool Ok, string Message)> ActualizarUsuarioAsync(int idUsuario, string nombre, string? correo, int idRol, bool estado, string? nuevaClave)
    {
        try
        {
            var resp = await _http.PutAsJsonAsync($"{BaseUrl}/api/v1/usuarios/{idUsuario}", new
            {
                nombre_completo = nombre,
                correo,
                id_rol = idRol,
                estado,
                nueva_clave = nuevaClave
            });
            return resp.IsSuccessStatusCode ? (true, "Usuario actualizado.") : (false, await ExtractErrorAsync(resp));
        }
        catch { return (false, "Sin conexión con el servidor."); }
    }

    public void Dispose()
    {
        _http.Dispose();
    }
}
