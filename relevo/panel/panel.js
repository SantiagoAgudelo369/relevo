"use strict";
const $ = (id) => document.getElementById(id);
const est = { vista: "ejecuciones", estado: "", flujo: "", texto: "", ver: null, filas: [], resumen: null, vistas: new Set() };
const NOMBRES = { pendiente: "Por empezar", corriendo: "Corriendo", dormida: "Dormida", esperando: "Esperando", en_duda: "En duda", hecha: "Hecha", fallida: "Falló", deshecha: "Deshecha", cancelada: "Cancelada",
  hecho: "Hecho", fallo: "Falló", reintento: "Va a reintentar", ensayo: "Ensayo" };

// El texto siempre entra como texto: nada de lo que mande un cliente se interpreta como HTML.
function n(tag, atr = {}, ...hijos) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(atr)) {
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (v !== null && v !== undefined && v !== false) e.setAttribute(k, v);
  }
  e.append(...hijos.flat().filter((h) => h !== null && h !== undefined && h !== false).map((h) => (h instanceof Node ? h : String(h))));
  return e;
}

const cab = () => ({ "X-Relevo": "1", ...(sessionStorage.clave ? { Authorization: "Bearer " + sessionStorage.clave } : {}) });
async function api(ruta, cuerpo) {
  const r = await fetch(ruta, { method: cuerpo ? "POST" : "GET", headers: cab(), body: cuerpo ? JSON.stringify(cuerpo) : undefined });
  if (r.status === 401) {
    const clave = prompt("Clave de Relevo");
    if (!clave) throw new Error("Falta la clave");
    sessionStorage.clave = clave;
    return api(ruta, cuerpo);
  }
  const d = await r.json();
  if (!r.ok) throw new Error(d.error);
  return d;
}

const hora = new Intl.DateTimeFormat("es-CO", { hour: "2-digit", minute: "2-digit", hour12: false });
const MES = "ene feb mar abr may jun jul ago sep oct nov dic".split(" ");
function cuando(t) {
  if (!t) return "";
  const d = new Date(t * 1000);
  return d.toDateString() === new Date().toDateString() ? hora.format(d) : `${d.getDate()} ${MES[d.getMonth()]} ${hora.format(d)}`;
}
function dura(s) {
  if (s === null || s === undefined) return "";
  if (s < 1) return `${Math.round(s * 1000)} ms`;
  if (s < 90) return `${Math.round(s)} s`;
  if (s < 5400) return `${Math.round(s / 60)} min`;
  return s < 129600 ? `${(s / 3600).toFixed(1).replace(".", ",").replace(",0", "")} h` : `${Math.round(s / 86400)} días`;
}
const marca = (e) => n("span", { class: `e ${e}` }, NOMBRES[e] || e);
const quien = (et) => et.cliente || et.sucursal || Object.values(et)[0] || "";
const texto = (v) => (typeof v === "string" ? v : JSON.stringify(v, null, 2));

function boton(nombre, cuenta, elegido, al, alerta) {
  return n("button", { "aria-pressed": elegido, onclick: al }, n("span", { class: "nombre" }, nombre), n("span", { class: alerta && cuenta ? "n-alerta" : null }, cuenta));
}

function pintarLado() {
  const r = est.resumen, suma = Object.values(r.estados).reduce((a, b) => a + b, 0);
  const ir = (cambio) => () => { Object.assign(est, { vista: "ejecuciones" }, cambio); est.vistas.clear(); refrescar(); };
  $("vistas").replaceChildren(
    boton("Ejecuciones", suma, est.vista === "ejecuciones" && !est.estado && !est.flujo, ir({ estado: "", flujo: "" })),
    boton("Por responder", r.aprobaciones, est.vista === "aprobaciones", ir({ vista: "aprobaciones" }), true),
    boton("Fallas abiertas", r.fallas, est.vista === "fallas", ir({ vista: "fallas" }), true));
  $("estados").replaceChildren(...Object.keys(NOMBRES).filter((e) => r.estados[e]).map((e) => {
    const b = boton("", r.estados[e], est.vista === "ejecuciones" && est.estado === e, ir({ estado: est.estado === e ? "" : e }));
    b.firstChild.replaceWith(marca(e));
    return b;
  }));
  const hoy = Object.fromEntries(r.por_flujo.map((f) => [f.flujo, f.total]));
  $("flujos").replaceChildren(...r.flujos.map((f) => {
    const b = boton(f.nombre, hoy[f.nombre] || "", est.vista === "ejecuciones" && est.flujo === f.nombre, ir({ flujo: est.flujo === f.nombre ? "" : f.nombre }));
    b.title = f.descripcion;
    return b;
  }));
  $("crones").replaceChildren(...(r.crones.length ? r.crones.map((c) => n("div", { class: "cron" }, n("span", { class: "nombre" }, c.flujo), n("span", {}, cuando(c.siguiente)))) : [n("div", { class: "cron gris" }, "Ninguna")]));
  const vivos = r.obreros.filter((o) => r.ahora - o.latido < 90);
  $("pulso").className = vivos.length ? "" : "mal";
  $("pulso").textContent = vivos.length ? `${vivos.length === 1 ? "1 obrero" : vivos.length + " obreros"}, ${r.repetidas} webhooks repetidos frenados` : "Ningún obrero corriendo";
  $("base").textContent = "ENSAYO: nada sale"; $("base").classList.toggle("ver", r.ensayo);
  document.title = r.aprobaciones ? `(${r.aprobaciones}) Relevo` : "Relevo";
}

