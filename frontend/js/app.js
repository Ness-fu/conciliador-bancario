// Interfaz del conciliador bancario: sube los archivos, llama a la API y dibuja el resultado.

const formulario = document.getElementById("formulario");
const archivoBanco = document.getElementById("archivo-banco");
const archivoLibro = document.getElementById("archivo-libro");
const botonConciliar = document.getElementById("boton-conciliar");
const botonEjemplo = document.getElementById("boton-ejemplo");
const botonExcel = document.getElementById("boton-excel");
const mensaje = document.getElementById("mensaje");
const seccionResultados = document.getElementById("resultados");
const buscador = document.getElementById("buscar");

// Último resultado y cómo se pidió, para la tabla, la descarga en Excel y las confirmaciones.
let ultimoResultado = null;
let ultimaConsulta = null; // { tipo: "ejemplo" | "archivos", tolerancia, confirmadas: [claves] }
let tablaActiva = "conciliados";

const TEXTO_RANURA = "Arrastra el archivo aquí o haz clic para elegirlo";

const COLUMNAS = {
  conciliados: [
    { clave: "fecha_banco", titulo: "Fecha banco", tipo: "fecha" },
    { clave: "descripcion_banco", titulo: "Banco" },
    { clave: "monto", titulo: "Monto", tipo: "monto" },
    { clave: "descripcion_libro", titulo: "Libro", separador: true },
    { clave: "fecha_libro", titulo: "Fecha libro", tipo: "fecha" },
    { clave: "dias", titulo: "Desfase", tipo: "desfase" },
  ],
  solo_banco: [
    { clave: "fecha", titulo: "Fecha", tipo: "fecha" },
    { clave: "descripcion", titulo: "Descripción en la cartola" },
    { clave: "monto", titulo: "Monto", tipo: "monto" },
  ],
  solo_libro: [
    { clave: "fecha", titulo: "Fecha", tipo: "fecha" },
    { clave: "descripcion", titulo: "Glosa en el libro" },
    { clave: "monto", titulo: "Monto", tipo: "monto" },
  ],
  sugerencias: [
    { clave: "fecha_banco", titulo: "Fecha", tipo: "fecha" },
    { clave: "descripcion_banco", titulo: "Banco" },
    { clave: "monto_banco", titulo: "Monto banco", tipo: "monto" },
    { clave: "descripcion_libro", titulo: "Libro", separador: true },
    { clave: "monto_libro", titulo: "Monto libro", tipo: "monto" },
    { clave: "diferencia", titulo: "Diferencia", tipo: "monto" },
  ],
  agrupaciones: [
    { clave: "grupo", titulo: "Grupo", tipo: "grupo" },
    { clave: "origen", titulo: "Origen" },
    { clave: "fecha", titulo: "Fecha", tipo: "fecha" },
    { clave: "descripcion", titulo: "Descripción" },
    { clave: "monto", titulo: "Monto", tipo: "monto" },
  ],
};

const EXPLICACIONES = {
  conciliados: "Movimientos que aparecen en el banco y en el libro con el mismo monto y fechas cercanas.",
  solo_banco: "Están en la cartola pero no en el libro: comisiones, intereses o pagos sin identificar. Hay que registrarlos en la contabilidad.",
  solo_libro: "Están en el libro pero el banco aún no los muestra: cheques no cobrados o depósitos en tránsito. Suelen aparecer el mes siguiente.",
  sugerencias: "Pendientes con montos parecidos y fechas cercanas. Pueden ser errores de digitación: compáralos con el respaldo antes de corregir.",
  agrupaciones: "Un movimiento que suma exactamente lo mismo que 2 o 3 del otro lado, por ejemplo un depósito que paga varias facturas. Siguen pendientes hasta que confirmes que corresponden.",
};

// ---------- Formato chileno ----------

const formatoPesos = new Intl.NumberFormat("es-CL", { style: "currency", currency: "CLP" });
const formatoFechaLarga = new Intl.DateTimeFormat("es-CL", { day: "numeric", month: "long", year: "numeric" });

// En Chile un negativo se escribe -$48.500 (Intl lo deja como $-48.500).
function pesos(monto) {
  const texto = formatoPesos.format(Math.abs(monto));
  return monto < 0 ? `−${texto}` : texto;
}

function pesosConSigno(monto) {
  return monto > 0 ? `+${pesos(monto)}` : pesos(monto);
}

