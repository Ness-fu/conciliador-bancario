from pathlib import Path

import pandas as pd
import pytest

from app.conciliador import (
    MAX_CANDIDATOS,
    _palabras,
    conciliar,
    sugerir_agrupaciones,
    sugerir_coincidencias,
)
from app.lectores import leer_movimientos, normalizar_fecha, normalizar_monto

DATOS = Path(__file__).resolve().parents[2] / "datos_ejemplo"


def movimientos(filas):
    """Arma un DataFrame de prueba a partir de tuplas (fecha, descripcion, monto)."""
    tabla = pd.DataFrame(filas, columns=["fecha", "descripcion", "monto"])
    tabla["fecha"] = pd.to_datetime(tabla["fecha"])
    return tabla


@pytest.fixture
def ejemplo():
    banco = leer_movimientos(DATOS / "cartola_banco_octubre.csv")
    libro = leer_movimientos(DATOS / "libro_contable_octubre.csv")
    return conciliar(banco, libro)


@pytest.mark.parametrize(
    "texto, esperado",
    [
        ("$1.250.000", 1250000),
        ("-48.500", -48500),
        ("(8.500)", -8500),
        ("1.234,60", 1235),
        ("", 0),
        (320000, 320000),
    ],
)
def test_normalizar_monto(texto, esperado):
    assert normalizar_monto(texto) == esperado


@pytest.mark.parametrize("texto", ["2026-10-02", "02/10/2026", "02-10-2026", "02/10/26", "2026-10-02 00:00:00"])
def test_normalizar_fecha_siempre_2_de_octubre(texto):
    assert normalizar_fecha(texto) == pd.Timestamp("2026-10-02")


def test_fecha_invalida_da_error_claro():
    with pytest.raises(ValueError, match="fecha no reconocida"):
        normalizar_fecha("ayer")


def test_cargos_y_abonos_se_convierten_a_monto_con_signo():
    banco = leer_movimientos(DATOS / "cartola_banco_octubre.csv")
    comision = banco[banco["descripcion"] == "COMISION MANTENCION CUENTA"]
    venta = banco[banco["descripcion"] == "DEPOSITO EN EFECTIVO"]
    assert comision["monto"].iloc[0] == -8500
    assert venta["monto"].iloc[0] == 320000


def test_columnas_faltantes(tmp_path):
    archivo = tmp_path / "malo.csv"
    archivo.write_text("Fecha,Detalle\n01/10/2026,algo\n", encoding="utf-8")
    with pytest.raises(ValueError, match="faltan columnas: monto"):
        leer_movimientos(archivo)


def test_lee_excel(tmp_path):
    archivo = tmp_path / "libro.xlsx"
    pd.DataFrame(
        {"Fecha": ["02/10/2026"], "Glosa": ["Venta"], "Monto": ["1.250.000"]}
    ).to_excel(archivo, index=False)
    libro = leer_movimientos(archivo)
    assert libro["monto"].iloc[0] == 1250000
    assert libro["fecha"].iloc[0] == pd.Timestamp("2026-10-02")


def test_ejemplo_completo(ejemplo):
    assert ejemplo["resumen"]["conciliados"] == 15
    assert sorted(ejemplo["solo_banco"]["monto"]) == [-48500, -12340, -8500, 90000, 400000]
    assert sorted(ejemplo["solo_libro"]["monto"]) == [-132000, -45800, 150000, 250000, 275000]


def test_diferencia_se_explica_por_los_pendientes(ejemplo):
    pendiente_banco = ejemplo["solo_banco"]["monto"].sum()
    pendiente_libro = ejemplo["solo_libro"]["monto"].sum()
    assert ejemplo["resumen"]["diferencia"] == pendiente_banco - pendiente_libro == -76540


