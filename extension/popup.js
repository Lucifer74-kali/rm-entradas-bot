// Ventana de la extensión: guardar socios y activar/parar el automático.
const CAMPOS = ["socio1", "clave1", "socio2", "clave2"];
const PAGINA_PARTIDO = /^https:\/\/(?:www\.realmadrid\.com\/\S*?\/futbol\/partidos\/entradas\/[a-z0-9-]+(?:\?venta=[a-z]+)?|tickets\.realmadrid\.com\/[^\s<>"']+)/i;
// Enlace de la venta a público en general (no hace falta validar socios)
const esPublico = (u) => /venta=publico/.test(u || "") || (/^https:\/\/tickets\.realmadrid\.com\//.test(u || "") && !/verify-access/.test(u));
const $ = (id) => document.getElementById(id);
const estado = (t) => { $("estado").textContent = t; };
let aviso = null;

chrome.action.setBadgeText({ text: "" });
chrome.storage.local.get(["socios", "activo", "aviso"], (d) => {
  const socios = d.socios || {};
  CAMPOS.forEach((k) => { $(k).value = socios[k] || ""; });
  aviso = d.aviso || null;
  if (aviso) {
    $("enlace").value = aviso.enlace;
    $("partido").textContent = `${aviso.partido} · ${aviso.etiqueta}`;
  }
  if (d.activo && d.activo.hasta > Date.now()) estado("🤖 Automático activado. Mira la barra azul de la página.");
});

function leer() {
  const s = {};
  CAMPOS.forEach((k) => { s[k] = $(k).value.trim(); });
  return s;
}

$("guardar").onclick = () => {
  chrome.storage.local.set({ socios: leer() }, () => estado("✅ Socios guardados en este Chrome."));
};

$("activar").onclick = async () => {
  const s = leer();
  const enlace = ($("enlace").value.trim().match(PAGINA_PARTIDO) || [])[0];
  const publico = esPublico(enlace) || !!(aviso && aviso.enlace === enlace && aviso.tipo === "publico");
  if (!publico && (!s.socio1 || !s.clave1)) { estado("Pon al menos el socio 1 y su contraseña."); return; }
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  const url = enlace || (tab && PAGINA_PARTIDO.test(tab.url || "") ? tab.url : null);
  if (!url) {
    estado("Aún no ha llegado ningún aviso: pega el enlace del partido o ábrelo y vuelve a pulsar.");
    return;
  }
  // Activo durante 2 horas (cubre la cola). Lleva la cuenta de socios validados entre páginas.
  const datos = { socios: s, activo: { hasta: Date.now() + 2 * 3600 * 1000, validados: 0, t0: 0, publico } };
  if (aviso && aviso.enlace === url) datos.aviso = Object.assign({}, aviso, { usado: true });
  await chrome.storage.local.set(datos);
  let tabId = tab && tab.id;
  if (tab && (tab.url || "").split("#")[0] === url) chrome.tabs.reload(tab.id);
  else tabId = (await chrome.tabs.create({ url, active: true })).id;
  await chrome.storage.local.set({
    enCurso: { url, tipo: publico ? "publico" : "socios", tabId, hasta: datos.activo.hasta, listo: false },
  });
  window.close();
};

$("parar").onclick = () => {
  chrome.storage.local.remove("activo", () => estado("⏸ Automático parado: sigue tú."));
};
