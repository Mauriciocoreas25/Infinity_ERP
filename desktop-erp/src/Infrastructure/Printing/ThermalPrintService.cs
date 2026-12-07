using System.Drawing;
using System.Drawing.Printing;
using System.Runtime.InteropServices;
using FerreteriaLaCarmenza.Core.DTOs;

namespace FerreteriaLaCarmenza.Infrastructure.Printing;

/// <summary>
/// Motor de impresión térmica directa 80mm/58mm y apertura de gaveta ESC/POS vía Spooler Windows nativo.
/// </summary>
public sealed class ThermalPrintService
{
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct DOCINFOW
    {
        [MarshalAs(UnmanagedType.LPWStr)] public string pDocName;
        [MarshalAs(UnmanagedType.LPWStr)] public string? pOutputFile;
        [MarshalAs(UnmanagedType.LPWStr)] public string pDataType;
    }

    [DllImport("winspool.drv", EntryPoint = "OpenPrinterW", SetLastError = true, CharSet = CharSet.Unicode)]
    private static extern bool OpenPrinter(string szPrinter, out nint hPrinter, nint pd);

    [DllImport("winspool.drv", SetLastError = true)]
    private static extern bool ClosePrinter(nint hPrinter);

    [DllImport("winspool.drv", EntryPoint = "StartDocPrinterW", SetLastError = true, CharSet = CharSet.Unicode)]
    private static extern bool StartDocPrinter(nint hPrinter, int level, ref DOCINFOW di);

    [DllImport("winspool.drv", SetLastError = true)]
    private static extern bool EndDocPrinter(nint hPrinter);

    [DllImport("winspool.drv", SetLastError = true)]
    private static extern bool StartPagePrinter(nint hPrinter);

    [DllImport("winspool.drv", SetLastError = true)]
    private static extern bool EndPagePrinter(nint hPrinter);

    [DllImport("winspool.drv", SetLastError = true)]
    private static extern bool WritePrinter(nint hPrinter, byte[] pBytes, int dwCount, out int dwWritten);

    /// <summary>
    /// Envía el pulso estándar ESC/POS (ESC p 0 25 250) para abrir la gaveta conectada a la impresora térmica.
    /// </summary>
    public (bool Ok, string Message) AbrirGaveta(string? impresoraNombre = null)
    {
        try
        {
            var settings = new PrinterSettings();
            var targetPrinter = string.IsNullOrWhiteSpace(impresoraNombre)
                ? settings.PrinterName
                : impresoraNombre;

            if (string.IsNullOrWhiteSpace(targetPrinter))
            {
                return (false, "No hay impresora predeterminada configurada en Windows.");
            }

            // Comando estándar Epson/Star/Bixolon para abrir cajón monedero RJ11
            byte[] pulse = [0x1B, 0x70, 0x00, 0x19, 0xFA];

            if (!OpenPrinter(targetPrinter, out var hPrinter, nint.Zero))
            {
                return (false, $"No se pudo abrir la impresora '{targetPrinter}'.");
            }

            try
            {
                var di = new DOCINFOW { pDocName = "Apertura Gaveta POS", pDataType = "RAW" };
                if (StartDocPrinter(hPrinter, 1, ref di))
                {
                    StartPagePrinter(hPrinter);
                    WritePrinter(hPrinter, pulse, pulse.Length, out _);
                    EndPagePrinter(hPrinter);
                    EndDocPrinter(hPrinter);
                }
            }
            finally
            {
                ClosePrinter(hPrinter);
            }

            return (true, $"Pulso de apertura enviado a gaveta ({targetPrinter}).");
        }
        catch (Exception ex)
        {
            return (false, $"Error al abrir gaveta: {ex.Message}");
        }
    }

