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
  5. Se para en la página de elegir zona y asientos, te avisa (pitido + Telegram) y eliges y
     compras TÚ. Con AUTO_ASIENTOS=1 elegiría los asientos solo y se pararía en el pago.
  6. Graba todo el proceso en vídeo y te lo manda por Telegram, con capturas de cada paso.
     La grabación se corta sola al llegar al pago, así tus datos de tarjeta nunca se graban.

No hace falta pulsar nada: el lanzador lee las mismas fechas que el bot de Telegram directamente
de realmadrid.com (incluso antes de que llegue el aviso) y entra solo. Si además le mandas al bot
el enlace de un partido, reenvías uno de sus avisos o pulsas «COMPRA AUTOMÁTICA (PC)», abre esa
preventa en el momento. Solo puede haber un lanzador abierto a la vez.

Uso:
  python lanzador_preventa.py --login               # 1ª vez: inicia sesión y queda guardada
  python lanzador_preventa.py                       # vigila y lo abre solo (déjalo abierto)
  python lanzador_preventa.py --partido osasuna     # vigila solo ese partido
  python lanzador_preventa.py --ahora osasuna       # abre la preventa de ese partido ya
  python lanzador_preventa.py --enlace URL          # abre la preventa del partido de ese enlace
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
  TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID   opcional: te avisa por Telegram de lo que hace,
                           te manda capturas y el vídeo, y recibe los enlaces que le mandes
  AUTO_ASIENTOS            0 = se para en la página de asientos y los eliges tú (por defecto);
                           1 = elige asientos solo y llega al pago
  OBJETIVO_SEGUNDOS        segundos objetivo para validar a los socios y pulsar «Continuar compra» (6)
  ZONA_PREFERIDA           opcional: texto de la zona que prefieres (p. ej. "Fondo Sur")
  GRABAR                   1 = graba el proceso en vídeo (por defecto); 0 = no graba
"""

import argparse
import base64
import json
import os
import re
import shutil
import socket
import subprocess
import threading
import sys
import time
from concurrent.futures import ThreadPoolExecutor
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

import requests  # noqa: E402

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
# Segundos que se espera a que la verificación de Cloudflare pase sola en la ventana del lanzador.
# Si no pasa, Cloudflare ha detectado que es un navegador automático y no la dejará pasar aunque
# pulses la casilla: el lanzador cierra su ventana y te manda por Telegram la página del partido
# para que entres tú desde tu Chrome normal o el móvil.
CLOUDFLARE_SEGUNDOS = float(os.environ.get("CLOUDFLARE_SEGUNDOS", "8"))
MINUTOS_TRAS_APERTURA = 15  # cuánto sigue intentando pulsar el botón tras la hora de apertura
AUTO_ASIENTOS = os.environ.get("AUTO_ASIENTOS", "0").strip() == "1"
OBJETIVO_SEGUNDOS = float(os.environ.get("OBJETIVO_SEGUNDOS", "6"))
PUERTO_UNICO = 47474  # impide abrir dos lanzadores a la vez (pelearían por Chrome y Telegram)
ZONA = os.environ.get("ZONA_PREFERIDA", "").strip()
GRABAR = os.environ.get("GRABAR", "1").strip() != "0"
ESCUCHAR = os.environ.get("ESCUCHAR_TELEGRAM", "1").strip() != "0"
GRABACIONES_DIR = Path(os.environ.get("RM_GRABACIONES", SCRIPT_DIR / "grabaciones"))
TG_MAX_BYTES = 49 * 1024 * 1024  # los bots de Telegram no pueden enviar archivos de más de 50 MB

# Elección automática de asientos
AUTO_RE = re.compile(r"mejor(es)? (sitio|ubicaci[oó]n|disponible|asiento|localidad)|"
                     r"(selecci[oó]n|asignaci[oó]n|elecci[oó]n) autom[aá]tica|best available", re.I)
SIGUIENTE_RE = re.compile(r"^\s*(a[ñn]adir( al carrito| entradas)?|reservar|continuar|siguiente|"
                          r"confirmar (selecci[oó]n|asientos|entradas|localidades)|buscar( entradas)?|"
                          r"ir al carrito|tramitar( pedido)?)\s*$", re.I)
# Nunca se pulsa nada que pague o cierre la compra: eso lo haces tú.
PROHIBIDO_RE = re.compile(r"pagar|pago|comprar ahora|finalizar|confirmar (y pagar|compra|pedido)|"
                          r"realizar", re.I)
MAS_RE = re.compile(r"^\s*\+\s*$|a[ñn]adir entrada|aumentar|increase|m[aá]s entradas", re.I)
# Página de pago: aquí se para todo (y se corta la grabación)
PAGO_URL_RE = re.compile(r"payment|/pago|/pay\b|checkout|redsys|sermepa|adyen|stripe|paypal", re.I)
PAGO_TXT_RE = re.compile(r"n[úu]mero de (la )?tarjeta|card ?number|m[ée]todo de pago|datos de pago|"
                         r"\bCVV\b|\bCVC\b", re.I)
ENLACE_RE = re.compile(r"https?://(?:[\w-]+\.)*(?:realmadrid\.com|queue-it\.net)/[^\s<>\"']*", re.I)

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

# Los envíos a Telegram (textos, capturas, vídeo) van en segundo plano y en orden, para que
# subir una foto nunca retrase ni un segundo la validación de los socios.
_TG_POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="telegram")


def en_segundo_plano(fn, *a, **kw):
    try:
        _TG_POOL.submit(fn, *a, **kw)
    except RuntimeError:  # el programa se está cerrando
        fn(*a, **kw)


def notificar(texto, boton=None):
    """boton = (texto, url) opcional: botón bajo el mensaje que abre esa URL."""
    if os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID"):
        en_segundo_plano(bot.send, "🖥️ <b>Lanzador PC</b>\n" + texto, False, boton)


def pitar():
    """Tres pitidos en Windows para que sepas que ya puedes elegir asientos."""
    def _p():
        try:
            import winsound
            for _ in range(3):
                winsound.Beep(1200, 250)
        except Exception:  # noqa: BLE001 - no es Windows o no hay altavoz
            print("\a", end="", flush=True)
    threading.Thread(target=_p, daemon=True).start()


class Alarma:
    """Pitido continuo (cada 1,5 s) hasta que se pare o pasen max_s segundos."""

    def __init__(self, max_s=300):
        self.max_s = max_s
        self._stop = threading.Event()
        self._hilo = None

    def sonando(self):
        return bool(self._hilo and self._hilo.is_alive())

    def empezar(self):
        if self.sonando():
            return
        self._stop.clear()

        def _bucle():
            fin = time.time() + self.max_s
            while not self._stop.is_set() and time.time() < fin:
                try:
                    import winsound
                    winsound.Beep(1400, 300)
                    winsound.Beep(1000, 300)
                except Exception:  # noqa: BLE001 - no es Windows o no hay altavoz
                    print("\a", end="", flush=True)
                self._stop.wait(0.9)
        self._hilo = threading.Thread(target=_bucle, daemon=True)
        self._hilo.start()

    def parar(self):
        self._stop.set()


def telegram_activo():
    return bool(os.environ.get("TELEGRAM_BOT_TOKEN") and bot.chat_ids())


def tg(metodo, data=None, files=None, timeout=60):
    """Llama a la API de Telegram. Devuelve el campo «result» o None si falla."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        return None
    try:
        r = requests.post(f"https://api.telegram.org/bot{token}/{metodo}", data=data, files=files,
                          timeout=timeout)
        j = r.json()
    except Exception as e:  # noqa: BLE001
        log(f"Telegram ({metodo}): {e.__class__.__name__}")
        return None
    if not j.get("ok"):
        log(f"Telegram ({metodo}): {j.get('description')}")
        return None
    return j.get("result")


