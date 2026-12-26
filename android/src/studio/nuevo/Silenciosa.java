package studio.nuevo;

import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInstaller;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;

import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;

/**
 * Instala la actualización sin preguntar. Android 12 o más nuevo lo permite cuando una app se actualiza a sí misma.
 * Algunos teléfonos lo rechazan igual (POCO con HyperOS, 4-12-2026: «INSTALL_FAILED_ABORTED: Permission denied») o no
 * contestan nunca: ahí se vuelve al instalador de un toque y se recuerda hasta que cambie el sistema del teléfono.
 */
public final class Silenciosa extends BroadcastReceiver {
    static final String CLASICO = "clasico", ESPERA = "espera", SOLA = "sola";
    private static final String RESULTADO = "studio.nuevo.RESULTADO_INSTALACION";
    private static final long SIN_RESPUESTA = 45_000;
    /** Sesión entregada a Android que todavía no contestó, o -1. */
    private static volatile int sesion = -1;
    private static volatile boolean reintentada;

    /** Qué hacer con una APK ya verificada. A mano se instala en el momento; sola, nunca encima de quien usa la app. */
    static String camino(int sdk, boolean rechazada, boolean aMano, boolean visible, boolean generando) {
        if (sdk < 31 || rechazada) return CLASICO;
        if (generando || (visible && !aMano)) return ESPERA;
        return SOLA;
    }

    static boolean enCurso() { return sesion >= 0; }

    static boolean rechazada(Context context) {
        return Build.FINGERPRINT.equals(Avisos.ajustes(context).getString("silenciosa_rechazada", ""));
    }

    static boolean disponible(Context context) { return Build.VERSION.SDK_INT >= 31 && !rechazada(context); }

    static void instalar(Context context, File apk) throws IOException {
        PackageInstaller instalador = context.getPackageManager().getPackageInstaller();
        PackageInstaller.SessionParams datos = new PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL);
        datos.setAppPackageName(context.getPackageName());
        datos.setSize(apk.length());
        if (Build.VERSION.SDK_INT >= 31) datos.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED);
        int id = instalador.createSession(datos);
        try (PackageInstaller.Session abierta = instalador.openSession(id)) {
            try (InputStream entrada = new FileInputStream(apk); OutputStream salida = abierta.openWrite("app", 0, apk.length())) {
                byte[] bloque = new byte[65536];
                int leidos;
                while ((leidos = entrada.read(bloque)) != -1) salida.write(bloque, 0, leidos);
                abierta.fsync(salida);
            }
            // Mutable: Android le agrega el resultado.
            PendingIntent aviso = PendingIntent.getBroadcast(context, id, new Intent(context, Silenciosa.class).setAction(RESULTADO),
                    PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= 31 ? PendingIntent.FLAG_MUTABLE : 0));
            sesion = id;
            Actualizador.registrar(context, "silenciosa");
            abierta.commit(aviso.getIntentSender());
        } catch (IOException | RuntimeException error) {
            sesion = -1;
            abandonar(context, id);
            throw error;
        }
        // Si se instala, Android cierra este proceso y esto no llega a correr.
        new Handler(Looper.getMainLooper()).postDelayed(() -> {
            if (sesion == id) unToque(context, id, "sin-respuesta", true);
        }, SIN_RESPUESTA);
    }

    @Override public void onReceive(Context context, Intent intent) {
        if (!RESULTADO.equals(intent.getAction())) return;
        Context app = context.getApplicationContext();
        int id = intent.getIntExtra(PackageInstaller.EXTRA_SESSION_ID, -1);
        int estado = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE);
        if (estado == PackageInstaller.STATUS_SUCCESS) { sesion = -1; return; }
        if (sesion != id) return;   // ya se pasó al instalador de un toque
        // Pedir confirmación no es un rechazo del teléfono: la próxima se vuelve a intentar sola.
        boolean pregunta = estado == PackageInstaller.STATUS_PENDING_USER_ACTION;
        if (pregunta && !Inicio.visible && !reintentada) {
            reintentada = true;
            sesion = -1;
            abandonar(app, id);
            Actualizador.registrar(app, "silenciosa-reintento");
            Actualizador.reintentarSola(app);
            return;
        }
        unToque(app, id, estado + "-" + intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE),
                !pregunta && estado != PackageInstaller.STATUS_FAILURE_STORAGE);
    }

    /** Suelta la sesión (si queda, traba el instalador de Android) y abre el de siempre. */
    private static void unToque(Context context, int id, String motivo, boolean recordar) {
        sesion = -1;
        abandonar(context, id);
        if (recordar) Avisos.ajustes(context).edit().putString("silenciosa_rechazada", Build.FINGERPRINT).apply();
        Actualizador.registrar(context, "silenciosa-no-" + motivo);
        Actualizador.pasarAUnToque(context);
    }

    private static void abandonar(Context context, int id) {
        try { context.getPackageManager().getPackageInstaller().abandonSession(id); } catch (RuntimeException ignorada) { }
    }
}
