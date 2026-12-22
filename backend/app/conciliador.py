"""Motor de conciliación bancaria.

Cruza los movimientos de la cartola del banco con los del libro contable.
Dos movimientos se concilian cuando tienen el mismo monto y sus fechas están
a lo más a `tolerancia_dias` de distancia. Cada movimiento se usa una sola vez.
Si varios pares empatan en días, gana el de glosas más parecidas.

Además, entre los movimientos que quedan pendientes, sugiere para revisión:
  - agrupaciones: un movimiento que es la suma exacta de 2 o 3 del otro lado
    (por ejemplo, un depósito que paga dos facturas);
  - pares con montos parecidos (posibles errores de digitación).

Las agrupaciones que la persona confirma se reciben como claves (por ejemplo
"b19+l15+l16": fila 19 del banco con las filas 15 y 16 del libro) y pasan a
conciliados. El servidor no guarda estado: las claves llegan en cada pedido.
"""

import re
from itertools import combinations

import pandas as pd

from app.lectores import _limpiar_nombre

TOLERANCIA_DIAS = 3
MARGEN_SUGERENCIA = 0.10  # 10 % de diferencia como máximo
MAX_GRUPO = 3  # una agrupación junta como máximo 3 movimientos contra 1
MAX_CANDIDATOS = 25  # tope de candidatos por movimiento, para que las combinaciones no exploten

# Palabras que aparecen en muchas glosas y no ayudan a distinguir un movimiento de otro.
PALABRAS_GENERICAS = {
    "transf", "transferencia", "pago", "abono", "cargo", "deposito",
    "del", "las", "los", "por", "para", "con", "linea", "cuenta",
}


def _palabras(texto):
    """'TRANSF A JUAN PÉREZ' -> {'juan', 'perez'}: palabras útiles, sin tildes ni mayúsculas."""
    palabras = re.findall(r"[a-z0-9]+", _limpiar_nombre(texto))
    return {p for p in palabras if len(p) >= 3 and p not in PALABRAS_GENERICAS}


def _parecido(descripcion_banco, descripcion_libro):
    """Cantidad de palabras útiles que comparten dos glosas."""
    return len(_palabras(descripcion_banco) & _palabras(descripcion_libro))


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


def _candidatos_agrupacion(unos, varios, origen, tolerancia_dias, max_grupo):
    """Combinaciones de 2 a `max_grupo` movimientos de `varios` que suman exactamente
    lo mismo que un movimiento de `unos`, con su mismo signo y fechas dentro de la tolerancia."""
    candidatos = []
    for indice_uno, uno in unos.iterrows():
        dias = (varios["fecha"] - uno["fecha"]).abs().dt.days
        mismo_signo = (varios["monto"] > 0) == (uno["monto"] > 0)
        cerca = varios[(dias <= tolerancia_dias) & mismo_signo]
        if len(cerca) > MAX_CANDIDATOS:
            continue  # demasiadas opciones: cualquier suma calzaría por casualidad
        montos = cerca["monto"].to_dict()
        for tamano in range(2, max_grupo + 1):
            for grupo in combinations(cerca.index, tamano):
                if sum(montos[i] for i in grupo) == uno["monto"]:
                    peor_desfase = int(dias[list(grupo)].max())
                    candidatos.append((tamano, peor_desfase, origen, indice_uno, grupo))
    return candidatos


def _elegir_agrupaciones(solo_banco, solo_libro, tolerancia_dias, max_grupo):
    """Elige agrupaciones sin repetir movimientos: primero las más chicas y cercanas en fecha."""
    candidatos = (
        _candidatos_agrupacion(solo_banco, solo_libro, "banco", tolerancia_dias, max_grupo)
        + _candidatos_agrupacion(solo_libro, solo_banco, "libro", tolerancia_dias, max_grupo)
    )
    usados = {"banco": set(), "libro": set()}
    elegidas = []
    for tamano, desfase, origen, indice_uno, grupo in sorted(candidatos):
        otro = "libro" if origen == "banco" else "banco"
        if indice_uno in usados[origen] or usados[otro].intersection(grupo):
            continue
        usados[origen].add(indice_uno)
        usados[otro].update(grupo)
        elegidas.append((origen, indice_uno, grupo))
    return elegidas, usados


def _clave(origen, indice_uno, grupo):
    """Identifica una agrupación por las filas originales de cada archivo: 'b19+l15+l16'."""
    ids = {"banco": [], "libro": []}
    ids[origen].append(indice_uno)
    ids["libro" if origen == "banco" else "banco"].extend(grupo)
    return "+".join([f"b{i}" for i in sorted(ids["banco"])] + [f"l{i}" for i in sorted(ids["libro"])])