def enviar_archivo(metodo, campo, nombre, datos, texto="", extra=None):
    """Manda una foto o un vídeo a cada chat de TELEGRAM_CHAT_ID."""
    if not telegram_activo():
        return

    def _enviar():
        for cid in bot.chat_ids():
            data = {"chat_id": cid, "caption": texto[:1000], "parse_mode": "HTML", **(extra or {})}
            tg(metodo, data=data, files={campo: (nombre, datos)}, timeout=180)
    en_segundo_plano(_enviar)


def foto(page, texto):
    """Captura de la ventana: se guarda en la carpeta de grabaciones y se manda por Telegram."""
    log("📸 " + re.sub(r"<[^>]+>", "", texto))
    try:
        png = page.screenshot(timeout=10000)
    except Exception as e:  # noqa: BLE001
        log(f"No he podido hacer la captura ({e.__class__.__name__})")
        return
    if GRABAR:
        try:
            d = GRABACIONES_DIR / "capturas"
            d.mkdir(parents=True, exist_ok=True)
            (d / f"{datetime.now():%Y%m%d-%H%M%S}.png").write_bytes(png)
        except OSError:
            pass
    enviar_archivo("sendPhoto", "photo", "captura.png", png, "🖥️ " + texto)


def enlaces_de_mensaje(msg):
    """Enlaces de realmadrid.com / Queue-it de un mensaje: en el texto, en enlaces con texto
    y en los botones (así vale reenviar al bot uno de sus propios avisos)."""
    texto = (msg.get("text") or "") + "\n" + (msg.get("caption") or "")
    urls = ENLACE_RE.findall(texto)
    for e in (msg.get("entities") or []) + (msg.get("caption_entities") or []):
        if e.get("type") == "text_link":
            urls.append(e.get("url") or "")
    for fila in ((msg.get("reply_markup") or {}).get("inline_keyboard") or []):
        for b in fila:
            urls.append(b.get("url") or "")
    return [u.rstrip(").,;") for u in urls if u and ENLACE_RE.fullmatch(u.rstrip(").,;"))]


