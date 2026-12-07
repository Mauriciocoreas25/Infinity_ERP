from decimal import Decimal, ROUND_HALF_UP


def to_decimal(value: Decimal | float | int | str | None, default: str = "0") -> Decimal:
    if value is None:
        return Decimal(default)
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def round2(value: Decimal | float | int | str) -> Decimal:
    """Redondeo financiero a 2 decimales (MidpointRounding.AwayFromZero)."""
    return to_decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def round3(value: Decimal | float | int | str) -> Decimal:
    """Precisión de inventario y cantidades fraccionadas a 3 decimales."""
    return to_decimal(value).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)


def round4(value: Decimal | float | int | str) -> Decimal:
    """Precisión de costos y precios unitarios a 4 decimales."""
    return to_decimal(value).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


def desglosar_iva_incluido(total: Decimal, porcentaje_iva: Decimal = Decimal("13.00")) -> tuple[Decimal, Decimal]:
    """Desglosa subtotal neto e IVA a partir de un total con IVA incluido (El Salvador 13%)."""
    divisor = Decimal("1") + (porcentaje_iva / Decimal("100"))
    subtotal_neto = round2(total / divisor)
    iva = round2(total - subtotal_neto)
    return subtotal_neto, iva
