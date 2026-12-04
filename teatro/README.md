# Bot de Telegram: entradas del Teatre Principal de Castelló («EntradasTeatro Lucifer»)

Funciona igual que el bot de entradas del Real Madrid de este repositorio, pero para las funciones del
**Teatre Principal de Castelló** (programación del IVC y su taquilla online, `taquilla.ivc.gva.es`).

## Qué avisos recibes

| Aviso | Cuándo llega |
|---|---|
| 🎭 Nueva función en la programación | El IVC añade una función que aún no está a la venta |
| 📢 Fecha de venta publicada | El IVC publica cuándo abre la venta de entradas sueltas o de abonos nuevos |
| ⏰ Mañana abre la venta | La víspera a las 20:00 (y 60 min antes si el IVC da la hora) |
| 🟢 ¡YA A LA VENTA! | La función aparece en la taquilla online, con el enlace **Comprar** directo al plano de butacas y las butacas libres |
| ⚠️ Últimas entradas | Quedan 20 butacas o menos |
| 🔴 Agotado | No queda ninguna butaca |
| 🟢 ¡VUELVE A HABER ENTRADAS! | Se libera alguna butaca de una función agotada |

El bot mira la web **cada minuto**, las 24 horas, en GitHub Actions (workflow *Teatro · Vigilar…*).
La primera vez manda un resumen de la programación y no repite lo que ya estaba publicado.

## Puesta en marcha (una sola vez)

1. En Telegram, abre **@BotFather**, escribe `/newbot`, ponle de nombre `EntradasTeatro Lucifer` y un usuario
   que acabe en `bot`. Copia el **token** que te da.
2. Abre tu bot nuevo y pulsa **Iniciar**.
3. En GitHub: **Settings → Secrets and variables → Actions → New repository secret**
   - Nombre: `TEATRO_BOT_TOKEN` · Valor: el token de BotFather.
   - (No hace falta otro chat_id: se usa el mismo `TELEGRAM_CHAT_ID` que el bot del Real Madrid, porque es tu
     usuario de Telegram. Si quieres otro destino, crea `TEATRO_CHAT_ID`.)
4. Pestaña **Actions → Teatro · Vigilar entradas… → Run workflow**. En un minuto llega el resumen de bienvenida.

## Apps EntradasTeatro (Android y Windows)

- **Android:** https://github.com/Lucifer74-kali/rm-entradas-bot/releases/download/teatro-apk/EntradasTeatro.apk
- **Windows:** https://github.com/Lucifer74-kali/rm-entradas-bot/releases/download/teatro-windows/EntradasTeatro.exe

Recogen solas el enlace del aviso «¡YA A LA VENTA!» (en el móvil, leyendo la notificación de Telegram; en el PC,
vigilando el chat del bot en una ventana de Telegram Web dentro de la app) y te avisan con el botón
**ENTRAR A COMPRAR**. Al pulsarlo entran en la función y se paran en el **plano de butacas**; si aún no se puede
comprar o está agotado, recargan solas cada 4 segundos. Las butacas y el pago los haces tú.

Para probarlas: **Actions → Teatro · Reenviar aviso o resumen → Run workflow → reenviar**.

## En tu PC (opcional)

```bash
pip install requests
export TELEGRAM_BOT_TOKEN="123456789:AAH..."
export TELEGRAM_CHAT_ID="123456789"
python teatro/teatro_bot.py --test        # mensaje de prueba
python teatro/teatro_bot.py --status      # resumen de la programación
python teatro/teatro_bot.py --dry-run     # muestra los avisos sin enviarlos
python teatro/teatro_bot.py --loop 60     # vigila cada minuto
```

## Límites conocidos

- El IVC no suele dar la hora exacta de apertura de la venta online («horario habitual»): por eso el aviso con
  el enlace llega en cuanto la función aparece en la taquilla online (como mucho ~1 minuto después).
- Solo vigila la taquilla del IVC. Si algún espectáculo de una promotora privada se vende en otra web
  (El Corte Inglés, etc.), no lo verá.
- Si el IVC cambia el diseño de su web o de la taquilla, puede que haya que ajustar el script.
