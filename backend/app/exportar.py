"""Convierte el resultado de la conciliación a JSON (para la web) y a Excel (para descargar)."""

from io import BytesIO

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

TABLAS = ["conciliados", "solo_banco", "solo_libro", "sugerencias", "agrupaciones"]

HOJAS = {
    "conciliados": "Conciliados",
    "solo_banco": "Solo en banco",
    "solo_libro": "Solo en libro",
    "sugerencias": "Posibles errores",
    "agrupaciones": "Posibles agrupaciones",
}

ENCABEZADOS = {
    "fecha": "Fecha",
    "descripcion": "Descripción",
    "monto": "Monto",
    "fecha_banco": "Fecha banco",
    "descripcion_banco": "Descripción banco",
    "fecha_libro": "Fecha libro",
    "descripcion_libro": "Descripción libro",
    "dias": "Días de diferencia",
    "monto_banco": "Monto banco",
    "monto_libro": "Monto libro",
    "diferencia": "Diferencia",
    "grupo": "Grupo",
    "origen": "Origen",
    "agrupacion": "Agrupación",
}

ETIQUETAS_RESUMEN = {
    "movimientos_banco": "Movimientos en el banco",
    "movimientos_libro": "Movimientos en el libro",
    "conciliados": "Conciliados uno a uno",
    "agrupaciones_confirmadas": "Agrupaciones confirmadas",
    "conciliados_banco": "Movimientos del banco conciliados",
    "conciliados_libro": "Movimientos del libro conciliados",
    "solo_banco": "Solo en banco",
    "solo_libro": "Solo en libro",
    "sugerencias": "Posibles errores de digitación",
    "agrupaciones": "Posibles agrupaciones",
    "porcentaje_conciliado": "% del banco conciliado",
    "total_banco": "Total banco",
    "total_libro": "Total libro",
    "diferencia": "Diferencia banco - libro",
    "tolerancia_dias": "Tolerancia (días)",
}


def _tabla_a_registros(tabla):
    """DataFrame -> lista de diccionarios, con las fechas como texto 'AAAA-MM-DD'."""
    tabla = tabla.copy()
    for columna in tabla.columns:
        if pd.api.types.is_datetime64_any_dtype(tabla[columna]):
            tabla[columna] = tabla[columna].dt.strftime("%Y-%m-%d")
    registros = tabla.to_dict(orient="records")
    for fila in registros:
        for clave, valor in fila.items():
            if hasattr(valor, "item"):  # tipos de numpy -> tipos de Python
                fila[clave] = valor.item()
    return registros


def resultado_a_json(resultado):
    datos = {nombre: _tabla_a_registros(resultado[nombre]) for nombre in TABLAS}
    datos["resumen"] = resultado["resumen"]
    return datos


def _para_excel(tabla):
    """Quita las claves internas: en el Excel basta con saber qué filas son agrupaciones."""
    if "clave" in tabla.columns:
        tabla = tabla.drop(columns="clave")
    if "agrupacion" in tabla.columns:
        tabla = tabla.assign(agrupacion=tabla["agrupacion"].notna().map({True: "Confirmada", False: ""}))
    return tabla


def _dar_formato(hoja, tabla):
    negrita = Font(bold=True, color="FFFFFF")
    relleno = PatternFill("solid", fgColor="1D4E89")
    for celda in hoja[1]:
        celda.font = negrita
        celda.fill = relleno
        celda.alignment = Alignment(vertical="center")

    for indice, columna in enumerate(tabla.columns, start=1):
        letra = get_column_letter(indice)
        largo = max([len(str(columna))] + [len(str(v)) for v in tabla[columna].head(200)])
        hoja.column_dimensions[letra].width = min(max(largo + 2, 10), 50)
        es_fecha = pd.api.types.is_datetime64_any_dtype(tabla[columna])
        es_monto = columna.startswith("monto") or columna == "diferencia"
        for fila in range(2, len(tabla) + 2):
            if es_fecha:
                hoja[f"{letra}{fila}"].number_format = "DD-MM-YYYY"
            elif es_monto:
                hoja[f"{letra}{fila}"].number_format = '"$"#,##0;-"$"#,##0'
    hoja.freeze_panes = "A2"


def exportar_excel(resultado):
    """Devuelve los bytes de un .xlsx con una hoja de resumen y una por tabla."""
    salida = BytesIO()
    with pd.ExcelWriter(salida, engine="openpyxl") as escritor:
        resumen = pd.DataFrame(
            [(ETIQUETAS_RESUMEN[k], v) for k, v in resultado["resumen"].items()],
            columns=["Indicador", "Valor"],
        )
        resumen.to_excel(escritor, sheet_name="Resumen", index=False)
        hoja_resumen = escritor.sheets["Resumen"]
        _dar_formato(hoja_resumen, resumen)
        for fila, clave in enumerate(resultado["resumen"], start=2):
            if clave in ("total_banco", "total_libro", "diferencia"):
                hoja_resumen[f"B{fila}"].number_format = '"$"#,##0;-"$"#,##0'

        for nombre in TABLAS:
            tabla = _para_excel(resultado[nombre])
            tabla.rename(columns=ENCABEZADOS).to_excel(escritor, sheet_name=HOJAS[nombre], index=False)
            _dar_formato(escritor.sheets[HOJAS[nombre]], tabla)
    return salida.getvalue()
