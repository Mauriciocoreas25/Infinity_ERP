namespace FerreteriaLaCarmenza.Core.Helpers;

/// <summary>
/// Motor de precisión financiera y fiscal heredado de Coreas ERP.
/// </summary>
public static class FinancialRoundingHelper
{
    public static decimal Round2(decimal value) => Math.Round(value, 2, MidpointRounding.AwayFromZero);
    public static decimal Round3(decimal value) => Math.Round(value, 3, MidpointRounding.AwayFromZero);
    public static decimal Round4(decimal value) => Math.Round(value, 4, MidpointRounding.AwayFromZero);

    public static (decimal SubtotalNeto, decimal Iva) DesglosarIva13(decimal totalConIva)
    {
        var subtotal = Round2(totalConIva / 1.13m);
        var iva = Round2(totalConIva - subtotal);
        return (subtotal, iva);
    }
}
