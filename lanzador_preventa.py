#!/usr/bin/env python3
"""
Lanzador de la PREVENTA SOCIOS del Real Madrid. Se ejecuta en TU PC (no en GitHub).

Qué hace:
  1. Vigila las fechas de venta para socios (las mismas que vigila el bot de Telegram).
  2. X minutos antes de que abra (por defecto 10), abre Chrome con tu sesión de socio ya
     iniciada en la página del partido. Si la sesión ha caducado, inicia sesión por ti
     (con el usuario y la contraseña de tu fichero .env) o te deja la ventana para hacerlo tú.
  3. Justo a la hora de apertura abre el enlace DIRECTO de la preventa
     (la cola de Queue-it que lleva a …/realmadrid_liga_socios/select/<evento>) y entra en
     la cola. Si no conoce el número del evento, pulsa «Preventa Socios» en la página del partido.
  4. Cuando es tu turno pulsa «Acceder» (usuario y contraseña de socio) y «Continuar compra».
  5. Te deja la ventana delante en la página de asientos. Elegir asientos y pagar lo haces tú.

Uso:
  python lanzador_preventa.py --login               # 1ª vez: inicia sesión y queda guardada
  python lanzador_preventa.py                       # vigila y lo abre solo (déjalo abierto)
  python lanzador_preventa.py --partido osasuna     # vigila solo ese partido
  python lanzador_preventa.py --ahora osasuna       # abre la preventa de ese partido ya
  python lanzador_preventa.py --lista               # muestra las próximas ventas para socios

Configuración (fichero .env junto a este script; NO lo subas a GitHub):
  RM_EMAIL / RM_PASSWORD   opcional: para iniciar sesión solo si la sesión guardada caduca
  RM_SOCIO_1 / RM_SOCIO_PASSWORD_1 … RM_SOCIO_4 / RM_SOCIO_PASSWORD_4
                           opcional: socios que se validan en la preventa («Acceder»; del 2º en
                           adelante con «Añadir más Socios / Madridistas»). Máximo 4 por compra.
  MINUTOS_ANTES            minutos de antelación con los que abre el navegador (10)
  COLECTIVOS               clubMembersCollective (socios no abonados, por defecto),
                           varios separados por comas, o "todos"
  RM_PERFIL                carpeta del perfil de Chrome del lanzador (./perfil-chrome)
  TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID   opcional: te avisa por Telegram de lo que hace
"""

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent


