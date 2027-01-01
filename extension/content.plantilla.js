// EntradasRM (extensión de Chrome). Se ejecuta en las páginas de realmadrid.com, de
// tickets.realmadrid.com y de la cola. Solo actúa cuando lo activas desde la extensión
// («ENTRAR EN LA PREVENTA»). La lógica de la página es la MISMA que la de la app del móvil:
// android/app/src/main/assets/auto.js, que se copia aquí al construir la extensión.
// Nunca pulsa nada de pago y no toca la verificación de seguridad de la web.
(function () {
  const TICK_MS = 300, RECARGA_MS = 4000;
  // Con más de 3 min por delante se recarga 1 vez por minuto, para que la web no bloquee la conexión.
  const CERCA_MS = 180000, RECARGA_LEJOS_MS = 60000;
  const cargadaEn = Date.now();
  let activo = null, socios = {}, listo = false, ocupado = false;

  // ----- Barra de estado arriba de la página
  let barra = null;
  function poner(texto, ok) {
    if (!barra) {
      barra = document.createElement("div");
      barra.style.cssText = "position:fixed;top:0;left:0;right:0;z-index:2147483647;padding:9px 14px;" +
        "font:600 15px 'Segoe UI',system-ui,sans-serif;color:#fff;box-shadow:0 2px 6px rgba(0,0,0,.3);pointer-events:none";
      document.documentElement.appendChild(barra);
    }
    barra.style.background = ok ? "#1E8E3E" : "#0B1F4D";
    barra.textContent = "EntradasRM · " + texto;
  }
  function quitarBarra() { if (barra) { barra.remove(); barra = null; } }

  function pitar() {
    try {
      const ctx = new AudioContext();
      [0, 0.35, 0.7].forEach((t) => {
        const o = ctx.createOscillator(), g = ctx.createGain();
        o.frequency.value = 1200; o.connect(g); g.connect(ctx.destination);
        g.gain.value = 0.2; o.start(ctx.currentTime + t); o.stop(ctx.currentTime + t + 0.25);
      });
    } catch (e) { /* sin sonido */ }
  }

  function guardarActivo() { if (activo) chrome.storage.local.set({ activo }); }

  /** Desde aquí la llevas tú (asientos a la vista o «Parar»): un aviso nuevo no toca esta pestaña en 30 min. */
  function tuya() {
    chrome.storage.local.get("enCurso", ({ enCurso }) => {
      if (enCurso) chrome.storage.local.set({ enCurso: Object.assign(enCurso, { listo: true, hasta: Date.now() + 30 * 60000 }) });
    });
  }

  // ----- Puente que usa auto.js (en Android es la interfaz «RM»)
  const RM = {
    inicio() { if (activo && !activo.t0) { activo.t0 = Date.now(); guardarActivo(); } },
    validados(n) { if (activo && n > activo.validados) { activo.validados = n; guardarActivo(); } },
    aviso(s) { poner("⚠️ " + s, false); },
    listo() {
      if (listo) return;
      listo = true;
      const seg = activo && activo.t0 ? ` en ${((Date.now() - activo.t0) / 1000).toFixed(1)} s` : "";
      const pub = activo && activo.publico;
      chrome.storage.local.remove("activo");
      activo = null;
      tuya();
      poner((pub ? "✅ Ya estás en la venta" : "✅ Socios validados" + seg) + ". ELIGE TÚ ZONA Y ASIENTOS", true);
      pitar();
      setTimeout(quitarBarra, 20000);
    },
  };

  const AUTO = /*AUTO_JS*/;

  function cfg() {
    const lista = [];
    if (socios.socio1) lista.push([socios.socio1, socios.clave1 || ""]);
    if (socios.socio2) lista.push([socios.socio2, socios.clave2 || ""]);
    return { socios: lista, validados: activo.validados || 0, t0: activo.t0 ? 1 : 0, publico: !!activo.publico };
  }

  const TEXTOS = {
    sinboton: "⏳ Esperando a que abra la venta…",
    nosesion: "🔑 No hay sesión: inicia sesión en realmadrid.com y sigo yo",
    login: "🔑 Inicia sesión con tu cuenta de socio",
    preventa: "👆 Pulsado «Preventa Socios»…", abriendo: "👆 Pulsado «Preventa Socios»…",
    cola: "🚶 En la cola. Cuando sea tu turno valido a los socios.",
    verificacion: "🛡️ Esperando la verificación de la web: si sale la casilla, márcala tú",
    sinmas: "✅ Todos los socios validados: paso a zonas y asientos…",
    sinventa: "⏳ Esperando a que abra la venta…",
    bloqueado: "🛡️ La web ha bloqueado la conexión: espera un poco y recarga",
  };

  function tick() {
    if (!activo || listo || ocupado) return;
    if (activo.hasta < Date.now()) { chrome.storage.local.remove("activo"); activo = null; quitarBarra(); return; }
    ocupado = true;
    try {
      const r = AUTO(cfg());
      const espera = r === "sinboton" || r === "sinventa", falta = (activo.abre || 0) - Date.now();
      if (espera && falta > 0) poner("⏳ La venta abre a las " + new Date(activo.abre + 30000)
        .toLocaleTimeString("es-ES", { hour: "2-digit", minute: "2-digit" }) + ". Entro sola en cuanto abra: no cierres esta pestaña", false);
      else if (TEXTOS[r]) poner(TEXTOS[r], false);
      else if (/^(validando|socio\d|mas)$/.test(r)) poner(`🔐 Validando socios (${activo.validados || 0}/${Math.max(cfg().socios.length, 1)})…`, false);
      if (espera && Date.now() - cargadaEn > (falta > CERCA_MS ? RECARGA_LEJOS_MS : RECARGA_MS)) location.reload();
    } catch (e) { /* la página cambia mientras miramos */ }
    ocupado = false;
  }

  chrome.storage.local.get(["activo", "socios"], (d) => {
    socios = d.socios || {};
    activo = d.activo && d.activo.hasta > Date.now() ? d.activo : null;
    if (activo) poner("🤖 Automático activado…", false);
  });
  chrome.storage.onChanged.addListener((ch) => {
    if (ch.socios) socios = ch.socios.newValue || {};
    if (ch.activo) {
      const nuevo = ch.activo.newValue;
      if (!nuevo && activo && !listo) { poner("⏸ Automático parado: sigue tú", false); tuya(); }
      if (nuevo) { activo = Object.assign(activo || {}, nuevo); listo = false; } else activo = null;
    }
  });
  setInterval(tick, TICK_MS);
})();
