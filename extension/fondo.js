// EntradasRM · fondo de la extensión: marca el icono cuando hay un enlace nuevo y abre el partido.
chrome.runtime.onMessage.addListener((m) => {
  if (m && m.tipo === "aviso") {
    chrome.action.setBadgeBackgroundColor({ color: "#1E8E3E" });
    chrome.action.setBadgeText({ text: "1" });
  }
  if (m && m.tipo === "abrir" && /^https:\/\/(www|tickets)\.realmadrid\.com\//.test(m.url || "")) {
    chrome.action.setBadgeText({ text: "" });
    chrome.tabs.create({ url: m.url, active: true });
  }
});
