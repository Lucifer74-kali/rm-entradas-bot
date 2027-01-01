// EntradasRM para Windows · vigilante de Telegram Web (ventana «Telegram» de la app).
// Mantiene abierto el chat del bot @RMLuciferBot y, cuando llega el aviso «¡YA A LA VENTA para Socios no
// abonados!» o «…para Público en general!», pasa el enlace del partido a la app. No lee otros chats.
(function () {
  if (window.__entradasRM) return;
  window.__entradasRM = true;
  const BOT = "@RMLuciferBot";
  const TITULO = /EntradasRM/i;
  const AVISO = /YA A LA VENTA para\s+(Socios no abonados|P[uú]blico en general)/i;
  // Socios no abonados: página del partido (?venta=socios). Público en general: enlace directo de compra.
  const ENLACE = /https:\/\/(?:www\.realmadrid\.com\/\S*?\/futbol\/partidos\/entradas\/[a-z0-9-]+(?:\?venta=[a-z]+)?|tickets\.realmadrid\.com\/[^\s<>"']+)/i;
  const VALIDO_MS = 3 * 3600 * 1000;
  let ultimoMid = null, ultimoEstado = "", fueraDesde = 0;

  function enviar(m) { try { window.chrome.webview.postMessage(m); } catch (e) { /* aún cargando */ } }
  function estado(s) { if (s !== ultimoEstado) { ultimoEstado = s; enviar("tg:" + s); } }

  function chatAbierto() {
    const t = document.querySelector(".chat-info .peer-title, .top .peer-title");
    return !!(t && TITULO.test(t.textContent || ""));
  }

  function abrirChatBot() {
    const item = Array.prototype.find.call(document.querySelectorAll("#column-left a.chatlist-chat"),
      (a) => TITULO.test((a.querySelector(".peer-title") || {}).textContent || ""));
    if (item) item.click(); else location.hash = BOT;
  }

  function leerAviso(b) {
    const ts = parseInt(b.getAttribute("data-timestamp") || "0", 10) * 1000;
    if (!ts || Date.now() - ts > VALIDO_MS) return null;
    const msg = b.querySelector(".message") || b;
    const crudo = msg.innerText || "";
    const texto = crudo.replace(/\s+/g, " ");
    const m = texto.match(AVISO);
    if (!m) return null;
    // En socios el aviso lleva dos enlaces: el directo (para tocarlo tú) y la página del partido, que es la de EntradasRM.
    const enlaces = Array.from(msg.querySelectorAll("a[href]"), (a) => a.href || "").concat(texto.split(" "))
      .map((h) => (h.match(ENLACE) || [])[0]).filter(Boolean);
    const enlace = (/socios/i.test(m[1]) && enlaces.find((h) => /venta=socios/.test(h))) || enlaces[0];
    if (!enlace) return null;
    const nom = crudo.match(/⚽\s*([^\n]+)/);
    const ab = texto.match(/Abre en\s+(\d+)\s+min/i);   // solo lo lleva el aviso de 1 hora antes
    const abre = ab ? ts + parseInt(ab[1], 10) * 60000 : 0;
    return { enlace, ts, abre, partido: nom ? nom[1].trim() : "", mid: b.getAttribute("data-peer-id") + ":" + b.getAttribute("data-mid"),
             tipo: /p[uú]blico/i.test(m[1]) ? "publico" : "socios" };
  }

  function revisar() {
    if (!document.querySelector("#column-left")) { estado("login"); return; }   // falta iniciar sesión (QR)
    if (!chatAbierto()) {
      estado("buscando");
      if (!fueraDesde) fueraDesde = Date.now();
      if (Date.now() - fueraDesde > 8000) { fueraDesde = Date.now(); abrirChatBot(); }
      return;
    }
    fueraDesde = 0;
    estado("ok");
    const bs = document.querySelectorAll(".bubble[data-mid][data-timestamp]");
    for (let i = bs.length - 1; i >= 0; i--) {
      const av = leerAviso(bs[i]);
      if (!av) continue;
      if (av.mid !== ultimoMid) { ultimoMid = av.mid; enviar("aviso:" + JSON.stringify(av)); }
      return;
    }
  }

  function arrancar() {
    new MutationObserver(() => { clearTimeout(revisar.t); revisar.t = setTimeout(revisar, 300); })
      .observe(document.documentElement, { childList: true, subtree: true });
    setInterval(revisar, 3000);
    revisar();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", arrancar); else arrancar();
})();
