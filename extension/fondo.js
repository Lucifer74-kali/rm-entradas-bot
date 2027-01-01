// EntradasRM · fondo de la extensión: marca el icono cuando hay un enlace nuevo y abre el partido.
// Guarda en «enCurso» la pestaña de la venta, para que el segundo aviso (el de «ya abierta») no abra otra
// ni recargue la página mientras esperas en la cola o eliges asientos.
const ENLACE_OK = /^https:\/\/(www|tickets)\.realmadrid\.com\//;

async function abrirVenta(av, sola) {
  const ahora = Date.now();
  const { enCurso, activo } = await chrome.storage.local.get(["enCurso", "activo"]);
  const aviso = Object.assign({}, av, { usado: true });
  let tab = null;
  if (enCurso && enCurso.hasta > ahora) { try { tab = await chrome.tabs.get(enCurso.tabId); } catch (e) { /* cerrada */ } }
  if (sola && tab) {
    if (enCurso.url !== av.enlace || enCurso.tipo !== av.tipo) {   // ocupada con otro partido: solo avisa
      await chrome.storage.local.set({ aviso });
      return "ocupada";
    }
    await chrome.storage.local.set({ aviso });
    if (!enCurso.listo) {
      if (activo) await chrome.storage.local.set({ activo: Object.assign({}, activo, { abre: av.abre || 0 }) });
      await chrome.tabs.update(tab.id, { active: true });
      await chrome.windows.update(tab.windowId, { focused: true });
    }
    return "ya";
  }
  const hasta = Math.max(ahora, av.abre || 0) + 3 * 3600 * 1000;
  await chrome.storage.local.set({
    aviso, activo: { hasta, validados: 0, t0: 0, publico: av.tipo === "publico", abre: av.abre || 0 },
  });
  chrome.action.setBadgeText({ text: "" });
  const nueva = await chrome.tabs.create({ url: av.enlace, active: true });
  await chrome.storage.local.set({ enCurso: { url: av.enlace, tipo: av.tipo, tabId: nueva.id, hasta, listo: false } });
  return "abierta";
}

chrome.runtime.onMessage.addListener((m, _quien, responder) => {
  if (m && m.tipo === "aviso") {
    chrome.action.setBadgeBackgroundColor({ color: "#1E8E3E" });
    chrome.action.setBadgeText({ text: "1" });
  }
  if (m && m.tipo === "abrir" && m.av && ENLACE_OK.test(m.av.enlace || "")) {
    abrirVenta(m.av, !!m.sola).then(responder, () => responder("error"));
    return true;   // la respuesta llega después
  }
});
