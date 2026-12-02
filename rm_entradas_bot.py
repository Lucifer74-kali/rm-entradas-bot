#!/usr/bin/env python3
"""
Bot de Telegram: avisa cuando el Real Madrid pone a la venta entradas para SOCIOS
(partidos del primer equipo masculino de fútbol, en el Bernabéu y fuera).

Fuentes que vigila en realmadrid.com:
  1. Calendario del primer equipo -> lista de partidos del mes.
  2. Página de entradas de cada partido -> fechas de venta por colectivo
     (Socios abonados, Socios no abonados, Socios afectados UEFA, Socios, etc.).
  3. Listados de noticias -> noticias cuyo título/URL hable de entradas
     (aquí es donde el club anuncia ventas/solicitudes para partidos fuera y finales).

Avisos que manda:
  📢 Nueva fecha de venta para socios publicada
  ⏰ Recordatorio X minutos antes de que abra
  🟢 La venta para socios ya está abierta
  ✈️ Aparece información de entradas en un partido fuera
  📰 Noticia nueva sobre entradas

Uso:
  python rm_entradas_bot.py                 # una pasada (lo que hace GitHub Actions)
  python rm_entradas_bot.py --loop 600      # en bucle cada 600 s (para tu PC/servidor)
  python rm_entradas_bot.py --dry-run       # imprime los avisos en vez de enviarlos
  python rm_entradas_bot.py --test          # manda un mensaje de prueba a Telegram
  python rm_entradas_bot.py --get-chat-id   # te dice tu chat_id (escríbele antes al bot)
  python rm_entradas_bot.py --status        # manda un resumen de lo que hay ahora mismo

Variables de entorno:
  TELEGRAM_BOT_TOKEN   token que te da @BotFather
  TELEGRAM_CHAT_ID     tu chat_id (puedes poner varios separados por comas)
  REMINDER_MINUTES     minutos de antelación del recordatorio (por defecto 60; 0 = sin recordatorio)
  STATE_FILE           ruta del fichero de estado (por defecto state.json junto al script)
"""

import argparse
import hashlib
import html
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

import requests

BASE = "https://www.realmadrid.com"
CALENDAR_URL = BASE + "/es-ES/calendario?filter-football=primer-equipo-masculino&filter-basketball="
TICKETS_LIST_URL = BASE + "/es-ES/entradas?filter-tickets=vip;general&filter-football=primer-equipo-masculino"
MATCH_TICKETS_URL = BASE + "/es-ES/futbol/partidos/entradas/{slug}"
# La Preventa Socios NO tiene un enlace directo fijo. El botón «Preventa Socios» de la página del
# partido pide a la web del club (con tu sesión de socio iniciada) un enlace firmado y caducable:
#   https://tickets.realmadrid.com/verify-access?ts=…&channel-name=…&partner-id=…&session-id=…&sign=…
# Cualquier enlace montado a mano (…/select/<evento>/presale, o la cola de Queue-it) da
# «Acceso restringido». Por eso el aviso lleva a la página del partido y ahí se pulsa el botón.
TICKETS_HOST = "https://tickets.realmadrid.com"
SELECT_URL = TICKETS_HOST + "/{channel}/select/{event}"
QUEUE_URL = "https://oneboxtm.queue-it.net/?c=oneboxtm&e={queue}&t={target}"
PRESALE_CHANNEL_DEFAULT = os.environ.get("PRESALE_CHANNEL", "realmadrid_liga_socios")
TICKET_LINK_RE = re.compile(r"tickets\.realmadrid\.com/([a-z0-9_]+)/select/(\d+)", re.I)
NEWS_URLS = [
    BASE + "/es-ES/noticias",
    BASE + "/es-ES/noticias/club",
    BASE + "/es-ES/noticias/futbol",
]
# Identificador interno del "Primer equipo masculino de fútbol" en las rutas de realmadrid.com
FIRST_TEAM_PATH = "/sports/football/3kq9cckrnlogidldtdie2fkbl/"

