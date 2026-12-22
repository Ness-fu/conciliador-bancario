"""Motor de conciliación bancaria.

Cruza los movimientos de la cartola del banco con los del libro contable.
Dos movimientos se concilian cuando tienen el mismo monto y sus fechas están
a lo más a `tolerancia_dias` de distancia. Cada movimiento se usa una sola vez.

Además, entre los movimientos que quedan pendientes, sugiere pares con montos
parecidos (posibles errores de digitación) para que una persona los revise.
"""

import pandas as pd

TOLERANCIA_DIAS = 3
MARGEN_SUGERENCIA = 0.10  # 10 % de diferencia como máximo


def _emparejar(pares, usados_banco, usados_libro):
    """Recorre pares ya ordenados y elige cada movimiento una sola vez (algoritmo greedy)."""
    elegidos = []
    for par in pares.itertuples(index=False):
        if par.index_banco in usados_banco or par.index_libro in usados_libro:
            continue
        usados_banco.add(par.index_banco)
        usados_libro.add(par.index_libro)
        elegidos.append(par)
    return elegidos


def sugerir_coincidencias(solo_banco, solo_libro, tolerancia_dias=TOLERANCIA_DIAS,
                          margen=MARGEN_SUGERENCIA):
    """Busca pares pendientes con montos parecidos, del mismo signo y fechas cercanas.

    No los concilia: solo los propone para revisión, porque un monto distinto
    puede ser un error de digitación o dos movimientos que no tienen relación.
    """
    columnas = [
        "fecha_banco", "descripcion_banco", "monto_banco",
        "fecha_libro", "descripcion_libro", "monto_libro", "diferencia",
    ]
    if solo_banco.empty or solo_libro.empty:
        return pd.DataFrame(columns=columnas)

    pares = solo_banco.reset_index().merge(
        solo_libro.reset_index(), how="cross", suffixes=("_banco", "_libro")
    )
    pares["dias"] = (pares["fecha_banco"] - pares["fecha_libro"]).abs().dt.days
    pares["diferencia"] = pares["monto_banco"] - pares["monto_libro"]
    mismo_signo = (pares["monto_banco"] > 0) == (pares["monto_libro"] > 0)
    cercano = pares["diferencia"].abs() <= margen * pares["monto_libro"].abs()
    pares = pares[mismo_signo & cercano & (pares["dias"] <= tolerancia_dias)]
    pares = pares.assign(abs_dif=pares["diferencia"].abs())
    pares = pares.sort_values(["abs_dif", "dias", "index_banco", "index_libro"])

    elegidos = _emparejar(pares, set(), set())
    return pd.DataFrame(elegidos, columns=pares.columns)[columnas].reset_index(drop=True)


def conciliar(banco, libro, tolerancia_dias=TOLERANCIA_DIAS):
    """Concilia dos DataFrames con columnas fecha, descripcion y monto.

    Devuelve un diccionario con:
      - conciliados: pares banco/libro que calzan
      - solo_banco: movimientos del banco sin registro contable
      - solo_libro: registros contables que el banco aún no refleja
      - sugerencias: pares pendientes con montos parecidos, para revisar
      - resumen: totales y diferencia entre ambos
    """
    banco = banco.reset_index(drop=True)
    libro = libro.reset_index(drop=True)

    pares = banco.reset_index().merge(
        libro.reset_index(), on="monto", suffixes=("_banco", "_libro")
    )
    pares["dias"] = (pares["fecha_banco"] - pares["fecha_libro"]).abs().dt.days
    pares = pares[pares["dias"] <= tolerancia_dias]
    pares = pares.sort_values(["dias", "index_banco", "index_libro"])

    usados_banco = set()
    usados_libro = set()
    elegidos = _emparejar(pares, usados_banco, usados_libro)

    columnas_conciliados = [
        "fecha_banco", "descripcion_banco", "fecha_libro", "descripcion_libro", "monto", "dias",
    ]
    conciliados = pd.DataFrame(elegidos, columns=pares.columns)[columnas_conciliados]
    conciliados = conciliados.sort_values("fecha_banco").reset_index(drop=True)

    solo_banco = banco.drop(index=list(usados_banco)).sort_values("fecha").reset_index(drop=True)
    solo_libro = libro.drop(index=list(usados_libro)).sort_values("fecha").reset_index(drop=True)
    sugerencias = sugerir_coincidencias(solo_banco, solo_libro, tolerancia_dias)

    total_banco = int(banco["monto"].sum())
    total_libro = int(libro["monto"].sum())

    resumen = {
        "movimientos_banco": len(banco),
        "movimientos_libro": len(libro),
        "conciliados": len(conciliados),
        "solo_banco": len(solo_banco),
        "solo_libro": len(solo_libro),
        "sugerencias": len(sugerencias),
        "porcentaje_conciliado": round(100 * len(conciliados) / max(len(banco), 1), 1),
        "total_banco": total_banco,
        "total_libro": total_libro,
        "diferencia": total_banco - total_libro,
        "tolerancia_dias": tolerancia_dias,
    }

    return {
        "conciliados": conciliados,
        "solo_banco": solo_banco,
        "solo_libro": solo_libro,
        "sugerencias": sugerencias,
        "resumen": resumen,
    }
