// Interfaz del conciliador bancario: sube los archivos, llama a la API y dibuja el resultado.

const formulario = document.getElementById("formulario");
const archivoBanco = document.getElementById("archivo-banco");
const archivoLibro = document.getElementById("archivo-libro");
const tolerancia = document.getElementById("tolerancia");
const botonConciliar = document.getElementById("boton-conciliar");
const botonEjemplo = document.getElementById("boton-ejemplo");
const botonExcel = document.getElementById("boton-excel");
const mensaje = document.getElementById("mensaje");
const seccionResultados = document.getElementById("resultados");

// Recordamos el último resultado y cómo se pidió, para la descarga en Excel.
let ultimoResultado = null;
let ultimaConsulta = null; // "ejemplo" o "archivos"
let tablaActiva = "conciliados";

const COLUMNAS = {
  conciliados: [
    { clave: "fecha_banco", titulo: "Fecha banco", tipo: "fecha" },
    { clave: "descripcion_banco", titulo: "Descripción banco" },
    { clave: "fecha_libro", titulo: "Fecha libro", tipo: "fecha" },
    { clave: "descripcion_libro", titulo: "Descripción libro" },
    { clave: "monto", titulo: "Monto", tipo: "monto" },
    { clave: "dias", titulo: "Días", tipo: "numero" },
  ],
  solo_banco: [
    { clave: "fecha", titulo: "Fecha", tipo: "fecha" },
    { clave: "descripcion", titulo: "Descripción" },
    { clave: "monto", titulo: "Monto", tipo: "monto" },
  ],
  solo_libro: [
    { clave: "fecha", titulo: "Fecha", tipo: "fecha" },
    { clave: "descripcion", titulo: "Descripción" },
    { clave: "monto", titulo: "Monto", tipo: "monto" },
  ],
  sugerencias: [
    { clave: "fecha_banco", titulo: "Fecha banco", tipo: "fecha" },
    { clave: "descripcion_banco", titulo: "Descripción banco" },
    { clave: "monto_banco", titulo: "Monto banco", tipo: "monto" },
    { clave: "descripcion_libro", titulo: "Descripción libro" },
    { clave: "monto_libro", titulo: "Monto libro", tipo: "monto" },
    { clave: "diferencia", titulo: "Diferencia", tipo: "monto" },
  ],
};

const EXPLICACIONES = {
  conciliados: "Movimientos que aparecen en ambos lados con el mismo monto y fechas cercanas.",
  solo_banco: "Están en el banco pero no en la contabilidad: suelen ser comisiones, intereses o pagos de clientes sin identificar. Hay que registrarlos.",
  solo_libro: "Están en la contabilidad pero el banco aún no los muestra: cheques no cobrados o depósitos en tránsito. Normalmente aparecen el mes siguiente.",
  sugerencias: "Pares pendientes con montos parecidos y fechas cercanas. Pueden ser errores de digitación: revísalos antes de corregir.",
};

const formatoPesos = new Intl.NumberFormat("es-CL", { style: "currency", currency: "CLP" });

// En Chile un negativo se escribe -$48.500 (Intl lo deja como $-48.500).
function pesos(monto) {
  const texto = formatoPesos.format(Math.abs(monto));
  return monto < 0 ? `-${texto}` : texto;
}

function fechaChilena(textoIso) {
  const [anio, mes, dia] = textoIso.split("-");
  return `${dia}-${mes}-${anio}`;
}

// ---------- Archivos ----------

function marcarArchivo(input, idZona, idNombre) {
  const zona = document.getElementById(idZona);
  const nombre = document.getElementById(idNombre);
  if (input.files.length > 0) {
    nombre.textContent = input.files[0].name;
    zona.classList.add("lista");
  } else {
    nombre.textContent = "Arrastra o elige un archivo .csv o .xlsx";
    zona.classList.remove("lista");
  }
}

function activarArrastre(input, idZona) {
  const zona = document.getElementById(idZona);
  zona.addEventListener("dragover", () => zona.classList.add("arrastrando"));
  zona.addEventListener("dragleave", () => zona.classList.remove("arrastrando"));
  zona.addEventListener("drop", () => zona.classList.remove("arrastrando"));
}

