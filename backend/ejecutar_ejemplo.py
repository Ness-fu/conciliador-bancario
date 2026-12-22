"""Corre la conciliación con los datos de ejemplo y muestra el resultado en la terminal.

Uso (desde la carpeta backend):  python ejecutar_ejemplo.py
"""

from pathlib import Path

import pandas as pd

from app.conciliador import conciliar
from app.lectores import leer_movimientos

CARPETA_DATOS = Path(__file__).resolve().parent.parent / "datos_ejemplo"


def pesos(monto):
    signo = "-" if monto < 0 else ""
    return f"{signo}${abs(monto):,}".replace(",", ".")


def main():
    banco = leer_movimientos(CARPETA_DATOS / "cartola_banco_octubre.csv")
    libro = leer_movimientos(CARPETA_DATOS / "libro_contable_octubre.csv")
    resultado = conciliar(banco, libro)
    resumen = resultado["resumen"]

    pd.set_option("display.width", 140)
    pd.set_option("display.max_colwidth", 45)

    print("\n=== RESUMEN ===")
    print(f"Movimientos banco: {resumen['movimientos_banco']}  |  libro: {resumen['movimientos_libro']}")
    print(f"Conciliados: {resumen['conciliados']} ({resumen['porcentaje_conciliado']}% del banco)")
    print(f"Diferencia banco - libro: {pesos(resumen['diferencia'])}")

    print("\n=== CONCILIADOS ===")
    print(resultado["conciliados"].to_string(index=False))

    print("\n=== SOLO EN BANCO (falta registrar en contabilidad) ===")
    print(resultado["solo_banco"].to_string(index=False))

    print("\n=== SOLO EN LIBRO (el banco aún no lo refleja) ===")
    print(resultado["solo_libro"].to_string(index=False))

    print("\n=== POSIBLES ERRORES DE DIGITACIÓN (revisar) ===")
    print(resultado["sugerencias"].to_string(index=False))


if __name__ == "__main__":
    main()
