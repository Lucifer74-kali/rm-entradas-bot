// EntradasRM para Windows.
// Igual que la app Android: entra en la preventa del partido, valida a los socios guardados,
// pulsa «Continuar compra» y se para en la página de zonas y asientos. Los asientos y el pago
// los haces tú. La verificación de seguridad de la web (Cloudflare) no la toca: si aparece, la
// haces tú en la ventana.
//
// La lógica de la página está en android/app/src/main/assets/auto.js (el mismo fichero que usa
// la app del móvil), que se incrusta en el .exe al compilar.

using System.Diagnostics;
using System.Drawing;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

namespace EntradasRM;

static class Program
{
    [STAThread]
    static void Main(string[] args)
    {
        Application.SetHighDpiMode(HighDpiMode.PerMonitorV2);
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        if (Instalador.InstalarSiHaceFalta(args)) return;
        Application.Run(new MainForm(args.Length > 0 ? Config.BuscarUrl(string.Join(" ", args)) : null));
    }
}

/// <summary>Copia la app a %LOCALAPPDATA%\EntradasRM y crea los accesos directos (escritorio y menú Inicio).</summary>
static class Instalador
{
    public static string Carpeta => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "EntradasRM");
    static string ExeInstalado => Path.Combine(Carpeta, "EntradasRM.exe");

    public static bool InstalarSiHaceFalta(string[] args)
    {
        string actual = Environment.ProcessPath ?? "";
        if (string.Equals(Path.GetFullPath(actual), Path.GetFullPath(ExeInstalado), StringComparison.OrdinalIgnoreCase))
        {
            CrearAccesos(ExeInstalado);  // por si se borraron
            return false;
        }
        try
        {
            Directory.CreateDirectory(Carpeta);
            foreach (var p in Process.GetProcessesByName("EntradasRM"))
                if (p.Id != Environment.ProcessId) { try { p.Kill(); p.WaitForExit(3000); } catch { } }
            File.Copy(actual, ExeInstalado, true);
            CrearAccesos(ExeInstalado);
            MessageBox.Show("EntradasRM se ha instalado.\n\nTienes el acceso directo «EntradasRM» en el escritorio y en el menú Inicio.",
                "EntradasRM", MessageBoxButtons.OK, MessageBoxIcon.Information);
            Process.Start(new ProcessStartInfo(ExeInstalado, string.Join(" ", args.Select(a => "\"" + a + "\""))) { UseShellExecute = true });
            return true;
        }
        catch (Exception e)
        {
            MessageBox.Show("No he podido instalar EntradasRM (" + e.Message + "). La abro desde aquí.", "EntradasRM");
            return false;
        }
    }

    static void CrearAccesos(string exe)
    {
        string[] destinos =
        {
            Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory),
            Environment.GetFolderPath(Environment.SpecialFolder.Programs),
        };
        foreach (var dir in destinos)
        {
            try
            {
                string lnk = Path.Combine(dir, "EntradasRM.lnk");
                if (File.Exists(lnk)) continue;
                var tipo = Type.GetTypeFromProgID("WScript.Shell");
                if (tipo == null) return;
                dynamic shell = Activator.CreateInstance(tipo);
                dynamic acceso = shell.CreateShortcut(lnk);
                acceso.TargetPath = exe;
                acceso.WorkingDirectory = Path.GetDirectoryName(exe);
                acceso.IconLocation = exe + ",0";
                acceso.Description = "Entra en la preventa de socios del Real Madrid y valida a los socios";
                acceso.Save();
            }
            catch { }
        }
    }
}

/// <summary>Datos guardados SOLO en este PC. Las contraseñas van cifradas con tu usuario de Windows (DPAPI).</summary>
class Config
{
    public string Socio1 { get; set; } = "";
    public string Clave1 { get; set; } = "";
    public string Socio2 { get; set; } = "";
    public string Clave2 { get; set; } = "";
    public string Ultimo { get; set; } = "";

