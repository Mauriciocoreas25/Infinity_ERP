"""
Catálogos oficiales del Ministerio de Hacienda de El Salvador para Facturación Electrónica (DTE):
- CAT-012: Departamentos (14)
- CAT-013: Municipios vigentes (44 municipios)
- CAT-022: Tipos de documento de identificación del receptor
- CAT-019: Actividades económicas frecuentes (ferretería, construcción, comercio y servicios)
"""

DEPARTAMENTOS_MH: list[dict[str, str]] = [
    {"codigo": "01", "nombre": "Ahuachapán"},
    {"codigo": "02", "nombre": "Santa Ana"},
    {"codigo": "03", "nombre": "Sonsonate"},
    {"codigo": "04", "nombre": "Chalatenango"},
    {"codigo": "05", "nombre": "La Libertad"},
    {"codigo": "06", "nombre": "San Salvador"},
    {"codigo": "07", "nombre": "Cuscatlán"},
    {"codigo": "08", "nombre": "La Paz"},
    {"codigo": "09", "nombre": "Cabañas"},
    {"codigo": "10", "nombre": "San Vicente"},
    {"codigo": "11", "nombre": "Usulután"},
    {"codigo": "12", "nombre": "San Miguel"},
    {"codigo": "13", "nombre": "Morazán"},
    {"codigo": "14", "nombre": "La Unión"},
]

# CAT-013 vigente (44 municipios de El Salvador) agrupados por código de departamento
MUNICIPIOS_MH: dict[str, list[dict[str, str]]] = {
    "01": [
        {"codigo": "13", "nombre": "Ahuachapán Norte"},
        {"codigo": "14", "nombre": "Ahuachapán Centro"},
        {"codigo": "15", "nombre": "Ahuachapán Sur"},
    ],
    "02": [
        {"codigo": "14", "nombre": "Santa Ana Norte"},
        {"codigo": "15", "nombre": "Santa Ana Centro"},
        {"codigo": "16", "nombre": "Santa Ana Este"},
        {"codigo": "17", "nombre": "Santa Ana Oeste"},
    ],
    "03": [
        {"codigo": "17", "nombre": "Sonsonate Norte"},
        {"codigo": "18", "nombre": "Sonsonate Centro"},
        {"codigo": "19", "nombre": "Sonsonate Este"},
        {"codigo": "20", "nombre": "Sonsonate Oeste"},
    ],
    "04": [
        {"codigo": "34", "nombre": "Chalatenango Norte"},
        {"codigo": "35", "nombre": "Chalatenango Centro"},
        {"codigo": "36", "nombre": "Chalatenango Sur"},
    ],
    "05": [
        {"codigo": "23", "nombre": "La Libertad Norte"},
        {"codigo": "24", "nombre": "La Libertad Centro"},
        {"codigo": "25", "nombre": "La Libertad Oeste"},
        {"codigo": "26", "nombre": "La Libertad Este"},
        {"codigo": "27", "nombre": "La Libertad Costa"},
        {"codigo": "28", "nombre": "La Libertad Sur"},
    ],
    "06": [
        {"codigo": "20", "nombre": "San Salvador Norte"},
        {"codigo": "21", "nombre": "San Salvador Oeste"},
        {"codigo": "22", "nombre": "San Salvador Este"},
        {"codigo": "23", "nombre": "San Salvador Centro"},
        {"codigo": "24", "nombre": "San Salvador Sur"},
    ],
    "07": [
        {"codigo": "17", "nombre": "Cuscatlán Norte"},
        {"codigo": "18", "nombre": "Cuscatlán Sur"},
    ],
    "08": [
        {"codigo": "23", "nombre": "La Paz Oeste"},
        {"codigo": "24", "nombre": "La Paz Centro"},
        {"codigo": "25", "nombre": "La Paz Este"},
    ],
    "09": [
        {"codigo": "10", "nombre": "Cabañas Oeste"},
        {"codigo": "11", "nombre": "Cabañas Este"},
    ],
    "10": [
        {"codigo": "14", "nombre": "San Vicente Norte"},
        {"codigo": "15", "nombre": "San Vicente Sur"},
    ],
    "11": [
        {"codigo": "24", "nombre": "Usulután Norte"},
        {"codigo": "25", "nombre": "Usulután Este"},
        {"codigo": "26", "nombre": "Usulután Oeste"},
    ],
    "12": [
        {"codigo": "21", "nombre": "San Miguel Norte"},
        {"codigo": "22", "nombre": "San Miguel Centro"},
        {"codigo": "23", "nombre": "San Miguel Oeste"},
    ],
    "13": [
        {"codigo": "27", "nombre": "Morazán Norte"},
        {"codigo": "28", "nombre": "Morazán Sur"},
    ],
    "14": [
        {"codigo": "19", "nombre": "La Unión Norte"},
        {"codigo": "20", "nombre": "La Unión Sur"},
    ],
}

