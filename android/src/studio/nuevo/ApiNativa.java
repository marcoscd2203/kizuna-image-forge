package studio.nuevo;

import android.os.Handler;
import android.os.Looper;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.Executor;

/** Cliente asíncrono para que las pantallas Android nativas usen las mismas API que la interfaz actual. */
final class ApiNativa {
    interface Respuesta {
        void terminar(JSONObject json, byte[] bytes, Exception error);
    }

    private final Conexion conexion;
    private final Executor trabajos;
    private final Handler principal = new Handler(Looper.getMainLooper());

    ApiNativa(Conexion conexion, Executor trabajos) {
        this.conexion = conexion;
        this.trabajos = trabajos;
    }

    Conexion conexion() { return conexion; }

    void get(String ruta, Respuesta callback) {
        pedir(ruta, null, callback);
    }

    void post(String ruta, JSONObject datos, Respuesta callback) {
        pedir(ruta, datos == null ? new JSONObject() : datos, callback);
    }

    /** POST que puede tardar minutos (espera en ms). */
    void postLargo(String ruta, JSONObject datos, int espera, Respuesta callback) {
        byte[] cuerpo = (datos == null ? new JSONObject() : datos).toString().getBytes(StandardCharsets.UTF_8);
        ejecutar(ruta, cuerpo, "application/json; charset=utf-8", espera, callback);
    }

    void postBytes(String ruta, byte[] datos, String tipo, Respuesta callback) {
        ejecutar(ruta, datos, tipo == null ? "application/octet-stream" : tipo, callback);
    }

    /** POST de bytes que puede tardar minutos (espera en ms). */
    void postBytesLargo(String ruta, byte[] datos, String tipo, int espera, Respuesta callback) {
        ejecutar(ruta, datos, tipo == null ? "application/octet-stream" : tipo, espera, callback);
    }

    void imagen(String ruta, Respuesta callback) {
        trabajos.execute(() -> {
            try {
                byte[] bytes = conexion.pedirFirme(ruta, null, null, 60_000_000, 30000);
                principal.post(() -> callback.terminar(null, bytes, null));
            } catch (Exception error) {
                principal.post(() -> callback.terminar(null, null, error));
            }
        });
    }

    private void pedir(String ruta, JSONObject datos, Respuesta callback) {
        byte[] cuerpo = datos == null ? null : datos.toString().getBytes(StandardCharsets.UTF_8);
        ejecutar(ruta, cuerpo, datos == null ? null : "application/json; charset=utf-8", callback);
    }

    private void ejecutar(String ruta, byte[] cuerpo, String tipo, Respuesta callback) {
        ejecutar(ruta, cuerpo, tipo, 30000, callback);
    }

    private void ejecutar(String ruta, byte[] cuerpo, String tipo, int espera, Respuesta callback) {
        trabajos.execute(() -> {
            try {
                byte[] bytes = conexion.pedirFirme(ruta, cuerpo, tipo, 4_000_000, espera);
                JSONObject json = new JSONObject(new String(bytes, StandardCharsets.UTF_8));
                principal.post(() -> callback.terminar(json, null, null));
            } catch (JSONException | IOException error) {
                principal.post(() -> callback.terminar(null, null, error));
            }
        });
    }
}
