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

Los avisos del bot llevan a la **página del partido**, donde pulsas **«Preventa Socios»** con tu sesión de realmadrid.com iniciada. No existe un enlace directo fijo a la preventa: ese botón genera en el momento un enlace firmado y caducable (`tickets.realmadrid.com/verify-access?…&sign=…`) ligado a tu sesión, y cualquier enlace montado a mano da «Acceso restringido». Tras la cola pulsas **«Acceder»** y **«Continuar compra»**, y ya estás eligiendo asientos. El lanzador hace todo esto solo en tu PC:

1. 10 minutos antes (`MINUTOS_ANTES`) abre Chrome con tu sesión de socio iniciada.
2. A la hora exacta de apertura pulsa «Preventa Socios» en la página del partido y entra en la cola.
3. Cuando es tu turno valida a los socios del `.env` (socio 1 → «Acceder»; socio 2 → «Añadir más Socios / Madridistas» → «Añadir») y pulsa «Continuar compra». Va lo más rápido que deja la web (objetivo: **6 segundos** desde que aparece el formulario) y te dice por Telegram cuánto ha tardado. La cola y la verificación de seguridad de Cloudflare no las toca: en la cola te manda una captura cada 5 min. Si la verificación de Cloudflare no pasa sola en 8 s (`CLOUDFLARE_SEGUNDOS`), es que Cloudflare ha detectado que la ventana del lanzador es un navegador automático y no la dejará pasar ni marcando la casilla a mano: el lanzador cierra su ventana al momento y te manda por Telegram la página del partido para que sigas tú desde tu Chrome normal o el móvil (allí sí pasa).

**Comprar desde tu Chrome normal o el móvil (recomendado si Cloudflare bloquea el lanzador):** los avisos llevan el botón «Comprar desde mi Chrome / móvil». Con tu sesión de realmadrid.com iniciada pulsa «Preventa Socios», pasa la verificación y la cola, y valida a los dos socios («Acceder» y «Añadir más Socios / Madridistas») antes de «Continuar compra». Guarda los dos socios en el gestor de contraseñas de Chrome para que se rellenen solos.
4. Se para en la **página de zonas y asientos**, trae la ventana al frente, pita tres veces y te avisa por Telegram. **Los asientos y la compra los haces tú.** (Con `AUTO_ASIENTOS=1` elegiría los asientos solo y se pararía en la página de pago.)
5. **Graba todo el proceso** en vídeo (carpeta `grabaciones`) y te lo manda por Telegram, junto con capturas de cada paso. La grabación se corta sola al llegar a la página de pago, así lo que escribas allí (tarjeta) nunca se graba. La espera en la cola sale a cámara rápida. Para desactivarlo: `GRABAR=0`.

### Sin pulsar nada

El lanzador no necesita que pulses el aviso: lee las mismas fechas que el bot directamente de realmadrid.com (a veces antes de que te llegue el aviso, porque GitHub puede ir unos minutos tarde) y entra solo en cada venta para socios. `instalar.bat` lo deja en el **arranque de Windows**, así que basta con que el PC esté encendido, sin suspender y con sesión iniciada a la hora de la venta. Solo puede haber un lanzador abierto a la vez.

### Botón «🤖 COMPRA AUTOMÁTICA (PC)» en Telegram

Los avisos de venta para socios llevan el botón **«🤖 COMPRA AUTOMÁTICA (PC)»**. Con el lanzador abierto en el PC, al pulsarlo el lanzador abre la preventa de ese partido y hace todo el proceso de arriba hasta la página de pago (si la venta aún no ha abierto, espera y abre Chrome `MINUTOS_ANTES` minutos antes). También vale mandarle al bot el enlace de la página del partido, o reenviarle uno de sus avisos. Los botones pulsados mientras el lanzador estaba cerrado se ignoran.

Para que el bot te vuelva a mandar las ventas abiertas o próximas con ese botón: pestaña **Actions → Enviar resumen de ventas a Telegram → Run workflow**.

Desde el PC también puedes lanzarlo con `python lanzador_preventa.py --enlace <enlace del partido>`.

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

## App para el móvil (Android)

Descarga en el móvil **[PreventaRM.apk](https://github.com/Lucifer74-kali/rm-entradas-bot/releases/download/apk/PreventaRM.apk)** e instálala (Android te pedirá permitir «instalar apps de fuentes desconocidas» para el navegador o Telegram).

1. Abre **Preventa RM**, pon el nº de socio y la contraseña de los dos socios y pulsa «Guardar socios». Se guardan solo en el móvil.
2. Pulsa «Iniciar sesión en realmadrid.com» e inicia sesión con tu cuenta de socio (solo la primera vez).
3. En el aviso de Telegram pulsa **«📄 Página del partido»** y ábrelo con Preventa RM (o compártelo con la app, o pega el enlace y pulsa «ENTRAR EN LA PREVENTA»).
4. La app espera al botón «Preventa Socios» (recarga cada 4 s), entra en la cola, valida a los dos socios, pulsa «Continuar compra» y se para en la página de zonas y asientos: vibra, pita y te dice cuántos segundos ha tardado. **Los asientos y el pago los haces tú.**

Para que los enlaces de realmadrid.com se abran directamente con la app: Ajustes → Aplicaciones → Preventa RM → Abrir de forma predeterminada → Añadir enlace → `www.realmadrid.com`. Cada cambio en la carpeta `android/` vuelve a compilar la app y sustituye el APK.

## Comandos útiles

- `--test`: manda un mensaje de prueba.
- `--status`: manda un resumen de los próximos partidos y, por cada venta para socios abierta o próxima, un mensaje con el botón «COMPRA AUTOMÁTICA (PC)».
- `--dry-run`: muestra los avisos en pantalla sin enviarlos.
- `--get-chat-id`: muestra tu chat_id (escríbele antes al bot).

## Límites conocidos

- **Partidos fuera:** el club gestiona muchas de estas ventas dentro del área privada del socio (Oficina online de Atención al Socio). El bot no entra en tu cuenta. Avisa cuando el club lo publica en la web pública: en la ficha del partido o en una noticia.
- El calendario público solo muestra el mes en curso. Los partidos de los primeros días del mes siguiente entran cuando cambia el mes, aunque las noticias de entradas se detectan igualmente.
- Si realmadrid.com cambia el diseño de su web, puede que haya que ajustar el script.