function tabla(columnas, filas, celdas, al, clave) {
  const anchos = n("colgroup", {}, columnas.map(([, a]) => { const c = n("col"); c.style.width = a; return c; }));
  const cuerpo = n("tbody", {}, filas.map((f) => n("tr", { tabindex: 0, "data-id": f[clave], class: f[clave] === est.ver ? "ahi" : est.vistas.size && !est.vistas.has(f[clave]) ? "nueva" : null,
    onclick: () => al(f), onkeydown: (ev) => ev.key === "Enter" && al(f) }, celdas(f))));
  filas.forEach((f) => est.vistas.add(f[clave]));
  return n("table", {}, anchos, n("thead", {}, n("tr", {}, columnas.map(([t, , c]) => n("th", { class: c }, t)))), cuerpo);
}
const td = (v, clase, titulo) => n("td", { class: clase, title: titulo || (typeof v === "string" ? v : null) }, v);

async function pintarLista() {
  const lista = $("lista"), alto = lista.scrollTop;
  let t;
  if (est.vista === "aprobaciones") {
    est.filas = await api("/api/aprobaciones");
    t = tabla([["Pregunta", "auto"], ["Para", "92px"], ["Flujo", "158px"], ["Desde", "92px"], ["Vence", "92px"]], est.filas,
      (a) => [td(a.pregunta), td(a.para || "", "gris"), td(a.flujo), td(cuando(a.creada), "gris"), td(cuando(a.vence), a.vence && a.vence - est.resumen.ahora < 86400 ? "error" : "gris")], (a) => ver(a.ejecucion), "ejecucion");
  } else if (est.vista === "fallas") {
    est.filas = await api("/api/fallas");
    t = tabla([["Qué pasó", "auto"], ["Dónde", "190px"], ["Veces", "52px", "num"], ["Volvió", "56px", "num"], ["Última", "92px"], ["", "78px"]], est.filas,
      (f) => [td(`${f.tipo}: ${f.mensaje}`, f.estado === "abierta" ? "error" : "gris"), td(`${f.flujo}, ${f.paso || "el flujo"}`), td(f.veces, "num"), td(f.vueltas || "", "num"), td(cuando(f.ultima), "gris"),
        n("td", { class: "cierra" }, f.estado === "abierta" ? n("button", { onclick: async (ev) => { ev.stopPropagation(); await hacer(`/api/fallas/${f.huella}/cerrar`, {}); } }, "Cerrar") : "Cerrada")], (f) => ver(f.ejecucion), "huella");
  } else {
    const q = new URLSearchParams(Object.entries({ estado: est.estado, flujo: est.flujo, texto: est.texto, limite: 200 }).filter(([, v]) => v));
    est.filas = await api(`/api/ejecuciones?${q}`);
    t = tabla([["Estado", "102px"], ["Flujo", "164px"], ["Quién", "auto"], ["Empezó", "92px"], ["Tardó", "62px", "num"], ["Sigue", "98px"]], est.filas,
      (e) => [n("td", {}, marca(e.estado)), td(e.flujo + (e.ensayo ? " (ensayo)" : "")), td(e.error ? n("span", {}, quien(e.etiquetas) ? `${quien(e.etiquetas)}  ` : "", n("span", { class: "error" }, e.error)) : quien(e.etiquetas), null, e.error || quien(e.etiquetas)),
        td(cuando(e.creada), "gris"), td(e.terminada ? dura(e.terminada - e.creada) : "", "num"), td(cuando(e.despertar), "gris")], (e) => ver(e.id), "id");
  }
  const mas = est.vista === "ejecuciones" && est.filas.length === 200 && n("button", { class: "mas", onclick: async () => {
    const viejas = await api(`/api/ejecuciones?${new URLSearchParams(Object.entries({ estado: est.estado, flujo: est.flujo, texto: est.texto, limite: 500 }).filter(([, v]) => v))}`);
    alert(viejas.length === 500 ? "Hay más de 500. Use la búsqueda para llegar a la que necesita." : `Son ${viejas.length} en total.`); } }, "Se ven las 200 más nuevas. ¿Cuántas hay?");
  lista.replaceChildren(est.filas.length ? t : n("p", { class: "vacio" }, est.vista === "ejecuciones" ? "No hay ejecuciones con ese filtro." : est.vista === "fallas" ? "No hay fallas." : "Nadie está esperando una respuesta."), mas || "");
  lista.scrollTop = alto;
}

