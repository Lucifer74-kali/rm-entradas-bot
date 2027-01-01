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
  🔄 Próximos partidos: información actualizada (partido nuevo, cambio de fecha/hora o de fechas de venta)

Uso:
  python rm_entradas_bot.py                 # una pasada (lo que hace GitHub Actions)
  python rm_entradas_bot.py --loop 60       # en bucle cada 60 s (para tu PC/servidor)
  python rm_entradas_bot.py --dry-run       # imprime los avisos en vez de enviarlos
  python rm_entradas_bot.py --test          # manda un mensaje de prueba a Telegram
  python rm_entradas_bot.py --get-chat-id   # te dice tu chat_id (escríbele antes al bot)
  python rm_entradas_bot.py --status        # manda un resumen de lo que hay ahora mismo

Variables de entorno:
  TELEGRAM_BOT_TOKEN   token que te da @BotFather
  TELEGRAM_OWNER_ID    chat_id del propietario: el bot es privado y SOLO le escribe a él
                       (por defecto 854134820; cualquier otro chat_id se ignora)
  TELEGRAM_CHAT_ID     (antiguo) se ignora salvo que coincida con el propietario
  REMINDER_MINUTES     minutos de antelación del aviso con el enlace de compra (por defecto 60; 0 = sin aviso)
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
from zoneinfo import ZoneInfo

import requests

BASE = "https://www.realmadrid.com"
CALENDAR_URL = BASE + "/es-ES/calendario?filter-football=primer-equipo-masculino&filter-basketball="
TICKETS_LIST_URL = BASE + "/es-ES/entradas?filter-tickets=vip;general&filter-football=primer-equipo-masculino"
# Datos del calendario para cualquier rango de fechas. Las páginas de arriba solo traen el mes en curso, y el club
# abre la preventa de socios 2-4 semanas antes: sin esto se perdían las ventas de los partidos del mes siguiente.
AGENDA_URL = ("https://publish.realmadrid.com/graphql/execute.json/realmadridmastersite/diaryV2"
              "%3BfromDate={desde}T00:00:00.000Z%3BtoDate={hasta}T23:59:00.000Z"
              "%3Balang=/content/dam/portals/realmadrid-com/es-es/sports/")
