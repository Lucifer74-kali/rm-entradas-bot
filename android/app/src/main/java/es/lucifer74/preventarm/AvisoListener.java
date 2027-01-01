package es.lucifer74.preventarm;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Build;
import android.os.Bundle;
import android.os.Parcelable;
import android.service.notification.NotificationListenerService;
import android.service.notification.StatusBarNotification;

import java.util.ArrayList;
import java.util.List;

/**
 * Lee las notificaciones de Telegram en el móvil. Cuando llega el aviso «¡YA A LA VENTA para Socios no
 * abonados!» o «¡YA A LA VENTA para Público en general!» del bot, copia el enlace del partido en la app
 * y ENTRA SOLA en la preventa (como si pulsaras «ENTRAR EN LA PREVENTA»). Si Android no la deja abrirse
 * sola, la notificación se abre a pantalla completa y lleva el botón de reserva. No guarda ningún otro mensaje.
 */
public class AvisoListener extends NotificationListenerService {
    static final String CANAL = "avisos";
    static final int ID_NOTIF = 74;
    private static final long DUPLICADO_MS = 3 * 3600 * 1000L;

    /** Si Android desconecta el lector de avisos (ahorro de energía, actualización…), se vuelve a conectar. */
    @Override
    public void onListenerDisconnected() {
        super.onListenerDisconnected();
        try { requestRebind(new ComponentName(this, AvisoListener.class)); } catch (Exception ignored) { }
    }

    @Override
    public void onNotificationPosted(StatusBarNotification sbn) {
        if (sbn == null || getPackageName().equals(sbn.getPackageName())) return;
        boolean telegram = sbn.getPackageName().contains("telegram") || sbn.getPackageName().contains("challegram");
        if (telegram) Prefs.get(this).edit().putLong("visto_ts", System.currentTimeMillis()).apply();
        long ahora = System.currentTimeMillis();
        // Del más nuevo al más antiguo: entra en el primero que no se haya usado ya.
        List<LectorAvisos.Aviso> todos = avisos(sbn.getNotification(), ahora);
        for (LectorAvisos.Aviso a : todos) {
            if (ahora - Prefs.get(this).getLong("aviso_visto|" + a.clave(), 0) < DUPLICADO_MS) continue;
            String nombre = a.nombre.isEmpty() ? partido(a.url) : a.nombre;
            SharedPreferences.Editor ed = Prefs.get(this).edit();
            for (LectorAvisos.Aviso t : todos) ed.putLong("aviso_visto|" + t.clave(), ahora);  // los anteriores ya no cuentan
            ed.putString("aviso_url", a.url)
                    .putString("aviso_tipo", a.tipo)
                    .putString("aviso_partido", nombre)
                    .putLong("aviso_ts", ahora)
                    .putBoolean("aviso_usado", false)
                    .putString("ultimo", a.url)
                    .apply();
            entrarSola(this, a.url, a.tipo, nombre, a.abre);
            return;
        }
    }

    /** Abre el partido y arranca el automático sin pulsar nada; si no se puede, notificación con el botón. */
    static void entrarSola(Context c, String url, String tipo, String nombre, long abre) {
        BrowserActivity b = BrowserActivity.ocupada();
        if (b != null && b.esDe(url, "publico".equals(tipo) || Prefs.esPublico(url))) {
            // Ya está dentro de esta misma venta. Si estás eligiendo asientos no se toca nada; si aún espera
            // o está en la cola, se trae delante SIN recargar, para no perder el sitio.
            if (b.enTusManos()) return;
            b.ponerApertura(abre);
        } else if (b != null) {
            notificar(c, url, tipo, nombre, abre, false, true);  // ocupada con otro partido: solo avisa, con su botón
            return;
        }
        boolean abierta = Lanzador.abrir(c, intentEntrar(c, url, tipo, abre), "🎟️ EntradasRM: entrando en la venta…");
        notificar(c, url, tipo, nombre, abre, abierta, false);
    }

    static Intent intentEntrar(Context c, String url, String tipo, long abre) {
        return new Intent(c, BrowserActivity.class)
                .putExtra("url", url).putExtra("auto", true).putExtra("publico", "publico".equals(tipo) || Prefs.esPublico(url))
                .putExtra("desdeAviso", true).putExtra("abre", abre)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
    }

