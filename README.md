# Bot de Telegram: entradas para socios del Real Madrid

Te avisa por Telegram cuando el Real Madrid publica o abre la venta de entradas para **socios**, en partidos del primer equipo masculino, tanto en el Bernabéu como fuera.

## Qué avisos recibes

| Aviso | Cuándo llega |
|---|---|
| 📢 Fecha de venta para socios publicada | En cuanto el club publica la fecha para Socios abonados, Socios no abonados, Socios afectados UEFA, etc. |
| ⏰ Recordatorio | 60 minutos antes de que abra (se cambia con `REMINDER_MINUTES`) |
| 🟢 ¡Ya a la venta! | Cuando abre la venta, con el enlace para comprar |
| ✈️ Partido fuera | Cuando aparece información de entradas en un partido fuera de casa |
| 📰 Noticia sobre entradas | Cuando realmadrid.com publica una noticia de entradas (así anuncia el club las ventas para partidos fuera y finales) |

La primera vez que se ejecuta te manda un resumen de los próximos partidos y no repite lo que ya estaba publicado.

---

## Paso 1: crear el bot en Telegram (2 minutos)

1. En Telegram, abre **@BotFather** y escribe `/newbot`.
2. Ponle un nombre (por ejemplo `Entradas RM`) y un usuario que acabe en `bot` (por ejemplo `entradas_rm_lucifer_bot`).
3. BotFather te da un **token** del tipo `123456789:AAH...`. Guárdalo y no lo compartas.
4. Abre tu bot nuevo, pulsa **Iniciar** y escríbele `hola`.
5. Para sacar tu **chat_id**, abre en el navegador (pon tu token):
   `https://api.telegram.org/bot<TU_TOKEN>/getUpdates`
   y busca `"chat":{"id":123456789`. Ese número es tu chat_id.

## Paso 2 (opción recomendada): que funcione solo en GitHub, sin tener el PC encendido

1. Crea una cuenta en github.com si no la tienes.
2. Crea un repositorio **nuevo y público** (por ejemplo `rm-entradas-bot`). Que sea público hace que GitHub Actions sea gratis sin límite de minutos. El token **no** queda a la vista porque va en "Secrets".
3. Sube estos archivos tal cual, incluida la carpeta `.github/workflows/`.
4. En el repositorio: **Settings → Secrets and variables → Actions → New repository secret** y crea dos secretos:
   - `TELEGRAM_BOT_TOKEN` → el token de BotFather
   - `TELEGRAM_CHAT_ID` → tu chat_id (para varias personas, sepáralos con comas)
5. Ve a la pestaña **Actions**, activa los workflows si te lo pide, entra en *Vigilar entradas socios Real Madrid* y pulsa **Run workflow**. En un minuto te llegará el mensaje de bienvenida.

A partir de ahí se ejecuta solo cada 10 minutos. GitHub a veces retrasa las tareas programadas entre 5 y 15 minutos, así que el aviso de "ya a la venta" puede llegar unos minutos tarde. Para eso existe el recordatorio de 60 minutos antes.

## Opción alternativa: en tu PC o en un servidor

```bash
pip install requests
# Windows (PowerShell):
$env:TELEGRAM_BOT_TOKEN="123456789:AAH..."
$env:TELEGRAM_CHAT_ID="123456789"
# Linux/Mac:
export TELEGRAM_BOT_TOKEN="123456789:AAH..."
export TELEGRAM_CHAT_ID="123456789"

python rm_entradas_bot.py --test        # mensaje de prueba
python rm_entradas_bot.py --loop 300    # vigila cada 5 minutos mientras esté abierto
```

## Lanzador de la preventa en tu PC (entra solo en la cola)

Los avisos del bot llevan el **enlace directo a la Preventa Socios** de cada partido, con este formato:

`https://oneboxtm.queue-it.net/?c=oneboxtm&e=rm2627socios&t=https://tickets.realmadrid.com/realmadrid_liga_socios/select/<evento>`