DIAS_AGENDA = 75
MATCH_TICKETS_URL = BASE + "/es-ES/futbol/partidos/entradas/{slug}"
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
    "generalPublicCollective": "Público en general",
}
# Mismos colectivos, tal y como aparecen en purchasesSlots[].id
SOCIO_SLOT_IDS = {
    "seasonTicketHolders": "seasonTicketHoldersCollective",
    "clubMembers": "clubMembersCollective",
    "members": "membersCollective",
    "affectedUefa": "affectedUefaCollective",
    "awardedMembers": "awardedMembersCollective",
    "generalPublic": "generalPublicCollective",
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
# Si el aviso de REMINDER_MINUTES antes toca dentro de los próximos ESPERA_MAX_MIN minutos, la pasada
# espera hasta ese minuto exacto para mandarlo (el vigilante de GitHub ejecuta el bot cada minuto).
ESPERA_MAX_MIN = int(os.environ.get("ESPERA_MAX_MIN", "2"))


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


def agenda():
    """Partidos del primer equipo de los próximos DIAS_AGENDA días (incluidos los de los meses siguientes)."""
    hoy = datetime.now(timezone.utc).date()
    page = fetch(AGENDA_URL.format(desde=hoy - timedelta(days=1), hasta=hoy + timedelta(days=DIAS_AGENDA)))
    try:
        return first_team_matches(json.loads(page)) if page else {}
    except json.JSONDecodeError:
        return {}


def get_matches():
    """Partidos próximos del calendario del club, con el detalle de entradas de cada uno."""
    matches = agenda()
    if not matches:   # respaldo: las páginas de la web (solo el mes en curso)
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
        url = (slot.get("ticketLink") or {}).get("url")
        if url:
            s["link"] = url
            s["securized"] = bool(slot.get("securized"))  # True = el club crea un enlace personal al pulsar
    return [s for s in sales.values() if s["start"]]


def tipo_venta(s):
    return "publico" if s["key"] == "generalPublicCollective" else "socios"


def enlace_directo(m):
    """Página de compra del partido (https://tickets.realmadrid.com/<canal>/select/<id>), nunca la de VIP.

    Es la misma para todas las ventas de aforo general: en la preventa de socios pide nº de socio y contraseña
    («Área exclusiva Socio / Madridista») y en la venta a público en general enseña el mapa de asientos.
    """
    ti = m["ti"] or {}
    urls = [ti.get("ticketsLink")]
    urls += [(x.get("ticketLink") or {}).get("url") for x in ti.get("purchasesSlots") or []
             if "vip" not in str(x.get("id")).lower()]
    for u in urls:
        r = re.match(r"https://tickets\.realmadrid\.com/[a-z0-9_]+/select/\d+", str(u or "").strip())
        if r:
            return r.group(0)
    return None


def lineas_compra(m, s):
    """Líneas «Comprar» del aviso.

    En las ventas de socios van dos enlaces: el directo, para tocarlo, y la página del partido, que es la que usa
    EntradasRM para entrar sola. El directo va sin «https://» (Telegram lo enlaza igual) para que las versiones
    ya instaladas de EntradasRM no lo confundan con el suyo.
    """
    enlace = enlace_compra(m, s)
    directo = enlace_directo(m)
    if enlace.startswith("https://tickets.") or not directo or s["key"] == "seasonTicketHoldersCollective":
        return f"🎟️ Comprar: {enlace}"
    nota = "" if tipo_venta(s) == "publico" else "\n(te pedirá tu nº de socio y contraseña)"
    return f"🎟️ Comprar: {directo.removeprefix('https://')}{nota}\n\n🤖 Para EntradasRM: {enlace}"


def enlace_compra(m, s):
    """Enlace que usa EntradasRM para ESTA venta de ESTE partido.

    - Venta con enlace directo de compra publicado por el club (público en general):
      https://tickets.realmadrid.com/realmadrid_futbol/select/<id del partido>
    - Preventa de socios: el club crea un enlace personal para cada socio al pulsar «Preventa Socios»
      con la sesión iniciada, así que va la página del partido marcada con ?venta=socios (EntradasRM
      pulsa ese botón sola).
    """
    link = (s.get("link") or "").strip()
    if link.startswith("https://tickets.realmadrid.com/") and not s.get("securized") \
            and "verify-access" not in link:
        return link
    return f"{m['url']}?venta={tipo_venta(s)}"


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

# Bot PRIVADO: los avisos solo van al chat del propietario. Aunque otra persona encuentre el bot y
# pulse «Iniciar», nunca recibe nada (el bot no contesta a nadie). Se puede cambiar con TELEGRAM_OWNER_ID.
PROPIETARIO = os.environ.get("TELEGRAM_OWNER_ID", "").strip() or "854134820"


def chat_ids():
    otros = [c.strip() for c in os.environ.get("TELEGRAM_CHAT_ID", "").split(",")
             if c.strip() and c.strip() != PROPIETARIO]
    if otros:
        log(f"Bot privado: se ignoran {len(otros)} chat_id que no son del propietario")
    return [PROPIETARIO]


def send(text, dry_run=False):
    if dry_run:
        print("\n----- AVISO -----\n" + re.sub(r"<[^>]+>", "", text) + "\n-----------------")
        return True
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    ids = chat_ids()
    if not token or not ids:
        log("Faltan TELEGRAM_BOT_TOKEN o TELEGRAM_CHAT_ID")
        return False
    ok = True
    for cid in ids:
        try:
            r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                              json={"chat_id": cid, "text": text, "parse_mode": "HTML",
                                    "disable_web_page_preview": True}, timeout=30)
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
    return (f"⚽ <b>{esc(m['name'])}</b>\n{esc(m['competition'])} · {where}"
            f"{' (' + esc(m['venue']) + ')' if m['venue'] else ''}\nPartido: {k}")


def es_publico(s):
    """Venta a público en general (en su aviso no se indica el «Hasta»)."""
    return bool(re.search(r"p[uú]blico", s.get("label") or "", re.I))


