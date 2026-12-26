package studio.nuevo;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.view.View;
import android.view.Gravity;
import android.view.Window;
import android.view.WindowInsets;
import android.widget.FrameLayout;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.util.concurrent.ExecutorService;
import java.util.function.Consumer;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** Actividad principal nativa: vinculación, estudio, avisos y conexión al puente de la PC. */
public final class Inicio extends Activity {
    static volatile boolean visible;
    private static java.lang.ref.WeakReference<Inicio> enPantalla = new java.lang.ref.WeakReference<>(null);

    /** Abre la confirmación de Android desde esta actividad, en el hilo principal. */
    static boolean abrirDesdeApp(Intent confirmar) {
        Inicio a = enPantalla.get();
        if (a == null || a.isFinishing()) return false;
        a.runOnUiThread(() -> {
            try { a.startActivity(confirmar); }
            catch (RuntimeException error) { Actualizador.confirmacionPendiente = confirmar; }
        });
        return true;
    }

    private static final String RUTA_VINCULAR = "nativa://vincular";
    private static final String RUTA_SIN_CONEXION = "nativa://sin-conexion";
    private static final int PERMISO_AVISOS = 8;
    private static final int PERMISO_RED_LOCAL = 9;
    private static final int FOTO_PERSONAJE = 10;
    private static final int ARCHIVO_PROMPTS = 11;
    private static final int FOTOS_DATASET = 12;
    // Android 17 (API 37): permiso de red local para encontrar la PC por Wi‑Fi. Constante en texto para compilar igual.
    private static final String RED_LOCAL = "android.permission.ACCESS_LOCAL_NETWORK";

    private final Handler principal = new Handler(Looper.getMainLooper());
    private final ExecutorService trabajos = new java.util.concurrent.ThreadPoolExecutor(3, 3, 0,
            java.util.concurrent.TimeUnit.SECONDS, new java.util.concurrent.LinkedBlockingQueue<>(),
            new java.util.concurrent.ThreadPoolExecutor.DiscardPolicy());   // con la pantalla cerrada, lo que llega tarde se descarta
    private Conexion conexion;
    private ApiNativa apiNativa;
    private Consumer<byte[]> fotoPersonaje;
    private Consumer<java.util.List<Uri>> fotosDataset;
    private Consumer<String> archivoPrompts;
    private ConnectivityManager.NetworkCallback red;
    private FrameLayout raiz;
    private EstudioNativo estudioNativo;
    private volatile String pagina = "";
    private volatile boolean conectando, revisando;
    private volatile Network redActual;
    private boolean revisarOtraVez;   // solo en el hilo principal
    private String destino;
    private final Runnable revisarRed = this::revisarRuta;

    /** Si la app se cierra sola, guarda dónde y lo manda al registro de la PC (/api/diag/crash_...) al volver a abrir. */
    private void registrarCierres() {
        android.content.SharedPreferences p = getSharedPreferences("cierres", MODE_PRIVATE);
        String pendiente = p.getString("ultimo", "");
        if (!pendiente.isEmpty()) {
            p.edit().remove("ultimo").apply();
            Conexion c = conexion;
            new Thread(() -> { try { c.pedir("/api/diag/crash_" + pendiente, null, null, 1000); } catch (Exception ignorada) { } }).start();
        }
        Thread.UncaughtExceptionHandler previo = Thread.getDefaultUncaughtExceptionHandler();
        if (previo instanceof Cierre) return;
        Thread.setDefaultUncaughtExceptionHandler(new Cierre(p, previo));
    }

    private static final class Cierre implements Thread.UncaughtExceptionHandler {
        private final android.content.SharedPreferences p;
        private final Thread.UncaughtExceptionHandler previo;
        Cierre(android.content.SharedPreferences p, Thread.UncaughtExceptionHandler previo) { this.p = p; this.previo = previo; }
        @Override public void uncaughtException(Thread hilo, Throwable error) {
            try { Registro.cierre(hilo, error); } catch (Throwable ignorada) { }
            try {
                Throwable raiz = error;
                while (raiz.getCause() != null && raiz.getCause() != raiz) raiz = raiz.getCause();
                StringBuilder b = new StringBuilder(raiz.getClass().getSimpleName());
                for (StackTraceElement el : raiz.getStackTrace()) {
                    if (el.getClassName().startsWith("studio.nuevo")) { b.append('_').append(el.getFileName()).append('_').append(el.getLineNumber()); break; }
                }
                String texto = b.toString().replaceAll("[^A-Za-z0-9_.]", "");
                p.edit().putString("ultimo", texto.length() > 150 ? texto.substring(0, 150) : texto)
                        .putString("veces", Reparador.sumar(p.getString("veces", ""), System.currentTimeMillis())).commit();
            } catch (Throwable ignorada) { }
            if (previo != null) previo.uncaughtException(hilo, error);
        }
    }