archivoBanco.addEventListener("change", () => marcarArchivo(archivoBanco, "zona-banco", "nombre-banco"));
archivoLibro.addEventListener("change", () => marcarArchivo(archivoLibro, "zona-libro", "nombre-libro"));
activarArrastre(archivoBanco, "zona-banco");
activarArrastre(archivoLibro, "zona-libro");

// ---------- Llamadas a la API ----------

function mostrarError(texto) {
  mensaje.textContent = texto;
  mensaje.hidden = false;
}

function ocultarError() {
  mensaje.hidden = true;
}

function cargando(activo) {
  botonConciliar.disabled = activo;
  botonEjemplo.disabled = activo;
  botonConciliar.textContent = activo ? "Conciliando..." : "Conciliar";
}

async function leerErrorDeApi(respuesta) {
  try {
    const datos = await respuesta.json();
    if (typeof datos.detail === "string") return datos.detail;
    return "Revisa que los archivos tengan el formato correcto.";
  } catch {
    return `Error del servidor (${respuesta.status}).`;
  }
}

function datosDelFormulario() {
  const datos = new FormData();
  datos.append("banco", archivoBanco.files[0]);
  datos.append("libro", archivoLibro.files[0]);
  datos.append("tolerancia_dias", tolerancia.value);
  return datos;
}

async function pedirResultado(peticion, tipoConsulta) {
  ocultarError();
  cargando(true);
  try {
    const respuesta = await peticion();
    if (!respuesta.ok) {
      mostrarError(await leerErrorDeApi(respuesta));
      return;
    }
    ultimoResultado = await respuesta.json();
    ultimaConsulta = tipoConsulta;
    mostrarResultado(ultimoResultado);
  } catch {
    mostrarError("No se pudo conectar con el servidor. ¿Está corriendo la API?");
  } finally {
    cargando(false);
  }
}

formulario.addEventListener("submit", (evento) => {
  evento.preventDefault();
  if (!archivoBanco.files.length || !archivoLibro.files.length) {
    mostrarError("Sube los dos archivos: la cartola del banco y el libro contable.");
    return;
  }
  pedirResultado(
    () => fetch("/api/conciliar", { method: "POST", body: datosDelFormulario() }),
    "archivos"
  );
});

botonEjemplo.addEventListener("click", () => {
  pedirResultado(() => fetch(`/api/ejemplo?tolerancia_dias=${tolerancia.value}`), "ejemplo");
});

botonExcel.addEventListener("click", async () => {
  if (!ultimaConsulta) return;
  botonExcel.disabled = true;
  try {
    const respuesta = ultimaConsulta === "ejemplo"
      ? await fetch(`/api/ejemplo/excel?tolerancia_dias=${tolerancia.value}`)
      : await fetch("/api/conciliar/excel", { method: "POST", body: datosDelFormulario() });
    if (!respuesta.ok) {
      mostrarError(await leerErrorDeApi(respuesta));
      return;
    }
    const archivo = await respuesta.blob();
    const enlace = document.createElement("a");
    enlace.href = URL.createObjectURL(archivo);
    enlace.download = "conciliacion.xlsx";
    enlace.click();
    URL.revokeObjectURL(enlace.href);
  } catch {
    mostrarError("No se pudo descargar el Excel.");
  } finally {
    botonExcel.disabled = false;
  }
});

// ---------- Dibujar el resultado ----------

function mostrarResultado(datos) {
  const r = datos.resumen;
  document.getElementById("ind-conciliados").textContent = `${r.conciliados} de ${r.movimientos_banco}`;
  document.getElementById("ind-porcentaje").textContent = `${r.porcentaje_conciliado.toLocaleString("es-CL")}% de la cartola`;
  document.getElementById("ind-banco").textContent = r.solo_banco;
  document.getElementById("ind-libro").textContent = r.solo_libro;
  document.getElementById("ind-diferencia").textContent = pesos(r.diferencia);

  // La conciliación cuadra si la diferencia total se explica por los pendientes.
  const sumaBanco = datos.solo_banco.reduce((total, fila) => total + fila.monto, 0);
  const sumaLibro = datos.solo_libro.reduce((total, fila) => total + fila.monto, 0);
  const cuadra = document.getElementById("ind-cuadra");
  if (sumaBanco - sumaLibro === r.diferencia) {
    cuadra.textContent = "✓ Explicada por los pendientes";
    cuadra.className = "indicador__detalle cuadra";
  } else {
    cuadra.textContent = "No cuadra: revisa los datos";
    cuadra.className = "indicador__detalle no-cuadra";
  }

  for (const nombre of Object.keys(COLUMNAS)) {
    document.getElementById(`cont-${nombre}`).textContent = datos[nombre].length;
  }

  mostrarSugerencias(datos.sugerencias);
  cambiarTabla(tablaActiva);
  seccionResultados.hidden = false;
  seccionResultados.scrollIntoView({ behavior: "smooth", block: "start" });
}