class Escucha:
    """Recibe los enlaces que le mandes al bot de Telegram mientras el lanzador espera."""

    def __init__(self):
        self.activa = ESCUCHAR and telegram_activo()
        self.offset = None
        self.inicio = time.time()
        if self.activa:
            # Descarta lo que se pulsó o mandó mientras el lanzador estaba cerrado: no se compra
            # nada por un botón viejo.
            viejos = tg("getUpdates", data={"timeout": 0, "allowed_updates": json.dumps(["message", "callback_query"])})
            if viejos:
                self.offset = viejos[-1]["update_id"] + 1

    def _boton(self, cq):
        """Botón «Compra automática (PC)» de un aviso -> enlace del partido."""
        data = cq.get("data") or ""
        if str(((cq.get("message") or {}).get("chat") or {}).get("id")) not in bot.chat_ids():
            return None
        if not data.startswith(bot.AUTO_PREFIX):
            return None
        tg("answerCallbackQuery", data={"callback_query_id": cq["id"],
                                        "text": "🤖 Recibido: abro la compra automática en el PC"})
        return bot.MATCH_TICKETS_URL.format(slug=data[len(bot.AUTO_PREFIX):])

    def esperar(self, segundos):
        """Espera `segundos`. Si mientras tanto le mandas un enlace al bot, lo devuelve enseguida."""
        fin = time.time() + segundos
        while True:
            falta = fin - time.time()
            if falta <= 0:
                return None
            if not self.activa:
                time.sleep(falta)
                return None
            res = tg("getUpdates", data={"timeout": int(min(25, max(1, falta))), "offset": self.offset,
                                         "allowed_updates": json.dumps(["message", "callback_query"])},
                     timeout=40)
            if res is None:
                time.sleep(min(10, max(0, fin - time.time())))
                continue
            for u in res:
                self.offset = u["update_id"] + 1
                if u.get("callback_query"):
                    url = self._boton(u["callback_query"])
                    if url:
                        log(f"🤖 Botón «Compra automática» pulsado en Telegram: {url}")
                        return url
                    continue
                msg = u.get("message") or {}
                if str((msg.get("chat") or {}).get("id")) not in bot.chat_ids():
                    continue  # solo hace caso a tus chats
                if msg.get("date", 0) < self.inicio - 60:
                    continue  # mensajes viejos de antes de arrancar el lanzador
                urls = enlaces_de_mensaje(msg)
                if urls:
                    log(f"🔗 Enlace recibido por Telegram: {urls[0]}")
                    return urls[0]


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


CLOUDFLARE_TXT_RE = re.compile(r"verificaci[oó]n de seguridad|verifica(r)? que (eres|es) (un )?(ser )?humano|"
                               r"verifying you are human|performing security verification|"
                               r"comprobando si (la|tu) conexi[oó]n es segura|just a moment|un momento", re.I)


def estado_pagina(page):
    """'cloudflare' (verificación de seguridad), 'cola' (Queue-it) o '' (otra cosa)."""
    try:
        if any("challenges.cloudflare.com" in (f.url or "") for f in page.frames):
            return "cloudflare"
        if CLOUDFLARE_TXT_RE.search(page.title() or ""):
            return "cloudflare"
        if "queue-it" in page.url.lower() or "queue" in page.url.lower():
            return "cola"
        if CLOUDFLARE_TXT_RE.search(page.locator("body").inner_text(timeout=500)[:600]):
            return "cloudflare"
    except Exception:  # noqa: BLE001
        pass
    return ""


class CloudflareBloquea(Exception):
    """Cloudflare no deja pasar a la ventana del lanzador: hay que seguir en tu Chrome normal."""


class Vigia:
    """Avisa por Telegram (con captura) de en qué punto está la ventana mientras se espera al
    formulario de socios, para que nunca te quedes sin saber qué pasa:
      - Verificación de Cloudflare: el lanzador no la toca. Si no pasa sola en CLOUDFLARE_SEGUNDOS
        lanza CloudflareBloquea: Cloudflare ha detectado el navegador automático y no la dejará
        pasar ni pulsándola a mano, así que hay que seguir desde tu Chrome normal o el móvil.
      - Cola de Queue-it: captura al entrar y cada 5 min (para ver tu posición / tiempo estimado).
      - Página que no reconoce durante 1 min: captura para que veas dónde está."""

    def __init__(self, page):
        self.page = page
        self.estado = None
        self.desde = time.time()
        self.ultimo_aviso = 0
        self.avisos_cf = 0
        self.alarma = Alarma()

    def revisar(self, hay_formulario):
        ahora = time.time()
        est = "form" if hay_formulario else estado_pagina(self.page)
        if est != self.estado:
            self.alarma.parar()
            if self.estado == "cloudflare" and self.avisos_cf:
                log("Verificación de seguridad superada ✔")
                notificar("✅ Verificación de seguridad superada. Sigo yo.")
            self.estado, self.desde, self.ultimo_aviso, self.avisos_cf = est, ahora, 0, 0
            if est == "cola":
                log("En la cola de espera… cuando sea tu turno validaré a los socios.")
                foto(self.page, "⏳ Estás en la <b>cola</b>. Te mando captura cada 5 min; cuando sea tu turno "
                                "valido a los socios solo.")
                self.ultimo_aviso = ahora
            return
        dur = ahora - self.desde
        if est == "cloudflare":
            if dur > CLOUDFLARE_SEGUNDOS:
                log("⛔ Cloudflare no deja pasar a la ventana del lanzador (navegador automático)")
                raise CloudflareBloquea()
        elif est == "cola":
            if ahora - self.ultimo_aviso > 300:
                self.ultimo_aviso = ahora
                foto(self.page, f"⏳ Sigues en la cola ({int(dur // 60)} min).")
        elif est == "" and dur > 60 and not self.ultimo_aviso:
            self.ultimo_aviso = ahora
            foto(self.page, "🤔 Llevo 1 min esperando el formulario de socios y no lo veo. Así está la ventana:")