async function hacer(ruta, cuerpo) {
  try { await api(ruta, cuerpo); } catch (x) { alert(x.message); }
  await refrescar();
}

async function ver(id) {
  est.ver = id;
  document.querySelectorAll("tr.ahi").forEach((f) => f.classList.remove("ahi"));
  document.querySelector(`tr[data-id="${CSS.escape(id)}"]`)?.classList.add("ahi");
  await pintarDetalle();
  if (innerWidth <= 900) $("detalle").scrollIntoView();
}

function lineaDeTiempo(p, desde, total) {
  const ini = ((p.inicio || desde) - desde) / total, fin = ((p.fin || est.resumen.ahora) - desde) / total;
  const i = n("i", { class: ["dormir", "esperar", "aprobar", "hijo"].includes(p.tipo) ? "espera" : p.estado === "fallo" || p.estado === "en_duda" ? "mal" : null });
  i.style.left = `${Math.min(98, ini * 100)}%`; i.style.width = `${Math.max(0, Math.min(1, fin) - ini) * 100}%`;
  return n("div", { class: "barra", title: `${cuando(p.inicio)} a ${p.fin ? cuando(p.fin) : "ahora"}` }, i);
}

const TIPO = { dormir: "Dormir ", esperar: "Esperar: ", hijo: "Flujo: ", lanzar: "Lanzar: ", paralelo: "A la vez: ", valor: "", paso: "", aprobar: "", deshacer: "", parche: "Parche: " };
async function pintarDetalle() {
  const caja = $("detalle");
  if (!est.ver) return caja.replaceChildren(n("p", { class: "vacio" }, "Escoja una fila para ver sus pasos."));
  let e;
  try { e = await api(`/api/ejecuciones/${est.ver}`); } catch (x) { return caja.replaceChildren(n("p", { class: "vacio" }, x.message)); }
  if (e.id !== est.ver) return;
  const total = Math.max(1, (e.terminada || est.resumen.ahora) - e.creada), viva = !["hecha", "fallida", "deshecha", "cancelada"].includes(e.estado);
  const ordenar = (accion, cuerpo = {}) => () => hacer(`/api/ejecuciones/${e.id}/${accion}`, cuerpo);
  const quienSoy = () => (localStorage.nombre ||= prompt("¿Quién responde? Queda anotado.") || "panel");
  const pasos = e.pasos.flatMap((p) => {
    const abierto = n("pre", { hidden: true }, texto({ resultado: p.salida, ...(p.error ? { error: `${p.error_tipo}: ${p.error}` } : {}), ...(p.nota ? { nota: p.nota } : {}), ...(p.intento > 1 ? { intentos: p.intento } : {}) }));
    const f = n("div", { class: "paso", tabindex: 0, onclick: () => { abierto.hidden = !abierto.hidden; }, onkeydown: (ev) => { if (ev.key === "Enter") abierto.hidden = !abierto.hidden; } },
      n("span", { class: `nombre e ${p.estado}${p.ruta.includes(".") ? " rama" : ""}`, title: p.nombre }, (TIPO[p.tipo] ?? "") + p.nombre), lineaDeTiempo(p, e.creada, total),
      n("span", { class: "num gris" }, p.fin ? dura(p.fin - p.inicio) : p.despertar ? cuando(p.despertar).split(" ").slice(0, 2).join(" ") : ""));
    return [f, abierto];
  });
  caja.replaceChildren(
    n("div", { class: "cab" }, n("h1", {}, quien(e.etiquetas) || e.flujo), n("p", {}, marca(e.estado), ` en ${e.flujo}, versión ${e.version}${e.ensayo ? ", ensayo" : ""}`),
      n("p", { class: "gris" }, `Empezó ${cuando(e.creada)}. ${e.terminada ? `Tardó ${dura(e.terminada - e.creada)}.` : e.despertar ? `Sigue ${cuando(e.despertar)}.` : ""}${e.cortes ? ` Retomada ${e.cortes === 1 ? "una vez" : e.cortes + " veces"} después de un corte.` : ""}`), n("p", { class: "id gris" }, e.id),
      e.error && n("p", { class: "error" }, e.error),
      n("div", { class: "acciones" }, e.estado === "fallida" && e.fase !== "deshacer" && n("button", { onclick: ordenar("reintentar") }, "Seguir desde donde falló"),
        e.estado === "en_duda" && n("button", { onclick: () => ordenar("resolver", { se_hizo: true, por: quienSoy() })() }, "Sí alcanzó a salir"),
        e.estado === "en_duda" && n("button", { onclick: () => ordenar("resolver", { se_hizo: false, por: quienSoy() })() }, "No salió, repetir"),
        viva && n("button", { onclick: () => confirm("¿Cancelar esta ejecución?") && ordenar("cancelar")() }, "Cancelar"),
        e.padre && n("button", { onclick: () => ver(e.padre) }, "Ver la que la lanzó"))),
    ...e.aprobaciones.map((a) => n("div", { class: "pregunta" }, n("b", {}, a.pregunta), a.para ? n("span", { class: "gris" }, `Para ${a.para}`) : "",
      n("div", { class: "resp" }, a.opciones.map((o) => n("button", { onclick: () => hacer(`/api/aprobaciones/${encodeURIComponent(a.id)}`, { opcion: o, por: quienSoy() }) }, o))))),
    n("h2", {}, `${e.pasos.length} pasos`), ...pasos,
    ...(e.hijas.length ? [n("h2", {}, "Flujos que lanzó"), ...e.hijas.map((h) => n("div", { class: "paso", tabindex: 0, onclick: () => ver(h.id) }, n("span", { class: `nombre e ${h.estado}` }, h.flujo), n("span", { class: "gris" }, NOMBRES[h.estado]), ""))] : []),
    n("h2", {}, "Entró"), n("pre", {}, texto(e.entrada)), ...(e.salida === null ? [] : [n("h2", {}, "Salió"), n("pre", {}, texto(e.salida))]));
}

