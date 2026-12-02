// Automatización de la preventa dentro de la app. La app llama a esta función cada 0,3 s con
// cfg = {socios: [[número, contraseña], ...], validados: n, t0: 0|1}.
// Nunca pulsa nada de pago: se para en la página de zonas y asientos.
(function (cfg) {
  var S = window.__rm || (window.__rm = {rellenado: -1, antes: -1, clickAt: 0, preventaAt: 0, masAt: 0, contAt: 0});
  var PROHIBIDO = /pagar|pago|comprar ahora|finalizar|confirmar (y pagar|compra|pedido)/i;
  function vis(el) {
    if (!el) return false;
    var r = el.getBoundingClientRect(), st = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && st.visibility !== 'hidden' && st.display !== 'none';
  }
  function txt(el) { return (el.innerText || el.value || el.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim(); }
  function botones(re) {
    var out = [], els = document.querySelectorAll('button,a,[role=button],input[type=submit],input[type=button]');
    for (var i = 0; i < els.length; i++) if (vis(els[i]) && re.test(txt(els[i])) && !PROHIBIDO.test(txt(els[i]))) out.push(els[i]);
    return out;
  }
  function poner(el, v) {
    var d = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value');
    el.focus(); d.set.call(el, v);
    ['input', 'change', 'blur'].forEach(function (t) { el.dispatchEvent(new Event(t, {bubbles: true})); });
  }
  function campos(boton) {
    // Sube desde el botón hasta encontrar el bloque que tiene los campos visibles del formulario.
    var c = boton;
    for (var i = 0; i < 8 && c; i++, c = c.parentElement) {
      var ins = Array.prototype.filter.call(c.querySelectorAll('input'), vis);
      var pw = ins.filter(function (e) { return e.type === 'password'; })[0];
      var us = ins.filter(function (e) { return /^(text|tel|number|email|)$/.test(e.type); })[0];
      if (us) return [us, pw];
    }
    return [null, null];
  }
  var host = location.hostname, now = Date.now();
  if (/queue-it/.test(host)) return 'cola';
  if (host.indexOf('signin.') === 0) return 'login';
  if (host === 'www.realmadrid.com') {
    var b = botones(/preventa\s+socios/i)[0];
    if (b) {
      if (now - S.preventaAt > 5000) { S.preventaAt = now; b.click(); return 'preventa'; }
      return 'abriendo';
    }
    if (botones(/^(iniciar sesi[oó]n|inicia sesi[oó]n)$/i)[0]) return 'nosesion';
    return 'sinboton';
  }
  if (host !== 'tickets.realmadrid.com') return 'otro';

  var m = (document.body.innerText || '').match(/\b([1-4])\s*\/\s*4\b/);
  var val = Math.max(cfg.validados, m ? parseInt(m[1], 10) : 0);
  var objetivo = Math.max(cfg.socios.length, 1);
  var enviar = botones(/^(acceder|a[ñn]adir)$/i)[0];
  var mas = botones(/a[ñn]adir m[aá]s socios/i)[0];
  var cont = botones(/continuar compra|seguir comprando/i)[0];

  if (!enviar && S.antes >= 0) { val = Math.max(val, S.antes + 1); S.antes = -1; S.rellenado = -1; }
  if ((cont || mas) && !enviar && val === 0) val = 1;  // panel «Se ha validado correctamente»
  if (val !== cfg.validados) RM.validados(val);

  if (enviar) {
    if (!cfg.t0) RM.inicio();
    if (S.antes >= 0 && now - S.clickAt < 8000) return 'validando';
    if (S.antes >= 0) RM.aviso('La web no ha aceptado al socio ' + (S.antes + 1) + ': revisa número y contraseña');
    S.antes = -1;
    if (val < cfg.socios.length && S.rellenado !== val) {
      var f = campos(enviar);
      if (f[0]) poner(f[0], cfg.socios[val][0]);
      if (f[1] && cfg.socios[val][1]) poner(f[1], cfg.socios[val][1]);
      S.rellenado = val;
    }
    if (!enviar.disabled && enviar.getAttribute('aria-disabled') !== 'true') {
      S.antes = val; S.clickAt = now; enviar.click();
      return 'socio' + (val + 1);
    }
    return 'verificacion';  // botón desactivado: esperando la verificación de Cloudflare
  }
  if (mas && val < objetivo) {
    if (now - S.masAt > 3000) { S.masAt = now; mas.click(); }
    return 'mas';
  }
  if (cont) {
    if (now - S.contAt > 4000) { S.contAt = now; cont.click(); RM.listo(); }
    return 'continuar';
  }
  return 'mirando';
})
