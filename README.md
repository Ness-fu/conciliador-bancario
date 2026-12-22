# Conciliador bancario

[![Tests](https://github.com/Ness-fu/conciliador-bancario/actions/workflows/tests.yml/badge.svg)](https://github.com/Ness-fu/conciliador-bancario/actions/workflows/tests.yml)

Aplicación web que cruza la **cartola del banco** con el **libro contable** de una empresa, muestra qué movimientos calzan y explica de dónde sale la diferencia. Automatiza la conciliación bancaria mensual, una tarea que en muchas pymes y oficinas contables todavía se hace a mano en Excel.

> **Proyecto de auto-aprendizaje.** Lo desarrollé por mi cuenta para practicar desarrollo backend con Python y FastAPI, manejo de datos con pandas, testing automatizado e integración continua. No es un producto comercial ni reemplaza el criterio de un contador.

![Resultado de una conciliación](docs/captura.png)

## Qué hace

- **Lee CSV y Excel en formato chileno** (`1.250.000`, `02/10/2026`), con columnas `Cargos`/`Abonos` o una columna `Monto` con signo. Reconoce variantes de nombres como `Glosa`, `Detalle` o `Descripción`.
- **Concilia uno a uno** los movimientos con el mismo monto y fechas cercanas (tolerancia configurable, 3 días por defecto), aunque haya montos repetidos.
- **Clasifica los pendientes:** lo que está solo en el banco (comisiones, intereses, pagos sin identificar) y lo que está solo en el libro (cheques no cobrados, depósitos en tránsito).
- **Detecta posibles errores de digitación:** sugiere pares pendientes con montos parecidos (diferencia de hasta 10 %) y fechas cercanas, sin conciliarlos automáticamente.
- **Propone agrupaciones uno a varios:** detecta un movimiento que es la suma exacta de 2 o 3 del otro lado (por ejemplo, un depósito que paga dos facturas) y lo deja para revisión. Desde la interfaz se puede **confirmar** (pasa a conciliados) o deshacer.
- **Verifica que la conciliación cuadre:** la diferencia total entre banco y libro debe ser igual a la suma de los pendientes.
- **Exporta a Excel** con una hoja de resumen y una hoja por cada tabla.

## Cómo funciona

```mermaid
flowchart LR
    A[Cartola CSV/XLSX] --> L[lectores.py<br/>normaliza fechas y montos]
    B[Libro CSV/XLSX] --> L
    L --> C[conciliador.py<br/>cruce por monto + tolerancia<br/>emparejamiento 1 a 1]
    C --> R[Conciliados]
    C --> P[Pendientes banco / libro]
    P --> S[Sugerencias<br/>agrupaciones y<br/>posibles errores]
    R & P & S --> API[FastAPI<br/>JSON y Excel]
    API --> W[Interfaz web]
```

1. `lectores.py` convierte cualquier formato de entrada a una tabla única: `fecha`, `descripcion`, `monto`.
2. `conciliador.py` junta los movimientos con el mismo monto (como un `JOIN` de SQL), descarta los que están a más días que la tolerancia y elige cada par una sola vez, empezando por los más cercanos en fecha (algoritmo *greedy*). Si dos pares empatan en días, gana el de glosas con más palabras en común (por ejemplo, "perez" en `TRANSF A JUAN PEREZ` y `Remuneración J. Pérez`), así el resultado no depende del orden de las filas.
3. Con los pendientes, busca agrupaciones (un movimiento que suma exactamente lo mismo que 2 o 3 del otro lado, del mismo signo y dentro de la tolerancia) y, entre lo que queda, pares de montos parecidos. Ambos se proponen para revisión humana: una suma puede calzar por casualidad.
4. `main.py` expone todo como API REST y sirve la interfaz web; `exportar.py` arma el JSON y el Excel.

## Tecnologías

**Backend:** Python 3.12, FastAPI, pandas, openpyxl · **Frontend:** HTML, CSS y JavaScript sin frameworks · **Calidad:** pytest (59 tests, cobertura mínima 90 %), ruff, GitHub Actions · **Despliegue:** Docker

## Ejecutarlo en local

Requiere Python 3.10 o superior.

```bash
cd backend
python -m venv .venv
source .venv/bin/activate          # En Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt

uvicorn app.main:app --reload      # abre http://localhost:8000
```

En la página, el botón **Probar con datos de ejemplo** concilia los archivos de `datos_ejemplo/` sin subir nada. La documentación interactiva de la API queda en `http://localhost:8000/docs`.

Otros comandos útiles:

```bash
python -m pytest            # corre los tests
python -m pytest --cov=app  # tests con reporte de cobertura
ruff check .                # revisa el estilo y errores comunes del código
python ejecutar_ejemplo.py  # muestra la conciliación de ejemplo en la terminal
```

### Con Docker

```bash
docker build -t conciliador .
docker run -p 8000:8000 conciliador
```

## API

| Método | Ruta | Descripción |
| --- | --- | --- |
| `GET` | `/api/salud` | Comprueba que el servidor está arriba |
| `POST` | `/api/conciliar` | Recibe `banco`, `libro` (archivos) y `tolerancia_dias`; devuelve el resultado en JSON |
| `POST` | `/api/conciliar/excel` | Igual, pero devuelve un archivo `.xlsx` |
| `GET` | `/api/ejemplo` | Concilia los datos de ejemplo del repositorio |
| `GET` | `/api/ejemplo/excel` | Lo mismo, como `.xlsx` |

Los errores de formato devuelven `422` con un mensaje claro (por ejemplo, qué columnas faltan). Los archivos de más de 5 MB devuelven `413`. Los archivos se procesan en memoria y no se guardan.

Para confirmar agrupaciones, todas las rutas de conciliación aceptan `confirmadas`: las claves de las agrupaciones aprobadas, separadas por coma (por ejemplo, `b16+l14+l15` es la fila 16 del banco con las filas 14 y 15 del libro). Como el servidor no guarda estado, la interfaz las envía en cada pedido. Una clave que no cuadra o que usa movimientos ya conciliados devuelve `422`.

Variables de entorno opcionales: `CONCILIADOR_MAX_MB` (tamaño máximo por archivo) y `PORT` (puerto en Docker).

## Estructura

```
conciliador-bancario/
├── backend/
│   ├── app/
│   │   ├── lectores.py       # lectura y normalización de archivos
│   │   ├── conciliador.py    # algoritmo de conciliación y sugerencias
│   │   ├── exportar.py       # resultado a JSON y Excel
│   │   └── main.py           # API FastAPI + archivos estáticos
│   ├── tests/                # tests del motor y de la API
│   └── ejecutar_ejemplo.py
├── frontend/                 # interfaz web (HTML, CSS, JS y tipografías)
├── datos_ejemplo/            # cartola y libro ficticios de octubre 2026
├── .github/workflows/        # CI: tests en cada push
└── Dockerfile
```

## Ejemplo incluido

Los datos de `datos_ejemplo/` (20 movimientos en el banco y 20 en el libro) incluyen a propósito los casos típicos de una conciliación real:

| Resultado | Cantidad |
| --- | --- |
| Conciliados | 15 |
| Solo en banco | 5 (comisión, intereses, transferencia sin identificar, error de digitación, depósito de dos facturas) |
| Solo en libro | 5 (cheque no cobrado, depósito en tránsito, error de digitación, las dos facturas del depósito) |
| Posibles errores | 1 ($48.500 en el banco contra $45.800 en el libro) |
| Posibles agrupaciones | 1 (depósito de $400.000 = facturas de $250.000 + $150.000) |
| Diferencia banco − libro | −$76.540, explicada completa por los pendientes |

## Limitaciones y próximos pasos

- Las confirmaciones viven en la página: si la recargas, hay que volver a confirmar (el servidor no guarda nada, a propósito).
- El emparejamiento greedy acierta en los casos habituales, pero no garantiza la solución óptima en todos los casos.

## Datos y créditos

Todos los datos del repositorio son ficticios. No subas cartolas ni registros contables reales.

Las tipografías [Source Sans 3](https://github.com/adobe-fonts/source-sans) y [Bitter](https://github.com/solmatas/BitterPro) se distribuyen bajo la SIL Open Font License y vienen incluidas en `frontend/fonts/`, así que la página no depende de servicios externos.

---

Hecho por **Sebastián Fuentes Abarca**, estudiante de Ingeniería Civil en Informática y Telecomunicaciones (UDP).