def test_tolerancia_de_dias():
    banco = movimientos([("2026-10-08", "CHEQUE COBRADO", -850000)])
    libro = movimientos([("2026-10-05", "Cheque arriendo", -850000)])

    assert conciliar(banco, libro, tolerancia_dias=3)["resumen"]["conciliados"] == 1
    assert conciliar(banco, libro, tolerancia_dias=2)["resumen"]["conciliados"] == 0


def test_montos_repetidos_se_usan_una_sola_vez():
    banco = movimientos([
        ("2026-10-13", "TRANSF COMERCIAL NORTE", 150000),
        ("2026-10-14", "TRANSF BAZAR", 150000),
    ])
    libro = movimientos([
        ("2026-10-12", "Factura 1023", 150000),
        ("2026-10-14", "Factura 1024", 150000),
        ("2026-10-14", "Factura 1027", 150000),
    ])
    resultado = conciliar(banco, libro)

    assert resultado["resumen"]["conciliados"] == 2
    assert len(resultado["solo_libro"]) == 1
    pares = resultado["conciliados"]
    assert set(zip(pares["descripcion_banco"], pares["descripcion_libro"])) == {
        ("TRANSF BAZAR", "Factura 1024"),
        ("TRANSF COMERCIAL NORTE", "Factura 1023"),
    }


def test_palabras_ignora_tildes_mayusculas_y_genericas():
    assert _palabras("TRANSF A JUAN PEREZ") == {"juan", "perez"}
    assert _palabras("Remuneración octubre J. Pérez") == {"remuneracion", "octubre", "perez"}
    assert _palabras("Cheque 004512 arriendo") == {"cheque", "004512", "arriendo"}


def test_desempata_por_descripcion_sin_importar_el_orden_de_las_filas():
    # Mismo monto y mismo día: sin desempate, ganaba el orden de las filas.
    banco = movimientos([
        ("2026-10-09", "TRANSF A JUAN PEREZ", -750000),
        ("2026-10-09", "TRANSF A MARIA ROJAS", -750000),
    ])
    libro = movimientos([
        ("2026-10-09", "Remuneración octubre M. Rojas", -750000),
        ("2026-10-09", "Remuneración octubre J. Pérez", -750000),
    ])
    pares = conciliar(banco, libro)["conciliados"]

    assert set(zip(pares["descripcion_banco"], pares["descripcion_libro"], strict=True)) == {
        ("TRANSF A JUAN PEREZ", "Remuneración octubre J. Pérez"),
        ("TRANSF A MARIA ROJAS", "Remuneración octubre M. Rojas"),
    }


def test_la_fecha_pesa_mas_que_la_descripcion():
    banco = movimientos([("2026-10-09", "TRANSF A JUAN PEREZ", -750000)])
    libro = movimientos([
        ("2026-10-11", "Remuneración J. Pérez", -750000),
        ("2026-10-09", "Anticipo honorarios", -750000),
    ])
    pares = conciliar(banco, libro)["conciliados"]

    assert list(pares["descripcion_libro"]) == ["Anticipo honorarios"]


def test_sin_coincidencias():
    banco = movimientos([("2026-10-01", "A", 100)])
    libro = movimientos([("2026-10-01", "B", 200)])
    resultado = conciliar(banco, libro)

    assert resultado["resumen"]["conciliados"] == 0
    assert len(resultado["conciliados"]) == 0


# --- Posibles errores de digitación (sugerencias) ---

def test_ejemplo_sugiere_el_error_de_digitacion(ejemplo):
    sugerencias = ejemplo["sugerencias"]
    assert len(sugerencias) == 1
    fila = sugerencias.iloc[0]
    assert (fila["monto_banco"], fila["monto_libro"], fila["diferencia"]) == (-48500, -45800, -2700)


def test_sugerencias_no_cambian_lo_conciliado(ejemplo):
    assert ejemplo["resumen"]["conciliados"] == 15
    assert -48500 in list(ejemplo["solo_banco"]["monto"])