    @Override protected void onCreate(Bundle estado) {
        super.onCreate(estado);
        Window ventana = getWindow();
        ventana.getDecorView().setBackgroundColor(Color.rgb(11, 11, 18));
        if (Build.VERSION.SDK_INT < 35) {
            // Desde la API 35 la app va de borde a borde y estos colores se ignoran (se usan los insets de abajo).
            ventana.setStatusBarColor(Color.rgb(11, 11, 18));
            ventana.setNavigationBarColor(Color.rgb(11, 11, 18));
        }
        conexion = new Conexion(this);
        registrarCierres();
        Registro.iniciar(this, conexion, version());
        Reparador.alAbrir(this);
        apiNativa = new ApiNativa(conexion, trabajos);
        Avisos.crearCanales(this);
        destino = getIntent().getStringExtra("destino");
        recibirCompartida(getIntent());

        // Borde a borde: el contenido no queda debajo de la barra de estado, la de navegación, el recorte ni el teclado.
        raiz = new FrameLayout(this);
        raiz.setBackgroundColor(Color.rgb(11, 11, 18));
        raiz.setOnApplyWindowInsetsListener((vista, insets) -> {
            if (Build.VERSION.SDK_INT >= 30) {
                android.graphics.Insets margen = insets.getInsets(WindowInsets.Type.systemBars()
                        | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                vista.setPadding(margen.left, margen.top, margen.right, margen.bottom);
                return WindowInsets.CONSUMED;
            }
            vista.setPadding(insets.getSystemWindowInsetLeft(), insets.getSystemWindowInsetTop(),
                    insets.getSystemWindowInsetRight(), insets.getSystemWindowInsetBottom());
            return insets.consumeSystemWindowInsets();
        });
        setContentView(raiz);
        if (Build.VERSION.SDK_INT >= 33) {
            // Atrás predictivo (API 36+ ya no llama a onBackPressed).
            getOnBackInvokedDispatcher().registerOnBackInvokedCallback(
                    android.window.OnBackInvokedDispatcher.PRIORITY_DEFAULT, this::manejarAtras);
        }
        pedirRedLocal();

        if (conexion.vinculada()) conectar();
        else cargar(RUTA_VINCULAR);
        escucharRed();
        Revision.programar(this);
        limpiarDisco();
    }

    /** Al abrir: borra lo que quedó en la caché privada (copias para compartir y actualizaciones ya instaladas). */
    private void limpiarDisco() {
        new Thread(() -> {
            long limite = System.currentTimeMillis() - 30 * 60_000L;   // lo reciente puede estar en uso (otra app, instalador)
            java.io.File base = getCacheDir();
            java.io.File[] compartidos = new java.io.File(base, Archivos.CARPETA).listFiles();
            if (compartidos != null) for (java.io.File f : compartidos) if (f.lastModified() < limite) f.delete();
            java.io.File apk = new java.io.File(base, "actualizacion.apk");
            if (apk.isFile() && apk.lastModified() < limite) apk.delete();
        }).start();
    }

    /** «Compartir → Identificar personaje» desde la galería o el navegador: la hoja de Entrenar identifica la imagen. */
    private void recibirCompartida(Intent intent) {
        if (intent == null) return;
        java.util.ArrayList<Uri> uris = new java.util.ArrayList<>();
        if (Intent.ACTION_SEND.equals(intent.getAction())) {
            Uri uri = intent.getParcelableExtra(Intent.EXTRA_STREAM);
            if (uri != null) uris.add(uri);
        } else if (Intent.ACTION_SEND_MULTIPLE.equals(intent.getAction())) {   // varias fotos: cada una se identifica
            java.util.ArrayList<Uri> varias = intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM);
            if (varias != null) for (Uri u : varias) if (u != null) uris.add(u);
        }
        if (uris.isEmpty()) return;
        intent.setAction(Intent.ACTION_MAIN);
        PantallaEntrenar.compartida = uris;
        if (estudioNativo != null) estudioNativo.abrirEntrenar();
    }