# Colectivos de socios (claves de ticketInformation) -> nombre visible
SOCIO_COLLECTIVES = {
    "seasonTicketHoldersCollective": "Socios abonados",
    "clubMembersCollective": "Socios no abonados",
    "membersCollective": "Socios",
    "affectedUefaCollective": "Socios afectados UEFA",
    "awardedMembersCollective": "Socios agraciados (sorteo)",
}
# Mismos colectivos, tal y como aparecen en purchasesSlots[].id
SOCIO_SLOT_IDS = {
    "seasonTicketHolders": "seasonTicketHoldersCollective",
    "clubMembers": "clubMembersCollective",
    "members": "membersCollective",
    "affectedUefa": "affectedUefaCollective",
    "awardedMembers": "awardedMembersCollective",
}

NEWS_REQUIRED = ("entrada",)
NEWS_EXCLUDE = ("/baloncesto/", "femenin", "cantera", "castilla")

TZ = ZoneInfo("Europe/Madrid")
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "Accept-Language": "es-ES,es;q=0.9",
}
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]

SCRIPT_DIR = Path(__file__).resolve().parent
STATE_FILE = Path(os.environ.get("STATE_FILE", SCRIPT_DIR / "state.json"))
REMINDER_MINUTES = int(os.environ.get("REMINDER_MINUTES", "60"))
LASTCALL_MINUTES = int(os.environ.get("LASTCALL_MINUTES", "10"))  # aviso "prepárate" justo antes de abrir
EXACT_WAIT_SECONDS = 170  # si la venta abre en menos de esto, el bot espera y avisa en el segundo exacto


# --------------------------------------------------------------------------- utilidades

