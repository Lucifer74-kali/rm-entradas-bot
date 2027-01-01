package es.lucifer74.preventarm;

import java.util.ArrayList;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Saca los avisos «¡YA A LA VENTA…!» del texto de una notificación de Telegram.
 *
 * Telegram junta en la misma notificación todos los mensajes sin leer del chat. Cada aviso se lee por separado,
 * con SU enlace: antes se cogía el primer enlace de todo el texto, que podía ser el de un aviso antiguo.
 */
final class LectorAvisos {
    static final Pattern AVISO = Pattern.compile("YA A LA VENTA para\\s+(Socios no abonados|P[uú]blico en general)",
            Pattern.CASE_INSENSITIVE);
    /** Comienzo de cualquier otro mensaje del bot: ahí termina el aviso anterior. */
    private static final Pattern OTRO = Pattern.compile("YA A LA VENTA para|📢|📰|🔄|✈️ Hay información");
    private static final Pattern NOMBRE = Pattern.compile("⚽\\s*([^\\n]+)");

    static final class Aviso {
        final String url, tipo, nombre;
        Aviso(String url, String tipo, String nombre) { this.url = url; this.tipo = tipo; this.nombre = nombre; }
        String clave() { return url + "|" + tipo; }
    }

    /** Avisos que hay en un texto, en el orden en que aparecen. */
    static List<Aviso> leer(String texto, Pattern patronUrl) {
        List<Aviso> out = new ArrayList<>();
        if (texto == null) return out;
        Matcher m = AVISO.matcher(texto);
        while (m.find()) {
            Matcher sig = OTRO.matcher(texto);
            int fin = sig.find(m.end()) ? sig.start() : texto.length();
            String trozo = texto.substring(m.start(), fin);
            Matcher u = patronUrl.matcher(trozo);
            if (!u.find()) continue;
            Matcher n = NOMBRE.matcher(trozo);
            out.add(new Aviso(u.group(), m.group(1).toLowerCase().startsWith("p") ? "publico" : "socios",
                    n.find() ? n.group(1).trim() : ""));
        }
        return out;
    }

    private LectorAvisos() {}
}
