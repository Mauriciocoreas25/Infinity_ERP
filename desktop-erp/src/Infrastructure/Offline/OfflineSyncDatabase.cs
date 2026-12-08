using System.Runtime.InteropServices;
using System.Text;
using System.Text.Json;
using FerreteriaLaCarmenza.Core.DTOs;
using Microsoft.Data.Sqlite;

namespace FerreteriaLaCarmenza.Infrastructure.Offline;

/// <summary>
/// Espejo local SQLite para catálogo y cola de contingencia offline (US-20 / RNF-03)
/// con protección en reposo mediante Windows DPAPI (CryptProtectData).
/// </summary>
public sealed class OfflineSyncDatabase
{
    private const string EncPrefix = "DPAPI:";
    private readonly string _connectionString;

    public OfflineSyncDatabase(string? dbPath = null)
    {
        var path = dbPath ?? Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "FerreteriaLaCarmenza",
            "pos_offline_queue.db");
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        _connectionString = $"Data Source={path}";
        InitializeSchema();
    }

    private void InitializeSchema()
    {
        using var conn = new SqliteConnection(_connectionString);
        conn.Open();
        using var cmd = conn.CreateCommand();
        cmd.CommandText = """
            CREATE TABLE IF NOT EXISTS catalogo_espejo (
                id_producto INTEGER PRIMARY KEY,
                sku_interno TEXT NOT NULL,
                codigo_barras TEXT NULL,
                nombre TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS cola_ventas_offline (
                uuid_operacion TEXT PRIMARY KEY,
                payload_json TEXT NOT NULL,
                estado TEXT NOT NULL DEFAULT 'PENDIENTE',
                num_comprobante_local TEXT NOT NULL,
                creado_en TEXT NOT NULL,
                sincronizado_en TEXT NULL
            );
            """;
        cmd.ExecuteNonQuery();
    }

    private static string ProtectString(string plain)
    {
        if (!OperatingSystem.IsWindows()) return plain;
        try
        {
            var plainBytes = Encoding.UTF8.GetBytes(plain);
            var protectedBytes = WindowsDpapi.Protect(plainBytes);
            return EncPrefix + Convert.ToBase64String(protectedBytes);
        }
        catch
        {
            return plain;
        }
    }

    private static string UnprotectString(string stored)
    {
        if (!stored.StartsWith(EncPrefix, StringComparison.Ordinal)) return stored;
        if (!OperatingSystem.IsWindows()) return stored;
        var cipherBytes = Convert.FromBase64String(stored[EncPrefix.Length..]);
        var plainBytes = WindowsDpapi.Unprotect(cipherBytes);
        return Encoding.UTF8.GetString(plainBytes);
    }

    public void GuardarEspejoCatalogo(IEnumerable<ProductoDto> productos, bool incluirCosto = false)
    {
        using var conn = new SqliteConnection(_connectionString);
        conn.Open();
        using var tx = conn.BeginTransaction();
        foreach (var p in productos)
        {
            var safeProd = incluirCosto ? p : new ProductoDto
            {
                IdProducto = p.IdProducto,
                SkuInterno = p.SkuInterno,
                CodigoBarras = p.CodigoBarras,
                Nombre = p.Nombre,
                CategoriaNombre = p.CategoriaNombre,
                MarcaNombre = p.MarcaNombre,
                UnidadBaseNombre = p.UnidadBaseNombre,
                UnidadBaseAbrev = p.UnidadBaseAbrev,
                UnidadEmpaqueNombre = p.UnidadEmpaqueNombre,
                EsGranel = p.EsGranel,
                CantidadPorEmpaque = p.CantidadPorEmpaque,
                PrecioCompra = 0m,
                PrecioDetalle = p.PrecioDetalle,
                PrecioCaja = p.PrecioCaja,
                StockActual = p.StockActual,
                StockReservadoWeb = p.StockReservadoWeb,
                StockDisponible = p.StockDisponible,
                StockMinimo = p.StockMinimo,
                EstadoStock = p.EstadoStock,
                ImagenPrincipalUrl = p.ImagenPrincipalUrl,
                EsDestacado = p.EsDestacado,
                VisibleWeb = p.VisibleWeb
            };

            using var cmd = conn.CreateCommand();
            cmd.Transaction = tx;
            cmd.CommandText = """
                INSERT INTO catalogo_espejo (id_producto, sku_interno, codigo_barras, nombre, payload_json, updated_at)
                VALUES ($id, $sku, $bar, $nom, $json, $now)
                ON CONFLICT(id_producto) DO UPDATE SET
                    sku_interno = excluded.sku_interno,
                    codigo_barras = excluded.codigo_barras,
                    nombre = excluded.nombre,
                    payload_json = excluded.payload_json,
                    updated_at = excluded.updated_at;
                """;
            cmd.Parameters.AddWithValue("$id", safeProd.IdProducto);
            cmd.Parameters.AddWithValue("$sku", safeProd.SkuInterno);
            cmd.Parameters.AddWithValue("$bar", (object?)safeProd.CodigoBarras ?? DBNull.Value);
            cmd.Parameters.AddWithValue("$nom", safeProd.Nombre);
            cmd.Parameters.AddWithValue("$json", ProtectString(JsonSerializer.Serialize(safeProd)));
            cmd.Parameters.AddWithValue("$now", DateTime.Now.ToString("O"));
            cmd.ExecuteNonQuery();
        }
        tx.Commit();
    }

    public List<ProductoDto> BuscarCatalogoLocal(string? termino = null)
    {
        var result = new List<ProductoDto>();
        using var conn = new SqliteConnection(_connectionString);
        conn.Open();
        using var cmd = conn.CreateCommand();
        if (string.IsNullOrWhiteSpace(termino))
        {
            cmd.CommandText = "SELECT payload_json FROM catalogo_espejo ORDER BY nombre LIMIT 200;";
        }
        else
        {
            cmd.CommandText = """
                SELECT payload_json FROM catalogo_espejo
                WHERE nombre LIKE $q OR sku_interno LIKE $q OR codigo_barras LIKE $q
                ORDER BY nombre LIMIT 100;
                """;
            cmd.Parameters.AddWithValue("$q", $"%{termino.Trim()}%");
        }
        using var reader = cmd.ExecuteReader();
        while (reader.Read())
        {
            try
            {
                var json = UnprotectString(reader.GetString(0));
                var prod = JsonSerializer.Deserialize<ProductoDto>(json);
                if (prod is not null) result.Add(prod);
            }
            catch
            {
                // Ignorar registro corrupto o cifrado por otro usuario de Windows
            }
        }
        return result;
    }

    public string EncolarVentaOffline(CrearVentaRequestDto venta)
    {
        var localTicket = $"OFF-{DateTime.Now:yyyyMMddHHmmss}";
        using var conn = new SqliteConnection(_connectionString);
        conn.Open();
        using var cmd = conn.CreateCommand();
        cmd.CommandText = """
            INSERT OR REPLACE INTO cola_ventas_offline (uuid_operacion, payload_json, estado, num_comprobante_local, creado_en)
            VALUES ($uuid, $json, 'PENDIENTE', $ticket, $now);
            """;
        cmd.Parameters.AddWithValue("$uuid", venta.UuidOperacion);
        cmd.Parameters.AddWithValue("$json", ProtectString(JsonSerializer.Serialize(venta)));
        cmd.Parameters.AddWithValue("$ticket", localTicket);
        cmd.Parameters.AddWithValue("$now", DateTime.Now.ToString("O"));
        cmd.ExecuteNonQuery();
        return localTicket;
    }

    public List<CrearVentaRequestDto> ObtenerVentasPendientes()
    {
        var list = new List<CrearVentaRequestDto>();
        using var conn = new SqliteConnection(_connectionString);
        conn.Open();
        using var cmd = conn.CreateCommand();
        cmd.CommandText = "SELECT payload_json FROM cola_ventas_offline WHERE estado = 'PENDIENTE' ORDER BY creado_en ASC;";
        using var reader = cmd.ExecuteReader();
        while (reader.Read())
        {
            try
            {
                var json = UnprotectString(reader.GetString(0));
                var item = JsonSerializer.Deserialize<CrearVentaRequestDto>(json);
                if (item is not null) list.Add(item);
            }
            catch
            {
                // Ignorar registro no descifrable
            }
        }
        return list;
    }

    public int ContarPendientes()
    {
        using var conn = new SqliteConnection(_connectionString);
        conn.Open();
        using var cmd = conn.CreateCommand();
        cmd.CommandText = "SELECT COUNT(*) FROM cola_ventas_offline WHERE estado = 'PENDIENTE';";
        return Convert.ToInt32(cmd.ExecuteScalar());
    }

    public void MarcarSincronizada(string uuidOperacion)
    {
        using var conn = new SqliteConnection(_connectionString);
        conn.Open();
        using var cmd = conn.CreateCommand();
        cmd.CommandText = "UPDATE cola_ventas_offline SET estado = 'SINCRONIZADO', sincronizado_en = $now WHERE uuid_operacion = $uuid;";
        cmd.Parameters.AddWithValue("$now", DateTime.Now.ToString("O"));
        cmd.Parameters.AddWithValue("$uuid", uuidOperacion);
        cmd.ExecuteNonQuery();
    }

    private static class WindowsDpapi
    {
        [StructLayout(LayoutKind.Sequential)]
        private struct DATA_BLOB
        {
            public int cbData;
            public IntPtr pbData;
        }

        [DllImport("crypt32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
        private static extern bool CryptProtectData(
            ref DATA_BLOB pDataIn,
            string? szDataDescr,
            IntPtr pOptionalEntropy,
            IntPtr pvReserved,
            IntPtr pPromptStruct,
            int dwFlags,
            out DATA_BLOB pDataOut);

        [DllImport("crypt32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
        private static extern bool CryptUnprotectData(
            ref DATA_BLOB pDataIn,
            IntPtr ppszDataDescr,
            IntPtr pOptionalEntropy,
            IntPtr pvReserved,
            IntPtr pPromptStruct,
            int dwFlags,
            out DATA_BLOB pDataOut);

        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern IntPtr LocalFree(IntPtr hMem);

        public static byte[] Protect(byte[] data)
        {
            var inBlob = new DATA_BLOB { cbData = data.Length, pbData = Marshal.AllocHGlobal(data.Length) };
            try
            {
                Marshal.Copy(data, 0, inBlob.pbData, data.Length);
                if (!CryptProtectData(ref inBlob, "LaCarmenzaPOS", IntPtr.Zero, IntPtr.Zero, IntPtr.Zero, 0, out var outBlob))
                    throw new InvalidOperationException("No se pudo cifrar el registro con Windows DPAPI.");
                try
                {
                    var result = new byte[outBlob.cbData];
                    Marshal.Copy(outBlob.pbData, result, 0, outBlob.cbData);
                    return result;
                }
                finally
                {
                    LocalFree(outBlob.pbData);
                }
            }
            finally
            {
                Marshal.FreeHGlobal(inBlob.pbData);
            }
        }

        public static byte[] Unprotect(byte[] data)
        {
            var inBlob = new DATA_BLOB { cbData = data.Length, pbData = Marshal.AllocHGlobal(data.Length) };
            try
            {
                Marshal.Copy(data, 0, inBlob.pbData, data.Length);
                if (!CryptUnprotectData(ref inBlob, IntPtr.Zero, IntPtr.Zero, IntPtr.Zero, IntPtr.Zero, 0, out var outBlob))
                    throw new InvalidOperationException("No se pudo descifrar el registro con Windows DPAPI.");
                try
                {
                    var result = new byte[outBlob.cbData];
                    Marshal.Copy(outBlob.pbData, result, 0, outBlob.cbData);
                    return result;
                }
                finally
                {
                    LocalFree(outBlob.pbData);
                }
            }
            finally
            {
                Marshal.FreeHGlobal(inBlob.pbData);
            }
        }
    }
}
