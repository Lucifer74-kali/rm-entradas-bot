package es.lucifer74.preventarm;

import android.content.Context;
import android.content.SharedPreferences;

import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Datos guardados SOLO en el móvil (almacenamiento privado de la app, sin copias de seguridad). */
final class Prefs {
    static final String HOME = "https://www.realmadrid.com/es-ES";

    /**
     * Enlaces «Comprar» de los avisos del bot:
     *  - Socios no abonados: página del partido en realmadrid.com con ?venta=socios (la app pulsa «Preventa Socios»).
     *  - Público en general: enlace directo de compra del partido en tickets.realmadrid.com/…/select/ID.
     */
    static final Pattern URL = Pattern.compile(
            "https://(?:www\\.realmadrid\\.com/\\S*?/futbol/partidos/entradas/[a-z0-9-]+(?:\\?venta=[a-z]+)?"
            + "|tickets\\.realmadrid\\.com/[^\\s<>\"']+)");

    static String buscarUrl(String s) {
        if (s == null) return null;
        Matcher m = URL.matcher(s);
        return m.find() ? m.group() : null;
    }

    /** ¿Es un enlace de la venta a público en general? (no hace falta validar socios) */
    static boolean esPublico(String url) {
        return url != null && (url.contains("venta=publico")
                || (url.startsWith("https://tickets.realmadrid.com/") && !url.contains("verify-access")));
    }

    static SharedPreferences get(Context c) {
        return c.getSharedPreferences("preventa", Context.MODE_PRIVATE);
    }

    static String s(Context c, String k) { return get(c).getString(k, ""); }

    /** Número de socios configurados (los que tienen número), máximo 2 en esta app. */
    static int socios(Context c) {
        int n = 0;
        for (int i = 1; i <= 2; i++) if (!s(c, "socio" + i).trim().isEmpty()) n++;
        return n;
    }

    private Prefs() {}
}
