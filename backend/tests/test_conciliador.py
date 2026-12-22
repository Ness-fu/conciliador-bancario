from pathlib import Path

import pandas as pd
import pytest

from app.conciliador import _palabras, conciliar, sugerir_coincidencias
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
    assert sorted(ejemplo["solo_banco"]["monto"]) == [-48500, -12340, -8500, 90000]
    assert sorted(ejemplo["solo_libro"]["monto"]) == [-132000, -45800, 275000]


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
