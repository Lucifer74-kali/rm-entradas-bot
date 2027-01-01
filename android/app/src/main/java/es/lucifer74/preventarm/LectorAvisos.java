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
    /** Solo lo lleva el aviso de 1 hora antes; el de venta abierta, no. */
    private static final Pattern ABRE = Pattern.compile("Abre en\\s+(\\d+)\\s+min", Pattern.CASE_INSENSITIVE);
    private static final Pattern NOMBRE = Pattern.compile("⚽\\s*([^\\n]+)");

    static final class Aviso {
        final String url, tipo, nombre;
        /** Hora del mensaje (0 si no se sabe) y hora a la que abre la venta (0 = ya abierta). */
        final long hora, abre;
        Aviso(String url, String tipo, String nombre, long hora, long abre) {
            this.url = url; this.tipo = tipo; this.nombre = nombre; this.hora = hora; this.abre = abre;
        }
        /** Un aviso por mensaje: el de «1 hora antes» y el de «ya abierta» son distintos aunque lleven el mismo enlace. */
        String clave() { return url + "|" + tipo + "|" + (abre > 0 ? "previo" : "abierta") + "|" + hora; }
    }

    /** Avisos que hay en un texto, en el orden en que aparecen. hora = la del mensaje, o 0 si no se sabe. */
    static List<Aviso> leer(String texto, Pattern patronUrl, long hora, long ahora) {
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
            Matcher ab = ABRE.matcher(trozo);
            long abre = ab.find() ? (hora > 0 ? hora : ahora) + Integer.parseInt(ab.group(1)) * 60000L : 0;
            out.add(new Aviso(u.group(), m.group(1).toLowerCase().startsWith("p") ? "publico" : "socios",
                    n.find() ? n.group(1).trim() : "", hora, abre));
        }
        return out;
    }

    private LectorAvisos() {}
}