def acceder_y_continuar(page, minutos=90):
    """Tras la cola: valida a los socios del .env y luego pulsa «Continuar compra» (o «Seguir
    comprando»). Devuelve (ok, segundos): segundos = desde que aparece el formulario del 1er socio
    hasta que se pulsa «Continuar compra» (objetivo: OBJETIVO_SEGUNDOS, 6 s).

    - 1er socio: formulario «Usuario» + «Contraseña» -> botón «Acceder».
    - Socios extra: «Añadir más Socios / Madridistas» -> formulario «Número» + «Contraseña» ->
      botón «Añadir». El contador «N/4» de abajo indica cuántos van validados.
    Chrome suele autorrellenar el primer socio en todos los formularios: por eso se sobrescribe
    siempre con el socio que toca. Si no hay socios en el .env, usa lo que autorrellene Chrome.
    La verificación de Cloudflare NO se toca: si no pasa sola, lanza CloudflareBloquea.
    """
    socios = socios_env()
    enviar = page.get_by_role("button", name=re.compile(r"^\s*(acceder|a[ñn]adir)\s*$", re.I)).locator("visible=true")
    anadir_mas = page.get_by_role("button", name=re.compile(r"a[ñn]adir m[aá]s socios", re.I))
    continuar = page.get_by_role("button", name=re.compile(r"continuar compra|seguir comprando", re.I))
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
    vigia = Vigia(page)

    def visible(loc):
        try:
            return loc.count() and loc.first.is_visible()
        except Exception:  # noqa: BLE001
            return False

    def primero_visible(loc):
        try:
            for i in range(min(loc.count(), 6)):
                if loc.nth(i).is_visible():
                    return loc.nth(i)
        except Exception:  # noqa: BLE001
            pass
        return None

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
            page.wait_for_timeout(50)
        return False

    inicio = None  # cuándo apareció el formulario del 1er socio (empieza a contar el cronómetro)

    def continuar_compra():
        vigia.alarma.parar()
        log(f"Pulso «{continuar.first.inner_text().strip() or 'Continuar compra'}»")
        continuar.first.click()
        seg = time.time() - inicio if inicio else None
        if seg is not None:
            nota = "✔" if seg <= OBJETIVO_SEGUNDOS else f"(objetivo {OBJETIVO_SEGUNDOS:g} s: la web tardó en validar)"
            log(f"⏱️ {validados} socio(s) validados y «Continuar compra» en {seg:.1f} s {nota}")
        esperar(lambda: not visible(continuar), 5)
        log("✅ Ya estás en la página para elegir zona y asientos")
        return True, seg

    while time.time() < fin:
        try:
            n = contador()
            if n:
                validados = max(validados, n)
            if validados >= objetivo and visible(continuar):
                return continuar_compra()
            if visible(enviar):
                inicio = inicio or time.time()
                if socios and rellenado_para != validados and validados < len(socios):
                    num, clave = socios[validados]
                    # Solo los campos VISIBLES: el formulario del socio anterior puede seguir en la
                    # página oculto, y rellenarlo haría perder segundos esperando.
                    usuario = primero_visible(page.get_by_label(usuario_re))
                    clave_in = primero_visible(page.locator(PASS_SEL))
                    if usuario:
                        usuario.fill(num, timeout=2000)
                    if clave and clave_in:
                        clave_in.fill(clave, timeout=2000)
                    rellenado_para = validados
                    log(f"Formulario rellenado para el socio {num}")
                if enviar.first.is_enabled():
                    antes = validados
                    log("Pulso «Acceder»" if antes == 0 else "Pulso «Añadir»")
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
                    seg = time.time() - inicio if inicio else None
                    log("✅ Ya estás en la página para elegir asientos con todos los socios validados")
                    return True, seg
                log("Mapa de asientos con socios pendientes: abro «Acceso Socio RM / Madridista»")
                cuenta.first.click()
                if esperar(lambda: visible(acceso_socio), 3):
                    acceso_socio.first.click()
                    esperar(lambda: visible(enviar), 5)
                continue
            else:
                vigia.revisar(False)
        except CloudflareBloquea:
            raise
        except Exception:  # noqa: BLE001 - la página cambia mientras miramos
            if page.is_closed():
                raise
        page.wait_for_timeout(50)
    vigia.alarma.parar()
    log("No he llegado a la página de asientos. Termina tú en la ventana.")
    return False, None


def en_pago(page):
    """¿Está la pestaña en la página de pago (o en la pasarela del banco)?"""
    try:
        urls = [page.url] + [f.url for f in page.frames]
        if any(PAGO_URL_RE.search(u or "") for u in urls):
            return True
        return bool(PAGO_TXT_RE.search(page.locator("body").inner_text(timeout=1000)))
    except Exception:  # noqa: BLE001
        return False


def buscar_ffmpeg():
    try:
        import imageio_ffmpeg  # se instala con requirements-lanzador.txt (trae ffmpeg dentro)
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001
        return shutil.which("ffmpeg")