TIPOS_DOCUMENTO_MH: list[dict[str, str]] = [
    {"codigo": "13", "nombre": "DUI"},
    {"codigo": "36", "nombre": "NIT"},
    {"codigo": "02", "nombre": "Carnet de Residente"},
    {"codigo": "03", "nombre": "Pasaporte"},
    {"codigo": "37", "nombre": "Otro"},
]

ACTIVIDADES_ECONOMICAS_MH: list[dict[str, str]] = [
    {"codigo": "41001", "nombre": "Construcción de edificios residenciales"},
    {"codigo": "41002", "nombre": "Construcción de edificios no residenciales"},
    {"codigo": "42100", "nombre": "Construcción de carreteras, calles y caminos"},
    {"codigo": "43210", "nombre": "Instalaciones eléctricas"},
    {"codigo": "43220", "nombre": "Instalación de fontanería, calefacción y aire acondicionado"},
    {"codigo": "43300", "nombre": "Terminación y acabado de edificios"},
    {"codigo": "46630", "nombre": "Venta al por mayor de materiales de construcción y artículos de ferretería"},
    {"codigo": "47520", "nombre": "Venta al por menor de artículos de ferretería, pinturas y productos de vidrio"},
    {"codigo": "47111", "nombre": "Venta en supermercados y comercios no especializados"},
    {"codigo": "47739", "nombre": "Venta al por menor de otros productos n.c.p."},
    {"codigo": "56101", "nombre": "Restaurantes"},
    {"codigo": "68101", "nombre": "Servicio de alquiler y venta de bienes inmuebles"},
    {"codigo": "71101", "nombre": "Servicios de arquitectura y planificación urbana"},
    {"codigo": "71102", "nombre": "Servicios de ingeniería"},
    {"codigo": "81210", "nombre": "Limpieza general y mantenimiento de edificios"},
    {"codigo": "10005", "nombre": "Otros / Actividades no especificadas"},
]

import re

VALID_DEPTOS = {d["codigo"] for d in DEPARTAMENTOS_MH}
VALID_DOC_TYPES_MH = {t["codigo"] for t in TIPOS_DOCUMENTO_MH}