function mostrarSugerencias(sugerencias) {
  const caja = document.getElementById("sugerencias");
  caja.replaceChildren();
  if (sugerencias.length === 0) {
    caja.hidden = true;
    return;
  }
  const titulo = document.createElement("strong");
  titulo.textContent = sugerencias.length === 1
    ? "1 posible error de digitación"
    : `${sugerencias.length} posibles errores de digitación`;
  const lista = document.createElement("ul");
  for (const s of sugerencias) {
    const item = document.createElement("li");
    const tipo = s.monto_banco < 0 ? "un pago" : "un ingreso";
    item.textContent = `${fechaChilena(s.fecha_banco)}: el banco registra ${tipo} de ${pesos(Math.abs(s.monto_banco))} y el libro de ${pesos(Math.abs(s.monto_libro))} (diferencia de ${pesos(Math.abs(s.diferencia))}). Revisa si es un error de digitación.`;
    lista.appendChild(item);
  }
  caja.append(titulo, lista);
  caja.hidden = false;
}

function crearCelda(etiqueta, texto, clase) {
  const celda = document.createElement(etiqueta);
  celda.textContent = texto; // textContent evita inyectar HTML desde los archivos
  if (clase) celda.className = clase;
  return celda;
}

function cambiarTabla(nombre) {
  tablaActiva = nombre;
  document.querySelectorAll(".pestana").forEach((pestana) => {
    const activa = pestana.dataset.tabla === nombre;
    pestana.classList.toggle("activa", activa);
    pestana.setAttribute("aria-selected", activa);
  });
  document.getElementById("explicacion").textContent = EXPLICACIONES[nombre];

  const tabla = document.getElementById("tabla");
  const columnas = COLUMNAS[nombre];
  const filas = ultimoResultado ? ultimoResultado[nombre] : [];

  const encabezado = document.createElement("thead");
  const filaTitulos = document.createElement("tr");
  for (const columna of columnas) {
    const clase = columna.tipo === "monto" || columna.tipo === "numero" ? "num" : "";
    filaTitulos.appendChild(crearCelda("th", columna.titulo, clase));
  }
  encabezado.appendChild(filaTitulos);

  const cuerpo = document.createElement("tbody");
  if (filas.length === 0) {
    const fila = document.createElement("tr");
    const celda = crearCelda("td", "No hay movimientos en esta tabla.", "vacia");
    celda.colSpan = columnas.length;
    fila.appendChild(celda);
    cuerpo.appendChild(fila);
  }
  for (const datosFila of filas) {
    const fila = document.createElement("tr");
    for (const columna of columnas) {
      const valor = datosFila[columna.clave];
      if (columna.tipo === "fecha") {
        fila.appendChild(crearCelda("td", fechaChilena(valor), "fecha"));
      } else if (columna.tipo === "monto") {
        fila.appendChild(crearCelda("td", pesos(valor), valor < 0 ? "num negativo" : "num positivo"));
      } else if (columna.tipo === "numero") {
        fila.appendChild(crearCelda("td", valor, "num"));
      } else {
        fila.appendChild(crearCelda("td", valor));
      }
    }
    cuerpo.appendChild(fila);
  }
  tabla.replaceChildren(encabezado, cuerpo);
}

document.querySelectorAll(".pestana").forEach((pestana) => {
  pestana.addEventListener("click", () => cambiarTabla(pestana.dataset.tabla));
});