class Grabadora:
    """Graba en vídeo lo que pasa en la ventana del lanzador (fotogramas de Chrome).

    Se para SOLA en cuanto aparece la página de pago: lo que escribas allí (tarjeta, CVV)
    nunca queda grabado ni se envía. La espera en la cola de Queue-it se guarda a cámara rápida
    (un fotograma cada 20 s) para que el vídeo no dure lo mismo que la cola.
    """

    def __init__(self, ctx, nombre):
        self.ctx = ctx
        self.nombre = nombre
        carpeta = re.sub(r"[^a-z0-9]+", "-", nombre.lower()).strip("-")[:40] or "preventa"
        self.dir = GRABACIONES_DIR / f"{datetime.now():%Y%m%d-%H%M%S}-{carpeta}"
        self.fotogramas = self.dir / "fotogramas"
        self.fotogramas.mkdir(parents=True, exist_ok=True)
        self.frames = []          # [(ruta, instante)]
        self.pendiente = None     # último fotograma descartado (para no perder el estado final)
        self.ultimo = 0.0
        self.cdp = None
        self.page = None
        self.activa = True

    # -- captura
    def seguir(self, page):
        """Graba esta pestaña (deja de grabar la anterior)."""
        if not self.activa or page is self.page:
            return
        self._soltar()
        try:
            self.cdp = self.ctx.new_cdp_session(page)
            self.cdp.on("Page.screencastFrame", self._frame)
            self.cdp.send("Page.startScreencast",
                          {"format": "jpeg", "quality": 70, "maxWidth": 1280, "maxHeight": 720})
            self.page = page
            log("🎬 Grabando la ventana")
        except Exception as e:  # noqa: BLE001
            self.cdp = None
            log(f"No puedo grabar esta pestaña ({e.__class__.__name__})")

    def _soltar(self):
        cdp, self.cdp, self.page = self.cdp, None, None
        if cdp:
            for metodo in ("stop", "detach"):
                try:
                    cdp.send("Page.stopScreencast") if metodo == "stop" else cdp.detach()
                except Exception:  # noqa: BLE001
                    pass

    def _guardar(self, datos, instante):
        ruta = self.fotogramas / f"f{len(self.frames):06d}.jpg"
        ruta.write_bytes(datos)
        self.frames.append((ruta, instante))

    def _frame(self, ev):
        cdp = self.cdp
        try:
            if cdp:
                cdp.send("Page.screencastFrameAck", {"sessionId": ev["sessionId"]})
        except Exception:  # noqa: BLE001
            pass
        if not self.activa:
            return
        ahora = time.time()
        datos = base64.b64decode(ev["data"])
        try:
            en_cola = "queue-it" in (self.page.url if self.page else "")
        except Exception:  # noqa: BLE001
            en_cola = False
        if ahora - self.ultimo < (20 if en_cola else 0.3):
            self.pendiente = (datos, ahora)
            return
        if self.pendiente and self.pendiente[1] > self.ultimo:
            self._guardar(*self.pendiente)
        self.pendiente = None
        self.ultimo = ahora
        self._guardar(datos, ahora)

    # -- final
    def parar(self, motivo):
        """Deja de grabar, monta el vídeo y lo manda por Telegram."""
        if not self.activa:
            return
        self.activa = False
        self._soltar()
        if self.pendiente and self.pendiente[1] > self.ultimo:
            self._guardar(*self.pendiente)
        log(f"🎬 Grabación terminada ({motivo}). Montando el vídeo…")
        video = self._montar()
        if not video:
            return
        tam = video.stat().st_size
        log(f"🎬 Vídeo guardado en {video} ({tam / 1e6:.1f} MB)")
        texto = (f"🎬 Grabación de la preventa de <b>{bot.esc(self.nombre)}</b> ({bot.esc(motivo)}). "
                 "La espera en la cola va a cámara rápida.")
        if tam <= TG_MAX_BYTES:
            enviar_archivo("sendVideo", "video", video.name, video.read_bytes(), texto,
                           {"supports_streaming": "true"})
        else:
            notificar(texto + f"\nPesa {tam / 1e6:.0f} MB (Telegram admite 50): está en tu PC, en {bot.esc(str(video))}")

    def _montar(self):
        if len(self.frames) < 2:
            log("No hay imágenes suficientes para montar un vídeo")
            return None
        ffmpeg = buscar_ffmpeg()
        if not ffmpeg:
            log(f"Falta ffmpeg para montar el vídeo (pip install imageio-ffmpeg). Imágenes en {self.fotogramas}")
            return None
        lista = self.dir / "fotogramas.txt"
        lineas = []
        for i, (ruta, t) in enumerate(self.frames):
            sig = self.frames[i + 1][1] if i + 1 < len(self.frames) else t + 2
            dur = min(max(sig - t, 0.1), 1.5)  # las esperas largas se recortan a 1,5 s
            lineas += [f"file '{ruta.resolve().as_posix()}'", f"duration {dur:.3f}"]
        lineas.append(f"file '{self.frames[-1][0].resolve().as_posix()}'")
        lista.write_text("\n".join(lineas) + "\n", encoding="utf-8")
        salida = self.dir / f"{self.dir.name}.mp4"
        cmd = [ffmpeg, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lista),
               "-vf", "scale=1280:720:force_original_aspect_ratio=decrease,"
                      "pad=1280:720:(ow-iw)/2:(oh-ih)/2,format=yuv420p",
               "-r", "10", "-c:v", "libx264", "-preset", "veryfast", "-crf", "28",
               "-movflags", "+faststart", str(salida)]
        try:
            subprocess.run(cmd, check=True, timeout=600, capture_output=True)
        except (subprocess.SubprocessError, OSError) as e:
            err = getattr(e, "stderr", b"") or b""
            log(f"No he podido montar el vídeo: {err.decode(errors='ignore')[-300:] or e}")
            return None
        shutil.rmtree(self.fotogramas, ignore_errors=True)
        lista.unlink(missing_ok=True)
        return salida