    public void ImprimirTicketVenta(
        VentaCreadaDto venta,
        IReadOnlyList<CartLineItem> lineas,
        string cajero,
        string tipoDocumentoTitulo = "TICKET DE VENTA",
        string? impresoraNombre = null,
        int anchoMm = 80)
    {
        using var doc = new PrintDocument();
        if (!string.IsNullOrWhiteSpace(impresoraNombre))
        {
            doc.PrinterSettings.PrinterName = impresoraNombre;
        }

        int widthPx = anchoMm <= 58 ? 190 : 280;
        doc.PrintPage += (_, e) =>
        {
            var g = e.Graphics!;
            using var fontTitle = new Font("Consolas", 10, FontStyle.Bold);
            using var fontBody = new Font("Consolas", 8, FontStyle.Regular);
            using var fontBold = new Font("Consolas", 8, FontStyle.Bold);

            float y = 8;
            float lineH = 14;

            void DrawCenter(string text, Font f)
            {
                var size = g.MeasureString(text, f);
                g.DrawString(text, f, Brushes.Black, Math.Max(0, (widthPx - size.Width) / 2), y);
                y += lineH;
            }

            void DrawLeft(string text, Font f)
            {
                g.DrawString(text, f, Brushes.Black, 4, y);
                y += lineH;
            }

            DrawCenter("FERRETERÍA LA CARMENZA", fontTitle);
            DrawCenter("Ruta Militar, Ent. Col. La Carmenza", fontBody);
            DrawCenter(tipoDocumentoTitulo.ToUpperInvariant(), fontBold);
            DrawCenter($"Comp: {venta.NumComprobante}", fontBold);
            if (venta.EsOffline) DrawCenter("** MODO CONTINGENCIA OFFLINE **", fontBold);
            DrawLeft($"Fecha: {DateTime.Now:dd/MM/yyyy HH:mm}", fontBody);
            DrawLeft($"Cajero: {cajero}", fontBody);
            DrawLeft(new string('-', anchoMm <= 58 ? 28 : 40), fontBody);

            foreach (var item in lineas)
            {
                var nombreCorto = item.Producto.Nombre.Length > 28
                    ? item.Producto.Nombre[..28]
                    : item.Producto.Nombre;
                DrawLeft($"{nombreCorto}", fontBold);
                DrawLeft($"  {item.Cantidad:0.###} {item.Presentacion} x ${item.PrecioUnitario:0.00} = ${item.Subtotal:0.00}", fontBody);
            }

            DrawLeft(new string('-', anchoMm <= 58 ? 28 : 40), fontBody);
            DrawLeft($"SUBTOTAL NETO:  ${venta.Subtotal:0.00}", fontBody);
            DrawLeft($"IVA (13%):      ${venta.Impuesto:0.00}", fontBody);
            DrawLeft($"TOTAL A PAGAR:  ${venta.Total:0.00}", fontTitle);
            if (venta.SaldoPendiente > 0)
            {
                DrawLeft($"ANTICIPO HOY:   ${venta.MontoAbonado:0.00}", fontBold);
                DrawLeft($"SALDO PEND.CxC: ${venta.SaldoPendiente:0.00}", fontTitle);
            }
            else
            {
                DrawLeft($"RECIBIDO:       ${venta.MontoPagado:0.00}", fontBody);
                DrawLeft($"CAMBIO:         ${venta.Cambio:0.00}", fontBold);
            }
            y += 8;
            DrawCenter("¡Gracias por su compra!", fontBody);
        };

        doc.Print();
    }