def sale_line(s):
    d = f" ({s['discount']}% dto)" if s.get("discount") else ""
    return f"• {esc(s['label'])}{d}: {fmt_dt(s['start'])}"


# --------------------------------------------------------------------------- lista de próximos eventos
# Cuando cambia la información de los próximos eventos (uno nuevo, uno que desaparece de la web, otra fecha u
# hora del evento o de su venta), el bot manda «🔄 … información actualizada» con lo que ha cambiado y la lista
# completa. Para no avisar por un fallo puntual de la web, el cambio tiene que verse en dos lecturas seguidas.
# Las líneas de venta dejan de contar cuando la venta ya ha abierto (de eso ya avisa «¡YA A LA VENTA!»).

def _fecha_lista(s):
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00")) if s else None
    except ValueError:
        return None
    return d.replace(tzinfo=timezone.utc) if d and not d.tzinfo else d


def entrada_lista(nombre, fecha, lineas):
    """Un evento de la lista: nombre, fecha (para quitarlo cuando pase) y líneas [(texto, caduca)].
    El texto ya va escapado y sin etiquetas; «caduca» es cuándo deja de contar la línea (None = nunca)."""
    return {"n": nombre, "f": fecha.isoformat() if fecha else "",
            "l": [[t, c.isoformat() if c else ""] for t, c in lineas]}


def lista_viva(lista, now):
    """{id: (fecha, nombre, líneas vigentes)} sin los eventos ya pasados ni las líneas caducadas."""
    out = {}
    for k, e in (lista or {}).items():
        f = _fecha_lista(e.get("f"))
        if f and f <= now:
            continue
        vivas = []
        for t, c in e.get("l", []):
            fc = _fecha_lista(c)
            if not c or (fc and fc > now):
                vivas.append(t)
        out[k] = (e.get("f") or "9999", e.get("n") or k, tuple(vivas))
    return out


def mensaje_lista(antes, ahora, titulo):
    def orden(claves, d):
        return sorted(claves, key=lambda k: (d[k][0], d[k][1]))

    nuevos = [k for k in ahora if k not in antes]
    cambiados = [k for k in ahora if k in antes and ahora[k][1:] != antes[k][1:]]
    quitados = [k for k in antes if k not in ahora]
    lineas = [f"🔄 <b>{titulo}: información actualizada</b>", ""]
    for k in orden(nuevos, ahora):
        lineas.append(f"🆕 <b>{esc(ahora[k][1])}</b>")
        lineas += [f"   {t}" for t in ahora[k][2]]
    for k in orden(cambiados, ahora):
        _, n, ls = ahora[k]
        _, n0, ls0 = antes[k]
        lineas.append(f"✏️ <b>{esc(n)}</b>" + (f" (antes «{esc(n0)}»)" if n0 != n else ""))
        lineas += [f"   ➖ <s>{t}</s>" for t in ls0 if t not in ls]
        lineas += [f"   ➕ {t}" for t in ls if t not in ls0]
    for k in orden(quitados, antes):
        lineas.append(f"🗑️ <b>{esc(antes[k][1])}</b>: ya no aparece en la web")
    lineas += ["", f"📋 <b>{titulo} (lista completa)</b>"]
    for k in orden(ahora, ahora):
        lineas.append(f"• <b>{esc(ahora[k][1])}</b>")
        lineas += [f"   {t}" for t in ahora[k][2]]
    return "\n".join(lineas)


def cambios_lista(state, actual, now, titulo):
    """Mensaje con los cambios en la lista de próximos eventos, o None si no hay (o aún no se han confirmado)."""
    if "lista" not in state:
        state["lista"] = actual    # primera vez: se guarda sin avisar
        return None
    antes, ahora = lista_viva(state["lista"], now), lista_viva(actual, now)
    if antes == ahora:
        state.pop("lista_pend", None)
        return None
    firma = hashlib.sha1(json.dumps(sorted(ahora.items()), ensure_ascii=False).encode()).hexdigest()[:12]
    if state.get("lista_pend") != firma:
        state["lista_pend"] = firma   # se confirma en la próxima lectura
        return None
    return mensaje_lista(antes, ahora, titulo)


def guardar_lista(state, actual):
    state["lista"] = actual
    state.pop("lista_pend", None)


