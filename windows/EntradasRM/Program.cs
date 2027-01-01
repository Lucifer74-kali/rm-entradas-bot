// EntradasRM para Windows.
// Recoge sola el enlace «Comprar» del aviso «¡YA A LA VENTA…!» del bot de Telegram: en la preventa de
// Socios no abonados es la página del partido (?venta=socios) y en la venta a Público en general es el
// enlace directo de compra de ese partido (tickets.realmadrid.com/…/select/<id>).
// Recoge sola el enlace del aviso «¡YA A LA VENTA…!» del bot de Telegram (vigila el chat del bot en una
// ventana de Telegram Web dentro de la app) y ENTRA SOLA en la preventa, sin pulsar «ENTRAR EN LA PREVENTA».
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
        using var unica = new Mutex(true, "EntradasRM-Lucifer74", out bool primera);
        if (!primera)
        {
            MessageBox.Show("EntradasRM ya está abierta. La tienes junto al reloj (icono del escudo).", "EntradasRM");
            return;
        }
        bool oculta = args.Contains("--oculta");
        args = args.Where(a => a != "--oculta").ToArray();
        Application.Run(new MainForm(args.Length > 0 ? Config.BuscarUrl(string.Join(" ", args)) : null, oculta));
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
            bool nueva = !File.Exists(ExeInstalado);
            File.Copy(actual, ExeInstalado, true);
            CrearAccesos(ExeInstalado);
            if (nueva) ArrancarConWindows(true);  // 24 h: se abre sola (junto al reloj) al encender el PC
            MessageBox.Show("EntradasRM se ha instalado.\n\nTienes el acceso directo «EntradasRM» en el escritorio y en el menú Inicio. " +
                "Se abre sola al encender el PC y vigila los avisos las 24 horas desde el icono junto al reloj.",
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

    static string LnkInicio => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Startup), "EntradasRM.lnk");
    public static bool ArrancaConWindows => File.Exists(LnkInicio);

    /// <summary>Abre EntradasRM (escondida junto al reloj) al encender el PC, para no perder ningún aviso.</summary>
    public static void ArrancarConWindows(bool si)
    {
        try
        {
            if (!si) { if (File.Exists(LnkInicio)) File.Delete(LnkInicio); return; }
            string exe = File.Exists(ExeInstalado) ? ExeInstalado : (Environment.ProcessPath ?? ExeInstalado);
            var tipo = Type.GetTypeFromProgID("WScript.Shell");
            if (tipo == null) return;
            dynamic shell = Activator.CreateInstance(tipo);
            dynamic acceso = shell.CreateShortcut(LnkInicio);
            acceso.TargetPath = exe;
            acceso.Arguments = "--oculta";
            acceso.WorkingDirectory = Path.GetDirectoryName(exe);
            acceso.IconLocation = exe + ",0";
            acceso.Description = "EntradasRM: vigila los avisos de entradas del Real Madrid";
            acceso.Save();
        }
        catch { }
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
    public string AvisoMid { get; set; } = "";
    public string AvisoUrl { get; set; } = "";
    public string AvisoTipo { get; set; } = "";
    public string AvisoPartido { get; set; } = "";
    public bool NoSuspender { get; set; } = true;

    public const string Home = "https://www.realmadrid.com/es-ES";
    // Socios no abonados: página del partido (?venta=socios). Público en general: enlace directo de compra.
    static readonly Regex UrlRe = new(@"https://(?:www\.realmadrid\.com/\S*?/futbol/partidos/entradas/[a-z0-9-]+(?:\?venta=[a-z]+)?|tickets\.realmadrid\.com/[^\s<>""']+)", RegexOptions.IgnoreCase);
    static string Fichero => Path.Combine(Instalador.Carpeta, "config.json");

    public static string BuscarUrl(string s)
    {
        if (string.IsNullOrEmpty(s)) return null;
        var m = UrlRe.Match(s);
        return m.Success ? m.Value : null;
    }

    /// <summary>¿Enlace de la venta a público en general? (no hace falta validar socios)</summary>
    public static bool EsPublico(string url) => url != null && (url.Contains("venta=publico") ||
        (url.StartsWith("https://tickets.realmadrid.com/", StringComparison.OrdinalIgnoreCase) && !url.Contains("verify-access")));

    public static string Partido(string url)
    {
        int i = url.IndexOf("/entradas/", StringComparison.Ordinal);
        if (i < 0) return "Partido";  // enlace directo de compra: sin nombre en la URL
        string slug = Regex.Replace(Regex.Replace(url[(i + 10)..], @"\?.*$", ""), @"(-\d+)+$", "");
        return string.Join(" ", slug.Split('-', StringSplitOptions.RemoveEmptyEntries).Select(p => char.ToUpper(p[0]) + p[1..]));
    }

    public static string Etiqueta(string tipo) => tipo == "publico" ? "Público en general" : "Socios no abonados";

    public List<string[]> Socios()
    {
        var l = new List<string[]>();
        if (Socio1.Trim() != "") l.Add(new[] { Socio1.Trim(), Clave1 });
        if (Socio2.Trim() != "") l.Add(new[] { Socio2.Trim(), Clave2 });
        return l;
    }

    record Guardado(string Socio1, string Clave1, string Socio2, string Clave2, string Ultimo,
                    string AvisoMid = "", string AvisoUrl = "", string AvisoTipo = "", string AvisoPartido = "",
                    bool NoSuspender = true);

    public static Config Cargar()
    {
        var c = new Config();
        try
        {
            if (!File.Exists(Fichero)) return c;
            var g = JsonSerializer.Deserialize<Guardado>(File.ReadAllText(Fichero));
            if (g == null) return c;
            c.Socio1 = g.Socio1 ?? ""; c.Socio2 = g.Socio2 ?? ""; c.Ultimo = g.Ultimo ?? "";
            c.AvisoMid = g.AvisoMid ?? ""; c.AvisoUrl = g.AvisoUrl ?? ""; c.AvisoTipo = g.AvisoTipo ?? "";
            c.AvisoPartido = g.AvisoPartido ?? ""; c.NoSuspender = g.NoSuspender;
            c.Clave1 = Descifrar(g.Clave1); c.Clave2 = Descifrar(g.Clave2);
        }
        catch { }
        return c;
    }

    public void Guardar()
    {
        Directory.CreateDirectory(Instalador.Carpeta);
        var g = new Guardado(Socio1, Cifrar(Clave1), Socio2, Cifrar(Clave2), Ultimo, AvisoMid, AvisoUrl, AvisoTipo,
                             AvisoPartido, NoSuspender);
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

/// <summary>Navegador interno (WebView2) compartido por todas las ventanas, con la sesión guardada en este PC.</summary>
static class Navegador
{
    static Task<CoreWebView2Environment> env;
    public static Task<CoreWebView2Environment> Entorno() => env ??= CoreWebView2Environment.CreateAsync(null,
        Path.Combine(Instalador.Carpeta, "navegador"),
        // Que Telegram siga vivo aunque su ventana esté minimizada o tapada.
        new CoreWebView2EnvironmentOptions("--disable-background-timer-throttling --disable-renderer-backgrounding " +
                                           "--disable-backgrounding-occluded-windows --disable-features=CalculateNativeWinOcclusion"));

    public static string Recurso(string nombre)
    {
        using var s = Assembly.GetExecutingAssembly().GetManifestResourceStream(nombre);
        using var r = new StreamReader(s!, Encoding.UTF8);
        return r.ReadToEnd();
    }

    public static void FaltaWebView2(Exception e) =>
        MessageBox.Show("Falta el componente Microsoft Edge WebView2 en Windows. Instálalo desde\n" +
                        "https://go.microsoft.com/fwlink/p/?LinkId=2124703\n\n(" + e.Message + ")", "EntradasRM");
}

/// <summary>Que Windows no suspenda el PC mientras EntradasRM está abierta (la pantalla sí puede apagarse).</summary>
static class SinSuspender
{
    [DllImport("kernel32.dll")] static extern uint SetThreadExecutionState(uint flags);
    const uint ES_CONTINUOUS = 0x80000000, ES_SYSTEM_REQUIRED = 0x00000001;
    public static void Poner(bool si) { try { SetThreadExecutionState(si ? ES_CONTINUOUS | ES_SYSTEM_REQUIRED : ES_CONTINUOUS); } catch { } }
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

/// <summary>Pantalla principal: avisos de Telegram, socios, enlace del partido y botón para entrar en la preventa.</summary>
class MainForm : Form
{
    readonly Config cfg = Config.Cargar();
    readonly TextBox[] campos = new TextBox[4];
    readonly TextBox enlace = new();
    readonly Label estadoTg = new(), avisoInfo = new();
    readonly NotifyIcon bandeja = new();
    readonly bool oculta;
    TelegramForm telegram;
    bool saliendo;

    public MainForm(string urlInicial, bool oculta)
    {
        this.oculta = oculta;
        Text = "EntradasRM";
        Icon = Estilo.Icono();
        Font = Estilo.Normal;
        ClientSize = new Size(460, 760);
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
        Label Texto(string s, Font f = null, Color? color = null, Label l = null)
        {
            l ??= new Label();
            l.Text = s; l.AutoSize = false; l.Font = f ?? Estilo.Normal; l.ForeColor = color ?? Color.Black;
            l.Height = TextRenderer.MeasureText(s, f ?? Estilo.Normal, new Size(ancho, 0), TextFormatFlags.WordBreak).Height + 4;
            return (Label)Add(l);
        }

        Texto("EntradasRM", new Font("Segoe UI", 18f, FontStyle.Bold), Estilo.AzulBoton);
        Texto("Recoge sola el enlace del aviso de Telegram y entra sola en la preventa, sin pulsar nada: valida a los socios, " +
              "pulsa «Continuar compra» y se para en zonas y asientos. Los asientos y el pago los haces tú.");

        Texto("Avisos de Telegram", Estilo.Negrita);
        Texto("La app vigila el chat de tu bot en una ventana de Telegram Web. La primera vez inicia sesión en ella con el código QR " +
              "(Telegram del móvil → Ajustes → Dispositivos → Vincular dispositivo).");
        Texto("⏳ Abriendo Telegram…", null, Estilo.Gris, estadoTg);
        estadoTg.Height = 44;
        var verTg = (Button)Add(Estilo.Boton("Ver / conectar Telegram", Estilo.Gris));
        verTg.Click += (s, e) => telegram?.Mostrar();
        var inicio = (CheckBox)Add(new CheckBox { Text = "Abrir EntradasRM al encender el PC (para no perder avisos)", Checked = Instalador.ArrancaConWindows, Height = 26 });
        inicio.CheckedChanged += (s, e) => Instalador.ArrancarConWindows(inicio.Checked);
        var despierto = (CheckBox)Add(new CheckBox { Text = "Que el PC no se suspenda mientras EntradasRM esté abierta (24 h)", Checked = cfg.NoSuspender, Height = 26 });
        despierto.CheckedChanged += (s, e) => { cfg.NoSuspender = despierto.Checked; cfg.Guardar(); SinSuspender.Poner(cfg.NoSuspender); };
        SinSuspender.Poner(cfg.NoSuspender);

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

        Texto("Inicia sesión en realmadrid.com (solo la primera vez)", Estilo.Negrita);
        var login = (Button)Add(Estilo.Boton("Iniciar sesión en realmadrid.com", Estilo.Gris));
        login.Click += (s, e) => Abrir(Config.Home, false);

        Texto("Partido", Estilo.Negrita);
        Texto("El enlace del aviso se pone aquí solo y la app entra sola en la preventa. Para entrar otra vez, o con un enlace pegado a mano, usa el botón.");
        Texto("", Estilo.Negrita, Estilo.AzulBoton, avisoInfo);
        avisoInfo.Height = 24;
        enlace.PlaceholderText = "Enlace «Comprar» del aviso";
        enlace.Text = urlInicial ?? cfg.Ultimo;
        Add(enlace);
        var pegar = (Button)Add(Estilo.Boton("Pegar enlace", Estilo.Gris));
        pegar.Click += (s, e) =>
        {
            var u = Clipboard.ContainsText() ? Config.BuscarUrl(Clipboard.GetText()) : null;
            if (u != null) enlace.Text = u; else MessageBox.Show("No hay ningún enlace de partido copiado.", "EntradasRM");
        };

        var entrar = (Button)Add(Estilo.Boton("ENTRAR EN LA PREVENTA", Estilo.AzulBoton, 13f));
        entrar.Click += (s, e) => Entrar();
        if (cfg.AvisoUrl != "") avisoInfo.Text = "Último aviso: " + NombrePartido() + " · " + Config.Etiqueta(cfg.AvisoTipo);

        // Icono junto al reloj: la app sigue vigilando aunque cierres la ventana.
        bandeja.Icon = Icon;
        bandeja.Text = "EntradasRM · vigilando avisos";
        bandeja.Visible = true;
        var menu = new ContextMenuStrip();
        menu.Items.Add("Abrir EntradasRM", null, (s, e) => Mostrar());
        menu.Items.Add("Ver Telegram", null, (s, e) => telegram?.Mostrar());
        menu.Items.Add("Salir", null, (s, e) => { saliendo = true; Close(); });
        bandeja.ContextMenuStrip = menu;
        bandeja.DoubleClick += (s, e) => Mostrar();
        bandeja.BalloonTipClicked += (s, e) => Mostrar();  // ya ha entrado sola: no abre otra ventana

        FormClosing += (s, e) =>
        {
            if (saliendo || e.CloseReason == CloseReason.WindowsShutDown) return;
            e.Cancel = true;
            Hide();
            bandeja.ShowBalloonTip(4000, "EntradasRM sigue vigilando", "Está junto al reloj. Para cerrarla del todo: botón derecho → Salir.", ToolTipIcon.Info);
        };
        FormClosed += (s, e) => { SinSuspender.Poner(false); bandeja.Visible = false; bandeja.Dispose(); };
        Shown += (s, e) =>
        {
            telegram = new TelegramForm(this);
            telegram.Arrancar();
            if (urlInicial != null) Abrir(urlInicial, true);
            if (oculta) BeginInvoke(new Action(Hide));
        };
    }

    public void Mostrar()
    {
        Show();
        if (WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Normal;
        TopMost = true; Activate(); TopMost = false;
    }

    /// <summary>Estado de la ventana de Telegram.</summary>
    public void EstadoTelegram(string e)
    {
        (string t, Color c) = e switch
        {
            "ok" => ("✅ Vigilando el chat de @RMLuciferBot: el enlace del aviso se copiará solo.", Estilo.Verde),
            "login" => ("⚠️ Inicia sesión en Telegram: pulsa «Ver / conectar Telegram» y escanea el QR.", Color.Firebrick),
            "buscando" => ("⏳ Abriendo el chat del bot en Telegram…", Estilo.Gris),
            _ => ("⏳ Abriendo Telegram…", Estilo.Gris),
        };
        estadoTg.Text = t; estadoTg.ForeColor = c;
        if (e == "login" && !oculta) telegram?.Mostrar();
    }

    record Aviso(string enlace, long ts, string mid, string tipo, string partido = "", long abre = 0);

    BrowserForm enCurso;  // ventana de la última venta abierta

    string NombrePartido() => cfg.AvisoPartido != "" ? cfg.AvisoPartido : Config.Partido(cfg.AvisoUrl);

    /// <summary>Ha llegado el aviso «¡YA A LA VENTA…!»: se copia el enlace y se entra sola en la preventa.</summary>
    public void AvisoRecibido(string json)
    {
        Aviso a;
        try { a = JsonSerializer.Deserialize<Aviso>(json); } catch { return; }
        if (a == null || Config.BuscarUrl(a.enlace) == null || a.mid == cfg.AvisoMid) return;
        cfg.AvisoMid = a.mid; cfg.AvisoUrl = a.enlace; cfg.AvisoTipo = a.tipo == "publico" ? "publico" : "socios";
        cfg.AvisoPartido = a.partido ?? "";
        cfg.Ultimo = a.enlace;
        cfg.Guardar();
        enlace.Text = a.enlace;
        string que = NombrePartido() + " · " + Config.Etiqueta(cfg.AvisoTipo);
        avisoInfo.Text = "📩 Enlace del aviso: " + que;
        if (enCurso != null && enCurso.Ocupada)
        {
            if (enCurso.EsDe(a.enlace, cfg.AvisoTipo == "publico"))
            {
                // Ya está dentro de esta venta: si eliges asientos no se toca; si espera, se pone delante sin recargar.
                if (!enCurso.EnTusManos) { enCurso.Abre = a.abre; enCurso.AlFrente(); }
            }
            else bandeja.ShowBalloonTip(15000, "🎟️ Otra venta: enlace copiado", que + "\nEstás con otro partido. Para cambiar: ENTRAR EN LA PREVENTA.", ToolTipIcon.Info);
            return;
        }
        Mostrar();
        bandeja.ShowBalloonTip(15000, "🤖 EntradasRM entra sola en la preventa", que, ToolTipIcon.Info);
        Task.Run(() =>
        {
            try { for (int i = 0; i < 3; i++) { Console.Beep(1000, 200); Thread.Sleep(100); } }
            catch { System.Media.SystemSounds.Exclamation.Play(); }
        });
        Abrir(a.enlace, true, a.abre);  // como si pulsaras «ENTRAR EN LA PREVENTA»
    }

    void Entrar()
    {
        Mostrar();
        var u = Config.BuscarUrl(enlace.Text);
        if (u == null) { MessageBox.Show("Aún no ha llegado ningún aviso: pega el enlace «Comprar» del aviso.", "EntradasRM"); return; }
        Abrir(u, true);
    }

    void GuardarCampos()
    {
        cfg.Socio1 = campos[0].Text.Trim(); cfg.Clave1 = campos[1].Text;
        cfg.Socio2 = campos[2].Text.Trim(); cfg.Clave2 = campos[3].Text;
        cfg.Guardar();
    }

    void Abrir(string url, bool auto, long abre = 0)
    {
        GuardarCampos();
        bool publico = auto && (Config.EsPublico(url) || (url == cfg.AvisoUrl && cfg.AvisoTipo == "publico"));
        if (auto && !publico && cfg.Socios().Count == 0) { MessageBox.Show("Pon al menos el socio 1 y su contraseña.", "EntradasRM"); return; }
        if (auto) { cfg.Ultimo = url; cfg.Guardar(); }
        var v = new BrowserForm(url, auto, publico, cfg) { Abre = abre };
        if (auto) enCurso = v;
        v.Show(this);
    }
}

/// <summary>Ventana de Telegram Web: vigila el chat del bot y pasa el enlace del aviso a la app.</summary>
class TelegramForm : Form
{
    const string Url = "https://web.telegram.org/k/#@RMLuciferBot";
    readonly WebView2 web = new() { Dock = DockStyle.Fill };
    readonly MainForm app;
    readonly System.Windows.Forms.Timer vigia = new() { Interval = 60000 };
    bool cerrar;

    public TelegramForm(MainForm app)
    {
        this.app = app;
        Text = "EntradasRM · Telegram (no la cierres: vigila los avisos)";
        Icon = Estilo.Icono();
        ClientSize = new Size(900, 720);
        ShowInTaskbar = false;
        Controls.Add(web);
        FormClosing += (s, e) => { if (!cerrar && e.CloseReason == CloseReason.UserClosing) { e.Cancel = true; WindowState = FormWindowState.Minimized; Hide(); } };
        app.FormClosed += (s, e) => { cerrar = true; Close(); };
    }

    public void Mostrar()
    {
        ShowInTaskbar = true;
        Show();
        if (WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Normal;
        Activate();
    }

    /// <summary>Crea la ventana (escondida) y carga Telegram Web.</summary>
    public async void Arrancar()
    {
        // La ventana tiene que existir para que funcione el navegador, pero no estorba: queda minimizada y oculta.
        WindowState = FormWindowState.Minimized;
        Show();
        Hide();
        try
        {
            await web.EnsureCoreWebView2Async(await Navegador.Entorno());
        }
        catch (Exception e) { Navegador.FaltaWebView2(e); return; }
        var cw = web.CoreWebView2;
        cw.Settings.IsStatusBarEnabled = false;
        await cw.AddScriptToExecuteOnDocumentCreatedAsync(Navegador.Recurso("telegram.js"));
        cw.WebMessageReceived += (s, e) =>
        {
            string m = e.TryGetWebMessageAsString() ?? "";
            if (m.StartsWith("tg:")) app.EstadoTelegram(m[3..]);
            else if (m.StartsWith("aviso:")) app.AvisoRecibido(m[6..]);
        };
        cw.NewWindowRequested += (s, e) =>
        {
            e.Handled = true;   // los enlaces del chat se abren en tu navegador normal
            try { Process.Start(new ProcessStartInfo(e.Uri) { UseShellExecute = true }); } catch { }
        };
        cw.ProcessFailed += (s, e) => { try { cw.Reload(); } catch { } };
        cw.Navigate(Url);
        // Si Telegram Web se queda colgado, se recarga solo.
        vigia.Tick += async (s, e) =>
        {
            try
            {
                string r = await cw.ExecuteScriptAsync("window.__entradasRM ? 1 : 0");
                if (r != "1") cw.Navigate(Url);
            }
            catch { }
        };
        vigia.Start();
    }
}

/// <summary>Navegador de la app: hace la preventa sola hasta la página de zonas y asientos.</summary>
class BrowserForm : Form
{
    const int TickMs = 300, RecargaMs = 4000;
    // Con más de 3 min por delante se recarga 1 vez por minuto, para que la web no bloquee la conexión.
    const long CercaMs = 180_000, RecargaLejosMs = 60_000;
    static long Ahora => DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();

    /// <summary>Hora (Unix, ms) a la que abre la venta; 0 = ya abierta o no se sabe.</summary>
    public long Abre { get; set; }
    readonly long inicio = Ahora;
    long tuyaDesde;  // desde cuándo la llevas tú (asientos a la vista o «Parar»)
    public bool EnTusManos => tuyaDesde > 0;
    public bool Ocupada => !IsDisposed && !Disposing &&
        (EnTusManos ? Ahora - tuyaDesde < 30 * 60_000L : auto && Ahora - Math.Max(inicio, Abre) < 3 * 3600_000L);
    public bool EsDe(string u, bool pub) => url == u && publico == pub;
    readonly WebView2 web = new() { Dock = DockStyle.Fill };
    readonly Label estado = new() { Dock = DockStyle.Fill, ForeColor = Color.White, Font = new Font("Segoe UI", 11f), TextAlign = ContentAlignment.MiddleLeft, Padding = new Padding(10, 0, 0, 0) };
    readonly Button parar = new() { Dock = DockStyle.Right, Width = 110, FlatStyle = FlatStyle.Flat, ForeColor = Color.White, BackColor = Estilo.AzulBoton, Font = new Font("Segoe UI", 10f, FontStyle.Bold) };
    readonly System.Windows.Forms.Timer timer = new() { Interval = TickMs };
    readonly Stopwatch reloj = new();
    readonly string url;
    readonly Config cfg;
    readonly string script;
    bool auto, listo, cargando, ocupado, publico;
    int validados;
    long t0 = -1, ultimaCarga;

    public BrowserForm(string url, bool auto, bool publico, Config cfg)
    {
        this.url = url; this.auto = auto; this.publico = publico; this.cfg = cfg;
        script = Navegador.Recurso("auto.js");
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
        Poner(auto ? (publico ? "🤖 Abriendo la venta a público en general…" : "🤖 Abriendo la preventa de socios…")
                   : "Inicia sesión y cierra esta ventana", false);
        Load += async (s, e) => await Iniciar();
    }

    async Task Iniciar()
    {
        try
        {
            await web.EnsureCoreWebView2Async(await Navegador.Entorno());
        }
        catch (Exception e)
        {
            Navegador.FaltaWebView2(e);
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
        cw.NavigationCompleted += async (s, e) =>
        {
            cargando = false; ultimaCarga = reloj.ElapsedMilliseconds;
            bool caida = !e.IsSuccess && (e.HttpStatusCode >= 500 || e.WebErrorStatus is CoreWebView2WebErrorStatus.Timeout
                or CoreWebView2WebErrorStatus.ServerUnreachable or CoreWebView2WebErrorStatus.CannotConnect
                or CoreWebView2WebErrorStatus.ConnectionReset or CoreWebView2WebErrorStatus.ConnectionAborted
                or CoreWebView2WebErrorStatus.Disconnected or CoreWebView2WebErrorStatus.HostNameNotResolved);
            if (!caida || !this.auto || listo) return;
            // La web no responde (saturada al abrir la venta): vuelve a entrar por el enlace.
            Poner("🔁 La web no responde: lo intento otra vez…", false);
            await Task.Delay(4000);
            if (this.auto && !listo && !cargando && !IsDisposed) cw.Navigate(url);
        };
        cw.Navigate(url);
        if (auto) timer.Start();
    }

    string CfgJson() => JsonSerializer.Serialize(new { socios = cfg.Socios(), validados, t0 = t0 >= 0 ? 1 : 0, publico });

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
            case "sinboton": case "sinventa":
                long falta = Abre - Ahora;
                Poner(falta > 0 ? $"⏳ La venta abre a las {DateTimeOffset.FromUnixTimeMilliseconds(Abre + 30_000).ToLocalTime():HH:mm}. Entro sola en cuanto abra: no cierres esta ventana"
                                : "⏳ Esperando a que abra la venta…", false);
                if (!cargando && reloj.ElapsedMilliseconds - ultimaCarga > (falta > CercaMs ? RecargaLejosMs : RecargaMs)) { cargando = true; web.CoreWebView2.Reload(); }
                break;
            case "nosesion": Poner("🔑 No hay sesión: inicia sesión aquí mismo y sigo yo", false); break;
            case "login": Poner("🔑 Inicia sesión con tu cuenta de socio", false); break;
            case "preventa": case "abriendo": Poner("👆 Pulsado «Preventa Socios»…", false); break;
            case "cola": Poner("🚶 En la cola. Cuando sea tu turno valido a los socios.", false); break;
            case "verificacion": Poner("🛡️ Esperando la verificación de la web: si sale la casilla, márcala tú", false); break;
            case "cargando": Poner("⏳ Cargando la página…", false); break;
            case "sinmas": Poner("✅ Todos los socios validados: paso a zonas y asientos…", false); break;
            case "bloqueado": Poner("🛡️ La web ha bloqueado la conexión: espera un poco y recarga", false); break;
            case "continuar": if (publico) Poner("👆 Pulsado «Continuar compra»…", false); break;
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
                tuyaDesde = Ahora;
                timer.Stop();
                string seg = t0 >= 0 ? $" en {(reloj.ElapsedMilliseconds - t0) / 1000.0:0.0} s" : "";
                Poner((publico || validados == 0 ? "✅ Ya estás en la venta" : "✅ Socios validados" + seg) + ". ELIGE TÚ ZONA Y ASIENTOS", true);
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
        tuyaDesde = Ahora;
        timer.Stop();
        Poner(s, false);
    }

    [DllImport("user32.dll")] static extern bool FlashWindow(IntPtr hwnd, bool invert);

    public void AlFrente()
    {
        try
        {
            if (WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Maximized;
            TopMost = true; Activate(); TopMost = false;
            FlashWindow(Handle, true);
        }
        catch { }
    }

    void Avisar()
    {
        AlFrente();
        Task.Run(() =>
        {
            try { for (int i = 0; i < 3; i++) { Console.Beep(1200, 250); Thread.Sleep(120); } }
            catch { System.Media.SystemSounds.Exclamation.Play(); }
        });
    }
}
