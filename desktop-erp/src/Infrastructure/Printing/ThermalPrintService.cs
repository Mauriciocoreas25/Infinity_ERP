using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Printing;
using System.Globalization;
using System.Runtime.InteropServices;
using System.Text;
using FerreteriaLaCarmenza.Core.DTOs;
using QRCoder;

namespace FerreteriaLaCarmenza.Infrastructure.Printing;

/// <summary>
/// Motor de impresión térmica estandarizado conforme a la Normativa de Representación Gráfica
/// DTE 2.0 del Ministerio de Hacienda de El Salvador (80mm / 58mm + QR oficial + gaveta ESC/POS).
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

    // Comandos estándar ESC/POS (Epson / Bixolon / Star / 3nStar / XPrinter / SAT)
    // Pulso RJ11 Pin 2 + Pin 5 para máxima compatibilidad de gavetas monederas
    private static readonly byte[] CmdAbrirGaveta =
    [
        0x1B, 0x70, 0x00, 0x19, 0xFA, // ESC p 0 (Pin 2)
        0x1B, 0x70, 0x01, 0x19, 0xFA  // ESC p 1 (Pin 5)
    ];

    // Avance de 3 líneas + Corte parcial de guillotina (GS V 66 0)
    private static readonly byte[] CmdCortarPapel =
    [
        0x1B, 0x64, 0x03,             // ESC d 3 (alimentar 3 líneas para despejar cuchilla)
        0x1D, 0x56, 0x42, 0x00        // GS V 66 0 (corte parcial estándar con avance)
    ];

    private static bool EsImpresoraVirtual(string printerName)
    {
        var n = printerName.ToUpperInvariant();
        return n.Contains("PDF") || n.Contains("XPS") || n.Contains("ONENOTE") || n.Contains("FAX");
    }

    private (bool Ok, string Message) EnviarRawEscPos(byte[] payload, string docName, string? impresoraNombre = null)
    {
        try
        {
            var settings = new PrinterSettings();
            var targetPrinter = string.IsNullOrWhiteSpace(impresoraNombre)
                ? settings.PrinterName
                : impresoraNombre;

            if (string.IsNullOrWhiteSpace(targetPrinter))
                return (false, "No hay impresora predeterminada configurada en Windows.");

            if (EsImpresoraVirtual(targetPrinter))
                return (true, $"Impresora virtual detectada ({targetPrinter}): pulsos ESC/POS omitidos.");

            if (!OpenPrinter(targetPrinter, out var hPrinter, nint.Zero))
                return (false, $"No se pudo abrir la impresora '{targetPrinter}'.");

            try
            {
                var di = new DOCINFOW { pDocName = docName, pDataType = "RAW" };
                if (StartDocPrinter(hPrinter, 1, ref di))
                {
                    StartPagePrinter(hPrinter);
                    WritePrinter(hPrinter, payload, payload.Length, out _);
                    EndPagePrinter(hPrinter);
                    EndDocPrinter(hPrinter);
                }
            }
            finally
            {
                ClosePrinter(hPrinter);
            }

            return (true, $"Comando ESC/POS enviado ({targetPrinter}).");
        }
        catch (Exception ex)
        {
            return (false, $"Error ESC/POS: {ex.Message}");
        }
    }

    /// <summary>
    /// Envía el pulso eléctrico estándar ESC/POS (Pin 2 y Pin 5 RJ11) para abrir la gaveta conectada a la impresora térmica.
    /// </summary>
    public (bool Ok, string Message) AbrirGaveta(string? impresoraNombre = null)
    {
        var (ok, msg) = EnviarRawEscPos(CmdAbrirGaveta, "Apertura Gaveta POS", impresoraNombre);
        return ok ? (true, msg.Contains("virtual") ? msg : $"Pulso de apertura enviado a gaveta ({impresoraNombre ?? new PrinterSettings().PrinterName}).") : (false, msg);
    }

    /// <summary>
    /// Envía el pulso ESC/POS de avance + corte automático de papel (GS V 66 0).
    /// </summary>
    public (bool Ok, string Message) CortarPapel(string? impresoraNombre = null)
        => EnviarRawEscPos(CmdCortarPapel, "Corte Papel POS", impresoraNombre);

    /// <summary>
    /// Ejecuta la secuencia física posterior a la impresión en un solo trabajo RAW:
    /// 1) Avance + corte de guillotina (si cortarPapel = true)
    /// 2) Pulso eléctrico RJ11 de apertura de gaveta (si abrirGaveta = true)
    /// </summary>
    public (bool Ok, string Message) FinalizarImpresionEscPos(bool cortarPapel, bool abrirGaveta, string? impresoraNombre = null)
    {
        if (!cortarPapel && !abrirGaveta) return (true, string.Empty);
        var bytes = new List<byte>(16);
        if (cortarPapel) bytes.AddRange(CmdCortarPapel);
        if (abrirGaveta) bytes.AddRange(CmdAbrirGaveta);
        return EnviarRawEscPos(bytes.ToArray(), "Fin Impresion ESC/POS", impresoraNombre);
    }

    /// <summary>
    /// Genera un Data URI PNG Base64 con el Código QR oficial de consulta pública MH para previsualización en pantalla.
    /// </summary>
    public static string? GenerarQrDataUri(string? qrUrl)
    {
        if (string.IsNullOrWhiteSpace(qrUrl)) return null;
        try
        {
            using var gen = new QRCodeGenerator();
            using var data = gen.CreateQrCode(qrUrl.Trim(), QRCodeGenerator.ECCLevel.M);
            var png = new PngByteQRCode(data);
            var bytes = png.GetGraphic(5);
            return $"data:image/png;base64,{Convert.ToBase64String(bytes)}";
        }
        catch
        {
            return null;
        }
    }

    public static string ObtenerNombreOficialDte(string? dteTipo, string fallbackTitulo) => dteTipo switch
    {
        "01" => "FACTURA ELECTRÓNICA (DTE-01 · v2)",
        "03" => "COMPROBANTE DE CRÉDITO FISCAL (DTE-03 · v4)",
        "04" => "NOTA DE REMISIÓN (DTE-04 · v4)",
        "05" => "NOTA DE CRÉDITO (DTE-05 · v4)",
        "06" => "NOTA DE DÉBITO (DTE-06 · v4)",
        "14" => "FACTURA DE SUJETO EXCLUIDO (DTE-14 · v2)",
        "17" => "EVENTO DE OPERACIONES ESPECIALES — EOP (DTE-17 · v1)",
        "18" => "EVENTO DE RETORNO — ERET (DTE-18 · v1)",
        _ => fallbackTitulo.ToUpperInvariant(),
    };

    public static DateTime ConvertirAHoraElSalvador(DateTime? fechaHora)
    {
        TimeZoneInfo tzSv;
        try
        {
            tzSv = TimeZoneInfo.FindSystemTimeZoneById("Central America Standard Time");
        }
        catch
        {
            tzSv = TimeZoneInfo.CreateCustomTimeZone("SV", TimeSpan.FromHours(-6), "El Salvador", "El Salvador");
        }

        if (!fechaHora.HasValue)
            return TimeZoneInfo.ConvertTimeFromUtc(DateTime.UtcNow, tzSv);

        var dt = fechaHora.Value;
        if (dt.Kind == DateTimeKind.Utc)
            return TimeZoneInfo.ConvertTimeFromUtc(dt, tzSv);
        if (dt.Kind == DateTimeKind.Local)
            return TimeZoneInfo.ConvertTime(dt, tzSv);
        return dt;
    }

    public static string ConstruirUrlConsultaMh(VentaCreadaDto venta)
    {
        if (!string.IsNullOrWhiteSpace(venta.DteQrUrl))
            return venta.DteQrUrl.Trim();
        if (string.IsNullOrWhiteSpace(venta.DteCodigoGeneracion))
            return string.Empty;
        var amb = string.IsNullOrWhiteSpace(venta.DteAmbiente) ? "00" : venta.DteAmbiente.Trim();
        var fecha = ConvertirAHoraElSalvador(venta.FechaHora).ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
        return $"https://admin.factura.gob.sv/consultaPublica?ambiente={amb}&codGen={venta.DteCodigoGeneracion.Trim()}&fechaEmi={fecha}";
    }

    /// <summary>
    /// Imprime la representación gráfica térmica estandarizada MH DTE 2.0 (80mm o 58mm) con márgenes cero,
    /// ajuste de texto limpio, total en letras y código QR oficial de verificación en factura.gob.sv.
    /// </summary>
    public void ImprimirTicketVenta(
        VentaCreadaDto venta,
        IReadOnlyList<CartLineItem> lineas,
        string cajero,
        string tipoDocumentoTitulo = "FACTURA ELECTRÓNICA",
        string? impresoraNombre = null,
        int anchoMm = 80,
        bool cortarPapel = true,
        bool abrirGavetaAlFinalizar = false)
    {
        using var doc = new PrintDocument();
        doc.DocumentName = $"DTE-{venta.NumComprobante}";
        if (!string.IsNullOrWhiteSpace(impresoraNombre))
        {
            doc.PrinterSettings.PrinterName = impresoraNombre;
        }

        bool es58 = anchoMm <= 58;
        // 1 pulgada = 25.4 mm -> 100 centésimas por pulgada: 80mm ≈ 315, 58mm ≈ 228
        int paperWidthHundredths = es58 ? 228 : 315;
        float marginX = 6f;
        float usableWidth = (es58 ? 208f : 292f) - (marginX * 2);

        // Pre-cálculo de altura para evitar cortes en drivers térmicos continuos
        int estimatedHeightHundredths = Math.Clamp(620 + (lineas.Count * 36) + (venta.DocRelacionado is not null ? 65 : 0), 650, 3200);
        doc.DefaultPageSettings.Margins = new Margins(0, 0, 0, 0);
        doc.DefaultPageSettings.PaperSize = new PaperSize(es58 ? "DTE58mm" : "DTE80mm", paperWidthHundredths, estimatedHeightHundredths);
        doc.OriginAtMargins = false;

        byte[]? qrPngBytes = null;
        var qrUrl = ConstruirUrlConsultaMh(venta);
        if (!string.IsNullOrWhiteSpace(qrUrl))
        {
            try
            {
                using var gen = new QRCodeGenerator();
                using var qrData = gen.CreateQrCode(qrUrl, QRCodeGenerator.ECCLevel.M);
                var pngQr = new PngByteQRCode(qrData);
                qrPngBytes = pngQr.GetGraphic(6);
            }
            catch
            {
                qrPngBytes = null;
            }
        }

        doc.PrintPage += (_, e) =>
        {
            var g = e.Graphics!;
            g.PageUnit = GraphicsUnit.Pixel;
            // En PrintDocument el Graphics está en 100 DPI (centésimas de pulgada) cuando PageUnit = Display
            g.PageUnit = GraphicsUnit.Display;
            g.SmoothingMode = SmoothingMode.AntiAlias;

            float scaleWidth = paperWidthHundredths - (marginX * 2);
            if (scaleWidth < usableWidth) usableWidth = scaleWidth;

            using var fontBrand = new Font("Segoe UI", es58 ? 8.5f : 10f, FontStyle.Bold);
            using var fontDocTitle = new Font("Segoe UI", es58 ? 7.5f : 8.5f, FontStyle.Bold);
            using var fontSection = new Font("Segoe UI", es58 ? 6.8f : 7.5f, FontStyle.Bold);
            using var fontRegular = new Font("Segoe UI", es58 ? 6.5f : 7.2f, FontStyle.Regular);
            using var fontMono = new Font("Consolas", es58 ? 6.2f : 7f, FontStyle.Regular);
            using var fontMonoBold = new Font("Consolas", es58 ? 6.4f : 7.2f, FontStyle.Bold);
            using var fontTotal = new Font("Consolas", es58 ? 8.5f : 9.5f, FontStyle.Bold);
            using var penSolid = new Pen(Color.Black, 1.0f);
            using var penDash = new Pen(Color.Black, 0.7f) { DashStyle = DashStyle.Dash };

            var fmtCenter = new StringFormat { Alignment = StringAlignment.Center, LineAlignment = StringAlignment.Near, Trimming = StringTrimming.Word };
            var fmtLeft = new StringFormat { Alignment = StringAlignment.Near, LineAlignment = StringAlignment.Near, Trimming = StringTrimming.Word };
            var fmtRight = new StringFormat { Alignment = StringAlignment.Far, LineAlignment = StringAlignment.Near, Trimming = StringTrimming.None };

            float y = 8f;

            void DrawWrappedCenter(string text, Font f, float extraGap = 2f)
            {
                if (string.IsNullOrWhiteSpace(text)) return;
                var rect = new RectangleF(marginX, y, usableWidth, 400f);
                var sz = g.MeasureString(text, f, (int)usableWidth, fmtCenter);
                g.DrawString(text, f, Brushes.Black, new RectangleF(marginX, y, usableWidth, sz.Height + 2f), fmtCenter);
                y += sz.Height + extraGap;
            }

            void DrawWrappedLeft(string text, Font f, float extraGap = 1.5f)
            {
                if (string.IsNullOrWhiteSpace(text)) return;
                var sz = g.MeasureString(text, f, (int)usableWidth, fmtLeft);
                g.DrawString(text, f, Brushes.Black, new RectangleF(marginX, y, usableWidth, sz.Height + 2f), fmtLeft);
                y += sz.Height + extraGap;
            }

            void DrawKeyValue(string left, string right, Font fLeft, Font fRight, float extraGap = 2f)
            {
                var rightSz = g.MeasureString(right, fRight);
                float leftMaxW = Math.Max(40f, usableWidth - rightSz.Width - 4f);
                var leftSz = g.MeasureString(left, fLeft, (int)leftMaxW, fmtLeft);
                float rowH = Math.Max(leftSz.Height, rightSz.Height);
                g.DrawString(left, fLeft, Brushes.Black, new RectangleF(marginX, y, leftMaxW, rowH + 2f), fmtLeft);
                g.DrawString(right, fRight, Brushes.Black, new RectangleF(marginX, y, usableWidth, rowH + 2f), fmtRight);
                y += rowH + extraGap;
            }

            void DrawRule(bool solid = false)
            {
                y += 3f;
                g.DrawLine(solid ? penSolid : penDash, marginX, y, marginX + usableWidth, y);
                y += 4f;
            }

            bool esFiscalDte = !string.IsNullOrWhiteSpace(venta.DteTipo);
            bool esCcfONota = venta.DteTipo is "03" or "05" or "06";
            var emisor = venta.Emisor ?? new EmisorDteDto();
            var receptor = venta.Receptor ?? new ReceptorDteDto();
            var fechaDoc = venta.FechaHora ?? DateTime.Now;

            // 1. ENCABEZADO LEGAL MH DTE 2.0
            if (esFiscalDte)
            {
                DrawWrappedCenter("DOCUMENTO TRIBUTARIO ELECTRÓNICO", fontDocTitle, 1f);
                DrawWrappedCenter(ObtenerNombreOficialDte(venta.DteTipo, tipoDocumentoTitulo), fontDocTitle, 2f);
            }
            else
            {
                DrawWrappedCenter(tipoDocumentoTitulo.ToUpperInvariant(), fontDocTitle, 1f);
                DrawWrappedCenter("DOCUMENTO INTERNO — NO VÁLIDO COMO DTE", fontRegular, 2f);
            }

            if (esFiscalDte && string.Equals(venta.DteAmbiente, "00", StringComparison.Ordinal))
            {
                var boxRect = new RectangleF(marginX, y, usableWidth, 16f);
                g.DrawRectangle(penSolid, boxRect.X, boxRect.Y, boxRect.Width, boxRect.Height);
                g.DrawString("AMBIENTE DE PRUEBAS MH (00)", fontSection, Brushes.Black, new RectangleF(marginX, y + 2f, usableWidth, 14f), fmtCenter);
                y += 20f;
            }
            if (venta.EsOffline || string.Equals(venta.DteEstado, "CONTINGENCIA", StringComparison.OrdinalIgnoreCase))
            {
                DrawWrappedCenter("** TRANSMISIÓN EN CONTINGENCIA **", fontSection, 2f);
            }

            // 2. DATOS DEL EMISOR
            DrawRule(solid: true);
            DrawWrappedCenter(emisor.NombreComercial.ToUpperInvariant(), fontBrand, 1f);
            if (!string.IsNullOrWhiteSpace(emisor.RazonSocial) &&
                !string.Equals(emisor.RazonSocial.Trim(), emisor.NombreComercial.Trim(), StringComparison.OrdinalIgnoreCase))
            {
                DrawWrappedCenter(emisor.RazonSocial, fontRegular, 1f);
            }
            if (!string.IsNullOrWhiteSpace(emisor.Nit) || !string.IsNullOrWhiteSpace(emisor.Nrc))
            {
                DrawWrappedCenter($"NIT: {emisor.Nit}   NRC: {emisor.Nrc}", fontMonoBold, 1f);
            }
            if (!string.IsNullOrWhiteSpace(emisor.DescActividad))
            {
                DrawWrappedCenter(emisor.DescActividad, fontRegular, 1f);
            }
            if (!string.IsNullOrWhiteSpace(emisor.Direccion))
            {
                DrawWrappedCenter(emisor.Direccion, fontRegular, 1f);
            }
            var contactoEmisor = string.Join(" · ", new[] { emisor.Telefono, emisor.Correo }.Where(s => !string.IsNullOrWhiteSpace(s)));
            if (!string.IsNullOrWhiteSpace(contactoEmisor))
            {
                DrawWrappedCenter(contactoEmisor, fontRegular, 1f);
            }

            // 3. IDENTIFICACIÓN OFICIAL DTE
            DrawRule();
            if (esFiscalDte)
            {
                DrawWrappedLeft("IDENTIFICACIÓN DTE", fontSection, 1f);
                if (!string.IsNullOrWhiteSpace(venta.DteCodigoGeneracion))
                {
                    DrawWrappedLeft($"Código Generación: {venta.DteCodigoGeneracion}", fontMono, 1f);
                }
                if (!string.IsNullOrWhiteSpace(venta.DteNumeroControl))
                {
                    DrawWrappedLeft($"N° Control: {venta.DteNumeroControl}", fontMonoBold, 1f);
                }
                var selloTexto = !string.IsNullOrWhiteSpace(venta.DteSelloRecibido)
                    ? venta.DteSelloRecibido
                    : (venta.DteEstado ?? "PENDIENTE");
                DrawWrappedLeft($"Sello Recepción: {selloTexto}", fontMono, 1f);
                var modeloTx = venta.EsOffline || venta.DteEstado == "CONTINGENCIA" ? "Diferido (Contingencia)" : "Previo / Normal";
                DrawWrappedLeft($"Modelo/Transmisión: {modeloTx}", fontRegular, 1f);
            }
            DrawKeyValue($"Comp. Interno: {venta.NumComprobante}", $"{fechaDoc:dd/MM/yyyy HH:mm}", fontMono, fontMono, 1f);
            DrawWrappedLeft($"Cajero: {cajero}", fontRegular, 1f);

            // 4. DATOS DEL RECEPTOR
            DrawRule();
            DrawWrappedLeft("RECEPTOR / CLIENTE", fontSection, 1f);
            DrawWrappedLeft($"Nombre: {receptor.Nombre}", fontRegular, 1f);
            if (!string.IsNullOrWhiteSpace(receptor.Documento))
            {
                var docEtiqueta = receptor.TipoDocumentoMh == "36" || esCcfONota ? "NIT" : (receptor.TipoDocumentoMh == "13" ? "DUI" : "Doc");
                var lineaDoc = $"{docEtiqueta}: {receptor.Documento}";
                if (!string.IsNullOrWhiteSpace(receptor.Nrc))
                    lineaDoc += $"   NRC: {receptor.Nrc}";
                DrawWrappedLeft(lineaDoc, fontMono, 1f);
            }
            if (esCcfONota && !string.IsNullOrWhiteSpace(receptor.DescActividad))
            {
                DrawWrappedLeft($"Actividad: {receptor.DescActividad}", fontRegular, 1f);
            }
            if (!string.IsNullOrWhiteSpace(receptor.Direccion))
            {
                DrawWrappedLeft($"Dirección: {receptor.Direccion}", fontRegular, 1f);
            }
            if (!string.IsNullOrWhiteSpace(receptor.Correo))
            {
                DrawWrappedLeft($"Correo: {receptor.Correo}", fontRegular, 1f);
            }

            // 4B. DOCUMENTO RELACIONADO (NC 05 / ND 06)
            if (venta.DocRelacionado is not null)
            {
                DrawRule();
                DrawWrappedLeft("DOCUMENTO RELACIONADO", fontSection, 1f);
                DrawWrappedLeft($"Tipo: DTE-{venta.DocRelacionado.DteTipo ?? "03"} · Comp: {venta.DocRelacionado.NumComprobante}", fontMono, 1f);
                if (!string.IsNullOrWhiteSpace(venta.DocRelacionado.DteCodigoGeneracion))
                    DrawWrappedLeft($"Cód. Gen.: {venta.DocRelacionado.DteCodigoGeneracion}", fontMono, 1f);
                if (!string.IsNullOrWhiteSpace(venta.DocRelacionado.FechaEmision))
                    DrawWrappedLeft($"Fecha Emisión: {venta.DocRelacionado.FechaEmision}", fontMono, 1f);
            }

            // 5. DETALLE DE ARTÍCULOS
            DrawRule(solid: true);
            DrawKeyValue("CANT · DESCRIPCIÓN", "GRAVADA", fontSection, fontSection, 2f);
            DrawRule();

            foreach (var item in lineas)
            {
                DrawWrappedLeft(item.Producto.Nombre, fontSection, 0.5f);
                var detalleLinea = $"{item.Cantidad:0.###} {item.Presentacion} × ${item.PrecioUnitario:0.00}";
                if (item.Descuento > 0)
                    detalleLinea += $" (-${item.Descuento:0.00})";
                DrawKeyValue($"  {detalleLinea}", $"${item.Subtotal:0.00}", fontMono, fontMonoBold, 3f);
            }

            // 6. RESUMEN TRIBUTARIO MH DTE 2.0
            DrawRule(solid: true);
            if (esCcfONota)
            {
                DrawKeyValue("Sumas Ventas Gravadas (Neto):", $"${venta.Subtotal:0.00}", fontRegular, fontMono, 1.5f);
                DrawKeyValue("Impuesto al Valor Agregado (13%):", $"${venta.Impuesto:0.00}", fontRegular, fontMono, 1.5f);
            }
            else
            {
                DrawKeyValue("Ventas Gravadas (IVA incluido):", $"${venta.Total:0.00}", fontRegular, fontMono, 1f);
                DrawKeyValue("IVA 13% incluido en operación:", $"${venta.Impuesto:0.00}", fontRegular, fontMono, 1.5f);
            }
            if (venta.Descuento > 0)
            {
                DrawKeyValue("Descuento Global:", $"-${venta.Descuento:0.00}", fontRegular, fontMono, 1.5f);
            }
            DrawKeyValue("TOTAL A PAGAR:", $"${venta.Total:0.00}", fontTotal, fontTotal, 3f);

            // Total en letras (Normativa DTE)
            DrawWrappedLeft($"SON: {MontoEnLetrasEs(venta.Total)}", fontRegular, 3f);

            // Condición y Forma de pago
            DrawRule();
            var condicionTxt = string.Equals(venta.MetodoPago, "Credito", StringComparison.OrdinalIgnoreCase) || venta.SaldoPendiente > 0
                ? "Crédito / Parcial"
                : "Contado";
            DrawKeyValue($"Condición: {condicionTxt}", $"Pago: {venta.MetodoPago}", fontRegular, fontRegular, 1.5f);
            if (venta.SaldoPendiente > 0)
            {
                DrawKeyValue("Anticipo / Prima recibida:", $"${venta.MontoAbonado:0.00}", fontRegular, fontMonoBold, 1.5f);
                DrawKeyValue("SALDO PENDIENTE (CxC):", $"${venta.SaldoPendiente:0.00}", fontSection, fontMonoBold, 2f);
            }
            else if (venta.Total > 0)
            {
                DrawKeyValue("Monto Recibido:", $"${venta.MontoPagado:0.00}", fontRegular, fontMono, 1f);
                DrawKeyValue("Cambio:", $"${venta.Cambio:0.00}", fontSection, fontMonoBold, 2f);
            }

            // 7. CÓDIGO QR OFICIAL DE CONSULTA PÚBLICA MH
            if (qrPngBytes is not null)
            {
                DrawRule();
                using var ms = new MemoryStream(qrPngBytes);
                using var qrImg = Image.FromStream(ms);
                float qrSize = es58 ? 92f : 112f;
                float qrX = marginX + Math.Max(0f, (usableWidth - qrSize) / 2f);
                g.InterpolationMode = InterpolationMode.NearestNeighbor;
                g.DrawImage(qrImg, qrX, y, qrSize, qrSize);
                y += qrSize + 4f;
                DrawWrappedCenter("Verifique este DTE en factura.gob.sv", fontRegular, 2f);
            }

            // 8. PIE DE TICKET
            DrawRule();
            DrawWrappedCenter("¡Gracias por su compra!", fontSection, 1f);
            DrawWrappedCenter("Conserve este comprobante electrónico", fontRegular, 8f);
            e.HasMorePages = false;
        };

        doc.Print();
        FinalizarImpresionEscPos(cortarPapel: cortarPapel, abrirGaveta: abrirGavetaAlFinalizar, impresoraNombre: impresoraNombre);
    }

    /// <summary>
    /// Helper interno estandarizado para imprimir comprobantes operativos térmicos (80mm / 58mm)
    /// con márgenes cero, tipografía limpia y pulsos posteriores ESC/POS (corte de papel y apertura de gaveta).
    /// </summary>
    private void ImprimirDocumentoOperativoTermico(
        string docName,
        int estimatedHeightHundredths,
        Action<ThermalReceiptCanvas> render,
        string? impresoraNombre = null,
        int anchoMm = 80,
        bool cortarPapel = true,
        bool abrirGaveta = false)
    {
        using var doc = new PrintDocument();
        doc.DocumentName = docName;
        if (!string.IsNullOrWhiteSpace(impresoraNombre))
            doc.PrinterSettings.PrinterName = impresoraNombre;

        bool es58 = anchoMm <= 58;
        int paperWidthHundredths = es58 ? 228 : 315;
        float marginX = 6f;
        float usableWidth = (es58 ? 208f : 292f) - (marginX * 2);

        doc.DefaultPageSettings.Margins = new Margins(0, 0, 0, 0);
        doc.DefaultPageSettings.PaperSize = new PaperSize(
            es58 ? "Ops58mm" : "Ops80mm",
            paperWidthHundredths,
            Math.Clamp(estimatedHeightHundredths, 480, 4200));
        doc.OriginAtMargins = false;

        doc.PrintPage += (_, e) =>
        {
            var g = e.Graphics!;
            g.PageUnit = GraphicsUnit.Display;
            g.SmoothingMode = SmoothingMode.AntiAlias;

            float scaleWidth = paperWidthHundredths - (marginX * 2);
            if (scaleWidth < usableWidth) usableWidth = scaleWidth;

            using var canvas = new ThermalReceiptCanvas(g, marginX, usableWidth, es58);
            render(canvas);
            e.HasMorePages = false;
        };

        doc.Print();
        FinalizarImpresionEscPos(cortarPapel: cortarPapel, abrirGaveta: abrirGaveta, impresoraNombre: impresoraNombre);
    }

    private sealed class ThermalReceiptCanvas : IDisposable
    {
        private readonly Graphics _g;
        private readonly float _marginX;
        private readonly float _usableWidth;
        private float _y = 8f;

        public Font FontBrand { get; }
        public Font FontTitle { get; }
        public Font FontSection { get; }
        public Font FontRegular { get; }
        public Font FontMono { get; }
        public Font FontMonoBold { get; }
        public Font FontTotal { get; }
        private readonly Pen _penSolid;
        private readonly Pen _penDash;
        private readonly StringFormat _fmtCenter = new() { Alignment = StringAlignment.Center, LineAlignment = StringAlignment.Near, Trimming = StringTrimming.Word };
        private readonly StringFormat _fmtLeft = new() { Alignment = StringAlignment.Near, LineAlignment = StringAlignment.Near, Trimming = StringTrimming.Word };
        private readonly StringFormat _fmtRight = new() { Alignment = StringAlignment.Far, LineAlignment = StringAlignment.Near, Trimming = StringTrimming.None };

        public ThermalReceiptCanvas(Graphics g, float marginX, float usableWidth, bool es58)
        {
            _g = g;
            _marginX = marginX;
            _usableWidth = usableWidth;
            FontBrand = new Font("Segoe UI", es58 ? 8.5f : 10f, FontStyle.Bold);
            FontTitle = new Font("Segoe UI", es58 ? 7.5f : 8.5f, FontStyle.Bold);
            FontSection = new Font("Segoe UI", es58 ? 6.8f : 7.5f, FontStyle.Bold);
            FontRegular = new Font("Segoe UI", es58 ? 6.5f : 7.2f, FontStyle.Regular);
            FontMono = new Font("Consolas", es58 ? 6.2f : 7f, FontStyle.Regular);
            FontMonoBold = new Font("Consolas", es58 ? 6.4f : 7.2f, FontStyle.Bold);
            FontTotal = new Font("Consolas", es58 ? 8.5f : 9.5f, FontStyle.Bold);
            _penSolid = new Pen(Color.Black, 1.0f);
            _penDash = new Pen(Color.Black, 0.7f) { DashStyle = DashStyle.Dash };
        }

        public void HeaderEmpresa(string tituloDocumento, string? subtitulo = null)
        {
            Center("FERRETERÍA LA CARMENZA", FontBrand, 1f);
            Center(tituloDocumento.ToUpperInvariant(), FontTitle, 1.5f);
            if (!string.IsNullOrWhiteSpace(subtitulo))
                Center(subtitulo, FontRegular, 1.5f);
            Rule(solid: true);
        }

        public void Center(string text, Font f, float extraGap = 2f)
        {
            if (string.IsNullOrWhiteSpace(text)) return;
            var sz = _g.MeasureString(text, f, (int)_usableWidth, _fmtCenter);
            _g.DrawString(text, f, Brushes.Black, new RectangleF(_marginX, _y, _usableWidth, sz.Height + 2f), _fmtCenter);
            _y += sz.Height + extraGap;
        }

        public void Left(string text, Font f, float extraGap = 1.5f)
        {
            if (string.IsNullOrWhiteSpace(text)) return;
            var sz = _g.MeasureString(text, f, (int)_usableWidth, _fmtLeft);
            _g.DrawString(text, f, Brushes.Black, new RectangleF(_marginX, _y, _usableWidth, sz.Height + 2f), _fmtLeft);
            _y += sz.Height + extraGap;
        }

        public void KeyValue(string left, string right, Font fLeft, Font fRight, float extraGap = 2f)
        {
            var rightSz = _g.MeasureString(right, fRight);
            float leftMaxW = Math.Max(40f, _usableWidth - rightSz.Width - 4f);
            var leftSz = _g.MeasureString(left, fLeft, (int)leftMaxW, _fmtLeft);
            float rowH = Math.Max(leftSz.Height, rightSz.Height);
            _g.DrawString(left, fLeft, Brushes.Black, new RectangleF(_marginX, _y, leftMaxW, rowH + 2f), _fmtLeft);
            _g.DrawString(right, fRight, Brushes.Black, new RectangleF(_marginX, _y, _usableWidth, rowH + 2f), _fmtRight);
            _y += rowH + extraGap;
        }

        public void Rule(bool solid = false)
        {
            _y += 3f;
            _g.DrawLine(solid ? _penSolid : _penDash, _marginX, _y, _marginX + _usableWidth, _y);
            _y += 4f;
        }

        public void Firma(string etiqueta)
        {
            _y += 22f;
            _g.DrawLine(_penSolid, _marginX + 18f, _y, _marginX + _usableWidth - 18f, _y);
            _y += 3f;
            Center(etiqueta, FontRegular, 4f);
        }

        public void Dispose()
        {
            FontBrand.Dispose();
            FontTitle.Dispose();
            FontSection.Dispose();
            FontRegular.Dispose();
            FontMono.Dispose();
            FontMonoBold.Dispose();
            FontTotal.Dispose();
            _penSolid.Dispose();
            _penDash.Dispose();
            _fmtCenter.Dispose();
            _fmtLeft.Dispose();
            _fmtRight.Dispose();
        }
    }

    /// <summary>
    /// Imprime el Comprobante Estandarizado de Apertura de Turno de Caja (80mm / 58mm).
    /// </summary>
    public void ImprimirComprobanteAperturaCaja(
        ResumenCorteDto corte,
        string cajero,
        string? impresoraNombre = null,
        int anchoMm = 80)
    {
        var fechaSv = ConvertirAHoraElSalvador(corte.FechaApertura);
        ImprimirDocumentoOperativoTermico(
            $"APERTURA-TURNO-{corte.IdCorte}",
            520,
            c =>
            {
                c.HeaderEmpresa("COMPROBANTE DE APERTURA DE CAJA", "Control Interno de Efectivo");
                c.KeyValue($"Turno N°: #{corte.IdCorte}", $"{fechaSv:dd/MM/yyyy HH:mm}", c.FontMonoBold, c.FontMono);
                c.Left($"Cajero: {corte.Cajero ?? cajero}", c.FontRegular);
                c.Rule();
                c.KeyValue("FONDO INICIAL RECIBIDO:", $"${corte.MontoInicial:0.00}", c.FontTotal, c.FontTotal, 3f);
                c.Left($"SON: {MontoEnLetrasEs(corte.MontoInicial)}", c.FontRegular, 4f);
                c.Rule();
                c.Firma("Recibido Conforme (Cajero)");
                c.Firma("Autorizado por (Supervisor / Admin)");
                c.Center("Conserve en gaveta hasta Corte Z", c.FontRegular, 6f);
            },
            impresoraNombre,
            anchoMm,
            cortarPapel: true,
            abrirGaveta: true);
    }

    /// <summary>
    /// Imprime el Comprobante Estandarizado de Retiro, Gasto Menor o Ingreso de Efectivo en Caja (80mm / 58mm).
    /// </summary>
    public void ImprimirComprobanteMovimientoCaja(
        MovimientoCajaDetalleDto mov,
        int idCorte,
        string cajero,
        decimal efectivoEsperadoActual,
        string? impresoraNombre = null,
        int anchoMm = 80)
    {
        var fechaSv = ConvertirAHoraElSalvador(mov.FechaHora == default ? null : mov.FechaHora);
        var titulo = mov.Tipo switch
        {
            "Retiro" => "COMPROBANTE DE RETIRO DE EFECTIVO",
            "Gasto" => "COMPROBANTE DE GASTO MENOR DE CAJA",
            "Ingreso" => "COMPROBANTE DE INGRESO DE SENCILLO",
            _ => "COMPROBANTE DE MOVIMIENTO DE CAJA",
        };
        var signo = string.Equals(mov.Tipo, "Ingreso", StringComparison.OrdinalIgnoreCase) ? "+" : "-";
        var folio = string.IsNullOrWhiteSpace(mov.Codigo) ? $"MOV-{mov.IdMovimiento:04d}" : mov.Codigo;

        ImprimirDocumentoOperativoTermico(
            folio,
            600,
            c =>
            {
                c.HeaderEmpresa(titulo, "Control Interno de Tesorería / Caja");
                c.KeyValue($"Folio: {folio}", $"Turno #{idCorte}", c.FontMonoBold, c.FontMonoBold);
                c.KeyValue("Fecha / Hora:", $"{fechaSv:dd/MM/yyyy HH:mm}", c.FontRegular, c.FontMono);
                c.Left($"Cajero: {mov.Cajero ?? cajero}", c.FontRegular);
                c.Left($"Operación: {mov.Tipo.ToUpperInvariant()}", c.FontSection);
                c.Rule();
                c.Left("MOTIVO / CONCEPTO:", c.FontSection, 1f);
                c.Left(mov.Motivo, c.FontRegular, 3f);
                c.Rule(solid: true);
                c.KeyValue("MONTO DEL MOVIMIENTO:", $"{signo}${mov.Monto:0.00}", c.FontTotal, c.FontTotal, 3f);
                c.Left($"SON: {MontoEnLetrasEs(mov.Monto)}", c.FontRegular, 3f);
                c.Rule();
                c.KeyValue("Efectivo esperado en gaveta:", $"${efectivoEsperadoActual:0.00}", c.FontRegular, c.FontMonoBold, 3f);
                c.Firma("Firma Cajero (Entrega / Registra)");
                c.Firma(mov.Tipo == "Retiro" ? "Firma Supervisor / Bóveda (Recibe)" : "Firma Autorización / Recibe");
                c.Center("Adjuntar al Corte Z del turno", c.FontRegular, 6f);
            },
            impresoraNombre,
            anchoMm,
            cortarPapel: true,
            abrirGaveta: true);
    }

    /// <summary>
    /// Imprime el Comprobante Estandarizado de Salida de Mercancía / Merma / Avería (80mm / 58mm).
    /// </summary>
    public void ImprimirComprobanteMerma(
        MermaResumenDto merma,
        string usuarioFallback,
        string? impresoraNombre = null,
        int anchoMm = 80)
    {
        var fechaSv = ConvertirAHoraElSalvador(merma.FechaHora == default ? null : merma.FechaHora);
        var folio = string.IsNullOrWhiteSpace(merma.CodigoMerma) ? $"MRM-{merma.IdMerma:04d}" : merma.CodigoMerma;
        var tipoEtiqueta = merma.Tipo switch
        {
            "Averia" => "AVERÍA / DAÑO",
            "Vencimiento" => "VENCIMIENTO",
            "ConsumoInterno" => "CONSUMO INTERNO",
            "RoboExtravio" => "ROBO / EXTRAVÍO",
            _ => merma.Tipo.ToUpperInvariant(),
        };

        ImprimirDocumentoOperativoTermico(
            folio,
            640,
            c =>
            {
                c.HeaderEmpresa("COMPROBANTE DE SALIDA / MERMA", "Descargo Auditado en Kardex");
                c.KeyValue($"Folio: {folio}", $"{fechaSv:dd/MM/yyyy HH:mm}", c.FontMonoBold, c.FontMono);
                c.Left($"Autorizó / Registró: {merma.Usuario ?? usuarioFallback}", c.FontRegular);
                c.Left($"Tipo de Descargo: {tipoEtiqueta}", c.FontSection);
                c.Rule();
                c.Left("ARTÍCULO DESCARGADO", c.FontSection, 1f);
                c.Left($"SKU: {merma.Sku}", c.FontMonoBold, 1f);
                c.Left(merma.Producto, c.FontRegular, 2f);
                c.KeyValue("Cantidad Descargada:", $"{merma.Cantidad:0.###} {merma.UnidadAbrev ?? "UND"}", c.FontRegular, c.FontMonoBold);
                if (merma.CostoUnitario > 0)
                    c.KeyValue("Costo Unitario (BD):", $"${merma.CostoUnitario:0.00}", c.FontRegular, c.FontMono);
                c.KeyValue("COSTO TOTAL PÉRDIDA:", $"${merma.CostoTotal:0.00}", c.FontTotal, c.FontTotal, 2f);
                c.Left($"SON: {MontoEnLetrasEs(merma.CostoTotal)}", c.FontRegular, 2f);
                if (merma.StockAnterior.HasValue && merma.StockRestante.HasValue)
                {
                    c.Rule();
                    c.KeyValue("Stock Anterior (Kardex):", $"{merma.StockAnterior.Value:0.###}", c.FontRegular, c.FontMono);
                    c.KeyValue("Stock Restante (Kardex):", $"{merma.StockRestante.Value:0.###}", c.FontSection, c.FontMonoBold);
                }
                c.Rule();
                c.Left("MOTIVO DETALLADO:", c.FontSection, 1f);
                c.Left(merma.Motivo, c.FontRegular, 3f);
                c.Firma("Firma Responsable / Bodega");
                c.Firma("Firma Administración / Auditoría");
                c.Center("Movimiento registrado en Kardex Perpetuo", c.FontRegular, 6f);
            },
            impresoraNombre,
            anchoMm,
            cortarPapel: true,
            abrirGaveta: false);
    }

    /// <summary>
    /// Imprime el Corte de Caja Estandarizado (CORTE X parcial o CORTE Z definitivo) en 80mm / 58mm,
    /// detallando cantidad, rango y monto de CADA tipo de documento, estado DTE, formas de pago,
    /// listado individual de retiros/gastos/ingresos, mermas del turno, arqueo y firmas de control.
    /// </summary>
    public void ImprimirCorteCaja(
        ResumenCorteDto corte,
        string tipoCorte,
        string cajeroFallback,
        decimal? montoFisicoContado = null,
        decimal? diferencia = null,
        string? impresoraNombre = null,
        int anchoMm = 80,
        Dictionary<string, int>? detalleArqueo = null)
    {
        bool esCorteZ = string.Equals(tipoCorte, "Z", StringComparison.OrdinalIgnoreCase);
        var fechaAp = ConvertirAHoraElSalvador(corte.FechaApertura);
        var fechaImpresion = ConvertirAHoraElSalvador(esCorteZ ? corte.FechaCierre : null);
        var arqueoEfectivo = detalleArqueo ?? corte.DetalleArqueoJson;
        var arqueoCount = arqueoEfectivo?.Count(kv => kv.Value > 0) ?? 0;
        var movCount = corte.MovimientosDetalle?.Count ?? 0;
        var docCount = corte.DesgloseDocumentos?.Count ?? 0;
        int alturaEst = 1180 + (docCount * 42) + (movCount * 40) + (arqueoCount * 24) + (esCorteZ ? 140 : 0);

        ImprimirDocumentoOperativoTermico(
            $"CORTE-{tipoCorte.ToUpperInvariant()}-TURNO-{corte.IdCorte}",
            alturaEst,
            c =>
            {
                c.HeaderEmpresa(
                    esCorteZ ? "CORTE Z — CIERRE DEFINITIVO DE CAJA" : "CORTE X — ARQUEO PARCIAL DE CAJA",
                    esCorteZ ? "Cierre Oficial de Turno" : "Consulta Parcial — Turno Abierto");

                // 1. IDENTIFICACIÓN DEL TURNO
                c.KeyValue($"Turno N°: #{corte.IdCorte}", $"Estado: {corte.Estado.ToUpperInvariant()}", c.FontMonoBold, c.FontMonoBold);
                c.Left($"Cajero: {corte.Cajero ?? cajeroFallback}", c.FontRegular);
                c.KeyValue("Apertura:", $"{fechaAp:dd/MM/yyyy HH:mm}", c.FontRegular, c.FontMono);
                c.KeyValue(esCorteZ ? "Cierre Z:" : "Corte X:", $"{fechaImpresion:dd/MM/yyyy HH:mm}", c.FontRegular, c.FontMono);

                // 2. DESGLOSE DE DOCUMENTOS EMITIDOS EN EL TURNO
                c.Rule(solid: true);
                c.Left("RESUMEN DE DOCUMENTOS DEL TURNO", c.FontSection, 2f);
                c.KeyValue("DOCUMENTO (CANT.)", "TOTAL", c.FontSection, c.FontSection, 1f);
                c.Rule();

                foreach (var d in corte.DesgloseDocumentos ?? [])
                {
                    var signoDoc = d.Tipo == "NotaCredito" ? "-" : "";
                    c.KeyValue($"{d.Etiqueta} ({d.Cantidad})", $"{signoDoc}${d.Total:0.00}", c.FontRegular, c.FontMonoBold, 0.5f);
                    if (d.Cantidad > 0 && !string.IsNullOrWhiteSpace(d.RangoDel))
                    {
                        var rangoTxt = string.Equals(d.RangoDel, d.RangoAl, StringComparison.Ordinal)
                            ? $"  Folio: {d.RangoDel}"
                            : $"  Del {d.RangoDel} al {d.RangoAl}";
                        c.Left(rangoTxt, c.FontMono, 2f);
                    }
                }

                c.Rule();
                c.KeyValue($"Total Docs. Válidos:", $"{corte.CantidadVentas}", c.FontRegular, c.FontMonoBold);
                c.KeyValue("Ventas Brutas:", $"${corte.TotalVentasBruto:0.00}", c.FontRegular, c.FontMono);
                if (corte.TotalDevoluciones > 0)
                    c.KeyValue("(-) Devoluciones / NC:", $"-${corte.TotalDevoluciones:0.00}", c.FontRegular, c.FontMono);
                c.KeyValue("VENTA NETA DEL TURNO:", $"${corte.TotalVentasNeto:0.00}", c.FontSection, c.FontMonoBold);
                c.KeyValue("IVA 13% incluido:", $"${corte.IvaTotal:0.00}", c.FontRegular, c.FontMono);
                if (corte.DescuentosTotal > 0)
                    c.KeyValue("Descuentos otorgados:", $"${corte.DescuentosTotal:0.00}", c.FontRegular, c.FontMono);

                // 3. ESTADO DTE ANTE HACIENDA
                if (corte.DesgloseDte is not null)
                {
                    c.Rule();
                    c.Left("TRANSMISIÓN DTE (HACIENDA MH)", c.FontSection, 1f);
                    c.KeyValue("Sellados (PROCESADO):", $"{corte.DesgloseDte.Procesados}", c.FontRegular, c.FontMonoBold);
                    if (corte.DesgloseDte.Contingencia > 0)
                        c.KeyValue("En Contingencia:", $"{corte.DesgloseDte.Contingencia}", c.FontRegular, c.FontMono);
                    if (corte.DesgloseDte.Rechazados > 0)
                        c.KeyValue("Rechazados (Revisar):", $"{corte.DesgloseDte.Rechazados}", c.FontSection, c.FontMonoBold);
                }

                // 4. DESGLOSE POR FORMA DE PAGO
                c.Rule(solid: true);
                c.Left("DESGLOSE POR FORMA DE PAGO", c.FontSection, 2f);
                c.KeyValue("Ventas Efectivo:", $"${corte.TotalVentasEfectivo:0.00}", c.FontRegular, c.FontMonoBold);
                c.KeyValue("Ventas Tarjeta / Wompi:", $"${corte.TotalVentasTarjeta:0.00}", c.FontRegular, c.FontMono);
                c.KeyValue("Ventas Transferencia:", $"${corte.TotalVentasTransferencia:0.00}", c.FontRegular, c.FontMono);
                if (corte.TotalVentasCredito > 0)
                    c.KeyValue("Ventas al Crédito (CxC):", $"${corte.TotalVentasCredito:0.00}", c.FontRegular, c.FontMono);
                if (corte.AbonosCxcCantidad > 0)
                {
                    c.KeyValue($"Abonos CxC Efectivo ({corte.AbonosCxcCantidad}):", $"+${corte.AbonosCxcEfectivo:0.00}", c.FontRegular, c.FontMonoBold);
                    if (corte.AbonosCxcOtros > 0)
                        c.KeyValue("Abonos CxC Otros Medios:", $"${corte.AbonosCxcOtros:0.00}", c.FontRegular, c.FontMono);
                }

                // 5. MOVIMIENTOS DE CAJA DETALLADOS (RETIROS, GASTOS, INGRESOS)
                c.Rule(solid: true);
                c.Left($"MOVIMIENTOS DE CAJA ({movCount})", c.FontSection, 2f);
                c.KeyValue("Ingresos de Sencillo:", $"+${corte.IngresosManuales:0.00}", c.FontRegular, c.FontMono);
                c.KeyValue("Retiros a Bóveda:", $"-${corte.RetirosTotal:0.00}", c.FontRegular, c.FontMono);
                c.KeyValue("Gastos / Otros Egresos:", $"-${(corte.GastosTotal + corte.EgresosOtrosTotal):0.00}", c.FontRegular, c.FontMono);

                if (corte.MovimientosDetalle is { Count: > 0 })
                {
                    c.Rule();
                    foreach (var m in corte.MovimientosDetalle)
                    {
                        var horaM = ConvertirAHoraElSalvador(m.FechaHora).ToString("HH:mm");
                        var sg = m.Tipo == "Ingreso" ? "+" : "-";
                        c.KeyValue($"{horaM} [{m.Tipo}] {m.Codigo}", $"{sg}${m.Monto:0.00}", c.FontMono, c.FontMonoBold, 0.5f);
                        c.Left($"  {m.Motivo}", c.FontRegular, 2f);
                    }
                }

                // 6. MERMAS REGISTRADAS EN EL TURNO
                if (corte.CantidadMermasTurno > 0)
                {
                    c.Rule();
                    c.KeyValue($"Mermas del Turno ({corte.CantidadMermasTurno}):", $"${corte.CostoMermasTurno:0.00}", c.FontRegular, c.FontMonoBold);
                }

                // 7. CUADRE / ARQUEO DE EFECTIVO EN GAVETA
                c.Rule(solid: true);
                c.Left("CUADRE DE EFECTIVO EN GAVETA", c.FontSection, 2f);
                c.KeyValue("(+) Fondo Inicial:", $"${corte.MontoInicial:0.00}", c.FontRegular, c.FontMono);
                c.KeyValue("(+) Ventas Efectivo:", $"${corte.TotalVentasEfectivo:0.00}", c.FontRegular, c.FontMono);
                if (corte.AbonosCxcEfectivo > 0)
                    c.KeyValue("(+) Abonos CxC Efectivo:", $"${corte.AbonosCxcEfectivo:0.00}", c.FontRegular, c.FontMono);
                if (corte.IngresosManuales > 0)
                    c.KeyValue("(+) Ingresos Manuales:", $"${corte.IngresosManuales:0.00}", c.FontRegular, c.FontMono);
                if (corte.EgresosManuales > 0)
                    c.KeyValue("(-) Retiros y Gastos:", $"-${corte.EgresosManuales:0.00}", c.FontRegular, c.FontMono);
                c.Rule();
                c.KeyValue("EFECTIVO ESPERADO:", $"${corte.EfectivoEsperado:0.00}", c.FontTotal, c.FontTotal, 2f);

                var contadoFinal = montoFisicoContado ?? corte.MontoFisicoContado;
                var difFinal = diferencia ?? (contadoFinal.HasValue ? contadoFinal.Value - corte.EfectivoEsperado : (decimal?)null);

                // 7B. DETALLE DE CONTEO DE BILLETES Y MONEDAS (ARQUEO)
                if (arqueoEfectivo is { Count: > 0 } && arqueoEfectivo.Values.Any(v => v > 0))
                {
                    (string Key, string Label, decimal Val, bool EsBillete)[] denoms =
                    [
                        ("B100", "Billete $100.00", 100m, true),
                        ("B50",  "Billete $50.00",   50m, true),
                        ("B20",  "Billete $20.00",   20m, true),
                        ("B10",  "Billete $10.00",   10m, true),
                        ("B5",   "Billete $5.00",     5m, true),
                        ("B1",   "Billete $1.00",     1m, true),
                        ("M1",   "Moneda  $1.00",     1m, false),
                        ("M025", "Moneda  $0.25",  0.25m, false),
                        ("M010", "Moneda  $0.10",  0.10m, false),
                        ("M005", "Moneda  $0.05",  0.05m, false),
                        ("M001", "Moneda  $0.01",  0.01m, false),
                    ];
                    c.Rule();
                    c.Left("DETALLE DE ARQUEO (BILLETES Y MONEDAS)", c.FontSection, 1.5f);
                    decimal subBill = 0m, subMon = 0m;
                    foreach (var d in denoms)
                    {
                        if (arqueoEfectivo.TryGetValue(d.Key, out var qty) && qty > 0)
                        {
                            var sub = decimal.Round(qty * d.Val, 2, MidpointRounding.AwayFromZero);
                            if (d.EsBillete) subBill += sub; else subMon += sub;
                            c.KeyValue($"{d.Label} x {qty}", $"${sub:0.00}", c.FontMono, c.FontMonoBold, 1f);
                        }
                    }
                    c.KeyValue("Subtotal Billetes:", $"${subBill:0.00}", c.FontRegular, c.FontMono, 1f);
                    c.KeyValue("Subtotal Monedas:", $"${subMon:0.00}", c.FontRegular, c.FontMono, 1.5f);
                }

                if (esCorteZ || contadoFinal.HasValue)
                {
                    var contadoVal = contadoFinal ?? corte.EfectivoEsperado;
                    var difVal = difFinal ?? 0m;
                    var difTag = difVal == 0m ? "CUADRADO" : (difVal > 0m ? "SOBRANTE" : "FALTANTE");
                    c.Rule();
                    c.KeyValue("EFECTIVO CONTADO:", $"${contadoVal:0.00}", c.FontTotal, c.FontTotal, 2f);
                    c.KeyValue($"DIFERENCIA ({difTag}):", $"{difVal:+$0.00;-$0.00;$0.00}", c.FontSection, c.FontMonoBold, 2f);
                    c.Left($"SON: {MontoEnLetrasEs(contadoVal)}", c.FontRegular, 3f);
                }

                // 8. FIRMAS DE CONTROL INTERNO
                c.Rule();
                c.Firma("Firma Cajero Responsable");
                c.Firma("Firma Administrador / Auditoría");
                c.Center(esCorteZ ? "FIN DE CORTE Z — ARCHIVAR EN CAJA" : "FIN DE CORTE X — CONSULTA PARCIAL", c.FontRegular, 8f);
            },
            impresoraNombre,
            anchoMm,
            cortarPapel: true,
            abrirGaveta: esCorteZ);
    }

    /// <summary>
    /// Convierte un monto monetario USD a texto oficial en español requerido en representaciones gráficas MH.
    /// Ejemplo: 25.50 -> "VEINTICINCO CON 50/100 DÓLARES USD".
    /// </summary>
    public static string MontoEnLetrasEs(decimal monto)
    {
        var abs = Math.Abs(decimal.Round(monto, 2, MidpointRounding.AwayFromZero));
        long enteros = (long)Math.Floor(abs);
        int centavos = (int)Math.Round((abs - enteros) * 100m, MidpointRounding.AwayFromZero);
        if (centavos == 100) { enteros++; centavos = 0; }
        return $"{NumeroEnteroALetras(enteros)} CON {centavos:00}/100 DÓLARES USD";
    }

    private static string NumeroEnteroALetras(long n)
    {
        if (n == 0) return "CERO";
        if (n == 1) return "UN";
        var sb = new StringBuilder();
        if (n >= 1_000_000)
        {
            long millones = n / 1_000_000;
            sb.Append(millones == 1 ? "UN MILLÓN " : $"{NumeroEnteroALetras(millones)} MILLONES ");
            n %= 1_000_000;
        }
        if (n >= 1000)
        {
            long miles = n / 1000;
            sb.Append(miles == 1 ? "MIL " : $"{NumeroEnteroALetras(miles)} MIL ");
            n %= 1000;
        }
        if (n > 0)
        {
            sb.Append(CentenasALetras((int)n));
        }
        return sb.ToString().Trim();
    }

    private static string CentenasALetras(int n)
    {
        string[] unidades = ["", "UN", "DOS", "TRES", "CUATRO", "CINCO", "SEIS", "SIETE", "OCHO", "NUEVE"];
        string[] especiales = ["DIEZ", "ONCE", "DOCE", "TRECE", "CATORCE", "QUINCE", "DIECISÉIS", "DIECISIETE", "DIECIOCHO", "DIECINUEVE"];
        string[] decenas = ["", "DIEZ", "VEINTE", "TREINTA", "CUARENTA", "CINCUENTA", "SESENTA", "SETENTA", "OCHENTA", "NOVENTA"];
        string[] centenas = ["", "CIENTO", "DOSCIENTOS", "TRESCIENTOS", "CUATROCIENTOS", "QUINIENTOS", "SEISCIENTOS", "SETECIENTOS", "OCHOCIENTOS", "NOVECIENTOS"];

        if (n == 100) return "CIEN";
        var partes = new List<string>();
        int c = n / 100;
        int resto = n % 100;
        if (c > 0) partes.Add(centenas[c]);
        if (resto >= 10 && resto <= 19)
        {
            partes.Add(especiales[resto - 10]);
        }
        else if (resto >= 21 && resto <= 29)
        {
            partes.Add($"VEINTI{unidades[resto - 20]}");
        }
        else
        {
            int d = resto / 10;
            int u = resto % 10;
            if (d > 0 && u > 0) partes.Add($"{decenas[d]} Y {unidades[u]}");
            else if (d > 0) partes.Add(decenas[d]);
            else if (u > 0) partes.Add(unidades[u]);
        }
        return string.Join(" ", partes);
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