# Mapeo oficial DTE 2.0: (CAT-012 departamento, CAT-013 municipio de los 44 vigentes) -> distrito cabecera CAT-008 (2 dígitos)
# Garantiza que NUNCA se copie el código de municipio dentro de distrito (rechazado por MH).
DISTRITO_DEFAULT_POR_MUNICIPIO: dict[tuple[str, str], str] = {
    # 01 Ahuachapán
    ("01", "13"): "03",  # Ahuachapán Norte -> Atiquizaya
    ("01", "14"): "01",  # Ahuachapán Centro -> Ahuachapán
    ("01", "15"): "08",  # Ahuachapán Sur -> San Francisco Menéndez
    # 02 Santa Ana
    ("02", "14"): "07",  # Santa Ana Norte -> Metapán
    ("02", "15"): "10",  # Santa Ana Centro -> Santa Ana
    ("02", "16"): "02",  # Santa Ana Este -> Coatepeque
    ("02", "17"): "03",  # Santa Ana Oeste -> Chalchuapa
    # 03 Sonsonate
    ("03", "17"): "07",  # Sonsonate Norte -> Juayúa
    ("03", "18"): "15",  # Sonsonate Centro -> Sonsonate
    ("03", "19"): "06",  # Sonsonate Este -> Izalco
    ("03", "20"): "01",  # Sonsonate Oeste -> Acajutla
    # 04 Chalatenango
    ("04", "34"): "12",  # Chalatenango Norte -> La Palma
    ("04", "35"): "16",  # Chalatenango Centro -> Nueva Concepción
    ("04", "36"): "07",  # Chalatenango Sur -> Chalatenango
    # 05 La Libertad
    ("05", "23"): "12",  # La Libertad Norte -> Quezaltepeque
    ("05", "24"): "02",  # La Libertad Centro -> Ciudad Arce
    ("05", "25"): "03",  # La Libertad Oeste -> Colón
    ("05", "26"): "01",  # La Libertad Este -> Antiguo Cuscatlán
    ("05", "27"): "09",  # La Libertad Costa -> La Libertad
    ("05", "28"): "11",  # La Libertad Sur -> Santa Tecla
    # 06 San Salvador
    ("06", "20"): "01",  # San Salvador Norte -> Aguilares
    ("06", "21"): "02",  # San Salvador Oeste -> Apopa
    ("06", "22"): "17",  # San Salvador Este -> Soyapango
    ("06", "23"): "14",  # San Salvador Centro -> San Salvador
    ("06", "24"): "16",  # San Salvador Sur -> Santo Tomás
    # 07 Cuscatlán
    ("07", "17"): "15",  # Cuscatlán Norte -> Suchitoto
    ("07", "18"): "02",  # Cuscatlán Sur -> Cojutepeque
    # 08 La Paz
    ("08", "23"): "08",  # La Paz Oeste -> Olocuilta
    ("08", "24"): "16",  # La Paz Centro -> San Pedro Nonualco
    ("08", "25"): "21",  # La Paz Este -> Zacatecoluca
    # 09 Cabañas
    ("09", "10"): "03",  # Cabañas Oeste -> Ilobasco
    ("09", "11"): "06",  # Cabañas Este -> Sensuntepeque
    # 10 San Vicente
    ("10", "14"): "01",  # San Vicente Norte -> Apastepeque
    ("10", "15"): "10",  # San Vicente Sur -> San Vicente
    # 11 Usulután
    ("11", "24"): "16",  # Usulután Norte -> Santiago de María
    ("11", "25"): "23",  # Usulután Este -> Usulután
    ("11", "26"): "08",  # Usulután Oeste -> Jiquilisco
    # 12 San Miguel
    ("12", "21"): "02",  # San Miguel Norte -> Ciudad Barrios
    ("12", "22"): "17",  # San Miguel Centro -> San Miguel
    ("12", "23"): "04",  # San Miguel Oeste -> Chinameca
    # 13 Morazán
    ("13", "27"): "17",  # Morazán Norte -> Perquín
    ("13", "28"): "19",  # Morazán Sur -> San Francisco Gotera
    # 14 La Unión
    ("14", "19"): "16",  # La Unión Norte -> Santa Rosa de Lima
    ("14", "20"): "08",  # La Unión Sur -> La Unión
}

EMAIL_DTE_REGEX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,15}$")