def trozos(text, limite=3900):
    """Telegram no admite mensajes de más de 4096 caracteres: se parten por líneas (cada línea cierra sus etiquetas)."""
    out, actual = [], ""
    for linea in text.split("\n"):
        if actual and len(actual) + len(linea) + 1 > limite:
            out.append(actual)
            actual = linea
        else:
            actual = f"{actual}\n{linea}" if actual else linea
    if actual:
        out.append(actual)
    return out


def enviar_largo(text, dry_run=False):
    ok = True
    for t in trozos(text):
        ok &= send(t, dry_run=dry_run)
        time.sleep(0.5)
    return ok

def lista_partidos(matches):
    """Foto de los próximos partidos para el aviso «🔄 información actualizada»."""
    out = {}
    for m in matches:
        where = "Bernabéu" if m["home"] else "Fuera" + (f" ({m['venue']})" if m["venue"] else "")
        k = fmt_dt(m["kickoff"]) if m["kickoff"] else "fecha por confirmar"
        lineas = [(esc(f"📅 {k} · {m['competition']} · {where}"), None)]
        sales = socio_sales(m)
        for s in sorted(sales, key=lambda x: x["start"]):
            d = f" ({s['discount']}% dto)" if s.get("discount") else ""
            lineas.append((esc(f"🗓️ Venta {s['label']}{d}: {fmt_dt(s['start'])}"), s["start"]))
        if not sales and not m["home"] and (m["ti"] or m["extra"]["ticketsLink"] or m["extra"]["fanClubTicket"]):
            lineas.append(("ℹ️ Hay información de entradas publicada", None))
        out[m["slug"]] = entrada_lista(m["name"], m["kickoff"], lineas)
    return out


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


def aviso_previo(m, s, now):
    """Aviso con el enlace de compra unos minutos antes de que abra la venta."""
    mins = max(1, round((s["start"] - now).total_seconds() / 60))
    espera = (f"\n(hasta las {s['start'].astimezone(TZ):%H:%M} h te saldrá el formulario de Socios y Madridistas. "
              "EntradasRM entra sola a esa hora; si vas por el navegador, recarga la página)") if es_publico(s) else ""
    return (f"🟢 <b>¡YA A LA VENTA para {esc(s['label'])}!</b>\n"
            f"⏰ Abre en {mins} min\n\n"
            f"{match_header(m)}\n\n{sale_line(s)}\n\n{lineas_compra(m, s)}{espera}")