function fechaCorta(textoIso) {
  const [anio, mes, dia] = textoIso.split("-");
  return `${dia}-${mes}-${anio}`;
}

function fechaLarga(textoIso) {
  const [anio, mes, dia] = textoIso.split("-").map(Number);
  return formatoFechaLarga.format(new Date(anio, mes - 1, dia));
}

const formatoLista = new Intl.ListFormat("es", { type: "conjunction" });

function plural(cantidad, singular, varios) {
  return `${cantidad} ${cantidad === 1 ? singular : varios}`;
}

// ---------- Archivos ----------

function marcarArchivo(input, idRanura, idDetalle) {
  const ranura = document.getElementById(idRanura);
  const detalle = document.getElementById(idDetalle);
  if (input.files.length > 0) {
    const archivo = input.files[0];
    const kb = Math.max(1, Math.round(archivo.size / 1024));
    detalle.textContent = `${archivo.name} · ${kb} KB`;
    ranura.classList.add("lista");
  } else {
    detalle.textContent = TEXTO_RANURA;
    ranura.classList.remove("lista");
  }
}

function activarArrastre(idRanura) {
  const ranura = document.getElementById(idRanura);
  ranura.addEventListener("dragenter", () => ranura.classList.add("arrastrando"));
  ranura.addEventListener("dragleave", () => ranura.classList.remove("arrastrando"));
  ranura.addEventListener("drop", () => ranura.classList.remove("arrastrando"));
}

archivoBanco.addEventListener("change", () => marcarArchivo(archivoBanco, "ranura-banco", "detalle-banco"));
archivoLibro.addEventListener("change", () => marcarArchivo(archivoLibro, "ranura-libro", "detalle-libro"));
activarArrastre("ranura-banco");
activarArrastre("ranura-libro");

function toleranciaElegida() {
  return document.querySelector('input[name="tolerancia"]:checked').value;
}

// ---------- Llamadas a la API ----------

function mostrarError(texto) {
  mensaje.textContent = texto;
  mensaje.hidden = false;
}

function ocultarError() {
  mensaje.hidden = true;
}

function cargando(activo, boton) {
  botonConciliar.disabled = activo;
  botonEjemplo.disabled = activo;
  if (boton) boton.dataset.textoOriginal ??= boton.textContent;
  if (boton) boton.textContent = activo ? "Conciliando…" : boton.dataset.textoOriginal;
}

async function leerErrorDeApi(respuesta) {
  try {
    const datos = await respuesta.json();
    if (typeof datos.detail === "string") return datos.detail;
    return "Revisa que los archivos tengan las columnas Fecha, Descripción y Monto.";
  } catch {
    return `El servidor respondió con un error (${respuesta.status}).`;
  }
}

function datosDelFormulario(consulta) {
  const datos = new FormData();
  datos.append("banco", archivoBanco.files[0]);
  datos.append("libro", archivoLibro.files[0]);
  datos.append("tolerancia_dias", consulta.tolerancia);
  datos.append("confirmadas", consulta.confirmadas.join(","));
  return datos;
}

// La API no guarda nada: cada consulta viaja completa, con las agrupaciones ya confirmadas.
function pedir(consulta, excel) {
  if (consulta.tipo === "ejemplo") {
    const parametros = new URLSearchParams({ tolerancia_dias: consulta.tolerancia, confirmadas: consulta.confirmadas.join(",") });
    return fetch(`/api/ejemplo${excel ? "/excel" : ""}?${parametros}`);
  }
  return fetch(excel ? "/api/conciliar/excel" : "/api/conciliar", { method: "POST", body: datosDelFormulario(consulta) });
}

function nuevaConsulta(tipo) {
  return { tipo, tolerancia: toleranciaElegida(), confirmadas: [] };
}

async function pedirResultado(consulta, boton, desplazar = true) {
  ocultarError();
  cargando(true, boton);
  try {
    const respuesta = await pedir(consulta, false);
    if (!respuesta.ok) {
      mostrarError(await leerErrorDeApi(respuesta));
      return;
    }
    ultimoResultado = await respuesta.json();
    ultimaConsulta = consulta;
    mostrarResultado(ultimoResultado, desplazar);
  } catch {
    mostrarError("No hay conexión con el servidor. Revisa que la API esté corriendo e inténtalo de nuevo.");
  } finally {
    cargando(false, boton);
  }
}

