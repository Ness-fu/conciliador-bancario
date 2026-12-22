from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app import main
from app.main import app

DATOS = Path(__file__).resolve().parents[2] / "datos_ejemplo"
cliente = TestClient(app)


def archivos(banco="cartola_banco_octubre.csv", libro="libro_contable_octubre.csv"):
    return {
        "banco": (banco, (DATOS / banco).read_bytes(), "text/csv"),
        "libro": (libro, (DATOS / libro).read_bytes(), "text/csv"),
    }


def test_salud():
    respuesta = cliente.get("/api/salud")
    assert respuesta.status_code == 200
    assert respuesta.json() == {"estado": "ok"}


def test_ejemplo():
    datos = cliente.get("/api/ejemplo").json()
    assert datos["resumen"]["conciliados"] == 15
    assert datos["resumen"]["diferencia"] == -76540
    assert datos["resumen"]["sugerencias"] == 1
    assert datos["resumen"]["agrupaciones"] == 1
    assert [f["monto"] for f in datos["agrupaciones"]] == [400000, 250000, 150000]
    assert datos["conciliados"][0]["fecha_banco"] == "2026-10-02"


def test_conciliar_archivos_subidos():
    respuesta = cliente.post("/api/conciliar", files=archivos(), data={"tolerancia_dias": "3"})
    assert respuesta.status_code == 200
    datos = respuesta.json()
    assert datos["resumen"]["conciliados"] == 15
    assert len(datos["solo_banco"]) == 5
    assert len(datos["solo_libro"]) == 5


def test_tolerancia_cambia_el_resultado():
    datos = cliente.post("/api/conciliar", files=archivos(), data={"tolerancia_dias": "0"}).json()
    # Con 0 días no calzan el cheque cobrado 3 días después ni la venta acreditada al día siguiente
    assert datos["resumen"]["conciliados"] == 13


def test_tolerancia_fuera_de_rango():
    respuesta = cliente.post("/api/conciliar", files=archivos(), data={"tolerancia_dias": "40"})
    assert respuesta.status_code == 422
    assert "tolerancia" in respuesta.json()["detail"]


def test_columnas_faltantes_devuelve_mensaje_claro():
    malos = archivos()
    malos["libro"] = ("libro.csv", b"Fecha,Detalle\n01/10/2026,algo\n", "text/csv")
    respuesta = cliente.post("/api/conciliar", files=malos)
    assert respuesta.status_code == 422
    assert "faltan columnas" in respuesta.json()["detail"]


def test_formato_no_soportado():
    malos = archivos()
    malos["banco"] = ("cartola.pdf", b"%PDF-1.4", "application/pdf")
    respuesta = cliente.post("/api/conciliar", files=malos)
    assert respuesta.status_code == 422
    assert "Formato no soportado" in respuesta.json()["detail"]


def test_archivo_vacio():
    malos = archivos()
    malos["banco"] = ("cartola.csv", b"", "text/csv")
    respuesta = cliente.post("/api/conciliar", files=malos)
    assert respuesta.status_code == 422
    assert "vacío" in respuesta.json()["detail"]


def test_archivo_demasiado_grande(monkeypatch):
    monkeypatch.setattr(main, "MAX_MB", 0.0001)
    respuesta = cliente.post("/api/conciliar", files=archivos())
    assert respuesta.status_code == 413


def test_descarga_excel():
    respuesta = cliente.post("/api/conciliar/excel", files=archivos())
    assert respuesta.status_code == 200
    assert "spreadsheetml" in respuesta.headers["content-type"]
    libro = load_workbook(BytesIO(respuesta.content))
    assert libro.sheetnames == [
        "Resumen", "Conciliados", "Solo en banco", "Solo en libro", "Posibles errores",
        "Posibles agrupaciones",
    ]
    assert libro["Conciliados"].max_row == 16  # encabezado + 15 filas


def test_descarga_excel_ejemplo():
    respuesta = cliente.get("/api/ejemplo/excel")
    assert respuesta.status_code == 200
    assert respuesta.headers["content-disposition"].startswith("attachment")


@pytest.mark.parametrize("ruta", ["/", "/datos-ejemplo/cartola_banco_octubre.csv"])
def test_sirve_frontend_y_ejemplos(ruta):
    assert cliente.get(ruta).status_code == 200


def test_confirmar_agrupacion_desde_la_api():
    clave = cliente.get("/api/ejemplo").json()["agrupaciones"][0]["clave"]
    datos = cliente.get("/api/ejemplo", params={"confirmadas": clave}).json()
    assert datos["resumen"]["agrupaciones_confirmadas"] == 1
    assert [f["monto"] for f in datos["conciliados"] if f["agrupacion"] == clave] == [250000, 150000]

    subidos = cliente.post(
        "/api/conciliar", files=archivos(), data={"tolerancia_dias": "3", "confirmadas": clave}
    ).json()
    assert subidos["resumen"]["conciliados_banco"] == 16


def test_excel_marca_las_agrupaciones_confirmadas_sin_mostrar_claves():
    clave = cliente.get("/api/ejemplo").json()["agrupaciones"][0]["clave"]
    respuesta = cliente.get("/api/ejemplo/excel", params={"confirmadas": clave})
    hoja = load_workbook(BytesIO(respuesta.content))["Conciliados"]
    valores = [celda.value for fila in hoja.iter_rows() for celda in fila]
    assert valores.count("Confirmada") == 2
    assert clave not in valores


def test_clave_invalida_devuelve_422():
    respuesta = cliente.post("/api/conciliar", files=archivos(), data={"confirmadas": "b0+l0+l1"})
    assert respuesta.status_code == 422
    assert "no están pendientes" in respuesta.json()["detail"]