    public const string Home = "https://www.realmadrid.com/es-ES";
    static readonly Regex UrlRe = new(@"https://www\.realmadrid\.com/\S*?/futbol/partidos/entradas/[a-z0-9-]+", RegexOptions.IgnoreCase);
    static string Fichero => Path.Combine(Instalador.Carpeta, "config.json");

    public static string BuscarUrl(string s)
    {
        if (string.IsNullOrEmpty(s)) return null;
        var m = UrlRe.Match(s);
        return m.Success ? m.Value : null;
    }

    public List<string[]> Socios()
    {
        var l = new List<string[]>();
        if (Socio1.Trim() != "") l.Add(new[] { Socio1.Trim(), Clave1 });
        if (Socio2.Trim() != "") l.Add(new[] { Socio2.Trim(), Clave2 });
        return l;
    }

    record Guardado(string Socio1, string Clave1, string Socio2, string Clave2, string Ultimo);

    public static Config Cargar()
    {
        var c = new Config();
        try
        {
            if (!File.Exists(Fichero)) return c;
            var g = JsonSerializer.Deserialize<Guardado>(File.ReadAllText(Fichero));
            if (g == null) return c;
            c.Socio1 = g.Socio1 ?? ""; c.Socio2 = g.Socio2 ?? ""; c.Ultimo = g.Ultimo ?? "";
            c.Clave1 = Descifrar(g.Clave1); c.Clave2 = Descifrar(g.Clave2);
        }
        catch { }
        return c;
    }

    public void Guardar()
    {
        Directory.CreateDirectory(Instalador.Carpeta);
        var g = new Guardado(Socio1, Cifrar(Clave1), Socio2, Cifrar(Clave2), Ultimo);
        File.WriteAllText(Fichero, JsonSerializer.Serialize(g, new JsonSerializerOptions { WriteIndented = true }));
    }

    static string Cifrar(string s) => string.IsNullOrEmpty(s) ? "" :
        Convert.ToBase64String(ProtectedData.Protect(Encoding.UTF8.GetBytes(s), null, DataProtectionScope.CurrentUser));

    static string Descifrar(string s)
    {
        if (string.IsNullOrEmpty(s)) return "";
        try { return Encoding.UTF8.GetString(ProtectedData.Unprotect(Convert.FromBase64String(s), null, DataProtectionScope.CurrentUser)); }
        catch { return ""; }
    }
}

static class Estilo
{
    public static readonly Color Azul = Color.FromArgb(0x0B, 0x1F, 0x4D);
    public static readonly Color AzulBoton = Color.FromArgb(0x00, 0x52, 0x9F);
    public static readonly Color Gris = Color.FromArgb(0x55, 0x55, 0x55);
    public static readonly Color Verde = Color.FromArgb(0x1E, 0x8E, 0x3E);
    public static readonly Font Normal = new("Segoe UI", 10f);
    public static readonly Font Negrita = new("Segoe UI", 11f, FontStyle.Bold);

    public static Icon Icono()
    {
        try
        {
            using var s = Assembly.GetExecutingAssembly().GetManifestResourceStream("EntradasRM.ico");
            return s == null ? SystemIcons.Application : new Icon(s);
        }
        catch { return SystemIcons.Application; }
    }

    public static Button Boton(string texto, Color color, float tam = 10f)
    {
        var b = new Button
        {
            Text = texto, BackColor = color, ForeColor = Color.White, FlatStyle = FlatStyle.Flat,
            Font = new Font("Segoe UI", tam, FontStyle.Bold), Dock = DockStyle.Top, Height = (int)(tam * 4), Cursor = Cursors.Hand,
        };
        b.FlatAppearance.BorderSize = 0;
        return b;
    }
}

/// <summary>Pantalla principal: socios, enlace del partido y botón para entrar en la preventa.</summary>
class MainForm : Form
{
    readonly Config cfg = Config.Cargar();
    readonly TextBox[] campos = new TextBox[4];
    readonly TextBox enlace = new();

