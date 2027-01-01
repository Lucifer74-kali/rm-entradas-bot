// Automatización de la preventa dentro de la app. La app llama a esta función cada 0,3 s con
// cfg = {socios: [[número, contraseña], ...], validados: n, t0: 0|1, publico: true|false}.
// Nunca pulsa nada de pago: se para en la página de zonas y asientos.
(function (cfg) {
  var S = window.__rm || (window.__rm = {antes: -1, clickAt: 0, preventaAt: 0, masAt: 0, contAt: 0, cerrarAt: 0,
                                         btnTxt: '', panelAntes: false, formAt: 0, fillAt: 0});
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
    // Busca los campos visibles del formulario del botón: primero en su formulario o ventana
    // (la del socio 2 suele ser una ventana emergente) y si no, subiendo desde el botón.
    function buscar(c) {
      var ins = Array.prototype.filter.call(c.querySelectorAll('input'), function (e) {
        return vis(e) && !e.disabled && !e.readOnly;
      });
      var pw = ins.filter(function (e) { return e.type === 'password'; })[0];
      var us = ins.filter(function (e) { return /^(text|tel|number|email|)$/.test(e.type); })[0];
      return us ? [us, pw] : null;
    }
    var caja = boton.closest('form,dialog,[role=dialog],[aria-modal=true]');
    var r = caja && buscar(caja);
    if (r) return r;
    var c = boton;
    for (var i = 0; i < 8 && c; i++, c = c.parentElement) if ((r = buscar(c))) return r;
    return [null, null];
  }
  var host = location.hostname, now = Date.now();
  if (/queue-it/.test(host)) return 'cola';
  if (host.indexOf('signin.') === 0) return 'login';
  if (host === 'www.realmadrid.com') {
    // Que la página termine de pintarse antes de decidir que no hay botón (si no, se recargaba sin parar).
    var cuerpoW = (document.body && document.body.innerText) || '';
    if (document.readyState !== 'complete' || cuerpoW.length < 300) return 'cargando';
    // El club cambia el nombre del botón según la venta: «Preventa Socios» o «Comprar entradas»
    // (este abre tickets.realmadrid.com/…/select/<id>, donde se validan los socios). Nunca el de VIP.
    var b = botones(/preventa\s+socios|comprar\s+entradas|venta\s+(general|p[uú]blico)/i)
      .filter(function (e) { return !/vip/i.test(txt(e)); })[0];
    if (b) {
      if (now - S.preventaAt > 5000) { S.preventaAt = now; b.click(); return 'preventa'; }
      return 'abriendo';
    }
    if (botones(/^(iniciar sesi[oó]n|inicia sesi[oó]n)$/i)[0]) return 'nosesion';
    // Las fechas y el botón de compra llegan del servidor 3-4 s después de cargar la página: antes de
    // dar por hecho que no hay botón (y recargar) se esperan 7 s desde que se abrió esta carga.
    if (!S.wwwAt) S.wwwAt = now;
    if (now - S.wwwAt < 7000) return 'cargando';
    return 'sinboton';
  }
  if (host !== 'tickets.realmadrid.com') return 'otro';

  // Verificación de seguridad de la web (Cloudflare), también en castellano: no se toca, la haces tú.
  var cuerpoT = (document.body && document.body.innerText) || '';
  if (/just a moment|un momento/i.test(document.title) ||
      /verificaci[oó]n de seguridad|verify you are human|verifica que eres/i.test(cuerpoT.slice(0, 800))) return 'verificacion';
  if (/access blocked|acceso bloqueado/i.test(document.title)) return 'bloqueado';

  // Con el mapa del estadio a la vista nunca se recarga, diga lo que diga el texto («aún no has elegido…»).
  var mapa = !!document.querySelector('[role=application]');

  // Venta a público en general: el aviso trae el enlace directo de compra del partido
  // (tickets.realmadrid.com/…/select/<id>). No hay socios que validar: en cuanto se ve la página
  // de compra, se avisa para que elijas tú zona y asientos.
  if (cfg.publico) {
    var cuerpo = (document.body && document.body.innerText) || '';
    if (/just a moment|un momento/i.test(document.title)) return 'verificacion';
    if (/access blocked|acceso bloqueado/i.test(document.title)) return 'bloqueado';
    var seguir = botones(/continuar compra|seguir comprando/i)[0];
    if (seguir) {
      if (now - S.contAt > 4000) { S.contAt = now; seguir.click(); }
      return 'continuar';
    }
    if (document.readyState !== 'complete') return 'cargando';
    // Mientras dura la venta anterior (Madridistas), el enlace lleva a …/select/<id>/presale, con un formulario
    // de usuario y contraseña: aún no es la venta a público. Se vuelve a probar el enlace (la app decide cada cuánto).
    if (/\/select\/\d+\/presale/.test(location.pathname)) {
      S.zonasAt = 0;
      if (!S.presaleAt) S.presaleAt = now;
      if (now - S.presaleAt < 5000) return 'cargando';
      history.replaceState(null, '', location.pathname.replace(/\/presale.*$/, ''));
      S.reintentar = true;
    }
    if (S.reintentar) return 'sinventa';
    if (!mapa && cuerpo.length < 1500 && /no (est[aá]n?|se encuentra) disponible|a[uú]n no|todav[ií]a no|pr[oó]ximamente|no est[aá] a la venta|fuera de (plazo|fecha)|evento no (encontrado|disponible)/i.test(cuerpo))
      return 'sinventa';  // aún no ha abierto: la app recarga cada 7 s
    // La página puede pintarse un instante antes de saltar a /presale: solo se da por buena si aguanta 1,5 s.
    if (/\/select\//.test(location.pathname) && cuerpo.length > 200 && !/^\s*preventa/i.test(document.title)) {
      if (!S.zonasAt) S.zonasAt = now;
      if (now - S.zonasAt > 1500) { RM.listo(); return 'zonas'; }
      return 'mirando';
    }
    S.zonasAt = 0;
    return 'mirando';
  }

  var m = (document.body.innerText || '').match(/\b([1-4])\s*\/\s*4\b/);
  var val = Math.max(cfg.validados, m ? parseInt(m[1], 10) : 0);
  var objetivo = Math.max(cfg.socios.length, 1);
  var enviar = botones(/^(acceder|a[ñn]adir)$/i)[0];
  var enviarTxt = enviar ? txt(enviar).toLowerCase() : '';
  var mas = botones(/a[ñn]adir m[aá]s socios/i)[0];
  var cont = botones(/continuar compra|seguir comprando/i)[0];
  if (enviar || mas || cont) S.zonasAt = 0;

  // ¿La web ha aceptado al socio que se acaba de enviar? Sí si el formulario desaparece, si cambia
  // (de «Acceder» a «Añadir») o si aparece el panel de «Añadir más socios» / «Continuar compra».
  if (S.antes >= 0 && (!enviar || enviarTxt !== S.btnTxt || (!S.panelAntes && (mas || cont)))) {
    val = Math.max(val, S.antes + 1); S.antes = -1; S.formAt = 0;
  }
  if (enviar && /a[ñn]adir/.test(enviarTxt) && val === 0) val = 1;  // «Añadir» solo sale con un socio ya validado
  if ((cont || mas) && !enviar && val === 0) val = 1;  // panel «Se ha validado correctamente»
  if (val !== cfg.validados) RM.validados(val);

  // Ya están validados todos los socios guardados en la app: NO se pide ninguno más.
  // Si la web abre el formulario de otro socio, no se envía (daría error): se cierra y se pulsa
  // «Continuar compra» para pasar directamente a la elección de zonas y asientos.
  if (val >= objetivo) {
    if (!cont) {
      var oculto = Array.prototype.filter.call(document.querySelectorAll('button,a,[role=button]'), function (e) {
        return /continuar compra|seguir comprando/i.test(txt(e));
      })[0];
      if (oculto && enviar) {
        var cerrar = botones(/^(cerrar|cancelar|volver|close|×|✕|x)$/i)[0]
          || document.querySelector('[aria-label*="errar" i],[aria-label*="close" i],[aria-label*="ancelar" i]');
        if (cerrar && vis(cerrar) && now - S.cerrarAt > 2000) { S.cerrarAt = now; cerrar.click(); return 'sinmas'; }
      }
      if (oculto) { oculto.scrollIntoView({block: 'center'}); cont = oculto; }
    }
    if (cont) {
      if (now - S.contAt > 4000) { S.contAt = now; S.antes = -1; cont.click(); RM.listo(); }
      return 'continuar';
    }
    if (enviar) return 'sinmas';  // no se envía un socio que no existe
  }
  if (enviar) {
    if (!cfg.t0) RM.inicio();
    if (S.antes >= 0 && now - S.clickAt < 8000) return 'validando';
    if (S.antes >= 0) RM.aviso('La web no ha aceptado al socio ' + (S.antes + 1) + ': revisa número y contraseña');
    S.antes = -1;
    if (val < cfg.socios.length) {
      // Se rellena en cada pasada hasta que los campos tengan de verdad el número y la contraseña
      // de este socio (la ventana del socio 2 tarda un poco en abrirse y la web puede borrarlos).
      var so = cfg.socios[val], f = campos(enviar);
      if (!S.formAt) S.formAt = now;
      if (!f[0]) return 'socio' + (val + 1);                          // aún no se ven los campos
      if (so[1] && !f[1] && now - S.formAt < 2000) return 'socio' + (val + 1);  // falta el de la contraseña
      var bien = f[0].value === so[0] && (!f[1] || !so[1] || f[1].value === so[1]);
      if (!bien) {
        if (f[0].value !== so[0]) poner(f[0], so[0]);
        if (f[1] && so[1] && f[1].value !== so[1]) poner(f[1], so[1]);
        S.fillAt = now;
        return 'socio' + (val + 1);  // se pulsa en la siguiente pasada, cuando la web ya lo ha recogido
      }
      if (now - S.fillAt < 150) return 'socio' + (val + 1);
    }
    if (!enviar.disabled && enviar.getAttribute('aria-disabled') !== 'true') {
      S.antes = val; S.clickAt = now; S.btnTxt = enviarTxt; S.panelAntes = !!(mas || cont);
      enviar.click();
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
  // Ya en la página de zonas y asientos sin que la web pida validar socios (p. ej. cuando la venta
  // ya está abierta para todos): se espera 3 s por si sale el formulario y, si no sale, se avisa.
  if (!mapa && document.readyState === 'complete' && cuerpoT.length < 1500 && /no (est[aá]n?|se encuentra) disponible|a[uú]n no|todav[ií]a no|pr[oó]ximamente|no est[aá] a la venta|fuera de (plazo|fecha)|evento no (encontrado|disponible)/i.test(cuerpoT))
    return 'sinventa';  // aún no ha abierto: se recarga, no se da por buena
  if (/\/select\//.test(location.pathname) && document.readyState === 'complete' && cuerpoT.length > 200) {
    if (!S.zonasAt) S.zonasAt = now;
    if (now - S.zonasAt > 3000) { RM.listo(); return 'zonas'; }
    return 'mirando';
  }
  S.zonasAt = 0;
  return 'mirando';
})