let andando = false, pendiente = false;
async function refrescar() {
  if (andando) { pendiente = true; return; }
  andando = true;
  try {
    est.resumen = await api("/api/resumen");
    pintarLado();
    await pintarLista();
    if (!est.ver && est.vista === "ejecuciones" && est.filas[0] && innerWidth > 900) est.ver = (est.filas.find((f) => f.estado === "esperando") || est.filas[0]).id;
    await pintarDetalle();
    document.querySelector(`tr[data-id="${CSS.escape(est.ver || "")}"]`)?.classList.add("ahi");
  } catch (x) {
    $("pulso").className = "mal"; $("pulso").textContent = "Sin conexión con Relevo";
  }
  andando = false;
  if (pendiente) { pendiente = false; setTimeout(refrescar, 250); }
}

async function escuchar() {
  for (;;) {
    try {
      const r = await fetch("/api/vivo", { headers: cab() }), lector = r.body.getReader(), dec = new TextDecoder();
      for (;;) {
        const { done, value } = await lector.read();
        if (done) break;
        if (dec.decode(value, { stream: true }).includes("data:")) refrescar();
      }
    } catch { /* se cayó: se vuelve a conectar */ }
    await new Promise((ok) => setTimeout(ok, 2000));
    refrescar();
  }
}

let espera;
$("buscar").addEventListener("input", (ev) => { clearTimeout(espera); espera = setTimeout(() => { est.texto = ev.target.value.trim(); est.vista = "ejecuciones"; est.vistas.clear(); refrescar(); }, 200); });
document.addEventListener("keydown", (ev) => {
  if (ev.target.matches("input")) { if (ev.key === "Escape") ev.target.blur(); return; }
  if (ev.key === "/") { ev.preventDefault(); $("buscar").focus(); }
  if (ev.key === "j" || ev.key === "k") {
    const filas = [...document.querySelectorAll("tbody tr")], i = filas.findIndex((f) => f.classList.contains("ahi"));
    const f = filas[Math.max(0, Math.min(filas.length - 1, i + (ev.key === "j" ? 1 : -1)))];
    if (f) { f.click(); f.scrollIntoView({ block: "nearest" }); }
  }
});
refrescar().then(escuchar);