    public MainForm(string urlInicial)
    {
        Text = "EntradasRM";
        Icon = Estilo.Icono();
        Font = Estilo.Normal;
        ClientSize = new Size(460, 640);
        StartPosition = FormStartPosition.CenterScreen;
        BackColor = Color.White;

        var col = new FlowLayoutPanel
        {
            Dock = DockStyle.Fill, FlowDirection = FlowDirection.TopDown, WrapContents = false,
            AutoScroll = true, Padding = new Padding(16),
        };
        Controls.Add(col);
        int ancho = ClientSize.Width - 40;

        Control Add(Control c) { c.Width = ancho; c.Margin = new Padding(0, 4, 0, 4); col.Controls.Add(c); return c; }
        Label Texto(string s, Font f = null, Color? color = null) =>
            (Label)Add(new Label { Text = s, AutoSize = false, Font = f ?? Estilo.Normal, ForeColor = color ?? Color.Black, Height = TextRenderer.MeasureText(s, f ?? Estilo.Normal, new Size(ancho, 0), TextFormatFlags.WordBreak).Height + 4 });

        Texto("EntradasRM", new Font("Segoe UI", 18f, FontStyle.Bold), Estilo.AzulBoton);
        Texto("Entra sola en la preventa, valida a los socios, pulsa «Continuar compra» y se para en la página de zonas y asientos. Los asientos y el pago los haces tú.");

        Texto("Socios", Estilo.Negrita);
        string[] nombres = { "Nº socio 1", "Contraseña socio 1", "Nº socio 2", "Contraseña socio 2" };
        string[] valores = { cfg.Socio1, cfg.Clave1, cfg.Socio2, cfg.Clave2 };
        for (int i = 0; i < 4; i++)
        {
            campos[i] = new TextBox { PlaceholderText = nombres[i], Text = valores[i], UseSystemPasswordChar = i % 2 == 1 };
            Add(campos[i]);
        }
        var guardar = (Button)Add(Estilo.Boton("Guardar socios", Estilo.Gris));
        guardar.Click += (s, e) => { GuardarCampos(); MessageBox.Show("Socios guardados en este PC (contraseñas cifradas con tu usuario de Windows).", "EntradasRM"); };

        Texto("1 · Inicia sesión (solo la primera vez)", Estilo.Negrita);
        Texto("Inicia sesión con tu cuenta de socio de realmadrid.com. La sesión queda guardada en la app.");
        var login = (Button)Add(Estilo.Boton("Iniciar sesión en realmadrid.com", Estilo.Gris));
        login.Click += (s, e) => Abrir(Config.Home, false);

        Texto("2 · Partido", Estilo.Negrita);
        Texto("Copia en Telegram el enlace «🎟️ Comprar» del aviso y pégalo aquí.");
        enlace.PlaceholderText = "https://www.realmadrid.com/es-ES/futbol/partidos/entradas/…";
        enlace.Text = urlInicial ?? cfg.Ultimo;
        Add(enlace);
        var pegar = (Button)Add(Estilo.Boton("Pegar enlace", Estilo.Gris));
        pegar.Click += (s, e) =>
        {
            var u = Clipboard.ContainsText() ? Config.BuscarUrl(Clipboard.GetText()) : null;
            if (u != null) enlace.Text = u; else MessageBox.Show("No hay ningún enlace de partido copiado.", "EntradasRM");
        };

        var entrar = (Button)Add(Estilo.Boton("ENTRAR EN LA PREVENTA", Estilo.AzulBoton, 13f));
        entrar.Click += (s, e) =>
        {
            var u = Config.BuscarUrl(enlace.Text);
            if (u == null) { MessageBox.Show("Pega el enlace de la página de entradas del partido.", "EntradasRM"); return; }
            Abrir(u, true);
        };

        if (urlInicial != null) Shown += (s, e) => Abrir(urlInicial, true);
    }

    void GuardarCampos()
    {
        cfg.Socio1 = campos[0].Text.Trim(); cfg.Clave1 = campos[1].Text;
        cfg.Socio2 = campos[2].Text.Trim(); cfg.Clave2 = campos[3].Text;
        cfg.Guardar();
    }

