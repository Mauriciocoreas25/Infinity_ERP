using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Text.Json;
using FerreteriaLaCarmenza.Core.DTOs;
using FerreteriaLaCarmenza.Core.Helpers;
using FerreteriaLaCarmenza.Infrastructure.Offline;

namespace FerreteriaLaCarmenza.Infrastructure.Services;

public sealed class ApiClientService
{
    private readonly HttpClient _http;
    private readonly OfflineSyncDatabase _offlineDb;

    public string BaseUrl { get; set; } = "https://infinity-erp-kohl.vercel.app";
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

    public async Task<(bool Ok, string Error)> LoginAsync(string usuario, string clave)
    {
        try
        {
            var resp = await _http.PostAsJsonAsync($"{BaseUrl}/api/v1/auth/login", new LoginRequestDto
            {
                UsuarioNombre = usuario,
                Clave = clave
            });

            if (!resp.IsSuccessStatusCode)
            {
                return (false, "Usuario o contraseña incorrectos.");
            }

            var data = await resp.Content.ReadFromJsonAsync<LoginResponseDto>();
            if (data is null) return (false, "Respuesta inválida del servidor.");

            AccessToken = data.AccessToken;
            CurrentUser = data.Usuario;
            _http.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", AccessToken);
            IsOnline = true;

            // Refresca espejo local en segundo plano para soporte offline
            _ = SincronizarCatalogoLocalAsync();
            return (true, string.Empty);
        }
        catch (Exception ex)
        {
            IsOnline = false;
            return (false, $"No se pudo conectar con la API ({BaseUrl}): {ex.Message}");
        }
    }

    public void Logout()
    {
        AccessToken = null;
        CurrentUser = null;
        _http.DefaultRequestHeaders.Authorization = null;
    }

    public async Task SincronizarCatalogoLocalAsync()
    {
        try
        {
            var productos = await _http.GetFromJsonAsync<List<ProductoDto>>($"{BaseUrl}/api/v1/productos");
            if (productos is not null)
            {
                _offlineDb.GuardarEspejoCatalogo(productos);
                IsOnline = true;
            }
        }
        catch
        {
            IsOnline = false;
        }
    }

    public async Task<List<ProductoDto>> BuscarProductosAsync(string? q = null, bool stockBajo = false)
    {
        try
        {
            var query = $"{BaseUrl}/api/v1/productos?stock_bajo={stockBajo.ToString().ToLowerInvariant()}";
            if (!string.IsNullOrWhiteSpace(q)) query += $"&q={Uri.EscapeDataString(q)}";
            var data = await _http.GetFromJsonAsync<List<ProductoDto>>(query) ?? new();
            IsOnline = true;
            return data;
        }
        catch
        {
            IsOnline = false;
            return _offlineDb.BuscarCatalogoLocal(q);
        }
    }

    public async Task<ProductoDto?> BuscarPorCodigoAsync(string codigo)
    {
        try
        {
            var resp = await _http.GetAsync($"{BaseUrl}/api/v1/productos/buscar-codigo/{Uri.EscapeDataString(codigo.Trim())}");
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
            var dto = await _http.GetFromJsonAsync<DashboardKpisDto>($"{BaseUrl}/api/v1/reportes/dashboard") ?? new();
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
            var dto = await _http.GetFromJsonAsync<DashboardFinancieroDto>(url) ?? new();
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
            var dto = await _http.GetFromJsonAsync<CajaActivaResponseDto>($"{BaseUrl}/api/v1/caja/activa") ?? new();
            IsOnline = true;
            return dto;
        }
        catch
        {
            IsOnline = false;
            return new CajaActivaResponseDto { Activa = false };
        }
    }

    public async Task<(bool Ok, string Message)> AbrirCajaAsync(decimal montoInicial)
    {
        try
        {
            var resp = await _http.PostAsJsonAsync($"{BaseUrl}/api/v1/caja/abrir", new { monto_inicial = montoInicial });
            return resp.IsSuccessStatusCode ? (true, "Turno de caja abierto.") : (false, await resp.Content.ReadAsStringAsync());
        }
        catch (Exception ex)
        {
            return (false, ex.Message);
        }
    }

    public async Task<(bool Ok, string Message)> CerrarCajaZAsync(decimal montoFisico, Dictionary<string, int>? arqueo = null)
    {
        try
        {
            var resp = await _http.PostAsJsonAsync($"{BaseUrl}/api/v1/caja/cerrar-z", new
            {
                monto_fisico_contado = montoFisico,
                detalle_arqueo_json = arqueo
            });
            return resp.IsSuccessStatusCode ? (true, "Corte Z completado.") : (false, await resp.Content.ReadAsStringAsync());
        }
        catch (Exception ex)
        {
            return (false, ex.Message);
        }
    }