formulario.addEventListener("submit", (evento) => {
  evento.preventDefault();
  if (!archivoBanco.files.length || !archivoLibro.files.length) {
    mostrarError("Faltan archivos: sube la cartola del banco y el libro contable.");
    return;
  }
  pedirResultado(nuevaConsulta("archivos"), botonConciliar);
});

botonEjemplo.addEventListener("click", () => {
  pedirResultado(nuevaConsulta("ejemplo"), botonEjemplo);
});

// Confirmar o deshacer vuelve a pedir la misma consulta con la lista de claves actualizada.
function confirmarAgrupacion(clave) {
  pedirResultado({ ...ultimaConsulta, confirmadas: [...ultimaConsulta.confirmadas, clave] }, null, false);
}

function deshacerAgrupacion(clave) {
  pedirResultado({ ...ultimaConsulta, confirmadas: ultimaConsulta.confirmadas.filter((c) => c !== clave) }, null, false);
}

botonExcel.addEventListener("click", async () => {
  if (!ultimaConsulta) return;
  botonExcel.disabled = true;
  try {
    // Se usa la consulta que está en pantalla, aunque después se haya movido la tolerancia.
    const respuesta = await pedir(ultimaConsulta, true);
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
    mostrarError("No se pudo descargar el Excel. Inténtalo de nuevo.");
  } finally {
    botonExcel.disabled = false;
  }
});

// ---------- Dibujar el resultado ----------

function sumar(filas) {
  return filas.reduce((total, fila) => total + fila.monto, 0);
}

function periodo(datos) {
  const fechas = [
    ...datos.conciliados.flatMap((f) => [f.fecha_banco, f.fecha_libro]),
    ...datos.solo_banco.map((f) => f.fecha),
    ...datos.solo_libro.map((f) => f.fecha),
  ].sort();
  if (fechas.length === 0) return "";
  return `Período del ${fechaLarga(fechas[0])} al ${fechaLarga(fechas[fechas.length - 1])}`;
}

function filaEstado(titulo, detalle, valor, clase) {
  const fila = document.createElement("div");
  fila.className = `libro__fila ${clase || ""}`;
  const dt = document.createElement("dt");
  dt.textContent = titulo;
  if (detalle) {
    const pequeno = document.createElement("small");
    pequeno.textContent = detalle;
    dt.appendChild(pequeno);
  }
  const dd = document.createElement("dd");
  dd.textContent = valor;
  fila.append(dt, dd);
  return fila;
}

function mostrarEstado(datos) {
  const r = datos.resumen;
  const pendientesBanco = sumar(datos.solo_banco);
  const pendientesLibro = sumar(datos.solo_libro);
  // Neto libro = neto banco − lo que solo está en el banco + lo que solo está en el libro
  const cuadra = r.total_banco - pendientesBanco + pendientesLibro === r.total_libro;
  const pendientes = r.solo_banco + r.solo_libro;

  document.getElementById("estado").replaceChildren(
    filaEstado("Neto según el banco", `Suma de ${plural(r.movimientos_banco, "movimiento", "movimientos")} de la cartola`, pesos(r.total_banco), "libro__fila--inicio"),
    filaEstado("Ajuste por movimientos solo en el banco", `${plural(r.solo_banco, "movimiento", "movimientos")} que faltan en el libro`, pesosConSigno(-pendientesBanco)),
    filaEstado("Ajuste por movimientos solo en el libro", `${plural(r.solo_libro, "movimiento", "movimientos")} que el banco aún no refleja`, pesosConSigno(pendientesLibro)),
    filaEstado("Neto según el libro", `Suma de ${plural(r.movimientos_libro, "movimiento", "movimientos")} del libro`, pesos(r.total_libro), "libro__fila--total")
  );

  const veredicto = document.getElementById("veredicto");
  const cierre = document.getElementById("cierre");
  if (!cuadra) {
    veredicto.textContent = "Hay una diferencia sin explicar";
    cierre.textContent = "Los pendientes no explican toda la diferencia. Revisa que los archivos sean del mismo período.";
  } else if (pendientes === 0) {
    veredicto.textContent = "Banco y libro coinciden";
    cierre.textContent = "Todos los movimientos están conciliados. No hay nada que registrar.";
  } else {
    veredicto.textContent = "La diferencia está explicada";
    cierre.textContent = `La diferencia de ${pesos(r.diferencia)} entre banco y libro se explica por ${plural(pendientes, "movimiento pendiente", "movimientos pendientes")}.`;
  }
  veredicto.classList.toggle("descuadre", !cuadra);
  cierre.classList.toggle("descuadre", !cuadra);
}

