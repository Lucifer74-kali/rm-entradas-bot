// Ventana de la extensión: guardar socios y activar/parar el automático.
const CAMPOS = ["socio1", "clave1", "socio2", "clave2"];
const PAGINA_PARTIDO = /^https:\/\/www\.realmadrid\.com\/.*\/futbol\/partidos\/entradas\/[a-z0-9-]+/i;
const $ = (id) => document.getElementById(id);
const estado = (t) => { $("estado").textContent = t; };

chrome.storage.local.get(["socios", "activo"], ({ socios = {}, activo }) => {
  CAMPOS.forEach((k) => { $(k).value = socios[k] || ""; });
  if (activo && activo.hasta > Date.now()) estado("🤖 Automático activado. Mira la barra azul de la página.");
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
  if (!s.socio1 || !s.clave1) { estado("Pon al menos el socio 1 y su contraseña."); return; }
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab || !PAGINA_PARTIDO.test(tab.url || "")) {
    estado("Abre primero la página de entradas del partido (enlace «🎟️ Comprar» del aviso) y vuelve a pulsar.");
    return;
  }
  // Activo durante 2 horas (cubre la cola). Lleva la cuenta de socios validados entre páginas.
  await chrome.storage.local.set({ socios: s, activo: { hasta: Date.now() + 2 * 3600 * 1000, validados: 0, t0: 0 } });
  chrome.tabs.reload(tab.id);
  window.close();
};

$("parar").onclick = () => {
  chrome.storage.local.remove("activo", () => estado("⏸ Automático parado: sigue tú."));
};