def load_env(path):
    """Lee KEY=VALOR de un fichero .env sin dependencias extra."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_env(SCRIPT_DIR / ".env")

import rm_entradas_bot as bot  # noqa: E402  (reutiliza el scraping del bot)

try:
    from playwright.sync_api import TimeoutError as PWTimeout
    from playwright.sync_api import sync_playwright
except ImportError:
    sys.exit("Falta Playwright. Instala con:\n  pip install -r requirements-lanzador.txt\n"
             "  python -m playwright install chromium")

PROFILE_DIR = Path(os.environ.get("RM_PERFIL", SCRIPT_DIR / "perfil-chrome"))
STATE_FILE = SCRIPT_DIR / "lanzador_state.json"
MINUTOS_ANTES = int(os.environ.get("MINUTOS_ANTES", "10"))
COLECTIVOS = os.environ.get("COLECTIVOS", "clubMembersCollective").strip()
EMAIL = os.environ.get("RM_EMAIL", "").strip()
PASSWORD = os.environ.get("RM_PASSWORD", "")
MINUTOS_TRAS_APERTURA = 15  # cuánto sigue intentando pulsar el botón tras la hora de apertura

HOME_URL = bot.BASE + "/es-ES"
PREVENTA_RE = re.compile(r"preventa\s+socios", re.I)
LOGIN_LINK_RE = re.compile(r"^\s*(iniciar sesi[oó]n|inicia sesi[oó]n|acceder|accede|entrar)\s*$", re.I)
SUBMIT_RE = re.compile(r"iniciar sesi[oó]n|inicia sesi[oó]n|entrar|acceder|continuar|siguiente|sign in|log in", re.I)
LOGIN_HOSTS = ("signin.realmadrid.com",)
EMAIL_SEL = ("input[type=email], input[autocomplete=username], input[name*=mail i], "
             "input[id*=mail i], input[id=signInName]")
PASS_SEL = "input[type=password]"

log = bot.log


# --------------------------------------------------------------------------- utilidades

def notificar(texto):
    if os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID"):
        bot.send("🖥️ <b>Lanzador PC</b>\n" + texto)


def load_state():
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {"abiertas": []}


def save_state(state):
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")


def colectivo_ok(key):
    return COLECTIVOS.lower() == "todos" or key in [c.strip() for c in COLECTIVOS.split(",")]


def ventas_socios(filtro=None):
    """[(apertura, partido, venta)] de las ventas para socios que aún no han terminado."""
    now = datetime.now(timezone.utc)
    out = []
    for m in bot.get_matches():
        if filtro and filtro.lower() not in (m["slug"] + " " + m["name"]).lower():
            continue
        for s in bot.socio_sales(m):
            if colectivo_ok(s["key"]) and (s["end"] is None or s["end"] > now):
                out.append((s["start"], m, s))
    out.sort(key=lambda x: x[0])
    return out


# --------------------------------------------------------------------------- navegador

def abrir_navegador(p):
    """Chrome con un perfil propio del lanzador: la sesión de socio queda guardada entre usos."""
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    opts = dict(user_data_dir=str(PROFILE_DIR), headless=False, no_viewport=True,
                locale="es-ES", args=["--start-maximized"])
    try:
        return p.chromium.launch_persistent_context(channel="chrome", **opts)
    except Exception:  # noqa: BLE001
        log("No encuentro Google Chrome instalado; uso el Chromium de Playwright")
        return p.chromium.launch_persistent_context(**opts)


def ir(page, url):
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=45000)
    except PWTimeout:
        log("La página tarda en cargar, sigo esperando…")
    try:
        page.wait_for_load_state("networkidle", timeout=8000)
    except PWTimeout:
        pass


def aceptar_cookies(page):
    for sel in ("#onetrust-accept-btn-handler", "button:has-text('Aceptar todas')",
                "button:has-text('Aceptar')", "button:has-text('Permitir todas')"):
        b = page.locator(sel).first
        try:
            if b.count() and b.is_visible():
                b.click(timeout=3000)
                return
        except Exception:  # noqa: BLE001
            pass


def en_login(page):
    return any(h in page.url for h in LOGIN_HOSTS)


def enlace_login(page):
    loc = page.get_by_role("link", name=LOGIN_LINK_RE).or_(page.get_by_role("button", name=LOGIN_LINK_RE))
    try:
        if loc.count() and loc.first.is_visible():
            return loc.first
    except Exception:  # noqa: BLE001
        pass
    return None


def pulsar_enviar(page):
    b = page.get_by_role("button", name=SUBMIT_RE)
    if b.count():
        b.first.click()
    else:
        page.keyboard.press("Enter")


def rellenar_login(page):
    page.wait_for_selector(EMAIL_SEL, timeout=30000)
    page.locator(EMAIL_SEL).first.fill(EMAIL)
    pw = page.locator(PASS_SEL).first
    if not pw.is_visible():  # formulario en dos pasos: correo -> continuar -> contraseña
        pulsar_enviar(page)
        pw.wait_for(state="visible", timeout=20000)
    pw.fill(PASSWORD)
    pulsar_enviar(page)


def hacer_login(page, minutos=5):
    if EMAIL and PASSWORD:
        log("Inicio sesión con el usuario del fichero .env")
        try:
            rellenar_login(page)
        except Exception as e:  # noqa: BLE001
            log(f"No he podido rellenar el formulario ({e.__class__.__name__}). Termina tú el inicio de sesión.")
    else:
        log("👉 Inicia sesión en la ventana de Chrome (quedará guardada para la próxima vez)")
    notificar("Hace falta iniciar sesión en el PC" if not (EMAIL and PASSWORD) else "Iniciando sesión…")
    # Si sale un captcha o un código de verificación, lo resuelves tú: espero a que vuelvas a realmadrid.com
    page.wait_for_url(lambda u: not any(h in u for h in LOGIN_HOSTS), timeout=minutos * 60 * 1000)
    log("Sesión iniciada ✔")


def asegurar_sesion(page, url):
    b = enlace_login(page)
    if not b:
        log("Sesión de socio iniciada ✔")
        return
    log("No hay sesión iniciada: abro el inicio de sesión")
    b.click()
    try:
        page.wait_for_url(lambda u: any(h in u for h in LOGIN_HOSTS), timeout=15000)
    except PWTimeout:
        pass
    if en_login(page):
        hacer_login(page)
    ir(page, url)


def boton_preventa(page):
    for loc in (page.get_by_role("button", name=PREVENTA_RE), page.get_by_text(PREVENTA_RE)):
        try:
            if loc.count() and loc.first.is_visible():
                return loc.first
        except Exception:  # noqa: BLE001
            pass
    return None


def segundos_hasta_recarga(apertura):
    """Recarga cada minuto antes de abrir, una vez justo en la apertura y luego cada 4 s."""
    if not apertura:
        return 4
    falta = (apertura - datetime.now(timezone.utc)).total_seconds()
    if falta > 90:
        return min(60, falta - 60)
    if falta > 0:
        return falta + 1
    return 4


def esperar_y_pulsar(ctx, page, url, apertura):
    """Espera a que aparezca «Preventa Socios», lo pulsa y devuelve la pestaña de la preventa/cola."""
    fin = (max(apertura, datetime.now(timezone.utc)) if apertura else datetime.now(timezone.utc)) \
        + timedelta(minutes=MINUTOS_TRAS_APERTURA)
    avisado = False
    while datetime.now(timezone.utc) < fin:
        b = boton_preventa(page)
        if b:
            log("Pulso «Preventa Socios»")
            antes = list(ctx.pages)
            b.click()
            t0 = time.time()
            while time.time() - t0 < 25:
                nuevas = [pg for pg in ctx.pages if pg not in antes]
                if nuevas:
                    return nuevas[0]
                if en_login(page):  # la sesión había caducado: la web manda a iniciar sesión
                    hacer_login(page)
                    ir(page, url)
                    break
                if "tickets.realmadrid.com" in page.url or "queue" in page.url.lower():
                    return page
                page.wait_for_timeout(500)
            else:
                log("El botón no ha abierto nada todavía; vuelvo a intentarlo")
            continue
        if not avisado:
            if apertura and apertura > datetime.now(timezone.utc):
                log(f"El botón aparecerá a las {apertura.astimezone(bot.TZ):%H:%M:%S}. Espero y recargo justo entonces…")
            else:
                log("Aún no veo el botón «Preventa Socios»; recargo cada pocos segundos…")
            avisado = True
        page.wait_for_timeout(int(segundos_hasta_recarga(apertura) * 1000))
        ir(page, url)
    return None


def esperar_apertura(apertura):
    """Duerme hasta la hora exacta de apertura (si aún no ha llegado)."""
    if not apertura:
        return
    falta = (apertura - datetime.now(timezone.utc)).total_seconds()
    if falta > 0:
        log(f"Abro el enlace directo de la preventa a las {apertura.astimezone(bot.TZ):%H:%M:%S}…")
        time.sleep(falta + 0.5)


def socios_env():
    """Socios del fichero .env: RM_SOCIO_1 / RM_SOCIO_PASSWORD_1 … RM_SOCIO_4 (máx. 4 por compra).
    También vale el formato antiguo RM_SOCIO / RM_SOCIO_PASSWORD para un solo socio."""
    out = []
    for i in range(1, 5):
        num = os.environ.get(f"RM_SOCIO_{i}", "").strip()
        if num:
            out.append((num, os.environ.get(f"RM_SOCIO_PASSWORD_{i}", "")))
    if not out and os.environ.get("RM_SOCIO", "").strip():
        out.append((os.environ["RM_SOCIO"].strip(), os.environ.get("RM_SOCIO_PASSWORD", "") or PASSWORD))
    return out


def acceder_y_continuar(page, minutos=90):
    """Tras la cola: valida a los socios del .env y luego pulsa «Continuar compra».

    - 1er socio: formulario «Usuario» + «Contraseña» -> botón «Acceder».
    - Socios extra: «Añadir más Socios / Madridistas» -> formulario «Número» + «Contraseña» ->
      botón «Añadir». El contador «N/4» de abajo indica cuántos van validados.
    Chrome suele autorrellenar el primer socio en todos los formularios: por eso se sobrescribe
    siempre con el socio que toca. Si no hay socios en el .env, usa lo que autorrellene Chrome.
    La verificación de Cloudflare NO se toca: se espera a que se complete sola.
    """
    socios = socios_env()
    enviar = page.get_by_role("button", name=re.compile(r"^\s*(acceder|a[ñn]adir)\s*$", re.I))
    anadir_mas = page.get_by_role("button", name=re.compile(r"a[ñn]adir m[aá]s socios", re.I))
    continuar = page.get_by_role("button", name=re.compile(r"continuar compra", re.I))
    usuario_re = re.compile(r"usuario|n[úu]mero", re.I)
    # Si la web recuerda al titular, tras la cola salta directamente al mapa de asientos con 1 socio
    # validado (icono de cuenta con un «1»). Entonces el 2º socio se añade desde ese icono →
    # «Acceso Socio RM / Madridista».
    cuenta = page.get_by_role("button", name=re.compile(r"account_circle", re.I))
    acceso_socio = page.get_by_role("menuitem", name=re.compile(r"acceso socio", re.I))
    objetivo = max(len(socios), 1)
    fin = time.time() + minutos * 60
    validados = 0
    rellenado_para = None
    avisado_cola = False

    def visible(loc):
        try:
            return loc.count() and loc.first.is_visible()
        except Exception:  # noqa: BLE001
            return False

    def contador():
        """Lee «N/4» del panel de socios (None si no aparece)."""
        try:
            m = re.search(r"\b([1-4])\s*/\s*4\b", page.locator("body").inner_text(timeout=500))
            return int(m.group(1)) if m else None
        except Exception:  # noqa: BLE001
            return None

    def esperar(cond, max_s):
        """Comprueba cond() cada 0,1 s hasta que se cumpla (True) o pasen max_s segundos (False).
        Así no se pierde tiempo con esperas fijas: en cuanto la página responde, sigue."""
        limite = time.time() + max_s
        while time.time() < limite:
            try:
                if cond():
                    return True
            except Exception:  # noqa: BLE001
                pass
            page.wait_for_timeout(100)
        return False

    inicio_socios = None  # momento del primer «Acceder»/«Añadir» (para medir el tiempo de los socios)

    def continuar_compra():
        log("Pulso «Continuar compra»")
        continuar.first.click()
        esperar(lambda: not visible(continuar), 5)
        if inicio_socios:
            log(f"⏱️ Socios validados y «Continuar compra» en {time.time() - inicio_socios:.1f} s")
        log("✅ Ya estás en la página para elegir asientos")
        return True

    while time.time() < fin:
        try:
            n = contador()
            if n:
                validados = max(validados, n)
            if validados >= objetivo and visible(continuar):
                return continuar_compra()
            if visible(enviar):
                if socios and rellenado_para != validados:
                    num, clave = socios[validados]
                    usuario = page.get_by_label(usuario_re).first
                    clave_in = page.locator(PASS_SEL).first
                    if usuario.count():
                        usuario.fill(num)
                    if clave and clave_in.count():
                        clave_in.fill(clave)
                    rellenado_para = validados
                    log(f"Formulario rellenado para el socio {num}")
                if enviar.first.is_enabled():
                    inicio_socios = inicio_socios or time.time()
                    antes = validados
                    log(f"Pulso «{enviar.first.inner_text().strip()}»")
                    enviar.first.click()
                    # Sigue en cuanto la web confirma el socio (sube el contador o aparecen
                    # «Añadir más Socios» / «Continuar compra»), sin esperas fijas.
                    esperar(lambda: (contador() or 0) > antes or visible(anadir_mas)
                            or (visible(continuar) and not visible(enviar)), 8)
                    n = contador()
                    if n and n > antes:
                        validados = n
                    elif not n and not visible(enviar):
                        validados = antes + 1
                    if validados > antes:
                        rellenado_para = None
                        log(f"Socio validado ({validados}/{objetivo})")
                    continue
            elif visible(continuar):
                if validados == 0:
                    validados = 1  # el panel «Se ha validado correctamente» ya está a la vista
                if validados < objetivo and visible(anadir_mas):
                    log("Pulso «Añadir más Socios / Madridistas»")
                    anadir_mas.first.click()
                    esperar(lambda: visible(enviar), 5)  # formulario del siguiente socio
                    continue
                return continuar_compra()
            elif visible(cuenta):
                mm = re.search(r"(\d)", cuenta.first.inner_text() or "")
                if mm:
                    validados = max(validados, int(mm.group(1)))
                if validados >= objetivo:
                    log("✅ Ya estás en la página para elegir asientos con todos los socios validados")
                    return True
                log("Mapa de asientos con socios pendientes: abro «Acceso Socio RM / Madridista»")
                cuenta.first.click()
                if esperar(lambda: visible(acceso_socio), 3):
                    acceso_socio.first.click()
                    esperar(lambda: visible(enviar), 5)
                continue
            elif "queue" in page.url.lower() and not avisado_cola:
                log("En la cola de espera… cuando sea tu turno pulsaré «Acceder».")
                avisado_cola = True
        except Exception:  # noqa: BLE001 - la página cambia mientras miramos
            pass
        page.wait_for_timeout(200)
    log("No he llegado a la página de asientos. Termina tú en la ventana.")
    return False


def esperar_cierre(ctx):
    log("Deja la ventana abierta y termina la compra. Cuando cierres Chrome, el lanzador sigue vigilando.")
    try:
        while ctx.pages:
            ctx.pages[0].wait_for_timeout(1000)
    except Exception:  # noqa: BLE001
        pass


def preventa(slug, apertura=None, nombre=None, directo=None):
    """directo = enlace a la cola de la preventa (Queue-it -> …/select/<evento>). Si existe se abre tal cual a la hora de apertura;
    si no, se pulsa «Preventa Socios» en la página del partido (método antiguo)."""
    url = bot.MATCH_TICKETS_URL.format(slug=slug)
    nombre = nombre or slug
    with sync_playwright() as p:
        ctx = abrir_navegador(p)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.bring_to_front()
        ir(page, url)
        aceptar_cookies(page)
        asegurar_sesion(page, url)
        destino = None
        if directo:
            esperar_apertura(apertura)
            log(f"Abro la preventa directa: {directo}")
            ir(page, directo)
            destino = page
        else:
            destino = esperar_y_pulsar(ctx, page, url, apertura)
        if destino:
            destino.bring_to_front()
            log(f"✅ Dentro de la preventa / cola: {destino.url}")
            listo = acceder_y_continuar(destino)
            notificar(f"✅ Ya estás en {'la página de asientos' if listo else 'la preventa'} de "
                      f"<b>{bot.esc(nombre)}</b>. Ve al PC, elige asientos y paga.")
        else:
            log("No ha aparecido el botón «Preventa Socios». Revisa la página en la ventana abierta.")
            notificar(f"⚠️ No he podido entrar en la preventa de {bot.esc(nombre)}. Mira la ventana del PC.")
        esperar_cierre(ctx)


def solo_login():
    with sync_playwright() as p:
        ctx = abrir_navegador(p)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        ir(page, HOME_URL)
        aceptar_cookies(page)
        b = enlace_login(page)
        if b:
            b.click()
            try:
                page.wait_for_url(lambda u: any(h in u for h in LOGIN_HOSTS), timeout=15000)
                hacer_login(page, minutos=10)
            except PWTimeout:
                log("Inicia sesión en la ventana y luego ciérrala.")
        else:
            log("Ya tienes la sesión iniciada en el perfil del lanzador ✔")
        log("Cierra Chrome cuando termines.")
        esperar_cierre(ctx)


# --------------------------------------------------------------------------- modos

def vigilar(filtro=None):
    log(f"Vigilando ventas para socios ({COLECTIVOS}). Abriré Chrome {MINUTOS_ANTES} min antes de cada apertura.")
    while True:
        state = load_state()
        try:
            ventas = ventas_socios(filtro)
        except Exception as e:  # noqa: BLE001
            log("No he podido leer realmadrid.com:", e)
            time.sleep(300)
            continue
        now = datetime.now(timezone.utc)
        pendientes = [(st, m, s) for st, m, s in ventas
                      if st > now - timedelta(minutes=MINUTOS_TRAS_APERTURA)
                      and f"{m['slug']}|{s['key']}|{st.isoformat()}" not in state["abiertas"]]
        if not pendientes:
            log("Ninguna venta para socios a la vista. Vuelvo a mirar en 10 min.")
            time.sleep(600)
            continue
        st, m, s = pendientes[0]
        lanzar = st - timedelta(minutes=MINUTOS_ANTES)
        falta = (lanzar - now).total_seconds()
        if falta > 0:
            log(f"Próxima: {m['name']} · {s['label']} abre el {bot.fmt_dt(st)}. "
                f"Abriré Chrome el {bot.fmt_dt(lanzar)}.")
            time.sleep(min(falta, 600))  # re-consulta como mucho cada 10 min por si cambia la fecha
            continue
        state["abiertas"] = (state["abiertas"] + [f"{m['slug']}|{s['key']}|{st.isoformat()}"])[-200:]
        save_state(state)
        notificar(f"Abriendo la preventa de <b>{bot.esc(m['name'])}</b> ({bot.esc(s['label'])}, "
                  f"{st.astimezone(bot.TZ):%H:%M} h) en tu PC.")
        try:
            preventa(m["slug"], st, m["name"], bot.presale_url(m))
        except Exception as e:  # noqa: BLE001
            log("Error en el navegador:", e)


def ahora(texto):
    ventas = ventas_socios(texto)
    if ventas:
        st, m, s = ventas[0]
        log(f"{m['name']} · {s['label']} ({bot.fmt_dt(st)})")
        preventa(m["slug"], st if st > datetime.now(timezone.utc) else None, m["name"], bot.presale_url(m))
    elif re.fullmatch(r"[a-z0-9-]+-\d{2}-\d{2}-\d{4}", texto):
        preventa(texto)  # slug exacto aunque no tenga venta para socios publicada
    else:
        sys.exit(f"No encuentro ninguna venta para socios de «{texto}». Prueba con --lista.")


def lista():
    ventas = ventas_socios()
    if not ventas:
        print("No hay ventas para socios publicadas ahora mismo.")
    for st, m, s in ventas:
        print(f"{bot.fmt_dt(st):<32} {s['label']:<24} {m['name']}   (--ahora {m['slug']})")


def main():
    ap = argparse.ArgumentParser(description="Lanzador de la preventa de socios del Real Madrid")
    ap.add_argument("--login", action="store_true", help="abrir Chrome para iniciar sesión una vez")
    ap.add_argument("--ahora", metavar="PARTIDO", help="abrir ya la preventa de ese partido (p. ej. osasuna)")
    ap.add_argument("--partido", metavar="TEXTO", help="vigilar solo los partidos que contengan TEXTO")
    ap.add_argument("--lista", action="store_true", help="ver las próximas ventas para socios")
    ap.add_argument("--minutos", type=int, help="minutos de antelación (por defecto 10)")
    a = ap.parse_args()
    global MINUTOS_ANTES
    if a.minutos is not None:
        MINUTOS_ANTES = a.minutos
    try:
        if a.login:
            solo_login()
        elif a.lista:
            lista()
        elif a.ahora:
            ahora(a.ahora)
        else:
            vigilar(a.partido)
    except KeyboardInterrupt:
        log("Lanzador detenido.")


if __name__ == "__main__":
    main()
