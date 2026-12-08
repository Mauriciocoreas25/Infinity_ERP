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

VALID_DEPTOS = {d["codigo"] for d in DEPARTAMENTOS_MH}
VALID_DOC_TYPES_MH = {t["codigo"] for t in TIPOS_DOCUMENTO_MH}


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