def test_no_sugiere_montos_de_distinto_signo():
    banco = movimientos([("2026-10-01", "Abono", 10000)])
    libro = movimientos([("2026-10-01", "Pago", -10500)])
    assert sugerir_coincidencias(banco, libro).empty


def test_no_sugiere_montos_muy_distintos_ni_fechas_lejanas():
    banco = movimientos([("2026-10-01", "Pago", -10000), ("2026-10-01", "Otro", -50000)])
    libro = movimientos([("2026-10-01", "Pago", -20000), ("2026-10-20", "Otro", -50500)])
    assert sugerir_coincidencias(banco, libro).empty


# ---------- Agrupaciones: uno contra varios ----------

def grupos(tabla):
    """Agrupaciones como tuplas de montos, en el orden en que se muestran."""
    return [tuple(g["monto"]) for _, g in tabla.groupby("grupo")]


def test_ejemplo_sugiere_un_deposito_que_paga_dos_facturas(ejemplo):
    agrupaciones = ejemplo["agrupaciones"]
    assert grupos(agrupaciones) == [(400000, 250000, 150000)]
    assert list(agrupaciones["origen"]) == ["Banco", "Libro", "Libro"]
    assert ejemplo["resumen"]["agrupaciones"] == 1


def test_agrupaciones_no_cambian_lo_conciliado_ni_la_diferencia(ejemplo):
    # Solo se proponen: los movimientos siguen pendientes y la diferencia sigue explicada.
    assert ejemplo["resumen"]["conciliados"] == 15
    assert 400000 in list(ejemplo["solo_banco"]["monto"])
    assert ejemplo["resumen"]["diferencia"] == -76540


def test_agrupa_en_el_otro_sentido_hasta_tres_movimientos():
    # Un pago registrado de una vez en el libro, que el banco muestra en tres transferencias.
    banco = movimientos([
        ("2026-10-10", "TRANSF A PROVEEDOR 1/3", -100000),
        ("2026-10-11", "TRANSF A PROVEEDOR 2/3", -100000),
        ("2026-10-12", "TRANSF A PROVEEDOR 3/3", -50000),
    ])
    libro = movimientos([("2026-10-10", "Pago proveedor F-900", -250000)])
    agrupaciones = sugerir_agrupaciones(banco, libro)

    assert grupos(agrupaciones) == [(-250000, -100000, -100000, -50000)]
    assert list(agrupaciones["origen"]) == ["Libro", "Banco", "Banco", "Banco"]


def test_no_agrupa_mas_de_tres_movimientos():
    banco = movimientos([("2026-10-10", "DEPOSITO", 400000)])
    libro = movimientos([("2026-10-10", f"Factura {n}", 100000) for n in range(4)])
    assert sugerir_agrupaciones(banco, libro).empty


def test_agrupacion_respeta_signo_y_tolerancia_de_dias():
    banco = movimientos([("2026-10-10", "DEPOSITO", 300000)])
    libro_signo = movimientos([("2026-10-10", "Factura", 400000), ("2026-10-10", "Nota de crédito", -100000)])
    libro_lejos = movimientos([("2026-10-10", "Factura A", 200000), ("2026-10-20", "Factura B", 100000)])

    assert sugerir_agrupaciones(banco, libro_signo).empty
    assert sugerir_agrupaciones(banco, libro_lejos).empty


def test_prefiere_la_agrupacion_mas_chica_y_no_repite_movimientos():
    banco = movimientos([("2026-10-10", "DEPOSITO", 300000)])
    libro = movimientos([
        ("2026-10-10", "Factura A", 200000),
        ("2026-10-10", "Factura B", 100000),
        ("2026-10-10", "Factura C", 150000),
        ("2026-10-10", "Factura D", 50000),
    ])
    # 200.000 + 100.000 gana a 200.000 + 50.000 + ... y a 150.000 + 100.000 + 50.000
    assert grupos(sugerir_agrupaciones(banco, libro)) == [(300000, 200000, 100000)]