def _leer_clave(clave, pendientes_banco, pendientes_libro, max_grupo):
    """'b19+l15+l16' -> ([19], [15, 16]), validando que sea una agrupación que cuadra."""
    ids = {"b": [], "l": []}
    for parte in clave.split("+"):
        if not re.fullmatch(r"[bl]\d+", parte):
            raise ValueError(f"La agrupación '{clave}' no tiene un formato válido.")
        ids[parte[0]].append(int(parte[1:]))
    banco, libro = ids["b"], ids["l"]
    tamanos = sorted([len(banco), len(libro)])
    if tamanos[0] != 1 or not 2 <= tamanos[1] <= max_grupo:
        raise ValueError(f"La agrupación '{clave}' debe juntar 1 movimiento con 2 a {max_grupo} del otro lado.")
    if not set(banco) <= set(pendientes_banco.index) or not set(libro) <= set(pendientes_libro.index):
        raise ValueError(f"La agrupación '{clave}' usa movimientos que no están pendientes.")
    if pendientes_banco.loc[banco, "monto"].sum() != pendientes_libro.loc[libro, "monto"].sum():
        raise ValueError(f"La agrupación '{clave}' no cuadra: los montos no suman lo mismo.")
    return banco, libro


def _filas_confirmadas(clave, banco, libro, pendientes_banco, pendientes_libro):
    """Una agrupación confirmada como filas de conciliados: una por cada parte."""
    filas = []
    for i in banco:
        for j in libro:
            mov_banco, mov_libro = pendientes_banco.loc[i], pendientes_libro.loc[j]
            # El monto de cada fila es el de la parte, así la columna suma lo conciliado.
            parte = mov_libro if len(banco) == 1 else mov_banco
            filas.append({
                "fecha_banco": mov_banco["fecha"],
                "descripcion_banco": mov_banco["descripcion"],
                "fecha_libro": mov_libro["fecha"],
                "descripcion_libro": mov_libro["descripcion"],
                "monto": parte["monto"],
                "dias": abs((mov_banco["fecha"] - mov_libro["fecha"]).days),
                "agrupacion": clave,
            })
    return filas


def _tabla_agrupaciones(elegidas, solo_banco, solo_libro):
    """Una fila por movimiento: primero el que suma el total y debajo sus partes."""
    tablas = {"banco": solo_banco, "libro": solo_libro}
    filas = []
    for numero, (origen, indice_uno, grupo) in enumerate(elegidas, start=1):
        otro = "libro" if origen == "banco" else "banco"
        clave = _clave(origen, indice_uno, grupo)
        partes = tablas[otro].loc[list(grupo)].sort_values("fecha")
        for lado, movimiento in [(origen, tablas[origen].loc[indice_uno])] + [
            (otro, fila) for _, fila in partes.iterrows()
        ]:
            filas.append({
                "grupo": numero,
                "clave": clave,
                "origen": lado.capitalize(),
                "fecha": movimiento["fecha"],
                "descripcion": movimiento["descripcion"],
                "monto": movimiento["monto"],
            })
    tabla = pd.DataFrame(filas, columns=["grupo", "clave", "origen", "fecha", "descripcion", "monto"])
    tabla["fecha"] = pd.to_datetime(tabla["fecha"])
    return tabla


def sugerir_agrupaciones(solo_banco, solo_libro, tolerancia_dias=TOLERANCIA_DIAS,
                         max_grupo=MAX_GRUPO):
    """Busca movimientos pendientes que son la suma exacta de 2 a `max_grupo` del otro lado.

    Como las sugerencias de digitación, no los concilia: una suma puede calzar por
    casualidad, así que se proponen para que una persona los confirme.
    """
    elegidas, _ = _elegir_agrupaciones(solo_banco, solo_libro, tolerancia_dias, max_grupo)
    return _tabla_agrupaciones(elegidas, solo_banco, solo_libro)


