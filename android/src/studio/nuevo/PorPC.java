package studio.nuevo;

import android.app.Notification;
import android.app.PendingIntent;
import android.app.RemoteInput;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;

import org.json.JSONObject;

import java.nio.charset.StandardCharsets;

/**
 * Opcional y apagado por defecto: la PC instala la actualización por la depuración inalámbrica, sin tocar el teléfono.
 * Es para los Xiaomi, Redmi y POCO, que rechazan que la app se actualice sola. Si falla, queda el instalador de un toque.
 */
public final class PorPC extends BroadcastReceiver {
    private static final String CODIGO = "codigo", RESPUESTA = "studio.nuevo.CODIGO_DEPURACION", RUTA = "/api/movil/instalar";
    private static final long LIMITE = 150_000;
    private static volatile boolean enCurso;

    static boolean vinculado(Context context) { return Avisos.ajustes(context).getBoolean("por_pc_vinculado", false); }

    static boolean activa(Context context) { return Avisos.activo(context, "por_pc") && vinculado(context); }

    static boolean enCurso() { return enCurso; }

    /** El código se escribe en la notificación: al salir de Ajustes, Android cierra la ventana que lo muestra. */
    static void vincular(Context actividad) {
        RemoteInput campo = new RemoteInput.Builder(CODIGO).setLabel("Código de 6 números").build();
        PendingIntent envio = PendingIntent.getBroadcast(actividad, 43, new Intent(actividad, PorPC.class).setAction(RESPUESTA),
                PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= 31 ? PendingIntent.FLAG_MUTABLE : 0));
        String texto = "En «Depuración inalámbrica», tocá «Vincular dispositivo con código de sincronización» y escribí acá el código.";
        Avisos.mostrar(actividad, Avisos.ID_ACTUALIZACION, Avisos.base(actividad, Avisos.CANAL_ACTUALIZACIONES, "Vincular con la PC", texto)
                .setStyle(new Notification.BigTextStyle().bigText(texto))
                .addAction(new Notification.Action.Builder(null, "Escribir el código", envio).addRemoteInput(campo).build())
                .build());
        try {
            actividad.startActivity(new Intent(Settings.ACTION_APPLICATION_DEVELOPMENT_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        } catch (RuntimeException sinOpciones) {
            actividad.startActivity(new Intent(Settings.ACTION_DEVICE_INFO_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        }
    }

    @Override public void onReceive(Context context, Intent intent) {
        if (!RESPUESTA.equals(intent.getAction())) return;
        Bundle datos = RemoteInput.getResultsFromIntent(intent);
        String codigo = datos == null ? "" : String.valueOf(datos.getCharSequence(CODIGO)).replaceAll("[^0-9]", "");
        Context app = context.getApplicationContext();
        avisar(app, "Vinculando con la PC…", "Dejá abierta la ventana del código.");
        PendingResult espera = goAsync();
        new Thread(() -> {
            try {
                mandar(app, new JSONObject().put("accion", "vincular").put("codigo", codigo));
                Avisos.ajustes(app).edit().putBoolean("por_pc_vinculado", true).apply();
                avisar(app, "Teléfono vinculado", "Las próximas versiones las instala la PC, sin tocar nada.");
            } catch (Exception error) {
                avisar(app, "No se pudo vincular", error.getMessage() == null ? "Probá otra vez desde Ajustes." : error.getMessage());
            } finally { espera.finish(); }
        }, "vincular-pc").start();
    }

    private static void avisar(Context app, String titulo, String texto) {
        Avisos.mostrar(app, Avisos.ID_ACTUALIZACION, Avisos.base(app, Avisos.CANAL_ACTUALIZACIONES, titulo, texto)
                .setStyle(new Notification.BigTextStyle().bigText(texto)).setOnlyAlertOnce(true).setAutoCancel(true).build());
    }

    private static void mandar(Context app, JSONObject cuerpo) throws Exception {
        new Conexion(app).pedir(RUTA, cuerpo.toString().getBytes(StandardCharsets.UTF_8), "application/json", 100_000, 60_000);
    }

    /** Si sale bien, Android cierra este proceso a mitad de la espera. Si no, sigue el instalador de un toque. */
    static void instalar(Context context) {
        Context app = context.getApplicationContext();
        synchronized (PorPC.class) {
            if (enCurso) return;
            enCurso = true;
        }
        Actualizador.registrar(app, "por-pc");
        new Thread(() -> {
            String motivo = "La PC no contestó.";
            try {
                mandar(app, new JSONObject().put("accion", "instalar"));
                long hasta = System.currentTimeMillis() + LIMITE;
                while (System.currentTimeMillis() < hasta) {
                    Thread.sleep(2000);
                    JSONObject estado = new Conexion(app).pedirJson(RUTA);
                    if ("instalando".equals(estado.optString("estado"))) continue;
                    motivo = estado.optString("mensaje");
                    break;
                }
            } catch (Exception error) {
                if (error.getMessage() != null) motivo = error.getMessage();
            }
            enCurso = false;
            Actualizador.anotarMotivo(app, motivo);
            Actualizador.registrar(app, "por-pc-no-" + motivo);
            Actualizador.unToque(app);
        }, "instalar-por-pc").start();
    }
}
