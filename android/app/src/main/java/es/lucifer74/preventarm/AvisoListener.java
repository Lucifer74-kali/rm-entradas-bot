package es.lucifer74.preventarm;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.os.Bundle;
import android.os.Parcelable;
import android.service.notification.NotificationListenerService;
import android.service.notification.StatusBarNotification;

import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Lee las notificaciones de Telegram en el móvil. Cuando llega el aviso «¡YA A LA VENTA para Socios no
 * abonados!» o «¡YA A LA VENTA para Público en general!» del bot, copia el enlace del partido en la app
 * y muestra una notificación con el botón «ENTRAR EN LA PREVENTA». No guarda ningún otro mensaje.
 */
public class AvisoListener extends NotificationListenerService {
    static final String CANAL = "avisos";
    static final int ID_NOTIF = 74;
    static final Pattern AVISO = Pattern.compile("YA A LA VENTA para\\s+(Socios no abonados|P[uú]blico en general)",
            Pattern.CASE_INSENSITIVE);
    static final Pattern NOMBRE = Pattern.compile("⚽\\s*([^\\n]+)");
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
        String texto = textos(sbn.getNotification());
        Matcher m = AVISO.matcher(texto);
        String url = Prefs.buscarUrl(texto);
        if (!m.find() || url == null) return;

        String tipo = m.group(1).toLowerCase().startsWith("p") ? "publico" : "socios";
        Matcher n = NOMBRE.matcher(texto);
        String nombre = n.find() ? n.group(1).trim() : partido(url);
        String clave = url + "|" + tipo;
        long ahora = System.currentTimeMillis();
        if (clave.equals(Prefs.s(this, "aviso_clave")) && ahora - Prefs.get(this).getLong("aviso_ts", 0) < DUPLICADO_MS) return;

        Prefs.get(this).edit()
                .putString("aviso_clave", clave)
                .putString("aviso_url", url)
                .putString("aviso_tipo", tipo)
                .putString("aviso_partido", nombre)
                .putLong("aviso_ts", ahora)
                .putBoolean("aviso_usado", false)
                .putString("ultimo", url)
                .apply();
        notificar(this, url, tipo, nombre);
    }

    /** Junta todo el texto de la notificación (Telegram usa el estilo de mensajes). */
    private static String textos(Notification n) {
        if (n == null || n.extras == null) return "";
        Bundle e = n.extras;
        StringBuilder sb = new StringBuilder();
        for (String k : new String[]{Notification.EXTRA_TITLE, Notification.EXTRA_TEXT, Notification.EXTRA_BIG_TEXT}) {
            CharSequence c = e.getCharSequence(k);
            if (c != null) sb.append(c).append('\n');
        }
        CharSequence[] lineas = e.getCharSequenceArray(Notification.EXTRA_TEXT_LINES);
        if (lineas != null) for (CharSequence c : lineas) sb.append(c).append('\n');
        Parcelable[] msgs = e.getParcelableArray(Notification.EXTRA_MESSAGES);
        if (msgs != null) for (Parcelable p : msgs) {
            if (p instanceof Bundle) {
                CharSequence c = ((Bundle) p).getCharSequence("text");
                if (c != null) sb.append(c).append('\n');
            }
        }
        return sb.toString();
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

    /** Notificación con el botón «ENTRAR EN LA PREVENTA» (abre el partido y arranca el automático). */
    static void notificar(Context c, String url, String tipo, String nombre) {
        crearCanal(c);
        int fl = PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= 23 ? PendingIntent.FLAG_IMMUTABLE : 0);

        Intent entrar = new Intent(c, BrowserActivity.class)
                .putExtra("url", url).putExtra("auto", true).putExtra("publico", "publico".equals(tipo) || Prefs.esPublico(url))
                .putExtra("desdeAviso", true)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        PendingIntent piEntrar = PendingIntent.getActivity(c, 1, entrar, fl);
        PendingIntent piApp = PendingIntent.getActivity(c, 2,
                new Intent(c, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP), fl);

        Notification.Builder b = Build.VERSION.SDK_INT >= 26 ? new Notification.Builder(c, CANAL) : new Notification.Builder(c);
        b.setSmallIcon(R.drawable.ic_launcher)
                .setContentTitle("🎟️ Enlace copiado en EntradasRM")
                .setContentText(nombre + " · " + etiqueta(tipo))
                .setContentIntent(piApp)
                .setAutoCancel(true)
                .setCategory(Notification.CATEGORY_EVENT)
                .addAction(new Notification.Action.Builder(null, "ENTRAR EN LA PREVENTA", piEntrar).build());
        if (Build.VERSION.SDK_INT < 26) b.setPriority(Notification.PRIORITY_HIGH).setDefaults(Notification.DEFAULT_ALL);
        try {
            c.getSystemService(NotificationManager.class).notify(ID_NOTIF, b.build());
        } catch (SecurityException ignored) { /* sin permiso de notificaciones: el enlace queda igualmente en la app */ }
    }
}