    /** Avisos de la notificación, del más nuevo al más antiguo, sin los mensajes de hace más de 3 horas. */
    private static List<LectorAvisos.Aviso> avisos(Notification n, long ahora) {
        List<LectorAvisos.Aviso> out = new ArrayList<>();
        if (n == null || n.extras == null) return out;
        Bundle e = n.extras;
        Parcelable[] msgs = e.getParcelableArray(Notification.EXTRA_MESSAGES);
        if (msgs != null && msgs.length > 0) {  // lo normal en Telegram: cada mensaje por separado, con su hora
            for (int i = msgs.length - 1; i >= 0; i--) {
                if (!(msgs[i] instanceof Bundle)) continue;
                Bundle b = (Bundle) msgs[i];
                long hora = b.getLong("time", 0);
                if (hora > 0 && ahora - hora > DUPLICADO_MS) continue;
                CharSequence c = b.getCharSequence("text");
                if (c != null) out.addAll(LectorAvisos.leer(c.toString(), Prefs.URL, hora, ahora));
            }
            return out;
        }
        for (String k : new String[]{Notification.EXTRA_BIG_TEXT, Notification.EXTRA_TEXT}) {
            CharSequence c = e.getCharSequence(k);
            if (c != null) out.addAll(LectorAvisos.leer(c.toString(), Prefs.URL, 0, ahora));
        }
        CharSequence[] lineas = e.getCharSequenceArray(Notification.EXTRA_TEXT_LINES);
        if (lineas != null) for (CharSequence c : lineas) if (c != null) out.addAll(LectorAvisos.leer(c.toString(), Prefs.URL, 0, ahora));
        return out;
    }

    static String partido(String url) {
        int i = url.indexOf("/entradas/");
        if (i < 0) return "Partido";  // enlace directo de compra (tickets.realmadrid.com): sin nombre en la URL
        String s = url.substring(i + 10).replaceAll("\\?.*$", "").replaceAll("(-\\d+)+$", "");
        StringBuilder sb = new StringBuilder();
        for (String p : s.split("-")) {
            if (p.isEmpty()) continue;
            if (sb.length() > 0) sb.append(' ');
            sb.append(Character.toUpperCase(p.charAt(0))).append(p.substring(1));
        }
        return sb.toString();
    }

    static String etiqueta(String tipo) { return "publico".equals(tipo) ? "Público en general" : "Socios no abonados"; }

    static void crearCanal(Context c) {
        if (Build.VERSION.SDK_INT < 26) return;
        NotificationChannel ch = new NotificationChannel(CANAL, "Enlace de compra", NotificationManager.IMPORTANCE_HIGH);
        ch.setDescription("Aviso cuando EntradasRM recoge el enlace de una venta");
        ch.enableVibration(true);
        c.getSystemService(NotificationManager.class).createNotificationChannel(ch);
    }

    /**
     * Notificación del aviso. Si la app ya se ha abierto sola, solo informa. Si no, se abre a pantalla completa
     * (con la pantalla apagada o bloqueada entra sola) y lleva el botón «ENTRAR EN LA PREVENTA» de reserva.
     * Con soloAvisar (estás con otro partido) nunca se abre sola: solo la notificación y el botón.
     */
    static void notificar(Context c, String url, String tipo, String nombre, long abre, boolean abierta, boolean soloAvisar) {
        crearCanal(c);
        int fl = PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= 23 ? PendingIntent.FLAG_IMMUTABLE : 0);

        Intent entrar = intentEntrar(c, url, tipo, abre);
        PendingIntent piEntrar = PendingIntent.getActivity(c, 1, entrar, fl);
        PendingIntent piApp = PendingIntent.getActivity(c, 2,
                new Intent(c, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP), fl);

        Notification.Builder b = Build.VERSION.SDK_INT >= 26 ? new Notification.Builder(c, CANAL) : new Notification.Builder(c);
        b.setSmallIcon(R.drawable.ic_launcher)
                .setContentTitle(abierta ? "🤖 EntradasRM ha entrado sola en la venta" : "🎟️ Enlace copiado en EntradasRM")
                .setContentText(nombre + " · " + etiqueta(tipo))
                .setContentIntent(abierta ? piEntrar : piApp)
                .setAutoCancel(true)
                .setCategory(abierta ? Notification.CATEGORY_EVENT : Notification.CATEGORY_ALARM);
        if (!abierta) {
            b.addAction(new Notification.Action.Builder(null, "ENTRAR EN LA PREVENTA", piEntrar).build());
            if (!soloAvisar) b.setFullScreenIntent(piEntrar, true);  // con la pantalla apagada o bloqueada se abre sola
        }
        if (Build.VERSION.SDK_INT < 26) b.setPriority(Notification.PRIORITY_HIGH).setDefaults(Notification.DEFAULT_ALL);
        try {
            c.getSystemService(NotificationManager.class).notify(ID_NOTIF, b.build());
        } catch (SecurityException ignored) { /* sin permiso de notificaciones: el enlace queda igualmente en la app */ }
    }
}
