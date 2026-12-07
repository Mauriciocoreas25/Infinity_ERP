using System.Text.Json;
using FerreteriaLaCarmenza.Core.DTOs;
using Microsoft.Data.Sqlite;

namespace FerreteriaLaCarmenza.Infrastructure.Offline;

/// <summary>
/// Espejo local SQLite para catálogo y cola de contingencia offline (US-20 / RNF-03).
/// </summary>
public sealed class OfflineSyncDatabase
{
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

    public void GuardarEspejoCatalogo(IEnumerable<ProductoDto> productos)
    {
        using var conn = new SqliteConnection(_connectionString);
        conn.Open();
        using var tx = conn.BeginTransaction();
        foreach (var p in productos)
        {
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
            cmd.Parameters.AddWithValue("$id", p.IdProducto);
            cmd.Parameters.AddWithValue("$sku", p.SkuInterno);
            cmd.Parameters.AddWithValue("$bar", (object?)p.CodigoBarras ?? DBNull.Value);
            cmd.Parameters.AddWithValue("$nom", p.Nombre);
            cmd.Parameters.AddWithValue("$json", JsonSerializer.Serialize(p));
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
            var prod = JsonSerializer.Deserialize<ProductoDto>(reader.GetString(0));
            if (prod is not null) result.Add(prod);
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
        cmd.Parameters.AddWithValue("$json", JsonSerializer.Serialize(venta));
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
            var item = JsonSerializer.Deserialize<CrearVentaRequestDto>(reader.GetString(0));
            if (item is not null) list.Add(item);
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
}