def pulsar(page, regex, roles=("button", "link")):
    """Pulsa el primer botón/enlace visible cuyo nombre encaje con regex y que NO sea de pago.
    Devuelve el texto pulsado o None."""
    for role in roles:
        loc = page.get_by_role(role, name=regex)
        try:
            for i in range(min(loc.count(), 6)):
                el = loc.nth(i)
                if not (el.is_visible() and el.is_enabled()):
                    continue
                nombre = " ".join(((el.inner_text(timeout=500) or "") + " " +
                                   (el.get_attribute("aria-label") or "")).split())
                if PROHIBIDO_RE.search(nombre):
                    continue
                el.click(timeout=3000)
                return nombre or regex.pattern
        except Exception:  # noqa: BLE001
            continue
    return None


def poner_cantidad(page, n, con_mas=True):
    """Pone n entradas: desplegable, casilla numérica o botón «+». Con «+» se pulsa n veces:
    la web no deja pasar del número de socios validados, así que nunca se piden de más."""
    try:
        sels = page.locator("select")
        for i in range(min(sels.count(), 8)):
            s = sels.nth(i)
            if not s.is_visible():
                continue
            ops = [o.strip() for o in s.locator("option").all_inner_texts()]
            if str(n) in ops and sum(o.isdigit() for o in ops) >= len(ops) - 1:
                s.select_option(label=str(n))
                log(f"Cantidad: {n} entrada(s)")
                return True
    except Exception:  # noqa: BLE001
        pass
    try:
        sp = page.get_by_role("spinbutton")
        if sp.count() and sp.first.is_visible() and sp.first.is_editable():
            sp.first.fill(str(n))
            log(f"Cantidad: {n} entrada(s)")
            return True
    except Exception:  # noqa: BLE001
        pass
    if con_mas:
        mas = page.get_by_role("button", name=MAS_RE)
        try:
            if mas.count() and mas.first.is_visible():
                for _ in range(n):
                    mas.first.click(timeout=2000)
                    page.wait_for_timeout(250)
                log(f"Cantidad: {n} entrada(s) (botón «+»)")
                return True
        except Exception:  # noqa: BLE001
            pass
    return False


def elegir_asientos(page, n, grab=None, max_s=90):
    """Elige n asientos solo y avanza hasta la página de pago, donde se para.
    Devuelve True si ha llegado al pago. Nunca pulsa «Pagar» ni acepta condiciones."""
    log(f"Elijo {n} asiento(s) automáticamente…")
    fin = time.time() + max_s
    if ZONA:
        try:
            z = page.get_by_text(re.compile(re.escape(ZONA), re.I)).first
            if z.count() and z.is_visible():
                z.click(timeout=3000)
                log(f"Zona preferida: «{ZONA}»")
                page.wait_for_timeout(1500)
        except Exception:  # noqa: BLE001
            log(f"No encuentro la zona «{ZONA}»; sigo con la selección automática")
    auto = pulsar(page, AUTO_RE, roles=("button", "link", "tab", "radio"))
    if auto:
        log(f"Pulso «{auto}»")
        page.wait_for_timeout(1500)
    cantidad = poner_cantidad(page, n)
    pasos = 0
    while time.time() < fin and pasos < 8:
        if en_pago(page):
            if grab:
                grab.parar("se ha parado al llegar al pago")
            foto(page, "✅ Asientos reservados. Estás en la <b>página de pago: paga tú</b>.")
            return True
        if not cantidad:  # el selector de cantidad puede salir en el paso siguiente
            cantidad = poner_cantidad(page, n)
        nombre = pulsar(page, SIGUIENTE_RE)
        if nombre:
            pasos += 1
            log(f"Pulso «{nombre}»")
            url0 = page.url
            limite = time.time() + 5
            while time.time() < limite and page.url == url0 and not en_pago(page):
                page.wait_for_timeout(250)
            page.wait_for_timeout(800)
        else:
            page.wait_for_timeout(500)
    log("No he conseguido elegir los asientos solo: termina tú en la ventana")
    foto(page, "⚠️ No he podido elegir asientos automáticamente. <b>Elígelos tú</b> en la ventana.")
    return False


def esperar_cierre(ctx, grab=None):
    log("Deja la ventana abierta y termina la compra. Cuando cierres Chrome, el lanzador sigue vigilando.")
    try:
        while ctx.pages:
            if grab and grab.activa and any(en_pago(pg) for pg in ctx.pages):
                grab.parar("se ha parado al llegar al pago")
            ctx.pages[0].wait_for_timeout(1000)
    except Exception:  # noqa: BLE001
        pass