    public async Task<(bool Ok, string Message)> RegistrarMovimientoCajaAsync(string tipo, decimal monto, string motivo)
    {
        try
        {
            var resp = await _http.PostAsJsonAsync($"{BaseUrl}/api/v1/caja/movimientos", new
            {
                tipo,
                monto,
                motivo
            });
            return resp.IsSuccessStatusCode ? (true, $"{tipo} de ${monto:0.00} registrado.") : (false, await resp.Content.ReadAsStringAsync());
        }
        catch (Exception ex)
        {
            return (false, ex.Message);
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
                var err = await resp.Content.ReadAsStringAsync();
                return (false, null, err);
            }
            var created = await resp.Content.ReadFromJsonAsync<VentaCreadaDto>();
            return (true, created, string.Empty);
        }
        catch
        {
            // Contingencia offline (US-20): guarda en cola local SQLite para sincronizar al volver la red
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

    public async Task<List<PedidoWebResumenDto>> ObtenerPedidosWebAsync()
    {
        try
        {
            return await _http.GetFromJsonAsync<List<PedidoWebResumenDto>>($"{BaseUrl}/api/v1/pedidos-web") ?? new();
        }
        catch { return new(); }
    }

    public async Task<bool> ActualizarEstadoPedidoWebAsync(int idPedido, string nuevoEstado)
    {
        try
        {
            var resp = await _http.PatchAsJsonAsync($"{BaseUrl}/api/v1/pedidos-web/{idPedido}/estado", new
            {
                estado_pedido = nuevoEstado
            });
            return resp.IsSuccessStatusCode;
        }
        catch { return false; }
    }

    public async Task<List<CambioPrecioDto>> ObtenerCambiosPrecioPendientesAsync()
    {
        try
        {
            return await _http.GetFromJsonAsync<List<CambioPrecioDto>>($"{BaseUrl}/api/v1/cambios-precio?estado=Pendiente") ?? new();
        }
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
            return resp.IsSuccessStatusCode ? (true, string.Empty) : (false, await resp.Content.ReadAsStringAsync());
        }
        catch (Exception ex) { return (false, ex.Message); }
    }

    public async Task<(bool Ok, string Error)> ActualizarProductoAsync(int idProducto, ProductoCreateDto dto)
    {
        try
        {
            var resp = await _http.PutAsJsonAsync($"{BaseUrl}/api/v1/productos/{idProducto}", dto);
            return resp.IsSuccessStatusCode ? (true, string.Empty) : (false, await resp.Content.ReadAsStringAsync());
        }
        catch (Exception ex) { return (false, ex.Message); }
    }

    public async Task<(bool Ok, string UrlOrError)> SubirImagenProductoAsync(int idProducto, Stream stream, string fileName, string contentType)
    {
        try
        {
            using var content = new MultipartFormDataContent();
            using var fileContent = new StreamContent(stream);
            fileContent.Headers.ContentType = new MediaTypeHeaderValue(string.IsNullOrWhiteSpace(contentType) ? "image/jpeg" : contentType);
            content.Add(fileContent, "file", fileName);

            var resp = await _http.PostAsync($"{BaseUrl}/api/v1/productos/{idProducto}/imagen", content);
            if (!resp.IsSuccessStatusCode) return (false, await resp.Content.ReadAsStringAsync());
            var doc = await resp.Content.ReadFromJsonAsync<JsonElement>();
            var url = doc.TryGetProperty("imagen_principal_url", out var u) ? (u.GetString() ?? string.Empty) : string.Empty;
            return (true, url);
        }
        catch (Exception ex) { return (false, ex.Message); }
    }

    // === COMPRAS & CXP ===
    public async Task<List<ProveedorDto>> ObtenerProveedoresAsync()
    {
        try { return await _http.GetFromJsonAsync<List<ProveedorDto>>($"{BaseUrl}/api/v1/proveedores") ?? new(); }
        catch { return new(); }
    }