function dibujarRayas(idContenedor, conciliados, pendientes, nombre) {
  const contenedor = document.getElementById(idContenedor);
  const total = conciliados + pendientes;
  const rayas = [];
  for (let i = 0; i < total; i++) {
    const raya = document.createElement("span");
    raya.className = i < conciliados ? "raya" : "raya raya--pendiente";
    raya.style.animationDelay = `${i * 22}ms`;
    rayas.push(raya);
  }
  contenedor.classList.remove("animar");
  contenedor.replaceChildren(...rayas);
  void contenedor.offsetWidth; // reinicia la animación en cada resultado
  contenedor.classList.add("animar");
  contenedor.setAttribute("aria-label", `${nombre}: ${conciliados} de ${total} movimientos conciliados`);
}

function mostrarConteo(datos) {
  const r = datos.resumen;
  // Una agrupación confirmada concilia 1 movimiento de un lado con varios del otro:
  // por eso cada lado tiene su propio conteo.
  const porcentajeLibro = r.movimientos_libro ? Math.round((1000 * r.conciliados_libro) / r.movimientos_libro) / 10 : 0;
  document.getElementById("conteo-banco-texto").textContent =
    `${r.conciliados_banco} de ${r.movimientos_banco} (${r.porcentaje_conciliado.toLocaleString("es-CL")} %)`;
  document.getElementById("conteo-libro-texto").textContent =
    `${r.conciliados_libro} de ${r.movimientos_libro} (${porcentajeLibro.toLocaleString("es-CL")} %)`;
  dibujarRayas("rayas-banco", r.conciliados_banco, r.solo_banco, "Banco");
  dibujarRayas("rayas-libro", r.conciliados_libro, r.solo_libro, "Libro");

  document.getElementById("cifra-conciliados").textContent = r.conciliados + r.agrupaciones_confirmadas;
  document.getElementById("cifra-banco").textContent = r.solo_banco;
  document.getElementById("cifra-libro").textContent = r.solo_libro;
  const revisar = document.getElementById("cifra-revisar");
  const porRevisar = r.sugerencias + r.agrupaciones;
  revisar.textContent = porRevisar;
  revisar.classList.toggle("con-datos", porRevisar > 0);
}

// Filas de agrupaciones -> [{ total, partes }], en el orden en que llegan.
function juntarAgrupaciones(filas) {
  const grupos = new Map();
  for (const fila of filas) {
    if (!grupos.has(fila.grupo)) grupos.set(fila.grupo, { total: fila, partes: [] });
    else grupos.get(fila.grupo).partes.push(fila);
  }
  return [...grupos.values()];
}

function mostrarSugerencias(sugerencias, agrupaciones) {
  const caja = document.getElementById("sugerencias");
  caja.replaceChildren();
  const grupos = juntarAgrupaciones(agrupaciones);
  if (sugerencias.length === 0 && grupos.length === 0) {
    caja.hidden = true;
    return;
  }
  const partesTitulo = [];
  if (sugerencias.length) partesTitulo.push(plural(sugerencias.length, "posible error de digitación", "posibles errores de digitación"));
  if (grupos.length) partesTitulo.push(plural(grupos.length, "posible agrupación", "posibles agrupaciones"));
  const titulo = document.createElement("strong");
  titulo.textContent = `Revisa ${formatoLista.format(partesTitulo)}`;
  caja.appendChild(titulo);
  for (const s of sugerencias) {
    const tipo = s.monto_banco < 0 ? "un pago" : "un ingreso";
    const linea = document.createElement("p");
    linea.textContent = `El ${fechaLarga(s.fecha_banco)} el banco registra ${tipo} de ${pesos(Math.abs(s.monto_banco))} y el libro de ${pesos(Math.abs(s.monto_libro))}. La diferencia es de ${pesos(Math.abs(s.diferencia))}.`;
    caja.appendChild(linea);
  }
  for (const { total, partes } of grupos) {
    const tipo = total.monto < 0 ? "un pago" : "un ingreso";
    const lado = total.origen === "Banco" ? "el banco" : "el libro";
    const otroLado = total.origen === "Banco" ? "del libro" : "del banco";
    const detalle = formatoLista.format(partes.map((p) => `${p.descripcion} (${pesos(Math.abs(p.monto))})`));
    const linea = document.createElement("p");
    linea.textContent = `El ${fechaLarga(total.fecha)} ${lado} registra ${tipo} de ${pesos(Math.abs(total.monto))}, que es la suma de ${plural(partes.length, "movimiento", "movimientos")} ${otroLado}: ${detalle}.`;
    caja.appendChild(linea);
  }
  if (grupos.length) {
    const nota = document.createElement("p");
    nota.textContent = "Si corresponden, confírmalas en la pestaña Agrupaciones y pasarán a conciliados.";
    caja.appendChild(nota);
  }
  caja.hidden = false;
}