def preventa(slug, apertura=None, nombre=None, directo=None):
    """directo = enlace a la cola de la preventa (Queue-it -> …/select/<evento>). Si existe se abre tal cual a la hora de apertura;
    si no, se pulsa «Preventa Socios» en la página del partido (método antiguo)."""
    url = bot.MATCH_TICKETS_URL.format(slug=slug) if slug else HOME_URL
    nombre = nombre or slug or "el partido"
    with sync_playwright() as p:
        ctx = abrir_navegador(p)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.bring_to_front()
        grab = Grabadora(ctx, nombre) if GRABAR else None
        try:
            if grab:
                grab.seguir(page)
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
                if grab:
                    grab.seguir(destino)
                log(f"✅ Dentro de la preventa / cola: {destino.url}")
                # Sin captura aquí: si no hay cola, el formulario sale al instante y no hay que perder ni 0,5 s.
                notificar(f"Dentro de la preventa / cola de <b>{bot.esc(nombre)}</b>. Cuando sea tu turno "
                          f"valido a los {len(socios_env()) or 1} socio(s) y pulso «Continuar compra».")
                listo, seg = acceder_y_continuar(destino)
                pago = False
                if listo:
                    destino.bring_to_front()
                    pitar()
                    t = f" en <b>{seg:.1f} s</b>" if seg is not None else ""
                    foto(destino, f"✅ Socios validados{t}. <b>Elige tú la zona y los asientos.</b>")
                    if AUTO_ASIENTOS:
                        pago = elegir_asientos(destino, max(len(socios_env()), 1), grab)
                if pago:
                    notificar(f"✅ Asientos reservados para <b>{bot.esc(nombre)}</b>. "
                              "<b>Ve al PC y paga</b> antes de que caduque la reserva.")
                elif listo:
                    notificar(f"✅ Ya estás en la página de zonas y asientos de <b>{bot.esc(nombre)}</b> con "
                              f"los socios validados. <b>Ve al PC: elige asientos y compra.</b>")
                else:
                    notificar(f"⚠️ Estás en la preventa de <b>{bot.esc(nombre)}</b> pero no he terminado de "
                              "validar a los socios. Mira la ventana del PC.")
            else:
                log("No ha aparecido el botón «Preventa Socios». Revisa la página en la ventana abierta.")
                notificar(f"⚠️ No he podido entrar en la preventa de {bot.esc(nombre)}. Mira la ventana del PC.")
            esperar_cierre(ctx, grab)
        except CloudflareBloquea:
            if grab and grab.activa:
                grab.parar("Cloudflare no deja pasar a la ventana del lanzador")
            notificar(
                f"⛔ Cloudflare no deja pasar a la ventana del lanzador en <b>{bot.esc(nombre)}</b>: detecta "
                "que es un navegador automático y repite la verificación aunque la marques. He cerrado esa "
                "ventana.\n\n<b>Entra tú ya desde tu Chrome normal o el móvil:</b>\n"
                "1. Abre la página del partido (botón de abajo) con tu sesión de realmadrid.com iniciada.\n"
                "2. Pulsa «Preventa Socios» y pasa la verificación y la cola.\n"
                "3. «Acceder» con el socio 1, «Añadir más Socios / Madridistas» con el socio 2 y "
                "«Continuar compra». Si los tienes guardados en Chrome, se rellenan solos.",
                ("🎟️ Abrir la página del partido", url))
        finally:
            if grab and grab.activa:
                grab.parar("ventana cerrada antes de llegar al pago")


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

def analizar_enlace(url):
    """Enlace -> (slug del partido, enlace directo a la preventa). Vale la página del partido
    de realmadrid.com o un enlace de tickets.realmadrid.com / Queue-it."""
    m = re.search(r"realmadrid\.com/.*?/?([a-z0-9-]+-\d{2}-\d{2}-\d{4})(?:[/?#]|$)", url, re.I)
    if m and "tickets.realmadrid.com" not in url.lower():
        return m.group(1).lower(), None
    if re.search(r"tickets\.realmadrid\.com|queue-it\.net", url, re.I):
        return None, url
    return None, None


def marcar_abierta(m, s, st):
    state = load_state()
    clave = f"{m['slug']}|{s['key']}|{st.isoformat()}"
    if clave not in state["abiertas"]:
        state["abiertas"] = (state["abiertas"] + [clave])[-200:]
        save_state(state)


def lanzar_enlace(url, escucha=None):
    """Abre la preventa del partido de un enlace (el que le mandas al bot o --enlace) y hace
    todo el proceso hasta la página de asientos. Si la venta aún no ha abierto, espera hasta MINUTOS_ANTES."""
    slug, directo = analizar_enlace(url)
    if not slug and not directo:
        log(f"No reconozco el enlace: {url}")
        notificar("⚠️ Ese enlace no es de un partido de realmadrid.com. Mándame el de la página "
                  "de entradas del partido (o reenvíame mi aviso).")
        return
    apertura, nombre, venta = None, None, None
    if slug:
        try:
            ventas = ventas_socios(slug)
        except Exception as e:  # noqa: BLE001
            log("No he podido leer las ventas de realmadrid.com:", e)
            ventas = []
        if ventas:
            apertura, m, s = ventas[0]
            nombre, venta = m["name"], (m, s, apertura)
    now = datetime.now(timezone.utc)
    if apertura and apertura <= now:
        apertura = None  # ya está abierta: entra ya
    if apertura:
        lanzar = apertura - timedelta(minutes=MINUTOS_ANTES)
        notificar(f"🔗 Enlace recibido: <b>{bot.esc(nombre or slug)}</b>. La venta abre el "
                  f"{bot.esc(bot.fmt_dt(apertura))}; abriré Chrome {MINUTOS_ANTES} min antes, validaré a los socios y "
                  "te dejaré en la página de asientos.")
        while datetime.now(timezone.utc) < lanzar:
            falta = (lanzar - datetime.now(timezone.utc)).total_seconds()
            otro = escucha.esperar(min(falta, 600)) if escucha else time.sleep(min(falta, 600))
            if otro and otro != url:
                log("Ha llegado otro enlace mientras esperaba: me quedo con el nuevo")
                return lanzar_enlace(otro, escucha)
    else:
        notificar(f"🔗 Enlace recibido: abro ya la preventa de <b>{bot.esc(nombre or slug or 'el partido')}</b> "
                  "en el PC.")
    if venta:
        marcar_abierta(*venta)  # para que la vigilancia normal no la vuelva a abrir
    try:
        preventa(slug, apertura, nombre, directo)
    except Exception as e:  # noqa: BLE001
        if "has been closed" in str(e):
            log("Has cerrado la ventana de Chrome del lanzador. Sigo vigilando.")
            notificar("ℹ️ Se ha cerrado la ventana de Chrome del lanzador antes de terminar. Sigo vigilando.")
            return
        log("Error en el navegador:", e)
        notificar(f"⚠️ Error en el navegador: {bot.esc(str(e)[:200])}")