    @Override protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        recibirCompartida(intent);
        String nuevo = intent.getStringExtra("destino");
        if (nuevo != null && estudioNativo != null) {
            estudioNativo.mostrarSeccion(nuevo.replaceAll("[^a-z]", ""));
        } else if (nuevo != null) {
            destino = nuevo;
        }
    }

    @Override protected void onResume() {
        super.onResume();
        visible = true;
        Registro.anotar("app", "a la vista");
        enPantalla = new java.lang.ref.WeakReference<>(this);
        Intent pendiente = Actualizador.confirmacionPendiente;
        if (pendiente != null) {
            Actualizador.confirmacionPendiente = null;
            try { startActivity(pendiente); } catch (RuntimeException ignorada) { }
        }
        if (estudioNativo != null) estudioNativo.reanudar();
        Avisos.quitar(this, Avisos.ID_RESULTADO);
    }

    /** Android pide memoria: en segundo plano se vacía la caché de imágenes; con presión, la mitad. */
    @Override public void onTrimMemory(int nivel) {
        super.onTrimMemory(nivel);
        if (estudioNativo != null) estudioNativo.img.recortar(nivel);
    }

    /** La app deja de verse: a los 30 s se sueltan las imágenes, también las que están puestas; al volver se piden de nuevo. */
    @Override protected void onStop() {
        if (estudioNativo != null) estudioNativo.img.ocultar();
        super.onStop();
    }

    @Override protected void onPause() {
        visible = false;
        Registro.anotar("app", "en segundo plano");
        Actualizador.oculta(this);
        if (estudioNativo != null) estudioNativo.suspender();
        super.onPause();
    }

    @Override protected void onDestroy() {
        if (estudioNativo != null) estudioNativo.cerrar();
        if (red != null) {
            try {
                getSystemService(ConnectivityManager.class).unregisterNetworkCallback(red);
            } catch (RuntimeException ignorada) { }
        }
        principal.removeCallbacks(revisarRed);
        trabajos.shutdownNow();
        super.onDestroy();
    }

    @Override public void onBackPressed() {
        manejarAtras();
    }

    private void manejarAtras() {
        if (estudioNativo != null && estudioNativo.volver()) return;
        atras();
    }

    /** Red local (API 37+): sin este permiso solo se llega a la PC por internet (Funnel). */
    private void pedirRedLocal() {
        if (Build.VERSION.SDK_INT >= 37 && checkSelfPermission(RED_LOCAL) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{RED_LOCAL}, PERMISO_RED_LOCAL);
        }
    }

    private void atras() {
        moveTaskToBack(true);
    }

    @Override protected void onActivityResult(int pedido, int resultado, Intent datos) {
        if (pedido == FOTO_PERSONAJE) {
            Consumer<byte[]> callback = fotoPersonaje;
            fotoPersonaje = null;
            if (callback != null && resultado == RESULT_OK && datos != null && datos.getData() != null) {
                Uri uri = datos.getData();
                trabajos.execute(() -> {
                    byte[] bytes = null;
                    try (InputStream input = getContentResolver().openInputStream(uri);
                         ByteArrayOutputStream output = new ByteArrayOutputStream()) {
                        if (input != null) {
                            byte[] bloque = new byte[16384]; int total = 0, n;
                            while ((n = input.read(bloque)) != -1 && total <= 8_000_000) { output.write(bloque, 0, n); total += n; }
                            if (total <= 8_000_000) bytes = output.toByteArray();
                        }
                    } catch (Exception ignored) { }
                    byte[] resultadoFoto = bytes;
                    principal.post(() -> callback.accept(resultadoFoto));
                });
            } else if (callback != null) callback.accept(null);
            return;
        }
        if (pedido == FOTOS_DATASET) {
            Consumer<java.util.List<Uri>> callback = fotosDataset; fotosDataset = null;
            if (callback == null) return;
            java.util.ArrayList<Uri> uris = new java.util.ArrayList<>();
            if (resultado == RESULT_OK && datos != null) {
                android.content.ClipData clip = datos.getClipData();
                if (clip != null) for (int i = 0; i < clip.getItemCount(); i++) { if (clip.getItemAt(i).getUri() != null) uris.add(clip.getItemAt(i).getUri()); }
                else if (datos.getData() != null) uris.add(datos.getData());
            }
            callback.accept(uris);
            return;
        }
        if (pedido == ARCHIVO_PROMPTS) {
            Consumer<String> callback = archivoPrompts; archivoPrompts = null;
            if (callback == null) return;
            if (resultado != RESULT_OK || datos == null || datos.getData() == null) { callback.accept(null); return; }
            Uri uri = datos.getData();
            trabajos.execute(() -> {
                String contenido = null;
                try (InputStream input = getContentResolver().openInputStream(uri); ByteArrayOutputStream output = new ByteArrayOutputStream()) {
                    if (input != null) {
                        byte[] bloque = new byte[8192]; int total = 0, n;
                        while ((n = input.read(bloque)) != -1 && total <= 262_144) { output.write(bloque, 0, n); total += n; }
                        if (total <= 262_144) contenido = new String(output.toByteArray(), StandardCharsets.UTF_8);
                    }
                } catch (Exception ignored) { }
                String finalContenido = contenido; principal.post(() -> callback.accept(finalContenido));
            });
            return;
        }
        super.onActivityResult(pedido, resultado, datos);
    }

    void elegirImagenNativa(Consumer<byte[]> callback) {
        fotoPersonaje = callback;
        Intent intent = new Intent(Intent.ACTION_GET_CONTENT);
        intent.setType("image/*");
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        startActivityForResult(Intent.createChooser(intent, "Elegir retrato"), FOTO_PERSONAJE);
    }

    /** Varias fotos para un dataset de entrenamiento (las lee después {@link #fotoDataset}). */
    void elegirImagenesNativas(Consumer<java.util.List<Uri>> callback) {
        fotosDataset = callback;
        Intent intent = new Intent(Intent.ACTION_GET_CONTENT);
        intent.setType("image/*");
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        intent.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
        startActivityForResult(Intent.createChooser(intent, "Elegir fotos para entrenar"), FOTOS_DATASET);
    }

    /** Lee la foto en segundo plano, la endereza según EXIF, la achica (lado ≤ 1280) sobre blanco y la entrega en JPEG. */
    void fotoDataset(Uri uri, Consumer<byte[]> listo) { fotoDataset(uri, 1280, listo); }

    /** Con otro lado máximo: las imágenes del diseño van más grandes para que se vean los detalles. */
    void fotoDataset(Uri uri, int lado, Consumer<byte[]> listo) {
        trabajos.execute(() -> {
            byte[] salida = null;
            try {
                byte[] datos;
                try (InputStream input = getContentResolver().openInputStream(uri); ByteArrayOutputStream output = new ByteArrayOutputStream()) {
                    if (input == null) throw new java.io.IOException();
                    byte[] bloque = new byte[32768]; int total = 0, n;
                    while ((n = input.read(bloque)) != -1 && total <= 40_000_000) { output.write(bloque, 0, n); total += n; }
                    datos = output.toByteArray();
                }
                int giro = 0;
                try (InputStream input = new java.io.ByteArrayInputStream(datos)) {
                    switch (new android.media.ExifInterface(input).getAttributeInt(android.media.ExifInterface.TAG_ORIENTATION, 1)) {
                        case android.media.ExifInterface.ORIENTATION_ROTATE_90: giro = 90; break;
                        case android.media.ExifInterface.ORIENTATION_ROTATE_180: giro = 180; break;
                        case android.media.ExifInterface.ORIENTATION_ROTATE_270: giro = 270; break;
                        default: break;
                    }
                } catch (Exception ignorada) { }
                android.graphics.Bitmap b = Imagenes.decodificar(datos, lado);
                if (b != null) {
                    float escala = Math.min(1f, (float) lado / Math.max(b.getWidth(), b.getHeight()));
                    android.graphics.Matrix m = new android.graphics.Matrix();
                    m.postScale(escala, escala);
                    if (giro != 0) m.postRotate(giro);
                    android.graphics.Bitmap g = android.graphics.Bitmap.createBitmap(b, 0, 0, b.getWidth(), b.getHeight(), m, true);
                    android.graphics.Bitmap lienzo = android.graphics.Bitmap.createBitmap(g.getWidth(), g.getHeight(), android.graphics.Bitmap.Config.ARGB_8888);
                    android.graphics.Canvas canvas = new android.graphics.Canvas(lienzo);
                    canvas.drawColor(Color.WHITE);
                    canvas.drawBitmap(g, 0, 0, new android.graphics.Paint(android.graphics.Paint.FILTER_BITMAP_FLAG));
                    try (ByteArrayOutputStream s = new ByteArrayOutputStream()) {
                        lienzo.compress(android.graphics.Bitmap.CompressFormat.JPEG, 95, s);
                        salida = s.toByteArray();
                    }
                    if (g != b) g.recycle();
                    b.recycle(); lienzo.recycle();
                }
            } catch (Exception | OutOfMemoryError ignorada) { }
            byte[] fin = salida;
            principal.post(() -> listo.accept(fin));
        });
    }

    void elegirArchivoPromptsNativo(Consumer<String> callback) {
        archivoPrompts = callback;
        Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        intent.setType("*/*"); intent.addCategory(Intent.CATEGORY_OPENABLE);
        startActivityForResult(intent, ARCHIVO_PROMPTS);
    }

    JSONObject accionNativa(String accion, JSONObject datos) {
        try { return atender(accion, datos == null ? new JSONObject() : datos, false); }
        catch (Exception error) {
            JSONObject salida = new JSONObject();
            try { salida.put("error", error.getMessage() == null ? "No se pudo completar la acción." : error.getMessage()); }
            catch (JSONException ignored) { }
            return salida;
        }
    }

    void mediosNativos(String accion, JSONObject datos, Consumer<JSONObject> callback) {
        trabajos.execute(() -> {
            JSONObject resultado;
            try { resultado = atender(accion, datos == null ? new JSONObject() : datos, false); }
            catch (Exception error) {
                resultado = new JSONObject();
                try { resultado.put("error", error.getMessage() == null ? "No se pudo completar la acción." : error.getMessage()); }
                catch (JSONException ignored) { }
            }
            JSONObject fin = resultado;
            principal.post(() -> callback.accept(fin));
        });
    }

    /** aMano: lo tocó el usuario; si no, espera a que la app quede en segundo plano. */
    void actualizarNativa(Consumer<String> avance, boolean aMano) {
        Actualizador.instalar(this, (fase, porcentaje) -> principal.post(() -> avance.accept(fase + ":" + porcentaje)), aMano);
    }

    void consultarActualizacionNativa(Consumer<JSONObject> callback) {
        trabajos.execute(() -> {
            JSONObject estado;
            try { estado = Actualizador.consultar(this); }
            catch (Exception error) { estado = new JSONObject(); try { estado.put("error", error.getMessage()); } catch (JSONException ignored) { } }
            JSONObject resultado = estado;
            principal.post(() -> callback.accept(resultado));
        });
    }

    void abrirUrlNativa(String url) {
        try { startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url))); } catch (RuntimeException ignored) { }
    }

    @Override public void onRequestPermissionsResult(int pedido, String[] permisos, int[] resultados) {
        // Con el permiso de red local recién dado, vuelve a buscar la PC por Wi‑Fi.
        if (pedido == PERMISO_RED_LOCAL && resultados.length > 0 && resultados[0] == PackageManager.PERMISSION_GRANTED
                && conexion.vinculada()) principal.post(this::revisarRuta);
    }

    // Navegación ------------------------------------------------------------------------------
    private void cargar(String url) {
        principal.post(() -> {
            pagina = url;
            Registro.anotar("pantalla", url.startsWith("http") ? "estudio por " + Conexion.via(url) : url);
            if (url.startsWith("http")) Registro.conRed();
            if (url.startsWith(RUTA_VINCULAR)) {
                if (estudioNativo != null) estudioNativo.cerrar();
                estudioNativo = null;
                raiz.removeAllViews();
                Uri uri = Uri.parse(url);
                raiz.addView(new VinculacionNativa(this, uri.getQueryParameter("motivo")),
                        new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT,
                                FrameLayout.LayoutParams.MATCH_PARENT));
                return;
            }
            if (url.startsWith(RUTA_SIN_CONEXION)) {
                if (estudioNativo != null) estudioNativo.cerrar();
                estudioNativo = null; raiz.removeAllViews();
                pantallaSinConexion(Uri.parse(url).getQueryParameter("motivo"));
                return;
            }
            if (url.startsWith(conexion.base() + "/movil/")) {
                if (estudioNativo != null) estudioNativo.cerrar();
                raiz.removeAllViews();
                estudioNativo = new EstudioNativo(this, apiNativa, url);
                raiz.addView(estudioNativo, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT,
                        FrameLayout.LayoutParams.MATCH_PARENT));
                return;
            }
            raiz.removeAllViews(); pantallaSinConexion("");
        });
    }

    private void pantallaSinConexion(String motivo) {
        raiz.addView(new SinConexionNativa(this, motivo, conexion.nombrePc(), version(), this::conectar, () -> cargar(RUTA_VINCULAR)),
                new FrameLayout.LayoutParams(-1, -1));
    }

    void generandoNativo() { Seguimiento.trabajo(this); }

    String codigoNativo() { return conexion.codigo(); }
    String ipNativa() { return conexion.ip(); }
    String remotaNativa() { return conexion.remota(); }

    void buscarPCsNativo(Consumer<Map<String, String>> callback) {
        trabajos.execute(() -> {
            Map<String, String> pcs = Conexion.buscar();
            principal.post(() -> callback.accept(pcs));
        });
    }

    void vincularNativo(JSONObject datos, Consumer<String> callback) {
        trabajos.execute(() -> {
            String error;
            try {
                error = vincular(datos).optString("error", "");
            } catch (Exception fallo) {
                error = fallo.getMessage() == null ? "No se pudo conectar con la PC." : fallo.getMessage();
            }
            String resultado = error;
            principal.post(() -> callback.accept(resultado));
        });
    }

    /** Elige la ruta que responde y abre el estudio nativo. */
    private void conectar() {
        if (conectando) return;
        conectando = true;
        cargar(RUTA_SIN_CONEXION + "?motivo=buscando");
        trabajos.execute(() -> {
            try {
                String ruta = conexion.elegirRuta();
                if (ruta == null) {
                    cargar(RUTA_SIN_CONEXION);
                } else if ("401".equals(ruta)) {
                    conexion.olvidarCodigo();
                    Seguimiento.ajustar(this);
                    cargar(RUTA_VINCULAR + "?motivo=codigo");
                } else if ("429".equals(ruta)) {
                    cargar(RUTA_SIN_CONEXION + "?motivo=bloqueo");
                } else {
                    String ir = destino == null ? "" : "#" + destino.replaceAll("[^a-z]", "");
                    destino = null;
                    cargar(ruta + "/movil/" + ir);
                    Seguimiento.ajustar(this);
                    pedirPermisoAvisos(false);
                    Actualizador.revisar(this, false);
                }
            } catch (Exception error) {
                cargar(RUTA_SIN_CONEXION);
            } finally {
                conectando = false;
            }
        });
    }

    private void escucharRed() {
        ConnectivityManager manager = getSystemService(ConnectivityManager.class);
        if (manager == null) return;
        red = new ConnectivityManager.NetworkCallback() {
            @Override public void onAvailable(Network network) {
                boolean otra = redActual != null && !network.equals(redActual) || redPerdida;
                redActual = network;
                redPerdida = false;
                Registro.anotar("red", "disponible" + (otra ? " (cambió)" : ""));
                if (otra) avisarCambio();
                programarRevision();
            }
            @Override public void onLost(Network network) {
                redPerdida = true;
                Registro.anotar("red", "perdida");
                avisarCambio();
                programarRevision();
            }
        };
        try {
            manager.registerDefaultNetworkCallback(red);
        } catch (RuntimeException ignorada) {
            red = null;
        }
    }

    private volatile boolean redPerdida;

    /** Empezó un cambio de red: los pedidos esperan la ruta nueva en vez de mostrar un error. */
    private void avisarCambio() {
        if (!pagina.startsWith("http")) return;
        Conexion.cambiando(true);
        principal.post(() -> { if (estudioNativo != null) estudioNativo.redCambiando(); });
    }

    /** El sondeo falla seguido sin aviso de Android (la PC cambió de IP, el Wi‑Fi quedó sin salida): busca otra ruta. */
    void buscarRuta() { principal.post(revisarRed); }

    void programarRevision() {
        principal.removeCallbacks(revisarRed);
        principal.postDelayed(revisarRed, 600);
    }

    /** Al cambiar de red (Wi‑Fi de casa ↔ datos) vuelve a elegir la ruta. La pantalla no se rearma: sigue
     *  donde estaba, con la dirección nueva (rearmarla perdía lo abierto y los pedidos viejos cerraban la app). */
    private void revisarRuta() {
        if (!conexion.vinculada() || conectando) return;
        String actual = pagina;
        if (actual.startsWith(RUTA_SIN_CONEXION)) {
            conectar();
            return;
        }
        if (actual.startsWith("nativa://")) return;
        if (revisando) { revisarOtraVez = true; return; }   // la red volvió a cambiar mientras elegía
        revisando = true;
        // En un hilo propio: los de trabajo pueden estar esperando justamente esta ruta.
        new Thread(() -> {
            String ruta = null;
            try { ruta = conexion.elegirRuta(); } catch (RuntimeException ignorada) { }
            String elegida = ruta;
            principal.post(() -> {
                revisando = false;
                if (revisarOtraVez) { revisarOtraVez = false; revisarRuta(); return; }
                if (!redPerdida) Conexion.cambiando(false);
                Registro.anotar("red", elegida != null && elegida.startsWith("http") ? "ruta elegida: " + Conexion.via(elegida) : "ninguna ruta responde");
                if (elegida != null && elegida.startsWith("http")) Registro.conRed();
                if (estudioNativo == null || !pagina.startsWith("http")) return;
                if (elegida != null && elegida.startsWith("http")) {
                    pagina = elegida + "/movil/";
                    estudioNativo.redLista();
                } else if (!redPerdida) estudioNativo.estadoConexion(false);
            });
        }, "elegir-ruta").start();
    }

    // Avisos ----------------------------------------------------------------------------------
    private static final String[] CLAVES_AVISOS = {"resultados", "entrenos", "progreso", "conexion", "actualizaciones",
            "segundo_plano", "instalacion_automatica", "por_pc"};

    private JSONObject avisos() {
        JSONObject datos = new JSONObject();
        try {
            for (String clave : CLAVES_AVISOS) datos.put(clave, Avisos.activo(this, clave));
            datos.put("pausa_hasta", Avisos.ajustes(this).getLong("pausa_hasta", 0));
            datos.put("permitidos", permisoAvisos());
        } catch (JSONException ignorada) { }
        return datos;
    }

    private boolean permisoAvisos() {
        return Build.VERSION.SDK_INT < 33
                || checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED;
    }

    private void pedirPermisoAvisos(boolean siempre) {
        if (permisoAvisos() || Build.VERSION.SDK_INT < 33) return;
        if (!siempre && Avisos.ajustes(this).getBoolean("permiso_pedido", false)) return;
        Avisos.ajustes(this).edit().putBoolean("permiso_pedido", true).apply();
        principal.post(() -> requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, PERMISO_AVISOS));
    }

    private String version() {
        try {
            return getPackageManager().getPackageInfo(getPackageName(), 0).versionName;
        } catch (PackageManager.NameNotFoundException error) {
            return "";
        }
    }


    private JSONObject atender(String accion, JSONObject entrada, boolean deAssets) throws Exception {
        JSONObject salida = new JSONObject().put("ok", true);
        switch (accion) {
            case "vinculacion":
                salida.put("ip", conexion.ip()).put("remota", conexion.remota())
                        .put("nombre", conexion.nombrePc()).put("version", version());
                return deAssets ? salida.put("codigo", conexion.codigo()) : salida;
            case "buscar": {
                JSONArray pcs = new JSONArray();
                for (Map.Entry<String, String> pc : Conexion.buscar().entrySet()) {
                    pcs.put(new JSONObject().put("ip", pc.getKey()).put("nombre", pc.getValue()));
                }
                return salida.put("pcs", pcs);
            }
            case "vincular":
                return vincular(entrada);
            case "reintentar":
                conectar();
                return salida;
            case "cambiar_conexion":
                // El código se conserva: solo se borra cuando la PC lo cambia (401 del puente).
                cargar(RUTA_VINCULAR);
                return salida;
            case "avisos":
                return avisos();
            case "permiso_avisos":
                pedirPermisoAvisos(true);
                if (!permisoAvisos() && Build.VERSION.SDK_INT >= 33
                        && !shouldShowRequestPermissionRationale(Manifest.permission.POST_NOTIFICATIONS)) {
                    abrirAjustesAvisos();
                }
                return salida;
            case "permiso_instalar":
                if (!Actualizador.permiso(this)) {
                    principal.post(() -> {
                        try {
                            startActivity(Actualizador.ajustesPermiso(this));
                        } catch (RuntimeException ignorada) { }
                    });
                }
                return salida.put("permiso", Actualizador.permiso(this));
            case "revisar_actualizacion":
                if (!deAssets) Actualizador.revisarAparte(this);
                return salida;
            case "sin_limites":
                principal.post(() -> SegundoPlano.pedir(this));
                return salida;
            case "vincular_pc":
                if (!permisoAvisos()) throw new IllegalArgumentException("Permití las notificaciones: ahí se escribe el código.");
                principal.post(() -> PorPC.vincular(this));
                return salida;
            case "ajustes_sistema":
                abrirAjustesAvisos();
                return salida;
        }
        if (deAssets) throw new IllegalArgumentException("Acción no disponible.");
        switch (accion) {
            case "conexion":
                return salida.put("base", conexion.base()).put("ip", conexion.ip()).put("remota", conexion.remota())
                        .put("nombre", conexion.nombrePc())
                        .put("ruta", conexion.base().equals("http://" + conexion.ip() + ":" + Conexion.PUERTO) ? "wifi" : "remota");
            case "guardar_remota":
                conexion.guardarRemota(entrada.optString("remota"));
                return salida.put("remota", conexion.remota());
            case "guardar_avisos": {
                String clave = entrada.optString("clave");
                boolean conocida = false;
                for (String item : CLAVES_AVISOS) conocida |= item.equals(clave);
                if (!conocida) throw new IllegalArgumentException("Ajuste desconocido.");
                Avisos.ajustes(this).edit().putBoolean(clave, entrada.optBoolean("valor")).apply();
                if ("segundo_plano".equals(clave)) Seguimiento.ajustar(this);
                return avisos();
            }
            case "pausar_avisos": {
                long minutos = Math.max(0, Math.min(24 * 60, entrada.optLong("minutos")));
                Avisos.ajustes(this).edit().putLong("pausa_hasta",
                        minutos == 0 ? 0 : System.currentTimeMillis() + minutos * 60_000).apply();
                return avisos();
            }
            case "generando":
                Seguimiento.trabajo(this);
                return salida;
            case "guardar":
            case "compartir":
            case "copiar":
            case "fondo":
                return medios(accion, entrada, salida);
            case "actualizacion":
                return Actualizador.consultar(this);
            case "actualizar":
                Actualizador.instalar(this, null, true);
                return salida;
            default:
                throw new IllegalArgumentException("Acción desconocida.");
        }
    }

    private JSONObject medios(String accion, JSONObject entrada, JSONObject salida) throws Exception {
        JSONArray rutas = entrada.optJSONArray("rutas");
        if (rutas == null) rutas = new JSONArray().put(entrada.optString("ruta"));
        if (rutas.length() == 0 || rutas.length() > 30) throw new IllegalArgumentException("Elegí entre 1 y 30 imágenes.");
        if (("fondo".equals(accion) || "copiar".equals(accion)) && rutas.length() != 1) throw new IllegalArgumentException("Elegí una sola imagen.");
        Medios.Imagen[] imagenes = new Medios.Imagen[rutas.length()];
        if (entrada.optBoolean("actual")) {
            // Última imagen generada, tal como la entrega /api/imagen.
            String nombre = "kizuna-image-forge-" + entrada.optString("nombre", String.valueOf(System.currentTimeMillis()))
                    .replaceAll("[^0-9A-Za-z_-]", "") + ".png";
            int indice = entrada.optInt("indice", -1);   // imagen elegida del lote; -1 = la última
            String ruta = indice >= 0 ? "/api/imagen?i=" + indice : "/api/imagen";
            imagenes = new Medios.Imagen[]{new Medios.Imagen(nombre, conexion.pedir(ruta, null, null, 60_000_000))};
            rutas = new JSONArray();
        }
        for (int i = 0; i < rutas.length(); i++) {
            String ruta = rutas.getString(i);
            if (ruta.isEmpty()) throw new IllegalArgumentException("Falta la imagen.");
            byte[] datos = conexion.pedir("/api/galeria/archivo?ruta=" + URLEncoder.encode(ruta, "UTF-8"),
                    null, null, 60_000_000);
            imagenes[i] = new Medios.Imagen(ruta.substring(ruta.lastIndexOf('/') + 1), datos);
        }
        if ("guardar".equals(accion)) {
            // Ya guardada en el teléfono: sin «si_existe» no se guarda nada y se avisa cuántas están repetidas,
            // para que la pantalla pregunte Reemplazar / Hacer una copia / Cancelar.
            String siExiste = entrada.optString("si_existe");
            android.net.Uri[] previas = new android.net.Uri[imagenes.length];
            int repetidas = 0;
            for (int i = 0; i < imagenes.length; i++) {
                previas[i] = Medios.yaGuardada(this, imagenes[i]);
                if (previas[i] != null) repetidas++;
            }
            if (repetidas > 0 && !"reemplazar".equals(siExiste) && !"copia".equals(siExiste))
                return salida.put("repetidas", repetidas).put("total", imagenes.length);
            for (int i = 0; i < imagenes.length; i++) {
                if (previas[i] == null) { Medios.guardar(this, imagenes[i]); continue; }
                if ("reemplazar".equals(siExiste)) {
                    Medios.borrar(this, previas[i]);
                    Medios.guardar(this, imagenes[i]);
                } else {
                    Medios.guardar(this, Medios.copia(this, imagenes[i]));
                }
            }
            return salida.put("guardadas", imagenes.length).put("repetidas", repetidas).put("si_existe", siExiste);
        }
        if ("compartir".equals(accion)) {
            Intent compartir = Medios.compartir(this, imagenes);
            principal.post(() -> {
                try {
                    startActivity(compartir);
                } catch (RuntimeException ignorada) { }
            });
            return salida;
        }
        if ("copiar".equals(accion)) {
            Medios.Imagen imagen = imagenes[0];
            java.util.concurrent.FutureTask<Void> copia = new java.util.concurrent.FutureTask<>(() -> { Medios.copiar(this, imagen); return null; });
            principal.post(copia);
            copia.get();
            return salida;
        }
        Medios.fondo(this, imagenes[0].datos, entrada.optString("destino", "ambos"));
        return salida;
    }

    private void abrirAjustesAvisos() {
        principal.post(() -> {
            try {
                startActivity(new Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                        .putExtra(Settings.EXTRA_APP_PACKAGE, getPackageName()));
            } catch (RuntimeException ignorada) { }
        });
    }

    /** Prueba el código contra el Wi‑Fi de casa y la dirección remota; guarda lo que responde. */
    private JSONObject vincular(JSONObject entrada) throws JSONException {
        String ip = entrada.optString("ip").trim();
        String codigo = Conexion.codigoLimpio(entrada.optString("codigo"));
        String remota = Conexion.normalizar(entrada.optString("remota"));
        String nombre = entrada.optString("nombre");
        JSONObject salida = new JSONObject();
        if (!codigo.matches("[0-9]{6}")) return salida.put("error", "El código tiene 6 dígitos.");
        if (ip.isEmpty() && remota.isEmpty()) return salida.put("error", "Buscá la PC o escribí su dirección.");
        if (!ip.isEmpty() && !Conexion.ipValida(ip)) return salida.put("error", "La IP de la PC no es válida.");
        int local = ip.isEmpty() ? 0 : Conexion.comprobar("http://" + ip + ":" + Conexion.PUERTO, codigo, 2500);
        int lejos = local == 200 || remota.isEmpty() ? 0 : Conexion.comprobar(remota, codigo, 6000);
        String conPuerto = Conexion.conPuertoFunnel(remota);
        if (local != 200 && lejos == 0 && !conPuerto.isEmpty()) {
            lejos = Conexion.comprobar(conPuerto, codigo, 6000);
            if (lejos != 0) remota = conPuerto;
        }
        if (local == 401 || lejos == 401) return salida.put("error", "El código no coincide con el de la PC.");
        if (local == 429 || lejos == 429) return salida.put("error", "Demasiados intentos. Esperá cinco minutos.");
        if (local != 200 && lejos != 200) {
            return salida.put("error", remota.isEmpty()
                    ? "La PC no responde. Revisá que esté prendida y en el mismo Wi‑Fi. Fuera de casa hace falta la dirección por internet."
                    : "La PC no responde ni por el Wi‑Fi ni por internet. Revisá que esté prendida y que la dirección sea la que muestra el programa.");
        }
        conexion.guardar(ip, codigo, nombre);
        conexion.guardarRemota(remota);
        conexion.usarBase(local == 200 ? "http://" + ip + ":" + Conexion.PUERTO : remota);
        principal.post(this::conectar);
        return salida.put("ok", true);
    }

    static String utf8(byte[] datos) { return new String(datos, StandardCharsets.UTF_8); }
}
