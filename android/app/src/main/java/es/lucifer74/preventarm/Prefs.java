package es.lucifer74.preventarm;

import android.content.Context;
import android.content.SharedPreferences;

/** Datos guardados SOLO en el móvil (almacenamiento privado de la app, sin copias de seguridad). */
final class Prefs {
    static final String HOME = "https://www.realmadrid.com/es-ES";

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