def vigilar(filtro=None):
    log(f"Vigilando ventas para socios ({COLECTIVOS}). Abriré Chrome {MINUTOS_ANTES} min antes de cada apertura.")
    escucha = Escucha()
    if escucha.activa:
        log("📨 También puedes mandarle al bot de Telegram el enlace de un partido y lo abro en el momento.")

    def esperar(segundos):
        enlace = escucha.esperar(segundos)
        if enlace:
            lanzar_enlace(enlace, escucha)

    while True:
        state = load_state()
        try:
            ventas = ventas_socios(filtro)
        except Exception as e:  # noqa: BLE001
            log("No he podido leer realmadrid.com:", e)
            esperar(300)
            continue
        now = datetime.now(timezone.utc)
        pendientes = [(st, m, s) for st, m, s in ventas
                      if st > now - timedelta(minutes=MINUTOS_TRAS_APERTURA)
                      and f"{m['slug']}|{s['key']}|{st.isoformat()}" not in state["abiertas"]]
        if not pendientes:
            log("Ninguna venta para socios a la vista. Vuelvo a mirar en 10 min.")
            esperar(600)
            continue
        st, m, s = pendientes[0]
        lanzar = st - timedelta(minutes=MINUTOS_ANTES)
        falta = (lanzar - now).total_seconds()
        if falta > 0:
            log(f"Próxima: {m['name']} · {s['label']} abre el {bot.fmt_dt(st)}. "
                f"Abriré Chrome el {bot.fmt_dt(lanzar)}.")
            esperar(min(falta, 600))  # re-consulta como mucho cada 10 min por si cambia la fecha
            continue
        marcar_abierta(m, s, st)
        notificar(f"Abriendo la preventa de <b>{bot.esc(m['name'])}</b> ({bot.esc(s['label'])}, "
                  f"{st.astimezone(bot.TZ):%H:%M} h) en tu PC.")
        try:
            preventa(m["slug"], st, m["name"], bot.presale_url(m))
        except Exception as e:  # noqa: BLE001
            if "has been closed" in str(e):
                log("Has cerrado la ventana de Chrome del lanzador. Sigo vigilando.")
                notificar("ℹ️ Se ha cerrado la ventana de Chrome del lanzador antes de terminar. Sigo vigilando.")
            else:
                log("Error en el navegador:", e)
                notificar(f"⚠️ Error en el navegador: {bot.esc(str(e)[:200])}")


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


_CANDADO = None


def main():
    ap = argparse.ArgumentParser(description="Lanzador de la preventa de socios del Real Madrid")
    ap.add_argument("--login", action="store_true", help="abrir Chrome para iniciar sesión una vez")
    ap.add_argument("--ahora", metavar="PARTIDO", help="abrir ya la preventa de ese partido (p. ej. osasuna)")
    ap.add_argument("--partido", metavar="TEXTO", help="vigilar solo los partidos que contengan TEXTO")
    ap.add_argument("--enlace", metavar="URL", help="abrir la preventa del partido de ese enlace y llegar a la página de asientos")
    ap.add_argument("--lista", action="store_true", help="ver las próximas ventas para socios")
    ap.add_argument("--minutos", type=int, help="minutos de antelación (por defecto 10)")
    a = ap.parse_args()
    global MINUTOS_ANTES, _CANDADO
    if not a.lista:
        _CANDADO = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            _CANDADO.bind(("127.0.0.1", PUERTO_UNICO))
        except OSError:
            sys.exit("Ya hay un lanzador abierto en este PC (mira la barra de tareas). "
                     "Ciérralo antes de abrir otro.")
    if a.minutos is not None:
        MINUTOS_ANTES = a.minutos
    try:
        if a.login:
            solo_login()
        elif a.lista:
            lista()
        elif a.ahora:
            ahora(a.ahora)
        elif a.enlace:
            lanzar_enlace(a.enlace)
        else:
            vigilar(a.partido)
    except KeyboardInterrupt:
        log("Lanzador detenido.")


if __name__ == "__main__":
    main()