COMMON_EMAIL_TYPOS: dict[str, str] = {
    "gmai.com": "gmail.com",
    "gmial.com": "gmail.com",
    "gmal.com": "gmail.com",
    "gamil.com": "gmail.com",
    "gmail.co": "gmail.com",
    "gmail.cm": "gmail.com",
    "gmail.con": "gmail.com",
    "gnail.com": "gmail.com",
    "hotmial.com": "hotmail.com",
    "hotmal.com": "hotmail.com",
    "hotmai.com": "hotmail.com",
    "hotmail.con": "hotmail.com",
    "outlok.com": "outlook.com",
    "outloo.com": "outlook.com",
    "outlook.con": "outlook.com",
    "yaho.com": "yahoo.com",
    "yahoo.con": "yahoo.com",
    "icloud.co": "icloud.com",
}


def validar_correo_dte(correo: str | None) -> tuple[bool, str | None, str | None]:
    """
    Valida el formato del correo del receptor para DTE 2.0 y detecta errores tipográficos comunes.
    Retorna: (es_valido, correo_normalizado, mensaje_error)
    """
    if correo is None or not correo.strip():
        return True, None, None
    clean = correo.strip().lower()
    if not EMAIL_DTE_REGEX.match(clean):
        return False, None, f"El correo '{correo.strip()}' no tiene un formato válido para DTE."
    domain = clean.rsplit("@", 1)[1]
    if domain in COMMON_EMAIL_TYPOS:
        sugerido = COMMON_EMAIL_TYPOS[domain]
        return (
            False,
            None,
            f"El correo '{clean}' parece tener un error de escritura en el dominio (@{domain}). ¿Quisiste decir @{sugerido}?",
        )
    return True, clean, None


def construir_direccion_dte20(
    cod_departamento: str | None,
    cod_municipio: str | None,
    complemento: str | None,
    cod_distrito: str | None = None,
) -> dict[str, str]:
    """
    Construye receptor.direccion conforme a Normativa DTE 2.0 (CAT-012 / CAT-013 / CAT-008):
    - Si (departamento, municipio) pertenece al catálogo vigente de 44 municipios (CAT-013),
      envía los 4 campos explícitos: departamento, municipio, distrito (CAT-008 válido) y complemento.
    - Si el cliente aún conserva un código histórico de 262 municipios (ej. 12/17 o 06/14),
      envía catMunicipio de 4 dígitos + complemento (sin distrito) para que FEL-SV lo geocodifique.
    """
    depto = (cod_departamento or "14").strip().zfill(2)[:2]
    muni = (cod_municipio or "20").strip().zfill(2)[:2]
    texto = (complemento or "La Unión, El Salvador").strip() or "La Unión, El Salvador"

    distrito_default = DISTRITO_DEFAULT_POR_MUNICIPIO.get((depto, muni))
    if distrito_default:
        distrito_clean = (cod_distrito or "").strip().zfill(2)[:2] if cod_distrito and cod_distrito.strip() else ""
        # Nunca copiar el código de municipio dentro de distrito (ej. municipio "22" != distrito "22")
        distrito_final = distrito_clean if (distrito_clean and distrito_clean != muni) else distrito_default
        return {
            "departamento": depto,
            "municipio": muni,
            "distrito": distrito_final,
            "complemento": texto,
        }

    # Código histórico de 4 dígitos (262 municipios): FEL-SV lo resuelve automáticamente
    return {
        "catMunicipio": f"{depto}{muni}",
        "complemento": texto,
    }


def is_valid_depto_muni(cod_departamento: str | None, cod_municipio: str | None) -> bool:
    if not cod_departamento or cod_departamento not in VALID_DEPTOS:
        return False
    if not cod_municipio:
        return False
    return any(m["codigo"] == cod_municipio for m in MUNICIPIOS_MH.get(cod_departamento, []))


def get_desc_actividad(cod_actividad: str | None, fallback: str | None = None) -> str | None:
    if fallback and fallback.strip():
        return fallback.strip()
    if not cod_actividad:
        return None
    for act in ACTIVIDADES_ECONOMICAS_MH:
        if act["codigo"] == cod_actividad:
            return act["nombre"]
    return fallback
