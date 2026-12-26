package studio.nuevo;

import android.app.ActivityManager;
import android.app.ApplicationExitInfo;
import android.content.Context;
import android.content.SharedPreferences;
import android.os.Build;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.PrintWriter;
import java.io.RandomAccessFile;
import java.io.StringWriter;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.Arrays;
import java.util.Date;
import java.util.Locale;
import java.util.concurrent.ScheduledThreadPoolExecutor;
import java.util.concurrent.TimeUnit;

import org.json.JSONObject;

/** Qué hace la app (pantallas, red, errores, cierres). Se guarda en el teléfono y se manda a la PC vinculada cuando hay
 *  conexión; ahí se lee con GET /api/registro. Nunca lleva prompts, imágenes ni el código. */
final class Registro {
    static final String RUTA = "/api/registro/app";
    private static final int TOPE = 256_000, ENVIO = 60_000;
    private static final Object ARCHIVO = new Object();
    private static File archivo;           // null en las pruebas de la PC: no anota nada
    private static Conexion conexion;
    private static String equipo = "";
    private static ScheduledThreadPoolExecutor hilo;
    private static boolean programado;
    private static String anterior = "";
    private static long anteriorHora;
    private static int repetidas;

    private Registro() { }

    static synchronized void iniciar(Context c, Conexion con, String version) {
        conexion = con;
        if (archivo != null) { anotar("app", "abierta " + version); return; }
        archivo = new File(c.getApplicationContext().getFilesDir(), "registro.txt");
        equipo = Build.MODEL + " Android " + Build.VERSION.RELEASE + " app " + version;
        hilo = new ScheduledThreadPoolExecutor(1, r -> { Thread t = new Thread(r, "registro"); t.setDaemon(true); return t; });
        anotar("app", "abierta " + version);
        Context app = c.getApplicationContext();
        hilo.execute(() -> salidas(app));
    }

    /** Una línea. No espera al disco ni a la red. */
    static synchronized void anotar(String tipo, String detalle) {
        if (archivo == null) return;
        String texto = tipo + " " + (detalle == null ? "" : detalle.replace('\n', ' ').replace('\r', ' '));
        long ahora = System.currentTimeMillis();
        if (texto.equals(anterior) && ahora - anteriorHora < 60_000) { repetidas++; return; }   // el sondeo que falla en cadena
        String linea = (repetidas > 0 ? fecha(ahora) + " igual que la anterior, " + repetidas + " veces más\n" : "")
                + fecha(ahora) + " " + (texto.length() > 1000 ? texto.substring(0, 1000) : texto) + "\n";
        anterior = texto; anteriorHora = ahora; repetidas = 0;
        hilo.execute(() -> escribir(linea));
        programar(3);
    }

    /** La app se está cerrando por un error: se escribe ya, con el recorrido entero. */
    static void cierre(Thread donde, Throwable error) {
        if (archivo == null) return;
        StringWriter texto = new StringWriter();
        error.printStackTrace(new PrintWriter(texto));
        String todo = texto.toString().replace("\r", "").replace("\n", " | ").replace("\t", "");
        escribir(fecha(System.currentTimeMillis()) + " CIERRE hilo " + donde.getName() + ": "
                + (todo.length() > 3500 ? todo.substring(0, 3500) : todo) + "\n");
    }

    /** Volvió la conexión: sale lo que quedó pendiente. */
    static synchronized void conRed() { if (archivo != null) programar(1); }

    private static synchronized void programar(int segundos) {
        if (programado || hilo == null) return;
        programado = true;
        hilo.schedule(Registro::enviar, segundos, TimeUnit.SECONDS);
    }

    private static String fecha(long hora) { return new SimpleDateFormat("yyyy-MM-dd HH:mm:ss.SSS", Locale.US).format(new Date(hora)); }