    void Abrir(string url, bool auto)
    {
        GuardarCampos();
        if (auto && cfg.Socios().Count == 0) { MessageBox.Show("Pon al menos el socio 1 y su contraseña.", "EntradasRM"); return; }
        if (auto) { cfg.Ultimo = url; cfg.Guardar(); }
        new BrowserForm(url, auto, cfg).Show(this);
    }
}

/// <summary>Navegador de la app: hace la preventa sola hasta la página de zonas y asientos.</summary>
class BrowserForm : Form
{
    const int TickMs = 300, RecargaMs = 4000;
    readonly WebView2 web = new() { Dock = DockStyle.Fill };
    readonly Label estado = new() { Dock = DockStyle.Fill, ForeColor = Color.White, Font = new Font("Segoe UI", 11f), TextAlign = ContentAlignment.MiddleLeft, Padding = new Padding(10, 0, 0, 0) };
    readonly Button parar = new() { Dock = DockStyle.Right, Width = 110, FlatStyle = FlatStyle.Flat, ForeColor = Color.White, BackColor = Estilo.AzulBoton, Font = new Font("Segoe UI", 10f, FontStyle.Bold) };
    readonly System.Windows.Forms.Timer timer = new() { Interval = TickMs };
    readonly Stopwatch reloj = new();
    readonly string url;
    readonly Config cfg;
    readonly string script;
    bool auto, listo, cargando, ocupado;
    int validados;
    long t0 = -1, ultimaCarga;

    public BrowserForm(string url, bool auto, Config cfg)
    {
        this.url = url; this.auto = auto; this.cfg = cfg;
        script = LeerScript();
        Text = "EntradasRM · Preventa";
        Icon = Estilo.Icono();
        WindowState = FormWindowState.Maximized;

        var barra = new Panel { Dock = DockStyle.Top, Height = 46, BackColor = Estilo.Azul };
        barra.Controls.Add(estado);
        barra.Controls.Add(parar);
        Controls.Add(web);
        Controls.Add(barra);
        parar.FlatAppearance.BorderSize = 0;
        parar.Click += (s, e) => { if (this.auto && !listo) Detener("⏸ Automático parado: sigue tú"); else Close(); };
        timer.Tick += async (s, e) => await Tick();
        FormClosed += (s, e) => { timer.Stop(); web.Dispose(); };
        reloj.Start();
        Poner(auto ? "🤖 Abriendo el partido…" : "Inicia sesión y cierra esta ventana", false);
        Load += async (s, e) => await Iniciar();
    }

    static string LeerScript()
    {
        using var s = Assembly.GetExecutingAssembly().GetManifestResourceStream("auto.js");
        using var r = new StreamReader(s!, Encoding.UTF8);
        return r.ReadToEnd();
    }

    async Task Iniciar()
    {
        try
        {
            var env = await CoreWebView2Environment.CreateAsync(null, Path.Combine(Instalador.Carpeta, "navegador"));
            await web.EnsureCoreWebView2Async(env);
        }
        catch (Exception e)
        {
            MessageBox.Show("Falta el componente Microsoft Edge WebView2 en Windows. Instálalo desde\n" +
                            "https://go.microsoft.com/fwlink/p/?LinkId=2124703\n\n(" + e.Message + ")", "EntradasRM");
            Close();
            return;
        }
        var cw = web.CoreWebView2;
        cw.Settings.IsStatusBarEnabled = false;
        // Puente para el script (en Android es la interfaz «RM»).
        await cw.AddScriptToExecuteOnDocumentCreatedAsync(
            "window.RM={validados:function(n){chrome.webview.postMessage('validados:'+n)}," +
            "inicio:function(){chrome.webview.postMessage('inicio:')}," +
            "aviso:function(s){chrome.webview.postMessage('aviso:'+s)}," +
            "listo:function(){chrome.webview.postMessage('listo:')}};");
        cw.WebMessageReceived += (s, e) => Mensaje(e.TryGetWebMessageAsString());
        // Los enlaces que abren pestaña nueva («Preventa Socios») se abren en esta misma ventana.
        cw.NewWindowRequested += (s, e) => { e.Handled = true; cw.Navigate(e.Uri); };
        cw.NavigationStarting += (s, e) => cargando = true;
        cw.NavigationCompleted += (s, e) => { cargando = false; ultimaCarga = reloj.ElapsedMilliseconds; };
        cw.Navigate(url);
        if (auto) timer.Start();
    }