def log(*a):
    print(datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


def fetch(url, retries=3):
    last = None
    for i in range(retries):
        try:
            r = requests.get(url, headers=HEADERS, timeout=30)
            if r.status_code == 200:
                return r.text
            last = f"HTTP {r.status_code}"
            if r.status_code == 404:
                return None
        except requests.RequestException as e:
            last = str(e)
        time.sleep(3 * (i + 1))
    log(f"No se pudo descargar {url}: {last}")
    return None


def ng_state(page_html):
    """Devuelve el JSON que Angular incrusta en la página (<script id="ng-state">)."""
    if not page_html:
        return None
    m = re.search(r'<script id="ng-state" type="application/json">(.*?)</script>', page_html, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError:
        return None


def walk(obj):
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk(v)


def parse_dt(s):
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def fmt_dt(dt):
    d = dt.astimezone(TZ)
    return f"{DIAS[d.weekday()]} {d.day} {MESES[d.month - 1]} a las {d:%H:%M} h"


def esc(s):
    return html.escape(str(s or ""), quote=False)


# --------------------------------------------------------------------------- scraping

def first_team_matches(state_json):
    """Partidos del primer equipo masculino encontrados en el JSON de una página."""
    out = {}
    for o in walk(state_json):
        if (isinstance(o.get("slug"), str) and o.get("dateTime")
                and FIRST_TEAM_PATH in str(o.get("_path", ""))):
            out[o["slug"]] = o
    return out


def match_name(m):
    h = m.get("homeTeamName") or (m.get("homeTeam") or {}).get("shortName") or (m.get("homeTeam") or {}).get("name")
    a = m.get("awayTeamName") or (m.get("awayTeam") or {}).get("shortName") or (m.get("awayTeam") or {}).get("name")
    if h and a:
        return f"{h} - {a}"
    desc = (m.get("description") or {}).get("plaintext")
    return desc or m["slug"]


def get_matches():
    """Une los partidos del calendario y del listado de entradas, y añade el detalle de entradas."""
    matches = {}
    for url in (CALENDAR_URL, TICKETS_LIST_URL):
        st = ng_state(fetch(url))
        if st:
            matches.update(first_team_matches(st))
    if not matches:
        raise RuntimeError("No se encontraron partidos: puede que realmadrid.com haya cambiado o bloquee la conexión.")

    now = datetime.now(timezone.utc)
    result = []
    for slug, m in matches.items():
        kickoff = parse_dt(m.get("dateTime"))
        if kickoff and kickoff < now - timedelta(hours=3):
            continue  # ya jugado
        detail = m
        st = ng_state(fetch(MATCH_TICKETS_URL.format(slug=slug)))
        if st:
            for o in walk(st):
                if o.get("slug") == slug and "ticketInformation" in o:
                    detail = o
                    if o.get("ticketInformation"):
                        break
        comp = (detail.get("competition") or m.get("competition") or {}).get("name") or ""
        venue = detail.get("venue") or m.get("venue")
        venue = venue.get("name") if isinstance(venue, dict) else (venue or "")
        result.append({
            "slug": slug,
            "name": match_name(detail if detail.get("homeTeam") else m),
            "kickoff": kickoff,
            "competition": comp,
            "venue": venue,
            "home": bool(detail.get("playAsHome", m.get("playAsHome"))),
            "url": MATCH_TICKETS_URL.format(slug=slug),
            "ti": detail.get("ticketInformation") or None,
            "extra": {
                "ticketsLink": detail.get("ticketsLink"),
                "fanClubTicket": detail.get("fanClubTicket"),
                "additionalLinks": detail.get("additionalLinks") or [],
            },
        })
    result.sort(key=lambda x: x["kickoff"] or now)
    return result


def socio_sales(match):
    """Lista de ventas para socios de un partido: [{key, label, start, end, discount, link}]."""
    ti = match["ti"] or {}
    sales = {}
    for key, label in SOCIO_COLLECTIVES.items():
        c = ti.get(key)
        if isinstance(c, dict) and c.get("startDateTime"):
            sales[key] = {"key": key, "label": label, "start": parse_dt(c["startDateTime"]),
                          "end": None, "discount": c.get("discount"), "link": None}
    for slot in ti.get("purchasesSlots") or []:
        ckey = SOCIO_SLOT_IDS.get(slot.get("id"))
        if not ckey and slot.get("fanTypesAllowed") == "member" and "vip" not in str(slot.get("id")).lower():
            ckey = "slot:" + str(slot.get("id"))
        if not ckey:
            continue
        s = sales.setdefault(ckey, {"key": ckey, "label": SOCIO_COLLECTIVES.get(ckey, f"Socios ({slot.get('id')})"),
                                    "start": None, "end": None, "discount": None, "link": None})
        s["start"] = s["start"] or parse_dt(slot.get("startDateTime"))
        s["end"] = parse_dt(slot.get("endDateTime")) or s["end"]
        s["discount"] = s["discount"] or slot.get("discount")
        s["link"] = (slot.get("ticketLink") or {}).get("url") or s["link"]
    return [s for s in sales.values() if s["start"]]


def ticket_links(match):
    """Todas las URLs de entradas que publica el club para un partido."""
    urls = []
    for slot in (match.get("ti") or {}).get("purchasesSlots") or []:
        urls.append((slot.get("ticketLink") or {}).get("url"))
    extra = match.get("extra") or {}
    for x in [extra.get("ticketsLink")] + list(extra.get("additionalLinks") or []):
        urls.append(x.get("url") if isinstance(x, dict) else x)
    return [u for u in urls if isinstance(u, str) and u]


def queue_event(now=None):
    """Nombre de la cola de Queue-it de las ventas para socios: «rm2627socios» en la temporada
    2026/27 (la temporada cambia en julio). Se puede fijar con la variable QUEUE_EVENT."""
    if os.environ.get("QUEUE_EVENT"):
        return os.environ["QUEUE_EVENT"]
    now = now or datetime.now(TZ)
    y = now.year if now.month >= 7 else now.year - 1
    return f"rm{y % 100:02d}{(y + 1) % 100:02d}socios"


def presale_url(match):
    """Antes devolvía un enlace directo a la preventa, pero la web exige un enlace firmado que solo
    genera el botón «Preventa Socios» con tu sesión iniciada (ver comentario de arriba). Devuelve
    None para que el aviso lleve a la página del partido, donde se pulsa ese botón."""
    return None


def get_ticket_news():
    news = {}
    for url in NEWS_URLS:
        page = fetch(url)
        if not page:
            continue
        for m in re.finditer(r'<a[^>]+href="(/es-ES/noticias/[^"#?]+)"[^>]*>(.*?)</a>', page, re.S):
            path = m.group(1)
            title = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", m.group(2)))).strip()
            hay = (path + " " + title).lower()
            if not all(k in hay for k in NEWS_REQUIRED):
                continue
            if any(k in hay for k in NEWS_EXCLUDE):
                continue
            if path not in news or len(title) > len(news[path]):
                news[path] = title or path.rsplit("/", 1)[-1].replace("-", " ")
    return news


# --------------------------------------------------------------------------- telegram

def chat_ids():
    return [c.strip() for c in os.environ.get("TELEGRAM_CHAT_ID", "").split(",") if c.strip()]


AUTO_PREFIX = "auto|"  # callback de los botones «Compra automática»: auto|<slug del partido>


def auto_button(match):
    """Botón que pide al lanzador del PC que haga la compra automática de este partido
    (cola, los socios y «Continuar compra» hasta la página de asientos). Solo funciona con el
    lanzador abierto; el lanzador además entra solo en cada venta para socios sin pulsar nada."""
    data = AUTO_PREFIX + match["slug"]
    return ("🤖 COMPRA AUTOMÁTICA (PC)", "cb:" + data) if len(data.encode()) <= 64 else None


def _boton(t, u):
    return {"text": t, "callback_data": u[3:]} if u.startswith("cb:") else {"text": t, "url": u}


def send(text, dry_run=False, button=None):
    """button = (texto, url) o lista de (texto, url): botones que abren la URL con un toque.
    Si la url empieza por «cb:», el botón no abre nada: manda ese dato al lanzador del PC."""
    buttons = [button] if isinstance(button, tuple) else list(button or [])
    buttons = [b for b in buttons if b]
    if dry_run:
        extra = "".join(f"\n[BOTÓN: {b[0]} -> {b[1]}]" for b in buttons)
        print("\n----- AVISO -----\n" + re.sub(r"<[^>]+>", "", text) + extra + "\n-----------------")
        return True
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    ids = chat_ids()
    if not token or not ids:
        log("Faltan TELEGRAM_BOT_TOKEN o TELEGRAM_CHAT_ID")
        return False
    ok = True
    for cid in ids:
        try:
            payload = {"chat_id": cid, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True}
            if buttons:
                payload["reply_markup"] = {"inline_keyboard": [[_boton(t, u)] for t, u in buttons]}
            r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage", json=payload, timeout=30)
            if not r.ok:
                ok = False
                log("Error de Telegram:", r.status_code, r.text[:300])
        except requests.RequestException as e:
            ok = False
            log("Error de Telegram:", e)
    return ok


def match_header(m):
    where = "🏟️ Bernabéu" if m["home"] else "✈️ Fuera"
    k = fmt_dt(m["kickoff"]) if m["kickoff"] else "fecha por confirmar"
    return (f"<b>{esc(m['name'])}</b>\n{esc(m['competition'])} · {where}"
            f"{' (' + esc(m['venue']) + ')' if m['venue'] else ''}\nPartido: {k}")


def sale_line(s):
    d = f" ({s['discount']}% dto)" if s.get("discount") else ""
    return f"• {esc(s['label'])}{d}: {fmt_dt(s['start'])}"


# --------------------------------------------------------------------------- lógica principal

def load_state():
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {}


def save_state(state):
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")


def h(obj):
    return hashlib.sha1(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()[:12]


def check(dry_run=False, now=None):
    fixed_now = now
    now = now or datetime.now(timezone.utc)
    state = load_state()
    first_run = not state.get("initialized")
    notified = set(state.get("notified", []))
    seen_news = set(state.get("news", []))
    away_info = dict(state.get("away_info", {}))
    messages = []   # cada aviso: texto o (texto, (texto_botón, url))
    soon = []       # ventas que abren en los próximos minutos (para avisar en el segundo exacto)

    matches = get_matches()
    log(f"{len(matches)} partidos próximos encontrados")

    for m in matches:
        sales = socio_sales(m)
        # Enlace DIRECTO a la preventa de socios (por la cola de Queue-it). Lleva a la cola y,
        # cuando es tu turno, al formulario «Acceder» y después a elegir asientos.
        # Si el club no publica el número del evento, se usa la página del partido.
        direct = presale_url(m)
        link = direct or m["url"]
        auto = auto_button(m)
        if direct:
            buy_button = [auto, ("🎟️ PREVENTA SOCIOS (DIRECTO)", direct), ("📄 Página del partido", m["url"])]
            how = ("👉 Pulsa <b>PREVENTA SOCIOS</b>: entras directo en la cola. Cuando sea tu turno pulsa "
                   "<b>«Acceder»</b> (usuario y contraseña de socio) y luego <b>«Continuar compra»</b> para "
                   "elegir asientos y pagar. Si el enlace directo fallase, usa «Página del partido» → "
                   "«Preventa Socios». Si tienes el lanzador abierto en el PC, lo hace él solo.")
        else:
            buy_button = [("🎟️ COMPRAR DESDE MI CHROME / MÓVIL", link), auto]
            how = ("👉 <b>Para comprar, entra desde tu Chrome normal o el móvil</b> (botón de arriba), con tu "
                   "sesión de realmadrid.com iniciada, y pulsa <b>«Preventa Socios»</b>. Pasa la verificación "
                   "de seguridad y la cola.\n"
                   "1️⃣ Cuando sea tu turno, socio 1: número y contraseña → <b>«Acceder»</b>.\n"
                   "2️⃣ <b>«Añadir más Socios»</b> → socio 2: número y contraseña → <b>«Añadir»</b> "
                   "(el contador pasa a 2/4).\n"
                   "3️⃣ <b>«Continuar compra»</b> → eliges asientos y pagas.\n"
                   "💡 Guarda los dos socios en el gestor de contraseñas de Chrome y se rellenan solos.\n\n"
                   "🤖 «COMPRA AUTOMÁTICA (PC)» lo intenta con el lanzador del PC; si Cloudflare lo bloquea, "
                   "te avisa al momento para que sigas tú.")
        for s in sales:
            base = f"{m['slug']}|{s['key']}|{s['start'].isoformat()}"
            # 1) Fecha publicada
            k_ann = "ann|" + base
            if k_ann not in notified:
                notified.add(k_ann)
                if s["start"] > now:
                    messages.append((f"📢 <b>Fecha de venta para socios publicada</b>\n\n{match_header(m)}\n\n"
                                     f"{sale_line(s)}\n\n🎟️ {link}", buy_button))
            mins = int((s["start"] - now).total_seconds() // 60)
            # 2) Recordatorio (por defecto 60 min antes)
            k_rem = "rem|" + base
            k_pre = "pre|" + base
            if (REMINDER_MINUTES > 0 and k_rem not in notified and mins >= LASTCALL_MINUTES
                    and s["start"] - timedelta(minutes=REMINDER_MINUTES) <= now < s["start"]):
                notified.add(k_rem)
                messages.append((f"⏰ <b>En {mins} min abre la venta para {esc(s['label'])}</b>\n\n"
                                 f"{match_header(m)}\n\n{sale_line(s)}\n\n"
                                 f"{how}\n\n🎟️ {link}", buy_button))
            # 2b) Última llamada (por defecto 10 min antes): entrar ya e iniciar sesión
            if (LASTCALL_MINUTES > 0 and k_pre not in notified
                    and s["start"] - timedelta(minutes=LASTCALL_MINUTES) <= now < s["start"]):
                notified.add(k_pre)
                notified.add(k_rem)
                messages.append((f"🚨 <b>En {max(mins, 1)} min abre la venta para {esc(s['label'])}</b> "
                                 f"({s['start'].astimezone(TZ).strftime('%H:%M')} h)\n\n"
                                 f"{match_header(m)}\n\n"
                                 + ("👉 <b>Ten el botón PREVENTA SOCIOS a mano</b> y púlsalo justo a la hora de "
                                    "apertura (si lo abres antes, recarga en punto). Entrarás en la cola; luego "
                                    "«Acceder» y «Continuar compra». (El lanzador del PC lo hace solo.)\n\n"
                                    if direct else
                                    "👉 <b>Pulsa el botón ya</b> e inicia sesión con tu cuenta de socio. El botón "
                                    "«Preventa Socios» aparece en la página justo a la hora de apertura: recarga "
                                    "entonces y púlsalo para entrar en la cola. (El lanzador del PC lo hace solo.)\n\n")
                                 + f"🎟️ {link}", buy_button))
            # 3) Venta abierta
            k_open = "open|" + base
            still_open = s["end"] is None or now < s["end"]
            if k_open not in notified and s["start"] <= now and still_open:
                notified.update({k_open, k_rem, k_pre})
                fin = f"\nHasta: {fmt_dt(s['end'])}" if s["end"] else ""
                messages.append((f"🟢 <b>¡YA A LA VENTA para {esc(s['label'])}!</b>\n\n"
                                 f"{match_header(m)}{fin}\n\n{how}\n\n🎟️ {link}", buy_button))
            elif k_open not in notified and timedelta(0) < s["start"] - now <= timedelta(seconds=EXACT_WAIT_SECONDS):
                soon.append(s["start"])

        # 4) Partidos fuera: cualquier info de entradas nueva
        if not m["home"]:
            payload = {"ti": m["ti"], "extra": m["extra"]}
            has_info = bool(m["ti"]) or bool(m["extra"]["ticketsLink"]) or bool(m["extra"]["fanClubTicket"]) \
                or bool(m["extra"]["additionalLinks"])
            sig = h(payload) if has_info else None
            if has_info and away_info.get(m["slug"]) != sig and not sales:
                messages.append(f"✈️ <b>Hay información de entradas para un partido fuera</b>\n\n{match_header(m)}\n\n"
                                f"Revísala aquí (y en tu área de socio):\n🔗 {m['url']}")
            if sig:
                away_info[m["slug"]] = sig

    # 5) Noticias de entradas
    for path, title in get_ticket_news().items():
        if path not in seen_news:
            seen_news.add(path)
            messages.append(f"📰 <b>Noticia sobre entradas</b>\n\n{esc(title)}\n🔗 {BASE}{path}")

    if first_run:
        # Primera ejecución: no inundar con todo lo existente; mandar un resumen.
        messages = [build_status(matches, now, intro="✅ <b>Bot de entradas del Real Madrid activado</b>\n"
                                                     "Te avisaré cuando salgan entradas para socios.\n")]

    sent_ok = True
    for msg in messages:
        text, button = (msg if isinstance(msg, tuple) else (msg, None))
        sent_ok &= send(text, dry_run=dry_run, button=button)
        time.sleep(1)

    if sent_ok or dry_run:
        state.update({
            "initialized": True,
            "notified": sorted(notified)[-3000:],
            "news": sorted(seen_news)[-1000:],
            "away_info": away_info,
        })
    # Latido semanal: hace que el repo tenga actividad y GitHub no pause la tarea programada.
    hb = parse_dt(state.get("heartbeat"))
    if not hb or now - hb > timedelta(days=7):
        state["heartbeat"] = now.isoformat()
    if not dry_run:
        save_state(state)
    log(f"{len(messages)} aviso(s) {'impresos' if dry_run else 'enviados'}")
    # Si una venta abre en los próximos minutos, espera y avisa en el segundo exacto de la apertura.
    if soon and not dry_run and not first_run and fixed_now is None:
        # Empieza ~3 s antes porque descargar las páginas del club tarda unos segundos.
        opening = min(soon)
        wait = (opening - datetime.now(timezone.utc)).total_seconds() - 3
        if wait <= EXACT_WAIT_SECONDS + 5:
            log(f"La venta abre en {int(wait) + 3} s: espero para avisar en el momento exacto")
            time.sleep(max(wait, 0))
            messages += check(dry_run=dry_run, now=max(opening, datetime.now(timezone.utc)))
    return messages


def build_status(matches, now, intro=""):
    lines = [intro] if intro else []
    lines.append("📅 <b>Próximos partidos del primer equipo</b>\n")
    for m in matches:
        sales = socio_sales(m)
        lines.append(match_header(m))
        if sales:
            for s in sales:
                tag = " ✅ abierta" if s["start"] <= now and (s["end"] is None or now < s["end"]) else ""
                tag = " (cerrada)" if s["end"] and now >= s["end"] else tag
                lines.append(sale_line(s) + tag)
        elif not m["home"] and (m["ti"] or m["extra"]["ticketsLink"] or m["extra"]["fanClubTicket"]):
            lines.append("• Hay información de entradas publicada")
        else:
            lines.append("• Venta para socios: sin fecha publicada")
        lines.append("")
    return "\n".join(lines).strip()


def sale_messages(matches, now):
    """Un mensaje por partido con venta para socios abierta o por abrir, con el botón de la página
    del partido (para comprar desde tu Chrome normal o el móvil) y el de compra automática (PC)."""
    out = []
    for m in matches:
        sales = [s for s in socio_sales(m) if s["end"] is None or now < s["end"]]
        if not sales:
            continue
        abierta = any(s["start"] <= now for s in sales)
        lines = [("🟢 <b>Venta para socios ABIERTA</b>" if abierta else "🎟️ <b>Próxima venta para socios</b>"),
                 "", match_header(m), ""] + [sale_line(s) for s in sales]
        lines += ["", "🎟️ <b>Para comprar:</b> pulsa «Comprar desde mi Chrome / móvil». Con tu sesión de "
                  "realmadrid.com iniciada, pulsa «Preventa Socios», pasa la verificación y la cola, "
                  "«Acceder» con el socio 1, «Añadir más Socios / Madridistas» con el socio 2 y «Continuar "
                  "compra». Si guardas los dos socios en el gestor de contraseñas de Chrome, se rellenan solos.",
                  "", "🤖 <b>COMPRA AUTOMÁTICA (PC)</b> lo intenta con el lanzador del PC; si Cloudflare lo "
                  "bloquea, te avisa al momento para que sigas tú." + ("" if abierta else
                  " Si la venta aún no ha abierto, entra unos minutos antes.")]
        out.append(("\n".join(lines), [("🎟️ Comprar desde mi Chrome / móvil", m["url"]), auto_button(m)]))
    return out


# --------------------------------------------------------------------------- CLI

def get_chat_id():
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        sys.exit("Define TELEGRAM_BOT_TOKEN primero.")
    r = requests.get(f"https://api.telegram.org/bot{token}/getUpdates", timeout=30).json()
    chats = {}
    for u in r.get("result", []):
        msg = u.get("message") or u.get("channel_post") or {}
        c = msg.get("chat") or {}
        if c:
            chats[c["id"]] = c.get("title") or c.get("first_name") or c.get("username")
    if not chats:
        print("No hay mensajes. Abre tu bot en Telegram, pulsa Iniciar / escribe 'hola' y vuelve a ejecutar.")
    for cid, name in chats.items():
        print(f"chat_id = {cid}   ({name})")


def main():
    p = argparse.ArgumentParser(description="Avisos de entradas para socios del Real Madrid")
    p.add_argument("--dry-run", action="store_true", help="imprime los avisos en vez de enviarlos")
    p.add_argument("--loop", type=int, metavar="SEGUNDOS", help="repetir cada N segundos")
    p.add_argument("--test", action="store_true", help="enviar mensaje de prueba")
    p.add_argument("--get-chat-id", action="store_true", help="mostrar tu chat_id")
    p.add_argument("--status", action="store_true", help="enviar resumen del estado actual")
    a = p.parse_args()

    if a.get_chat_id:
        return get_chat_id()
    if a.test:
        ok = send("👋 Prueba del bot de entradas del Real Madrid: ¡funciona!", dry_run=a.dry_run)
        sys.exit(0 if ok else 1)
    if a.status:
        now = datetime.now(timezone.utc)
        matches = get_matches()
        ok = send(build_status(matches, now), dry_run=a.dry_run)
        for text, buttons in sale_messages(matches, now):
            time.sleep(1)
            ok &= send(text, dry_run=a.dry_run, button=buttons)
        sys.exit(0 if ok else 1)

    if a.loop:
        while True:
            try:
                check(dry_run=a.dry_run)
            except Exception as e:  # noqa: BLE001 - en bucle nunca nos paramos
                log("Error:", e)
            time.sleep(a.loop)
    else:
        check(dry_run=a.dry_run)


if __name__ == "__main__":
    main()