    private static void escribir(String linea) {
        synchronized (ARCHIVO) {
            try {
                if (archivo.length() > TOPE) quitar(TOPE / 2);
                try (FileOutputStream salida = new FileOutputStream(archivo, true)) { salida.write(linea.getBytes(StandardCharsets.UTF_8)); }
            } catch (IOException | RuntimeException ignorada) { }
        }
    }

    /** Hasta «tope» bytes desde el principio, cortados al final de una línea. */
    private static byte[] principio(int tope) throws IOException {
        try (RandomAccessFile f = new RandomAccessFile(archivo, "r")) {
            byte[] datos = new byte[(int) Math.min(tope, f.length())];
            f.readFully(datos);
            int fin = datos.length;
            while (fin > 0 && datos[fin - 1] != '\n') fin--;
            return fin == datos.length ? datos : Arrays.copyOf(datos, fin);
        }
    }

    private static void quitar(int cuantos) throws IOException {
        byte[] resto;
        try (RandomAccessFile f = new RandomAccessFile(archivo, "r")) {
            f.seek(Math.min(cuantos, f.length()));
            resto = new byte[(int) (f.length() - f.getFilePointer())];
            f.readFully(resto);
        }
        try (FileOutputStream salida = new FileOutputStream(archivo)) { salida.write(resto); }
    }

    private static void enviar() {
        synchronized (Registro.class) { programado = false; }
        Conexion c = conexion;
        if (c == null || c.codigo().isEmpty() || c.base().isEmpty()) return;
        try {
            byte[] datos;
            synchronized (ARCHIVO) { if (archivo.length() == 0) return; datos = principio(ENVIO); }
            if (datos.length == 0) return;
            JSONObject cuerpo = new JSONObject().put("equipo", equipo).put("texto", new String(datos, StandardCharsets.UTF_8));
            c.pedir(RUTA, cuerpo.toString().getBytes(StandardCharsets.UTF_8), "application/json; charset=utf-8", 10_000, 8000);
            boolean quedan;
            synchronized (ARCHIVO) { quitar(datos.length); quedan = archivo.length() > 0; }
            if (quedan) programar(1);
        } catch (Exception ignorada) { }   // sin conexión o PC con una versión anterior: queda guardado para la próxima
    }

    /** Lo que Android sabe de los cierres anteriores: la app trabada, sin memoria, cerrada a mano… */
    private static void salidas(Context c) {
        if (Build.VERSION.SDK_INT < 30) return;
        try {
            SharedPreferences p = c.getSharedPreferences("cierres", Context.MODE_PRIVATE);
            long visto = p.getLong("salidas", 0), nuevo = visto;
            java.util.List<ApplicationExitInfo> lista = c.getSystemService(ActivityManager.class)
                    .getHistoricalProcessExitReasons(null, 0, 8);
            for (int i = lista.size() - 1; i >= 0; i--) {
                ApplicationExitInfo s = lista.get(i);
                if (s.getTimestamp() <= visto) continue;
                nuevo = Math.max(nuevo, s.getTimestamp());
                Reparador.salida(p, s.getReason(), s.getImportance(), s.getTimestamp());
                String d = s.getDescription();
                escribir(fecha(s.getTimestamp()) + " salida " + motivo(s.getReason()) + (d == null ? "" : ": " + d.replace('\n', ' ')) + "\n");
            }
            p.edit().putLong("salidas", nuevo).apply();
        } catch (RuntimeException ignorada) { }
    }

    private static String motivo(int r) {
        switch (r) {
            case 2: return "señal del sistema";
            case 3: return "sin memoria";
            case 4: return "error de la app";
            case 5: return "error nativo";
            case 6: return "la app se trabó";
            case 9: return "gastaba demasiado";
            case 10: return "cerrada por el usuario";
            case 11: return "detenida por el usuario";
            case 13: return "cerrada por el teléfono (limpieza de memoria o del fabricante)";
            case 14: return "congelada por el teléfono";
            case 15: return "cambio en la instalación";
            case 16: return "actualizada";
            default: return "motivo " + r;
        }
    }
}