def test_no_busca_combinaciones_si_hay_demasiados_candidatos():
    # Con muchos montos chicos cerca, alguna suma calzaría por casualidad: mejor no sugerir.
    banco = movimientos([("2026-10-10", "DEPOSITO", 30000)])
    libro = movimientos([("2026-10-10", f"Boleta {n}", 10000) for n in range(MAX_CANDIDATOS + 1)])
    assert sugerir_agrupaciones(banco, libro).empty
    assert not sugerir_agrupaciones(banco, libro.head(3)).empty


# ---------- Confirmar agrupaciones ----------

def test_confirmar_la_agrupacion_sugerida_la_pasa_a_conciliados():
    banco = leer_movimientos(DATOS / "cartola_banco_octubre.csv")
    libro = leer_movimientos(DATOS / "libro_contable_octubre.csv")
    clave = conciliar(banco, libro)["agrupaciones"]["clave"].iloc[0]
    resultado = conciliar(banco, libro, confirmadas=[clave])

    grupo = resultado["conciliados"].query("agrupacion == @clave")
    assert list(grupo["monto"]) == [250000, 150000]  # una fila por factura
    assert set(grupo["descripcion_banco"]) == {"DEPOSITO CON DOCUMENTOS"}
    resumen = resultado["resumen"]
    assert (resumen["conciliados_banco"], resumen["conciliados_libro"]) == (16, 17)
    assert (resumen["solo_banco"], resumen["solo_libro"], resumen["agrupaciones"]) == (4, 3, 0)
    # La diferencia sigue explicada por lo que queda pendiente.
    pendiente = resultado["solo_banco"]["monto"].sum() - resultado["solo_libro"]["monto"].sum()
    assert resumen["diferencia"] == pendiente == -76540


def test_sin_confirmar_los_conteos_por_lado_son_iguales(ejemplo):
    resumen = ejemplo["resumen"]
    assert resumen["conciliados_banco"] == resumen["conciliados_libro"] == resumen["conciliados"] == 15
    assert resumen["agrupaciones_confirmadas"] == 0
    assert ejemplo["conciliados"]["agrupacion"].isna().all()


def test_confirmar_en_el_otro_sentido_usa_los_montos_del_banco():
    banco = movimientos([
        ("2026-10-10", "TRANSF A PROVEEDOR 1/2", -100000),
        ("2026-10-11", "TRANSF A PROVEEDOR 2/2", -50000),
    ])
    libro = movimientos([("2026-10-10", "Pago proveedor F-900", -150000)])
    clave = sugerir_agrupaciones(banco, libro)["clave"].iloc[0]
    resultado = conciliar(banco, libro, confirmadas=[clave])

    assert clave == "b0+b1+l0"
    assert list(resultado["conciliados"]["monto"]) == [-100000, -50000]
    assert resultado["solo_banco"].empty and resultado["solo_libro"].empty


@pytest.mark.parametrize("clave, mensaje", [
    ("x1", "formato"),
    ("b16+l14", "1 movimiento con 2 a 3"),
    ("b16+l14+l99", "no están pendientes"),
    ("b0+l0+l1", "no están pendientes"),  # filas ya conciliadas uno a uno
    ("b16+l14+l17", "no cuadra"),
])
def test_clave_invalida_da_error_claro(clave, mensaje):
    banco = leer_movimientos(DATOS / "cartola_banco_octubre.csv")
    libro = leer_movimientos(DATOS / "libro_contable_octubre.csv")
    with pytest.raises(ValueError, match=mensaje):
        conciliar(banco, libro, confirmadas=[clave])


def test_no_se_puede_confirmar_dos_veces_la_misma_agrupacion():
    banco = leer_movimientos(DATOS / "cartola_banco_octubre.csv")
    libro = leer_movimientos(DATOS / "libro_contable_octubre.csv")
    with pytest.raises(ValueError, match="no están pendientes"):
        conciliar(banco, libro, confirmadas=["b16+l14+l15", "b16+l14+l15"])