El número del evento lo saca de la web del club, y el canal de socios lo deduce de la competición (`realmadrid_liga_socios` para LaLiga). La cola (`rm2627socios`) cambia cada temporada en julio; se puede fijar con la variable `QUEUE_EVENT`. Ese enlace te mete en la cola, igual que el botón «Preventa Socios» de la web (la página `…/presale` no se puede abrir directamente sin pasar antes por la cola). Cuando es tu turno pulsas **«Acceder»** (usuario y contraseña de socio) y **«Continuar compra»**, y ya estás eligiendo asientos. Debajo va también el botón «Página del partido», por si el enlace directo fallase en alguna competición. El lanzador hace todo esto solo en tu PC:

1. 10 minutos antes (`MINUTOS_ANTES`) abre Chrome con tu sesión de socio iniciada.
2. A la hora exacta de apertura abre el enlace directo de la preventa y entra en la cola. Si el club no publica el número del evento, pulsa «Preventa Socios» en la página del partido.
3. Cuando es tu turno valida a los socios del `.env` («Acceder» y, para cada socio extra, «Añadir más Socios / Madridistas») y luego pulsa «Continuar compra». La verificación de Cloudflare no la toca: espera a que se complete sola.
4. Te deja la ventana delante en la página de asientos (y te avisa por Telegram si lo configuras). Elegir asientos y pagar lo haces tú.

**Instalación rápida (Windows):** descarga [`instalar.bat`](https://github.com/Lucifer74-kali/rm-entradas-bot/raw/main/instalar.bat) y ábrelo con doble clic. Instala Python si falta, descarga el bot en `C:\Users\<tú>\rm-entradas-bot`, instala todo, crea el acceso directo «Lanzador Preventa RM» en el escritorio y abre Chrome para que inicies sesión.

**Instalación manual (una vez, Windows):**

```powershell
pip install -r requirements-lanzador.txt
python -m playwright install chromium
copy .env.ejemplo .env        # y rellénalo si quieres (opcional)
python lanzador_preventa.py --login
```

Con `--login` se abre un Chrome propio del lanzador: inicia sesión con tu cuenta de socio y ciérralo. La sesión queda guardada en la carpeta `perfil-chrome` y no hace falta guardar la contraseña. Si además pones `RM_EMAIL` y `RM_PASSWORD` en el `.env`, el lanzador vuelve a iniciar sesión solo cuando la sesión caduque. Para que el lanzador valide a uno o varios socios en la preventa (hasta 4 en la misma compra), pon en el `.env` `RM_SOCIO_1` y `RM_SOCIO_PASSWORD_1`, `RM_SOCIO_2` y `RM_SOCIO_PASSWORD_2`, etc. El primero entra con «Acceder» y los demás con «Añadir más Socios / Madridistas». Si aparece un captcha o un código, lo resuelves tú en la ventana y el lanzador sigue.

**Uso:** doble clic en `lanzador.bat` (o `python lanzador_preventa.py`) y déjalo abierto. Otras opciones:

- `python lanzador_preventa.py --lista`: próximas ventas para socios.
- `python lanzador_preventa.py --ahora osasuna`: abre ya la preventa de ese partido.
- `python lanzador_preventa.py --partido osasuna`: vigila solo ese partido.

`.env`, `perfil-chrome/` y `lanzador_state.json` están en `.gitignore`: tu contraseña y tu sesión nunca se suben a GitHub. El PC tiene que estar encendido y sin suspender a la hora de la venta.

## Comandos útiles

- `--test`: manda un mensaje de prueba.
- `--status`: manda un resumen de los próximos partidos y sus fechas de venta para socios.
- `--dry-run`: muestra los avisos en pantalla sin enviarlos.
- `--get-chat-id`: muestra tu chat_id (escríbele antes al bot).

## Límites conocidos

- **Partidos fuera:** el club gestiona muchas de estas ventas dentro del área privada del socio (Oficina online de Atención al Socio). El bot no entra en tu cuenta. Avisa cuando el club lo publica en la web pública: en la ficha del partido o en una noticia.
- El calendario público solo muestra el mes en curso. Los partidos de los primeros días del mes siguiente entran cuando cambia el mes, aunque las noticias de entradas se detectan igualmente.
- Si realmadrid.com cambia el diseño de su web, puede que haya que ajustar el script.