function mostrarResultado(datos, desplazar = true) {
  document.getElementById("periodo").textContent = periodo(datos);
  mostrarEstado(datos);
  mostrarConteo(datos);
  mostrarSugerencias(datos.sugerencias, datos.agrupaciones);

  for (const nombre of Object.keys(COLUMNAS)) {
    const cuenta = document.getElementById(`cuenta-${nombre}`);
    // En agrupaciones cada grupo ocupa varias filas: se cuentan grupos, no filas.
    const cantidad = nombre === "agrupaciones" ? datos.resumen.agrupaciones
      : nombre === "conciliados" ? datos.resumen.conciliados + datos.resumen.agrupaciones_confirmadas
      : datos[nombre].length;
    cuenta.textContent = cantidad;
    cuenta.classList.toggle("con-datos", cantidad > 0);
  }

  if (desplazar) buscador.value = "";
  cambiarTabla(tablaActiva);
  if (!desplazar) return; // confirmar o deshacer: la vista y la búsqueda se quedan como están
  seccionResultados.hidden = false;
  const movimiento = window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
  seccionResultados.scrollIntoView({ behavior: movimiento, block: "start" });
}

// ---------- Tabla con pestañas y buscador ----------

function crearCelda(etiqueta, texto, clase) {
  const celda = document.createElement(etiqueta);
  celda.textContent = texto; // textContent evita inyectar HTML desde los archivos
  if (clase) celda.className = clase;
  return celda;
}

function botonPequeno(texto, accion, clave, etiqueta) {
  const boton = document.createElement("button");
  boton.type = "button";
  boton.className = "boton-mini";
  boton.textContent = texto;
  boton.dataset.accion = accion;
  boton.dataset.clave = clave;
  boton.setAttribute("aria-label", etiqueta);
  return boton;
}

function celdaGrupo(fila, esPrimera) {
  const celda = crearCelda("td", "", "grupo");
  if (!esPrimera) return celda;
  celda.append(`Grupo ${fila.grupo} `, botonPequeno("Confirmar", "confirmar", fila.clave, `Confirmar la agrupación ${fila.grupo}`));
  return celda;
}

// "b16+l14+l15" -> lado que aporta un solo movimiento ("banco") y cuántos tiene cada lado.
function leerClave(clave) {
  const partes = clave.split("+");
  const banco = partes.filter((p) => p.startsWith("b")).length;
  return { banco, libro: partes.length - banco, unico: banco === 1 ? "banco" : "libro" };
}

function filaAgrupacionConfirmada(clave, columnas) {
  const { banco, libro } = leerClave(clave);
  const fila = document.createElement("tr");
  fila.className = "cabecera-grupo";
  const celda = document.createElement("td");
  celda.colSpan = columnas;
  const titulo = document.createElement("strong");
  titulo.textContent = "Agrupación confirmada";
  celda.append(titulo, ` · ${plural(banco, "movimiento", "movimientos")} del banco con ${plural(libro, "movimiento", "movimientos")} del libro `,
    botonPequeno("Deshacer", "deshacer", clave, "Deshacer la confirmación de esta agrupación"));
  fila.appendChild(celda);
  return fila;
}

function celdaDesfase(dias) {
  const celda = document.createElement("td");
  const etiqueta = document.createElement("span");
  etiqueta.className = dias === 0 ? "desfase desfase--mismo" : "desfase";
  etiqueta.textContent = dias === 0 ? "Mismo día" : plural(dias, "día", "días");
  celda.appendChild(etiqueta);
  return celda;
}

// "Ferretería" y "ferreteria" deben encontrarse igual: se comparan sin tildes.
function sinTildes(texto) {
  return texto.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
}