    string CfgJson() => JsonSerializer.Serialize(new { socios = cfg.Socios(), validados, t0 = t0 >= 0 ? 1 : 0 });

    async Task Tick()
    {
        if (!auto || listo || ocupado || web.CoreWebView2 == null) return;
        ocupado = true;
        try
        {
            string r = await web.CoreWebView2.ExecuteScriptAsync(script + "(" + CfgJson() + ")");
            Reaccionar((r ?? "").Trim('"'));
        }
        catch { }
        finally { ocupado = false; }
    }

    void Reaccionar(string r)
    {
        switch (r)
        {
            case "sinboton":
                Poner("⏳ Esperando el botón «Preventa Socios»… (recargo cada 4 s)", false);
                if (!cargando && reloj.ElapsedMilliseconds - ultimaCarga > RecargaMs) { cargando = true; web.CoreWebView2.Reload(); }
                break;
            case "nosesion": Poner("🔑 No hay sesión: inicia sesión aquí mismo y sigo yo", false); break;
            case "login": Poner("🔑 Inicia sesión con tu cuenta de socio", false); break;
            case "preventa": case "abriendo": Poner("👆 Pulsado «Preventa Socios»…", false); break;
            case "cola": Poner("🚶 En la cola. Cuando sea tu turno valido a los socios.", false); break;
            case "verificacion": Poner("🛡️ Esperando la verificación de la web: si sale la casilla, márcala tú", false); break;
            case "sinmas": Poner("✅ Todos los socios validados: paso a zonas y asientos…", false); break;
            case "validando": case "socio1": case "socio2": case "mas":
                Poner($"🔐 Validando socios ({validados}/{Math.Max(cfg.Socios().Count, 1)})…", false); break;
        }
    }

    void Mensaje(string m)
    {
        if (m == null) return;
        int i = m.IndexOf(':');
        string tipo = i < 0 ? m : m[..i], dato = i < 0 ? "" : m[(i + 1)..];
        switch (tipo)
        {
            case "inicio": if (t0 < 0) t0 = reloj.ElapsedMilliseconds; break;
            case "validados": if (int.TryParse(dato, out int n)) validados = Math.Max(validados, n); break;
            case "aviso": Poner("⚠️ " + dato, false); break;
            case "listo":
                if (listo) return;
                listo = true;
                timer.Stop();
                string seg = t0 >= 0 ? $" en {(reloj.ElapsedMilliseconds - t0) / 1000.0:0.0} s" : "";
                Poner("✅ Socios validados" + seg + ". ELIGE TÚ ZONA Y ASIENTOS", true);
                Avisar();
                break;
        }
    }

    void Poner(string s, bool ok)
    {
        estado.Text = s;
        estado.BackColor = ok ? Estilo.Verde : Color.Transparent;
        parar.Text = auto && !listo ? "Parar" : "Cerrar";
    }

    void Detener(string s)
    {
        auto = false;
        timer.Stop();
        Poner(s, false);
    }

    [DllImport("user32.dll")] static extern bool FlashWindow(IntPtr hwnd, bool invert);

    void Avisar()
    {
        try
        {
            if (WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Maximized;
            TopMost = true; Activate(); TopMost = false;
            FlashWindow(Handle, true);
        }
        catch { }
        Task.Run(() =>
        {
            try { for (int i = 0; i < 3; i++) { Console.Beep(1200, 250); Thread.Sleep(120); } }
            catch { System.Media.SystemSounds.Exclamation.Play(); }
        });
    }
}
