"""Lectura y normalización de cartolas bancarias y libros contables.

Convierte archivos CSV o Excel con formatos distintos a una tabla única
con tres columnas: fecha (datetime), descripcion (texto) y monto (entero en pesos).
Convención de signo: positivo = entra dinero, negativo = sale dinero.
"""

from pathlib import Path
import unicodedata

import pandas as pd

ALIAS_COLUMNAS = {
    "fecha": ["fecha", "fecha movimiento", "fecha contable", "fecha operacion"],
    "descripcion": ["descripcion", "glosa", "detalle", "concepto"],
    "monto": ["monto", "importe", "valor"],
    "cargo": ["cargo", "cargos", "debito", "debitos", "giros"],
    "abono": ["abono", "abonos", "credito", "creditos", "depositos"],
}

FORMATOS_FECHA = [
    "%Y-%m-%d",
    "%Y-%m-%d %H:%M:%S",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%d.%m.%Y",
    "%d/%m/%y",
    "%d-%m-%y",
]


def _limpiar_nombre(nombre):
    """'Descripción ' -> 'descripcion' (minúsculas, sin tildes ni espacios extra)."""
    texto = unicodedata.normalize("NFKD", str(nombre))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return " ".join(texto.lower().split())


def normalizar_monto(valor):
    """Convierte un monto escrito en formato chileno a entero.

    Ejemplos: '$1.250.000' -> 1250000, '-48.500' -> -48500,
    '(8.500)' -> -8500, '1.234,60' -> 1235, '' -> 0.
    """
    if valor is None or pd.isna(valor):
        return 0
    if isinstance(valor, (int, float)):
        return int(round(valor))

    texto = str(valor).strip().replace("$", "").replace(" ", "")
    if texto == "":
        return 0

    negativo = False
    if texto.startswith("(") and texto.endswith(")"):
        negativo = True
        texto = texto[1:-1]
    if texto.startswith("-"):
        negativo = True
        texto = texto[1:]

    texto = texto.replace(".", "").replace(",", ".")
    numero = int(round(float(texto)))
    return -numero if negativo else numero


def normalizar_fecha(valor):
    """Convierte una fecha a Timestamp probando formatos explícitos.

    Siempre interpreta día antes que mes (02/10/2026 = 2 de octubre), salvo
    en formato ISO (2026-10-02), que empieza por el año.
    """
    if isinstance(valor, pd.Timestamp):
        return valor.normalize()
    texto = str(valor).strip()
    for formato in FORMATOS_FECHA:
        try:
            return pd.to_datetime(texto, format=formato).normalize()
        except ValueError:
            continue
    raise ValueError(f"fecha no reconocida: '{texto}'")


def _buscar_columna(columnas, campo):
    for alias in ALIAS_COLUMNAS[campo]:
        if alias in columnas:
            return alias
    return None


def _leer_tabla(origen, nombre_archivo):
    extension = Path(nombre_archivo).suffix.lower()
    if extension in (".xlsx", ".xls"):
        return pd.read_excel(origen, dtype=str)
    if extension == ".csv":
        return pd.read_csv(origen, sep=None, engine="python", dtype=str, encoding="utf-8-sig")
    raise ValueError(f"Formato no soportado: '{extension}'. Usa .csv o .xlsx")


def leer_movimientos(origen, nombre_archivo=None):
    """Lee un archivo y devuelve un DataFrame con fecha, descripcion y monto.

    `origen` puede ser una ruta o un archivo abierto (como el que llega por la API).
    Acepta una columna 'monto' con signo, o dos columnas 'cargo' y 'abono'.
    """
    nombre_archivo = nombre_archivo or str(origen)
    tabla = _leer_tabla(origen, nombre_archivo)
    tabla.columns = [_limpiar_nombre(c) for c in tabla.columns]
    tabla = tabla.dropna(how="all")

    col_fecha = _buscar_columna(tabla.columns, "fecha")
    col_desc = _buscar_columna(tabla.columns, "descripcion")
    col_monto = _buscar_columna(tabla.columns, "monto")
    col_cargo = _buscar_columna(tabla.columns, "cargo")
    col_abono = _buscar_columna(tabla.columns, "abono")

    faltantes = []
    if col_fecha is None:
        faltantes.append("fecha")
    if col_desc is None:
        faltantes.append("descripcion (o glosa)")
    if col_monto is None and (col_cargo is None or col_abono is None):
        faltantes.append("monto (o cargo y abono)")
    if faltantes:
        raise ValueError(
            f"{nombre_archivo}: faltan columnas: {', '.join(faltantes)}. "
            f"Columnas encontradas: {', '.join(tabla.columns)}"
        )

    resultado = pd.DataFrame()

    try:
        resultado["fecha"] = pd.to_datetime(tabla[col_fecha].apply(normalizar_fecha))
    except ValueError as error:
        raise ValueError(f"{nombre_archivo}: {error}")

    resultado["descripcion"] = tabla[col_desc].fillna("").astype(str).str.strip()

    try:
        if col_monto is not None:
            resultado["monto"] = tabla[col_monto].apply(normalizar_monto)
        else:
            abonos = tabla[col_abono].apply(normalizar_monto)
            cargos = tabla[col_cargo].apply(normalizar_monto).abs()
            resultado["monto"] = abonos - cargos
    except ValueError as error:
        raise ValueError(f"{nombre_archivo}: monto no reconocido ({error})")

    resultado = resultado[resultado["monto"] != 0]
    return resultado.reset_index(drop=True)
