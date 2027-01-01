package es.lucifer74.preventarm;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.media.AudioManager;
import android.media.ToneGenerator;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.view.WindowManager;
import android.webkit.CookieManager;
import android.webkit.JavascriptInterface;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.util.Locale;

/** Navegador de la app: hace la preventa sola hasta la página de zonas y asientos. */
public class BrowserActivity extends Activity {
    private static final long TICK_MS = 300, RECARGA_MS = 4000;
    /** Mientras falten más de 3 min para la apertura se recarga 1 vez por minuto: recargar cada pocos segundos
     *  durante una hora puede hacer que la web bloquee la conexión justo antes de la venta. */
    private static final long CERCA_MS = 180_000, RECARGA_LEJOS_MS = 60_000;
    private static final long ERROR_MS = 4000, MAX_ESPERA_MS = 3 * 3600_000L, MAX_TUYA_MS = 30 * 60_000L;

    private static BrowserActivity actual;  // todo se usa en el hilo principal

    private WebView web;
    private TextView estado;
    private Button parar;
    private final Handler h = new Handler(Looper.getMainLooper());
    private String script;
    private boolean auto, listo, cargando, publico;
    private int validados;
    private long t0, ultimaCarga;
    private String urlVenta = "";
    private long abre, inicio, tuyaDesde;  // tuyaDesde: desde cuándo la llevas tú (asientos a la vista o «Parar»)
    private String ultimoEstado = "";

    @SuppressLint({"SetJavaScriptEnabled", "AddJavascriptInterface"})
    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        script = leerAsset("auto.js");
        actual = this;

        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        LinearLayout barra = new LinearLayout(this);
        barra.setBackgroundColor(Color.parseColor("#00529F"));
        estado = new TextView(this);
        estado.setTextColor(Color.WHITE);
        estado.setTextSize(14);
        estado.setPadding(dp(10), dp(8), dp(10), dp(8));
        barra.addView(estado, new LinearLayout.LayoutParams(0, -2, 1));
        parar = new Button(this);
        parar.setAllCaps(false);
        parar.setOnClickListener(v -> { if (auto && !listo) detener("⏸ Automático parado: sigue tú"); else finish(); });
        barra.addView(parar, new LinearLayout.LayoutParams(-2, -2));
        col.addView(barra, new LinearLayout.LayoutParams(-1, -2));

