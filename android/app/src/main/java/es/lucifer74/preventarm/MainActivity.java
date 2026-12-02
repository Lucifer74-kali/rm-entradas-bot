package es.lucifer74.preventarm;

import android.app.Activity;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.Typeface;
import android.os.Bundle;
import android.text.InputType;
import android.view.Gravity;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Pantalla principal: socios, enlace del partido y botón para entrar en la preventa. */
public class MainActivity extends Activity {
    static final Pattern URL = Pattern.compile("https://www\\.realmadrid\\.com/\\S*?/futbol/partidos/entradas/[a-z0-9-]+");

    private EditText[] campos;
    private EditText enlace;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        int pad = dp(16);
        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setPadding(pad, pad, pad, pad);

        TextView t = new TextView(this);
        t.setText("Preventa Socios Real Madrid");
        t.setTextSize(22);
        t.setTypeface(Typeface.DEFAULT_BOLD);
        t.setTextColor(Color.parseColor("#00529F"));
        col.addView(t);
        col.addView(texto("Entra sola en la preventa, valida a los socios, pulsa «Continuar compra» y se para "
                + "en la página de zonas y asientos. Los asientos y el pago los haces tú."));

        col.addView(titulo("Socios"));
        String[] claves = {"socio1", "clave1", "socio2", "clave2"};
        String[] nombres = {"Nº socio 1", "Contraseña socio 1", "Nº socio 2", "Contraseña socio 2"};
        campos = new EditText[4];
        for (int i = 0; i < 4; i++) {
            EditText e = new EditText(this);
            e.setHint(nombres[i]);
            e.setSingleLine(true);
            e.setInputType(i % 2 == 0 ? InputType.TYPE_CLASS_NUMBER
                    : InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
            e.setText(Prefs.s(this, claves[i]));
            campos[i] = e;
            col.addView(e);
        }
        Button guardar = boton("Guardar socios", "#555555");
        guardar.setOnClickListener(v -> { guardar(); Toast.makeText(this, "Socios guardados en el móvil", Toast.LENGTH_SHORT).show(); });
        col.addView(guardar);

        col.addView(titulo("1 · Inicia sesión (solo la primera vez)"));
        col.addView(texto("Inicia sesión con tu cuenta de socio de realmadrid.com. La sesión queda guardada en la app."));
        Button login = boton("Iniciar sesión en realmadrid.com", "#555555");
        login.setOnClickListener(v -> abrir(Prefs.HOME, false));
        col.addView(login);

        col.addView(titulo("2 · Partido"));
        col.addView(texto("Pulsa en Telegram el enlace «🎟️ Comprar» del aviso y elige abrirlo con EntradasRM, "
                + "o compártelo con la app, o pega aquí el enlace."));
        enlace = new EditText(this);
        enlace.setHint("https://www.realmadrid.com/es-ES/futbol/partidos/entradas/…");
        enlace.setSingleLine(true);
        enlace.setInputType(InputType.TYPE_TEXT_VARIATION_URI);
        enlace.setText(Prefs.s(this, "ultimo"));
        col.addView(enlace);
        Button pegar = boton("Pegar enlace", "#555555");
        pegar.setOnClickListener(v -> pegar());
        col.addView(pegar);

        Button entrar = boton("ENTRAR EN LA PREVENTA", "#00529F");
        entrar.setTextSize(18);
        entrar.setOnClickListener(v -> {
            String u = buscarUrl(enlace.getText().toString());
            if (u == null) { Toast.makeText(this, "Pega el enlace de la página de entradas del partido", Toast.LENGTH_LONG).show(); return; }
            abrir(u, true);
        });
        col.addView(entrar);

        ScrollView sv = new ScrollView(this);
        sv.addView(col);
        setContentView(sv);
        recibir(getIntent());
    }

    @Override
    protected void onNewIntent(Intent i) {
        super.onNewIntent(i);
        recibir(i);
    }

    /** Enlace compartido desde Telegram (botón Compartir). */
    private void recibir(Intent i) {
        if (i == null || !Intent.ACTION_SEND.equals(i.getAction())) return;
        String u = buscarUrl(i.getStringExtra(Intent.EXTRA_TEXT));
        if (u != null) abrir(u, true);
        else Toast.makeText(this, "Ese enlace no es de un partido de realmadrid.com", Toast.LENGTH_LONG).show();
    }

    static String buscarUrl(String s) {
        if (s == null) return null;
        Matcher m = URL.matcher(s);
        return m.find() ? m.group() : null;
    }

    private void pegar() {
        ClipboardManager cm = (ClipboardManager) getSystemService(CLIPBOARD_SERVICE);
        ClipData c = cm == null ? null : cm.getPrimaryClip();
        if (c != null && c.getItemCount() > 0 && c.getItemAt(0).getText() != null) {
            String u = buscarUrl(c.getItemAt(0).getText().toString());
            if (u != null) { enlace.setText(u); return; }
        }
        Toast.makeText(this, "No hay ningún enlace de partido copiado", Toast.LENGTH_SHORT).show();
    }

    private void guardar() {
        String[] claves = {"socio1", "clave1", "socio2", "clave2"};
        android.content.SharedPreferences.Editor ed = Prefs.get(this).edit();
        for (int i = 0; i < 4; i++) ed.putString(claves[i], campos[i].getText().toString().trim());
        ed.apply();
    }

    private void abrir(String url, boolean auto) {
        guardar();
        if (auto) Prefs.get(this).edit().putString("ultimo", url).apply();
        if (auto && Prefs.socios(this) == 0) {
            Toast.makeText(this, "Pon al menos el socio 1 y su contraseña", Toast.LENGTH_LONG).show();
            return;
        }
        Intent i = new Intent(this, BrowserActivity.class);
        i.putExtra("url", url);
        i.putExtra("auto", auto);
        startActivity(i);
    }

    private TextView titulo(String s) {
        TextView v = texto(s);
        v.setTypeface(Typeface.DEFAULT_BOLD);
        v.setTextSize(17);
        v.setPadding(0, dp(18), 0, dp(4));
        return v;
    }

    private TextView texto(String s) {
        TextView v = new TextView(this);
        v.setText(s);
        v.setTextSize(15);
        return v;
    }

    private Button boton(String s, String color) {
        Button b = new Button(this);
        b.setText(s);
        b.setAllCaps(false);
        b.setTextColor(Color.WHITE);
        b.setBackgroundColor(Color.parseColor(color));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2);
        lp.topMargin = dp(8);
        b.setLayoutParams(lp);
        b.setGravity(Gravity.CENTER);
        return b;
    }

    private int dp(int v) { return (int) (v * getResources().getDisplayMetrics().density + 0.5f); }

}