def _ordenar_conciliados(pares, filas_confirmadas):
    """Junta los pares 1 a 1 con las agrupaciones confirmadas, ordenados por fecha del banco.

    Las filas de una misma agrupación quedan juntas, en la posición de su fecha más temprana.
    """
    tabla = pares.assign(agrupacion=None)
    if filas_confirmadas:
        # Concatenar solo si hay filas: con una tabla vacía, pandas pierde los tipos enteros.
        tabla = pd.concat([tabla, pd.DataFrame(filas_confirmadas)], ignore_index=True)
        tabla = tabla.astype({"monto": "int64", "dias": "int64"})
    grupo = tabla["agrupacion"].where(tabla["agrupacion"].notna(), "fila" + tabla.index.astype(str))
    ancla = tabla.groupby(grupo)["fecha_banco"].transform("min")
    tabla = tabla.assign(_ancla=ancla, _grupo=grupo)
    tabla = tabla.sort_values(["_ancla", "_grupo", "fecha_banco"], kind="stable")
    return tabla.drop(columns=["_ancla", "_grupo"]).reset_index(drop=True)


def conciliar(banco, libro, tolerancia_dias=TOLERANCIA_DIAS, confirmadas=()):
    """Concilia dos DataFrames con columnas fecha, descripcion y monto.

    `confirmadas` son claves de agrupaciones que la persona ya revisó y aprobó.

    Devuelve un diccionario con:
      - conciliados: pares banco/libro que calzan
      - solo_banco: movimientos del banco sin registro contable
      - solo_libro: registros contables que el banco aún no refleja
      - agrupaciones: pendientes que suman exactamente lo mismo que otro, para revisar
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
    # La fecha manda; la descripción solo desempata entre pares con los mismos días.
    pares = pares.assign(parecido=[
        _parecido(banco_desc, libro_desc)
        for banco_desc, libro_desc in zip(
            pares["descripcion_banco"], pares["descripcion_libro"], strict=True
        )
    ])
    pares = pares.sort_values(
        ["dias", "parecido", "index_banco", "index_libro"],
        ascending=[True, False, True, True],
    )

    usados_banco = set()
    usados_libro = set()
    elegidos = _emparejar(pares, usados_banco, usados_libro)

    columnas_conciliados = [
        "fecha_banco", "descripcion_banco", "fecha_libro", "descripcion_libro", "monto", "dias",
    ]
    conciliados = pd.DataFrame(elegidos, columns=pares.columns)[columnas_conciliados]

    # Los pendientes conservan su número de fila original: con él se arman las claves.
    pendientes_banco = banco.drop(index=list(usados_banco)).sort_values("fecha")
    pendientes_libro = libro.drop(index=list(usados_libro)).sort_values("fecha")

    filas_confirmadas = []
    for clave in confirmadas:
        ids_banco, ids_libro = _leer_clave(clave, pendientes_banco, pendientes_libro, MAX_GRUPO)
        filas_confirmadas += _filas_confirmadas(
            clave, ids_banco, ids_libro, pendientes_banco, pendientes_libro
        )
        # Se sacan de pendientes: una misma fila no puede quedar en dos agrupaciones.
        pendientes_banco = pendientes_banco.drop(index=ids_banco)
        pendientes_libro = pendientes_libro.drop(index=ids_libro)

    conciliados = _ordenar_conciliados(conciliados, filas_confirmadas)
    conciliados_banco = len(banco) - len(pendientes_banco)
    conciliados_libro = len(libro) - len(pendientes_libro)

    # Una suma exacta es mejor pista que un monto parecido: primero las agrupaciones,
    # y los errores de digitación se buscan entre lo que no quedó agrupado.
    elegidas, agrupados = _elegir_agrupaciones(
        pendientes_banco, pendientes_libro, tolerancia_dias, MAX_GRUPO
    )
    agrupaciones = _tabla_agrupaciones(elegidas, pendientes_banco, pendientes_libro)
    sugerencias = sugerir_coincidencias(
        pendientes_banco.drop(index=list(agrupados["banco"])).reset_index(drop=True),
        pendientes_libro.drop(index=list(agrupados["libro"])).reset_index(drop=True),
        tolerancia_dias,
    )
    solo_banco = pendientes_banco.reset_index(drop=True)
    solo_libro = pendientes_libro.reset_index(drop=True)

    total_banco = int(banco["monto"].sum())
    total_libro = int(libro["monto"].sum())

    resumen = {
        "movimientos_banco": len(banco),
        "movimientos_libro": len(libro),
        "conciliados": len(elegidos),
        "agrupaciones_confirmadas": len(confirmadas),
        "conciliados_banco": conciliados_banco,
        "conciliados_libro": conciliados_libro,
        "solo_banco": len(solo_banco),
        "solo_libro": len(solo_libro),
        "sugerencias": len(sugerencias),
        "agrupaciones": len(elegidas),
        "porcentaje_conciliado": round(100 * conciliados_banco / max(len(banco), 1), 1),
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
        "agrupaciones": agrupaciones,
        "resumen": resumen,
    }
