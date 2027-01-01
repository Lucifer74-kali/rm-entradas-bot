// EntradasRM (extensión de Chrome) · parte de Telegram Web.
// Vigila el chat del bot en web.telegram.org. Cuando llega un aviso «¡YA A LA VENTA para Socios no
// abonados!» o «¡YA A LA VENTA para Público en general!», copia el enlace del partido en EntradasRM
// y ENTRA SOLA (como si pulsaras «ENTRAR EN LA PREVENTA»): abre el partido en una pestaña nueva y la
// extensión sigue sola (cola, socios, «Continuar compra») hasta zonas y asientos. El panel encima de
// Telegram queda con el botón por si quieres volver a entrar.
(function () {
  const AVISO = /YA A LA VENTA para\s+(Socios no abonados|P[uú]blico en general)/i;
  // Socios no abonados: página del partido (?venta=socios). Público en general: enlace directo de compra.
  const ENLACE = /https:\/\/(?:www\.realmadrid\.com\/\S*?\/futbol\/partidos\/entradas\/[a-z0-9-]+(?:\?venta=[a-z]+)?|tickets\.realmadrid\.com\/[^\s<>"']+)/i;
  const VALIDO_MS = 3 * 3600 * 1000;  // avisos de las últimas 3 horas (llegan 1 hora antes de la venta)

  let ultimoMid = null, panel = null;

  function leerAviso(bubble) {
    const ts = parseInt(bubble.getAttribute("data-timestamp") || "0", 10) * 1000;
    if (!ts || Date.now() - ts > VALIDO_MS) return null;
    const msg = bubble.querySelector(".message") || bubble;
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
    const partido = nom ? nom[1].trim() : enlace.includes("/entradas/")
      ? enlace.split("/entradas/")[1].replace(/\?.*$/, "").replace(/(-\d+)+$/, "").split("-")
          .map((p) => p.charAt(0).toUpperCase() + p.slice(1)).join(" ")
      : "Partido";
    const publico = /p[uú]blico/i.test(m[1]);
    const ab = texto.match(/Abre en\s+(\d+)\s+min/i);   // solo lo lleva el aviso de 1 hora antes
    const abre = ab ? ts + parseInt(ab[1], 10) * 60000 : 0;
    return {
      enlace, partido, ts, abre,
      mid: bubble.getAttribute("data-peer-id") + ":" + bubble.getAttribute("data-mid"),
      tipo: publico ? "publico" : "socios",
      etiqueta: publico ? "Público en general" : "Socios no abonados",
    };
  }

  function buscar() {
    const bubbles = document.querySelectorAll(".bubble[data-mid][data-timestamp]");
    for (let i = bubbles.length - 1; i >= 0; i--) {   // del más nuevo al más antiguo
      const av = leerAviso(bubbles[i]);
      if (!av) continue;
      if (av.mid === ultimoMid) return;
      ultimoMid = av.mid;
      chrome.storage.local.get("aviso", ({ aviso }) => {
        if (aviso && aviso.mid === av.mid && aviso.usado) return;   // ya lo usaste
        if (aviso && aviso.ts > av.ts) return;                     // hay uno más nuevo guardado
        chrome.storage.local.set({ aviso: av });
        try { chrome.runtime.sendMessage({ tipo: "aviso" }); } catch (e) { /* extensión recargada */ }
        mostrar(av);
        entrar(av, true);   // entra sola, sin pulsar el botón
      });
      return;
    }
  }

  // ----- Panel encima de Telegram con el botón
  function mostrar(av) {
    if (panel) panel.remove();
    panel = document.createElement("div");
    panel.style.cssText = "position:fixed;right:18px;bottom:18px;z-index:2147483647;width:330px;" +
      "background:#0B1F4D;color:#fff;border-radius:12px;padding:14px 16px;box-shadow:0 6px 20px rgba(0,0,0,.35);" +
      "font:14px 'Segoe UI',system-ui,sans-serif";
    panel.innerHTML =
      '<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px">' +
      '<b style="font-size:15px">🎟️ EntradasRM</b>' +
      '<span data-x style="cursor:pointer;font-size:18px;line-height:1;opacity:.8">✕</span></div>' +
      '<div style="margin-bottom:2px">Enlace copiado en EntradasRM:</div>' +
      '<div data-p style="font-weight:600"></div>' +
      '<div data-e style="opacity:.85;margin-bottom:10px"></div>' +
      '<button data-b style="width:100%;padding:11px;border:0;border-radius:8px;background:#00529F;color:#fff;' +
      'font:700 16px \'Segoe UI\',system-ui,sans-serif;cursor:pointer">ENTRAR EN LA PREVENTA</button>' +
      '<div data-s style="margin-top:8px;opacity:.9;font-size:13px"></div>';
    panel.querySelector("[data-p]").textContent = av.partido;
    panel.querySelector("[data-e]").textContent = "Venta para " + av.etiqueta;
    panel.querySelector("[data-x]").onclick = () => { panel.remove(); panel = null; };
    panel.querySelector("[data-b]").onclick = () => entrar(av, false);
    document.documentElement.appendChild(panel);
  }

  // sola = true: ha entrado por el aviso. El fondo mira si ya hay una pestaña en esa venta para no abrir otra.
  function entrar(av, sola) {
    const estado = panel && panel.querySelector("[data-s]");
    chrome.storage.local.get("socios", ({ socios = {} }) => {
      if (av.tipo === "socios" && (!socios.socio1 || !socios.clave1)) {  // en público en general no hace falta
        if (estado) estado.textContent = "Guarda antes tus socios en la extensión (icono EntradasRM).";
        return;
      }
      try {
        chrome.runtime.sendMessage({ tipo: "abrir", av, sola }, (r) => {
          if (chrome.runtime.lastError || !estado) return;
          if (r === "ocupada") { estado.textContent = "Estás con otro partido: pulsa el botón si quieres cambiar a este."; return; }
          estado.textContent = r === "ya" ? "✅ Ya estaba dentro de esta venta." : "✅ Abierto en una pestaña nueva. Sigue allí la barra azul.";
          setTimeout(() => { if (panel) { panel.remove(); panel = null; } }, 4000);
        });
      } catch (e) { window.open(av.enlace, "_blank"); }   // extensión recargada
    });
  }

  new MutationObserver(() => { clearTimeout(buscar.t); buscar.t = setTimeout(buscar, 400); })
    .observe(document.documentElement, { childList: true, subtree: true });
  setInterval(buscar, 5000);
  buscar();
})();