function coincideConBusqueda(fila, texto) {
  if (!texto) return true;
  const buscado = sinTildes(texto);
  const soloDigitos = texto.replace(/\D/g, "");
  return Object.values(fila).some((valor) => {
    if (typeof valor === "number") {
      return soloDigitos !== "" && String(Math.abs(valor)).includes(soloDigitos);
    }
    return sinTildes(String(valor)).includes(buscado);
  });
}

function cambiarTabla(nombre) {
  tablaActiva = nombre;
  document.querySelectorAll(".pestana").forEach((pestana) => {
    const activa = pestana.dataset.tabla === nombre;
    pestana.classList.toggle("activa", activa);
    pestana.setAttribute("aria-selected", activa);
  });
  document.getElementById("explicacion").textContent = EXPLICACIONES[nombre];
  dibujarTabla();
}

function dibujarTabla() {
  const columnas = COLUMNAS[tablaActiva];
  const texto = buscador.value.trim().toLowerCase();
  const todas = ultimoResultado ? ultimoResultado[tablaActiva] : [];
  const filas = todas.filter((fila) => coincideConBusqueda(fila, texto));

  const encabezado = document.createElement("thead");
  const filaTitulos = document.createElement("tr");
  for (const columna of columnas) {
    const clases = [];
    if (columna.tipo === "monto") clases.push("num");
    if (columna.separador) clases.push("separador");
    filaTitulos.appendChild(crearCelda("th", columna.titulo, clases.join(" ")));
  }
  encabezado.appendChild(filaTitulos);

  const cuerpo = document.createElement("tbody");
  if (filas.length === 0) {
    const fila = document.createElement("tr");
    const vacio = todas.length === 0 ? "No hay movimientos en esta tabla." : "Ningún movimiento coincide con la búsqueda.";
    const celda = crearCelda("td", vacio, "vacia");
    celda.colSpan = columnas.length;
    fila.appendChild(celda);
    cuerpo.appendChild(fila);
  }
  let grupoAnterior = null;
  for (const datosFila of filas) {
    // Filas de un mismo grupo: agrupaciones sugeridas (grupo) o confirmadas en conciliados (agrupacion).
    const grupo = datosFila.grupo ?? datosFila.agrupacion ?? null;
    const nuevoGrupo = grupo !== null && grupo !== grupoAnterior;
    if (datosFila.agrupacion && nuevoGrupo) cuerpo.appendChild(filaAgrupacionConfirmada(datosFila.agrupacion, columnas.length));
    const fila = document.createElement("tr");
    if (datosFila.grupo !== undefined && nuevoGrupo && grupoAnterior !== null) fila.classList.add("inicio-grupo");
    if (datosFila.agrupacion) fila.classList.add("fila-agrupada");
    // En una agrupación confirmada, el movimiento único se muestra solo en la primera fila.
    const ladoRepetido = datosFila.agrupacion && !nuevoGrupo ? leerClave(datosFila.agrupacion).unico : null;
    for (const columna of columnas) {
      const valor = datosFila[columna.clave];
      let celda;
      if (columna.tipo === "fecha") {
        celda = crearCelda("td", fechaCorta(valor), "fecha");
      } else if (columna.tipo === "monto") {
        celda = crearCelda("td", pesos(valor), valor < 0 ? "num negativo" : "num");
      } else if (columna.tipo === "desfase") {
        celda = celdaDesfase(valor);
      } else if (columna.tipo === "grupo") {
        celda = celdaGrupo(datosFila, nuevoGrupo);
      } else {
        celda = crearCelda("td", valor);
      }
      if (ladoRepetido && columna.clave.endsWith(`_${ladoRepetido}`)) celda.textContent = "";
      if (columna.separador) celda.classList.add("separador");
      fila.appendChild(celda);
    }
    grupoAnterior = grupo;
    cuerpo.appendChild(fila);
  }
  document.getElementById("tabla").replaceChildren(encabezado, cuerpo);
}

document.querySelectorAll(".pestana").forEach((pestana) => {
  pestana.addEventListener("click", () => cambiarTabla(pestana.dataset.tabla));
});
buscador.addEventListener("input", dibujarTabla);
document.getElementById("tabla").addEventListener("click", (evento) => {
  const boton = evento.target.closest("button[data-accion]");
  if (!boton || !ultimaConsulta) return;
  boton.disabled = true;
  if (boton.dataset.accion === "confirmar") confirmarAgrupacion(boton.dataset.clave);
  else deshacerAgrupacion(boton.dataset.clave);
});