def check(dry_run=False, now=None):
    now = now or datetime.now(timezone.utc)
    state = load_state()
    first_run = not state.get("initialized")
    notified = set(state.get("notified", []))
    seen_news = set(state.get("news", []))
    away_info = dict(state.get("away_info", {}))
    messages = []
    pendientes = []  # avisos de «1 hora antes» que tocan dentro de poco: (hora, clave, partido, venta)

    matches = get_matches()
    log(f"{len(matches)} partidos próximos encontrados")

    for m in matches:
        sales = socio_sales(m)
        for s in sales:
            base = f"{m['slug']}|{s['key']}|{s['start'].isoformat()}"
            # 1) Fecha publicada
            k_ann = "ann|" + base
            if k_ann not in notified:
                notified.add(k_ann)
                if s["start"] > now:
                    messages.append(f"📢 <b>Fecha de venta para {esc(s['label'])} publicada</b>\n\n{match_header(m)}\n\n"
                                    f"{sale_line(s)}\n\n🔗 {m['url']}"
                                    "\n(aún no se puede comprar: el enlace de compra te llega "
                                    f"{REMINDER_MINUTES} min antes de que abra)")
            # 2) Recordatorio
            k_rem = "rem|" + base
            aviso_at = s["start"] - timedelta(minutes=REMINDER_MINUTES)
            if REMINDER_MINUTES > 0 and k_rem not in notified and now < s["start"]:
                if aviso_at <= now:
                    notified.add(k_rem)
                    messages.append(aviso_previo(m, s, now))
                elif aviso_at <= now + timedelta(minutes=ESPERA_MAX_MIN):
                    pendientes.append((aviso_at, k_rem, m, s))
            # 3) Venta abierta
            k_open = "open|" + base
            still_open = s["end"] is None or now < s["end"]
            if k_open not in notified and s["start"] <= now and still_open:
                notified.add(k_open)
                notified.add(k_rem)
                fin = f"\nHasta: {fmt_dt(s['end'])}" if s["end"] and not es_publico(s) else ""
                messages.append(f"🟢 <b>¡YA A LA VENTA para {esc(s['label'])}!</b>\n\n{match_header(m)}{fin}\n\n"
                                f"{lineas_compra(m, s)}")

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

    # 6) Cambios en la lista de próximos partidos
    actual = lista_partidos(matches)
    msg_lista = None if first_run else cambios_lista(state, actual, now, "Próximos partidos")

    if first_run:
        guardar_lista(state, actual)
        # Primera ejecución: no inundar con todo lo existente; mandar un resumen.
        messages = [build_status(matches, now, intro="✅ <b>Bot de entradas del Real Madrid activado</b>\n"
                                                     "Te avisaré cuando salgan entradas para socios.\n")]

    sent_ok = True
    for msg in messages:
        sent_ok &= send(msg, dry_run=dry_run)
        time.sleep(1)
    if msg_lista and enviar_largo(msg_lista, dry_run=dry_run):
        guardar_lista(state, actual)
        messages.append(msg_lista)

    # Avisos de «1 hora antes» que tocan dentro de poco: se espera al minuto exacto y se mandan.
    for aviso_at, k_rem, m, s in sorted(pendientes, key=lambda x: x[0]):
        falta = (aviso_at - datetime.now(timezone.utc)).total_seconds()
        if falta > 0 and not dry_run:
            log(f"Espero {int(falta)} s para avisar {REMINDER_MINUTES} min antes de {m['name']} ({s['label']})")
            time.sleep(falta)
        msg = aviso_previo(m, s, datetime.now(timezone.utc) if not dry_run else aviso_at)
        if send(msg, dry_run=dry_run):
            notified.add(k_rem)
            messages.append(msg)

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


def reenviar(tipo, dry_run=False):
    """Vuelve a mandar el aviso «¡YA A LA VENTA!» del próximo partido (para probar EntradasRM)."""
    buscado = re.compile(r"no abonados" if tipo == "socios" else r"p[uú]blico", re.I)
    for m in get_matches():
        for s in socio_sales(m):
            if buscado.search(s["label"]):
                fin = f"\nHasta: {fmt_dt(s['end'])}" if s["end"] and not es_publico(s) else ""
                msg = (f"🟢 <b>¡YA A LA VENTA para {esc(s['label'])}!</b>\n"
                       f"🔁 Reenvío del aviso para probar EntradasRM\n\n{match_header(m)}\n\n"
                       f"{sale_line(s)}{fin}\n\n{lineas_compra(m, s)}")
                return send(msg, dry_run=dry_run)
    log("No hay ninguna venta de ese tipo en los próximos partidos")
    return False


def main():
    p = argparse.ArgumentParser(description="Avisos de entradas para socios del Real Madrid")
    p.add_argument("--dry-run", action="store_true", help="imprime los avisos en vez de enviarlos")
    p.add_argument("--loop", type=int, metavar="SEGUNDOS", help="repetir cada N segundos")
    p.add_argument("--test", action="store_true", help="enviar mensaje de prueba")
    p.add_argument("--get-chat-id", action="store_true", help="mostrar tu chat_id")
    p.add_argument("--status", action="store_true", help="enviar resumen del estado actual")
    p.add_argument("--reenviar", choices=["socios", "publico"],
                   help="volver a mandar el aviso «¡YA A LA VENTA!» (socios no abonados o público en general)")
    a = p.parse_args()

    if a.reenviar:
        sys.exit(0 if reenviar(a.reenviar, dry_run=a.dry_run) else 1)

    if a.get_chat_id:
        return get_chat_id()
    if a.test:
        ok = send("👋 Prueba del bot de entradas del Real Madrid: ¡funciona!", dry_run=a.dry_run)
        sys.exit(0 if ok else 1)
    if a.status:
        now = datetime.now(timezone.utc)
        ok = send(build_status(get_matches(), now), dry_run=a.dry_run)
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