    private static readonly Dictionary<char, string> Code39Patterns = new()
    {
        ['0'] = "nnnwwnwnn", ['1'] = "wnnwnnnnw", ['2'] = "nnwwnnnnw", ['3'] = "wnwwnnnnn",
        ['4'] = "nnnwwnnnw", ['5'] = "wnnwwnnnn", ['6'] = "nnwwwnnnn", ['7'] = "nnnwnnwnw",
        ['8'] = "wnnwnnwnn", ['9'] = "nnwwnnwnn", ['A'] = "wnnnnwnnw", ['B'] = "nnwnnwnnw",
        ['C'] = "wnwnnwnnn", ['D'] = "nnnnwwnnw", ['E'] = "wnnnwwnnn", ['F'] = "nnwnwwnnn",
        ['G'] = "nnnnnwwnw", ['H'] = "wnnnnwwnn", ['I'] = "nnwnnwwnn", ['J'] = "nnnnwwwnn",
        ['K'] = "wnnnnnnww", ['L'] = "nnwnnnnww", ['M'] = "wnwnnnnwn", ['N'] = "nnnnwnnww",
        ['O'] = "wnnnwnnwn", ['P'] = "nnwnwnnwn", ['Q'] = "nnnnnnwww", ['R'] = "wnnnnnwwn",
        ['S'] = "nnwnnnwwn", ['T'] = "nnnnwnwwn", ['U'] = "wwnnnnnnw", ['V'] = "nwwnnnnnw",
        ['W'] = "wwwnnnnnn", ['X'] = "nwnnwnnnw", ['Y'] = "wwnnwnnnn", ['Z'] = "nwwnwnnnn",
        ['-'] = "nwnnnnwnw", ['.'] = "wwnnnnwnn", [' '] = "nwwnnnwnn", ['*'] = "nwnnwnwnn"
    };

    /// <summary>
    /// Imprime viñetas de góndola con código de barras Code 39 real y escaneable (crítico por 0% códigos de fábrica).
    /// </summary>
    public void ImprimirVinetaPrecio(ProductoDto producto, int copias = 1, string? impresoraNombre = null)
    {
        using var doc = new PrintDocument();
        if (!string.IsNullOrWhiteSpace(impresoraNombre))
        {
            doc.PrinterSettings.PrinterName = impresoraNombre;
        }
        doc.PrinterSettings.Copies = (short)Math.Clamp(copias, 1, 50);

        var codeText = (producto.CodigoBarras ?? producto.SkuInterno).Trim().ToUpperInvariant();
        var encoded = $"*{codeText}*";

        doc.PrintPage += (_, e) =>
        {
            var g = e.Graphics!;
            using var fontSmall = new Font("Consolas", 7, FontStyle.Bold);
            using var fontName = new Font("Segoe UI", 8, FontStyle.Bold);
            using var fontPrice = new Font("Segoe UI", 16, FontStyle.Bold);
            using var fontSub = new Font("Segoe UI", 8, FontStyle.Regular);

            float y = 6;
            g.DrawString("FERRETERÍA LA CARMENZA", fontSmall, Brushes.Black, 6, y);
            y += 12;

            var nombre = producto.Nombre.Length > 34 ? producto.Nombre[..34] : producto.Nombre;
            g.DrawString(nombre, fontName, Brushes.Black, 6, y);
            y += 16;

            g.DrawString($"${producto.PrecioDetalle:0.00} / {producto.UnidadBaseAbrev}", fontPrice, Brushes.Black, 6, y);
            y += 28;

            if (producto.SoportaModoCaja)
            {
                g.DrawString($"Caja ({producto.CantidadPorEmpaque:0.##}): ${producto.PrecioCajaEfectivo:0.00}", fontSub, Brushes.Black, 6, y);
                y += 14;
            }

            // Dibujo vectorial de barras Code 39 (narrow = 1.5px, wide = 3.5px)
            float x = 8;
            float barHeight = 32;
            foreach (char ch in encoded)
            {
                if (!Code39Patterns.TryGetValue(ch, out var pat)) continue;
                for (int i = 0; i < pat.Length; i++)
                {
                    float w = pat[i] == 'w' ? 3.2f : 1.3f;
                    if (i % 2 == 0)
                    {
                        g.FillRectangle(Brushes.Black, x, y, w, barHeight);
                    }
                    x += w;
                }
                x += 1.5f;
            }

            y += barHeight + 3;
            g.DrawString(codeText, fontSmall, Brushes.Black, 14, y);
        };

        doc.Print();
    }
}