        web = new WebView(this);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setSupportMultipleWindows(false);             // los enlaces que abren pestaña nueva se abren aquí
        s.setJavaScriptCanOpenWindowsAutomatically(true);
        s.setLoadWithOverviewMode(true);
        s.setUseWideViewPort(true);
        CookieManager.getInstance().setAcceptCookie(true);
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, true);
        web.addJavascriptInterface(new Puente(), "RM");
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                String sc = r.getUrl().getScheme();
                return !("https".equals(sc) || "http".equals(sc));  // ignora intent:// y similares
            }
            @Override
            public void onPageStarted(WebView v, String url, android.graphics.Bitmap f) { cargando = true; }
            @Override
            public void onPageFinished(WebView v, String url) { cargando = false; ultimaCarga = SystemClock.elapsedRealtime(); }
            @Override
            public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
                if (r.isForMainFrame()) reintentar();
            }
            @Override
            public void onReceivedHttpError(WebView v, WebResourceRequest r, WebResourceResponse e) {
                if (r.isForMainFrame() && e.getStatusCode() >= 500) reintentar();
            }
        });
        col.addView(web, new LinearLayout.LayoutParams(-1, 0, 1));
        setContentView(col);
        abrir(getIntent());
    }

    @Override
    protected void onNewIntent(Intent i) {
        super.onNewIntent(i);
        abrir(i);
    }

    /** La web no responde (sin conexión o saturada al abrir la venta): vuelve a entrar por el enlace. */
    private final Runnable reentrar = () -> { if (auto && !listo) web.loadUrl(urlVenta); };

    private void reintentar() {
        if (!auto || listo) return;
        poner("🔁 La web no responde: lo intento otra vez…", false);
        h.removeCallbacks(reentrar);
        h.postDelayed(reentrar, ERROR_MS);
    }

    /** El navegador de la app, si está ocupado con una venta (esperando, en la cola o contigo eligiendo); si no, null. */
    static BrowserActivity ocupada() {
        BrowserActivity b = actual;
        if (b == null || b.isFinishing() || b.isDestroyed()) return null;
        long ahora = System.currentTimeMillis();
        if (b.enTusManos()) return ahora - b.tuyaDesde < MAX_TUYA_MS ? b : null;
        return b.auto && ahora - Math.max(b.inicio, b.abre) < MAX_ESPERA_MS ? b : null;
    }

    boolean esDe(String url, boolean pub) { return urlVenta.equals(url) && publico == pub; }
    boolean enTusManos() { return tuyaDesde > 0; }
    void ponerApertura(long t) { abre = t; }

    private long pausaRecarga() {
        return abre - System.currentTimeMillis() > CERCA_MS ? RECARGA_LEJOS_MS : RECARGA_MS;
    }

    private void abrir(Intent i) {
        String url = i.getStringExtra("url");
        boolean a = i.getBooleanExtra("auto", true);
        boolean pub = i.getBooleanExtra("publico", false);
        if (url == null && i.getData() != null) url = i.getData().toString();  // enlace abierto desde Telegram
        if (url == null) url = Prefs.HOME;
        if (i.getBooleanExtra("desdeAviso", false)) despertar();
        pub = pub || Prefs.esPublico(url);  // enlace de la venta a público en general: sin socios
        // Aviso (o su botón) de la venta en la que ya está: se queda como está, sin recargar.
        if (i.getBooleanExtra("desdeAviso", false) && ocupada() == this && esDe(url, pub)) return;
        if (a && !pub && Prefs.socios(this) == 0) {
            Toast.makeText(this, "Configura los socios en la app antes de entrar", Toast.LENGTH_LONG).show();
            a = false;
        }
        if (a) {
            android.content.SharedPreferences.Editor ed = Prefs.get(this).edit().putString("ultimo", url);
            if (url.equals(Prefs.s(this, "aviso_url"))) ed.putBoolean("aviso_usado", true);
            ed.apply();
            ((android.app.NotificationManager) getSystemService(NOTIFICATION_SERVICE)).cancel(AvisoListener.ID_NOTIF);
        }
        publico = pub;
        urlVenta = url; abre = i.getLongExtra("abre", 0); inicio = System.currentTimeMillis(); tuyaDesde = 0;
        h.removeCallbacks(reentrar);
        auto = a; listo = false; validados = 0; t0 = 0;
        poner(auto ? (pub ? "🤖 Abriendo la venta a público en general…" : "🤖 Abriendo la preventa de socios…")
                : "Inicia sesión y vuelve atrás", false);
        web.loadUrl(url);
        h.removeCallbacks(tick);
        if (auto) h.postDelayed(tick, TICK_MS);
    }

    /** Ha entrado sola con el aviso: enciende la pantalla y se ve encima de la pantalla de bloqueo. */
    private void despertar() {
        try {
            if (Build.VERSION.SDK_INT >= 27) {
                setShowWhenLocked(true);
                setTurnScreenOn(true);
                android.app.KeyguardManager km = (android.app.KeyguardManager) getSystemService(KEYGUARD_SERVICE);
                if (km != null) km.requestDismissKeyguard(this, null);  // te pide la huella / el PIN para desbloquear
            } else {
                getWindow().addFlags(WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED
                        | WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON | WindowManager.LayoutParams.FLAG_DISMISS_KEYGUARD);
            }
        } catch (Exception ignored) { }
    }

    private final Runnable tick = new Runnable() {
        @Override public void run() {
            if (!auto || listo) return;
            web.evaluateJavascript(script + "(" + cfg() + ")", r -> reaccionar(r == null ? "" : r.replace("\"", "")));
            h.postDelayed(this, TICK_MS);
        }
    };

    private String cfg() {
        JSONArray socios = new JSONArray();
        for (int i = 1; i <= 2; i++) {
            String n = Prefs.s(this, "socio" + i).trim();
            if (n.isEmpty()) continue;
            JSONArray par = new JSONArray();
            par.put(n);
            par.put(Prefs.s(this, "clave" + i));
            socios.put(par);
        }
        return "{\"socios\":" + socios + ",\"validados\":" + validados + ",\"t0\":" + (t0 > 0 ? 1 : 0) + ",\"publico\":" + publico + "}";
    }

    private void reaccionar(String r) {
        long ahora = SystemClock.elapsedRealtime();
        switch (r) {
            case "sinboton": case "sinventa":
                poner(abre > System.currentTimeMillis()
                        ? "⏳ La venta abre a las " + android.text.format.DateFormat.format("HH:mm", abre + 30_000) + ". Entro sola en cuanto abra: no cierres la app"
                        : "⏳ Esperando a que abra la venta…", false);
                if (!cargando && ahora - ultimaCarga > pausaRecarga()) { cargando = true; web.reload(); }
                break;
            case "bloqueado": poner("🛡️ La web ha bloqueado la conexión: espera un poco y recarga, o sigue desde Chrome", false); break;
            case "continuar": if (publico) poner("👆 Pulsado «Continuar compra»…", false); break;
            case "nosesion": poner("🔑 No hay sesión: inicia sesión aquí mismo y sigo yo", false); break;
            case "login": poner("🔑 Inicia sesión con tu cuenta de socio", false); break;
            case "preventa": case "abriendo": poner("👆 Pulsado «Preventa Socios»…", false); break;
            case "cola": poner("🚶 En la cola. Cuando sea tu turno valido a los socios.", false); break;
            case "verificacion": poner("🛡️ Esperando la verificación de la web…", false); break;
            case "sinmas": poner("✅ Todos los socios validados: paso a zonas y asientos…", false); break;
            case "validando": case "socio1": case "socio2": case "mas":
                poner("🔐 Validando socios (" + validados + "/" + Math.max(Prefs.socios(this), 1) + ")…", false); break;
            default: break;
        }
        ultimoEstado = r;
    }

    private void poner(String s, boolean ok) {
        estado.setText(s);
        estado.setBackgroundColor(ok ? Color.parseColor("#1E8E3E") : Color.TRANSPARENT);
        parar.setText(auto && !listo ? "Parar" : "Cerrar");
    }

    private void detener(String s) {
        auto = false;
        tuyaDesde = System.currentTimeMillis();
        h.removeCallbacks(tick);
        h.removeCallbacks(reentrar);
        poner(s, false);
    }

    /** Lo llama el script desde la página. */
    private class Puente {
        @JavascriptInterface public void inicio() { h.post(() -> { if (t0 == 0) t0 = SystemClock.elapsedRealtime(); }); }
        @JavascriptInterface public void validados(int n) { h.post(() -> validados = Math.max(validados, n)); }
        @JavascriptInterface public void aviso(String s) { h.post(() -> Toast.makeText(BrowserActivity.this, s, Toast.LENGTH_LONG).show()); }
        @JavascriptInterface public void listo() {
            h.post(() -> {
                if (listo) return;
                listo = true;
                tuyaDesde = System.currentTimeMillis();
                h.removeCallbacks(tick);
                h.removeCallbacks(reentrar);
                String seg = t0 > 0 ? String.format(Locale.ROOT, " en %.1f s", (SystemClock.elapsedRealtime() - t0) / 1000.0) : "";
                poner((publico || validados == 0 ? "✅ Ya estás en la venta" : "✅ Socios validados" + seg) + ". ELIGE TÚ ZONA Y ASIENTOS", true);
                avisar();
            });
        }
    }

    private void avisar() {
        try {
            Vibrator v = (Vibrator) getSystemService(VIBRATOR_SERVICE);
            long[] p = {0, 300, 150, 300, 150, 300};
            if (v != null) {
                if (Build.VERSION.SDK_INT >= 26) v.vibrate(VibrationEffect.createWaveform(p, -1));
                else v.vibrate(p, -1);
            }
        } catch (Exception ignored) { }
        try {
            ToneGenerator tg = new ToneGenerator(AudioManager.STREAM_NOTIFICATION, 100);
            tg.startTone(ToneGenerator.TONE_PROP_BEEP2, 600);
            h.postDelayed(tg::release, 1000);
        } catch (Exception ignored) { }
    }

    @Override
    public void onBackPressed() {
        if (web.canGoBack()) web.goBack(); else super.onBackPressed();
    }

    @Override
    protected void onPause() {
        super.onPause();
        CookieManager.getInstance().flush();  // la sesión de realmadrid.com queda guardada
    }

    @Override
    protected void onDestroy() {
        if (actual == this) actual = null;
        h.removeCallbacksAndMessages(null);
        web.destroy();
        super.onDestroy();
    }

    private String leerAsset(String n) {
        try (InputStream in = getAssets().open(n)) {
            ByteArrayOutputStream o = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int k;
            while ((k = in.read(buf)) > 0) o.write(buf, 0, k);
            return o.toString("UTF-8");
        } catch (Exception e) {
            throw new RuntimeException(e);
        }
    }

    private int dp(int v) { return (int) (v * getResources().getDisplayMetrics().density + 0.5f); }
}