    public async Task<(bool Ok, string Message)> RegistrarCompraAsync(CrearCompraRequestDto dto)
    {
        try
        {
            var resp = await _http.PostAsJsonAsync($"{BaseUrl}/api/v1/compras", dto);
            if (!resp.IsSuccessStatusCode) return (false, await resp.Content.ReadAsStringAsync());
            var doc = await resp.Content.ReadFromJsonAsync<JsonElement>();
            var alertas = doc.TryGetProperty("alertas_cambio_precio", out var a) ? a.GetInt32() : 0;
            return (true, alertas > 0
                ? $"Compra registrada. Se generaron {alertas} alerta(s) en Cambios de Precio."
                : "Compra registrada e inventario actualizado.");
        }
        catch (Exception ex) { return (false, ex.Message); }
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
            return resp.IsSuccessStatusCode ? (true, string.Empty) : (false, await resp.Content.ReadAsStringAsync());
        }
        catch (Exception ex) { return (false, ex.Message); }
    }

    // === COTIZACIONES (RF-05) ===
    public async Task<List<CotizacionResumenDto>> ObtenerCotizacionesAsync()
    {
        try { return await _http.GetFromJsonAsync<List<CotizacionResumenDto>>($"{BaseUrl}/api/v1/cotizaciones") ?? new(); }
        catch { return new(); }
    }

    public async Task<(bool Ok, string Message)> CrearCotizacionAsync(CrearCotizacionRequestDto dto)
    {
        try
        {
            var resp = await _http.PostAsJsonAsync($"{BaseUrl}/api/v1/cotizaciones", dto);
            if (!resp.IsSuccessStatusCode) return (false, await resp.Content.ReadAsStringAsync());
            var doc = await resp.Content.ReadFromJsonAsync<JsonElement>();
            var num = doc.TryGetProperty("num_cotizacion", out var p) ? p.GetString() : "COT";
            return (true, $"Cotización {num} creada con éxito.");
        }
        catch (Exception ex) { return (false, ex.Message); }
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
            if (!resp.IsSuccessStatusCode) return (false, await resp.Content.ReadAsStringAsync());
            var doc = await resp.Content.ReadFromJsonAsync<JsonElement>();
            return (true, doc.TryGetProperty("message", out var m) ? (m.GetString() ?? "Convertida.") : "Convertida.");
        }
        catch (Exception ex) { return (false, ex.Message); }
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
            return resp.IsSuccessStatusCode ? (true, "Sesión de conteo iniciada.") : (false, await resp.Content.ReadAsStringAsync());
        }
        catch (Exception ex) { return (false, ex.Message); }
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
            return resp.IsSuccessStatusCode ? (true, $"Escaneo registrado para {codigo}.") : (false, await resp.Content.ReadAsStringAsync());
        }
        catch (Exception ex) { return (false, ex.Message); }
    }

    public async Task<(bool Ok, string Message)> AplicarAjusteConteoAsync(int idSesion)
    {
        try
        {
            var resp = await _http.PostAsync($"{BaseUrl}/api/v1/conteos/{idSesion}/aplicar-ajuste", null);
            return resp.IsSuccessStatusCode ? (true, "Ajuste perpetuo aplicado al inventario y Kardex.") : (false, await resp.Content.ReadAsStringAsync());
        }
        catch (Exception ex) { return (false, ex.Message); }
    }

    public async Task<List<MermaResumenDto>> ObtenerMermasAsync()
    {
        try { return await _http.GetFromJsonAsync<List<MermaResumenDto>>($"{BaseUrl}/api/v1/mermas") ?? new(); }
        catch { return new(); }
    }

    public async Task<(bool Ok, string Message)> RegistrarMermaAsync(int idProducto, decimal cantidad, string tipo, string motivo)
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
            return resp.IsSuccessStatusCode ? (true, "Merma registrada y descontada del Kardex.") : (false, await resp.Content.ReadAsStringAsync());
        }
        catch (Exception ex) { return (false, ex.Message); }
    }

    // === CLIENTES & CXC (RF-07) ===
    public async Task<List<ClienteDto>> ObtenerClientesAsync()
    {
        try { return await _http.GetFromJsonAsync<List<ClienteDto>>($"{BaseUrl}/api/v1/clientes") ?? new(); }
        catch { return new(); }
    }

    public async Task<(bool Ok, string Message)> CrearClienteAsync(ClienteDto dto)
    {
        try
        {
            var resp = await _http.PostAsJsonAsync($"{BaseUrl}/api/v1/clientes", dto);
            return resp.IsSuccessStatusCode ? (true, "Cliente guardado.") : (false, await resp.Content.ReadAsStringAsync());
        }
        catch (Exception ex) { return (false, ex.Message); }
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
            return resp.IsSuccessStatusCode ? (true, "Abono registrado.") : (false, await resp.Content.ReadAsStringAsync());
        }
        catch (Exception ex) { return (false, ex.Message); }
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
            return resp.IsSuccessStatusCode ? (true, "Venta anulada y stock reintegrado al inventario.") : (false, await resp.Content.ReadAsStringAsync());
        }
        catch (Exception ex) { return (false, ex.Message); }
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
            var bytes = await _http.GetByteArrayAsync($"{BaseUrl}{endpointRelativo}");
            var folder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments), "FerreteriaLaCarmenza", "Reportes");
            Directory.CreateDirectory(folder);
            var fullPath = Path.Combine(folder, $"{DateTime.Now:yyyyMMdd_HHmm}_{nombreArchivo}");
            await File.WriteAllBytesAsync(fullPath, bytes);
            return (true, fullPath);
        }
        catch (Exception ex) { return (false, ex.Message); }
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
            return resp.IsSuccessStatusCode ? (true, $"Usuario '{usuario}' creado.") : (false, await resp.Content.ReadAsStringAsync());
        }
        catch (Exception ex) { return (false, ex.Message); }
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
            return resp.IsSuccessStatusCode ? (true, "Usuario actualizado.") : (false, await resp.Content.ReadAsStringAsync());
        }
        catch (Exception ex) { return (false, ex.Message); }
    }
}
