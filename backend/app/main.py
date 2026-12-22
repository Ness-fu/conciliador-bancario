"""API web del conciliador bancario (FastAPI).

Rutas:
  GET  /api/salud              -> comprueba que el servidor está arriba
  GET  /api/ejemplo            -> concilia los datos de ejemplo del repositorio
  GET  /api/ejemplo/excel      -> lo mismo, como archivo .xlsx
  POST /api/conciliar          -> recibe cartola + libro y devuelve el resultado en JSON
  POST /api/conciliar/excel    -> igual, pero devuelve un archivo .xlsx
  /                            -> la interfaz web (carpeta frontend/)
  /datos-ejemplo/...           -> los CSV de ejemplo, para descargarlos y probar
"""

import os
from io import BytesIO
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles

from app.conciliador import TOLERANCIA_DIAS, conciliar
from app.exportar import exportar_excel, resultado_a_json
from app.lectores import leer_movimientos

RAIZ = Path(__file__).resolve().parents[2]
CARPETA_FRONTEND = Path(os.getenv("CONCILIADOR_FRONTEND", RAIZ / "frontend"))
CARPETA_EJEMPLOS = Path(os.getenv("CONCILIADOR_EJEMPLOS", RAIZ / "datos_ejemplo"))
MAX_MB = float(os.getenv("CONCILIADOR_MAX_MB", "5"))
TOLERANCIA_MAXIMA = 15

app = FastAPI(
    title="Conciliador bancario",
    description="Cruza la cartola del banco con el libro contable y muestra las diferencias.",
    version="1.0.0",
)


async def _leer_subida(archivo: UploadFile, quien: str):
    """Valida el archivo subido y lo convierte a la tabla estándar de movimientos."""
    if not archivo.filename:
        raise HTTPException(422, f"Falta el archivo de {quien}.")
    contenido = await archivo.read()
    if len(contenido) > MAX_MB * 1024 * 1024:
        raise HTTPException(413, f"El archivo de {quien} supera el máximo de {MAX_MB:g} MB.")
    if not contenido.strip():
        raise HTTPException(422, f"El archivo de {quien} está vacío.")
    try:
        movimientos = leer_movimientos(BytesIO(contenido), archivo.filename)
    except ValueError as error:
        raise HTTPException(422, str(error))
    if movimientos.empty:
        raise HTTPException(422, f"El archivo de {quien} no tiene movimientos con monto.")
    return movimientos


def _conciliar_validando(banco, libro, tolerancia_dias, confirmadas):
    """Concilia con las agrupaciones confirmadas ('b16+l14+l15,b3+l2+l4'). Clave inválida -> 422."""
    claves = [clave.strip() for clave in confirmadas.split(",") if clave.strip()]
    try:
        return conciliar(banco, libro, tolerancia_dias, claves)
    except ValueError as error:
        raise HTTPException(422, str(error))


async def _conciliar_subidas(banco: UploadFile, libro: UploadFile, tolerancia_dias: int,
                             confirmadas: str):
    if not 0 <= tolerancia_dias <= TOLERANCIA_MAXIMA:
        raise HTTPException(422, f"La tolerancia debe estar entre 0 y {TOLERANCIA_MAXIMA} días.")
    movimientos_banco = await _leer_subida(banco, "la cartola")
    movimientos_libro = await _leer_subida(libro, "el libro contable")
    return _conciliar_validando(movimientos_banco, movimientos_libro, tolerancia_dias, confirmadas)


@app.get("/api/salud")
def salud():
    return {"estado": "ok"}


def _conciliar_ejemplo(tolerancia_dias, confirmadas):
    banco = leer_movimientos(CARPETA_EJEMPLOS / "cartola_banco_octubre.csv")
    libro = leer_movimientos(CARPETA_EJEMPLOS / "libro_contable_octubre.csv")
    return _conciliar_validando(banco, libro, tolerancia_dias, confirmadas)


def _respuesta_excel(resultado):
    return Response(
        content=exportar_excel(resultado),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="conciliacion.xlsx"'},
    )


@app.get("/api/ejemplo")
def ejemplo(
    tolerancia_dias: int = Query(TOLERANCIA_DIAS, ge=0, le=TOLERANCIA_MAXIMA),
    confirmadas: str = Query("", description="Claves de agrupaciones confirmadas, separadas por coma"),
):
    return resultado_a_json(_conciliar_ejemplo(tolerancia_dias, confirmadas))


@app.get("/api/ejemplo/excel")
def ejemplo_excel(
    tolerancia_dias: int = Query(TOLERANCIA_DIAS, ge=0, le=TOLERANCIA_MAXIMA),
    confirmadas: str = Query(""),
):
    return _respuesta_excel(_conciliar_ejemplo(tolerancia_dias, confirmadas))


@app.post("/api/conciliar")
async def conciliar_archivos(
    banco: UploadFile = File(..., description="Cartola del banco (.csv o .xlsx)"),
    libro: UploadFile = File(..., description="Libro contable (.csv o .xlsx)"),
    tolerancia_dias: int = Form(TOLERANCIA_DIAS),
    confirmadas: str = Form("", description="Claves de agrupaciones confirmadas, separadas por coma"),
):
    resultado = await _conciliar_subidas(banco, libro, tolerancia_dias, confirmadas)
    return resultado_a_json(resultado)


@app.post("/api/conciliar/excel")
async def conciliar_a_excel(
    banco: UploadFile = File(...),
    libro: UploadFile = File(...),
    tolerancia_dias: int = Form(TOLERANCIA_DIAS),
    confirmadas: str = Form(""),
):
    resultado = await _conciliar_subidas(banco, libro, tolerancia_dias, confirmadas)
    return _respuesta_excel(resultado)


if CARPETA_EJEMPLOS.is_dir():
    app.mount("/datos-ejemplo", StaticFiles(directory=CARPETA_EJEMPLOS), name="ejemplos")
if CARPETA_FRONTEND.is_dir():
    app.mount("/", StaticFiles(directory=CARPETA_FRONTEND, html=True), name="frontend")
