package studio.nuevo;

import android.content.Context;
import android.content.SharedPreferences;

import java.io.IOException;
import java.nio.charset.StandardCharsets;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** La app se repara sola: datos guardados que no se leen, cierres en cadena, errores de la PC y pantallas que fallan. Nunca
 *  toca la vinculación ni los ajustes; lo dañado se aparta con otro nombre. La mitad de la PC es puente/reparar.py. */
final class Reparador {
    static final String RUTA = "/api/reparar";
    static final long VENTANA = 10 * 60_000L, DESCANSO = 60_000L;
    private static final String[] LISTAS = {"fichas", "prompts_recientes"}, OBJETOS = {"sesion", "express"};
    private static long ultimoPedido;
    /** Qué parte de la memoria usan las imágenes: un sexto, o un duodécimo si Android ya cerró la app a la vista por falta de memoria. */
    static volatile int partes = 6;

    /** Un cierre que contó Android: por memoria, trabada (6) o error nativo (5). En segundo plano es normal y no cuenta. */
    static void salida(SharedPreferences p, int motivo, int importancia, long hora) {
        if (importancia > 100) return;
        if (motivo == 3) p.edit().putString("memoria_justa", "si").commit();
        if (motivo == 5 || motivo == 6) p.edit().putString("veces", sumar(p.getString("veces", ""), hora)).commit();
    }

    private Reparador() { }

    /** Suma un cierre a la lista de horas (las últimas cinco). */
    static String sumar(String horas, long ahora) {
        String[] partes = (horas == null || horas.isEmpty() ? "" + ahora : horas + "," + ahora).split(",");
        StringBuilder b = new StringBuilder();
        for (int i = Math.max(0, partes.length - 5); i < partes.length; i++) b.append(b.length() == 0 ? "" : ",").append(partes[i]);
        return b.toString();
    }

    /** ¿La app se cerró dos veces o más en los últimos diez minutos? */
    static boolean enCadena(String horas, long ahora) {
        int n = 0;
        for (String h : (horas == null ? "" : horas).split(",")) {
            try { if (ahora - Long.parseLong(h) < VENTANA) n++; } catch (NumberFormatException ignorada) { }
        }
        return n >= 2;
    }

    /** Aparta lo guardado que no se puede leer: cada pantalla vuelve a pedirlo a la PC. Devuelve cuántos arregló. */
    static int guardado(SharedPreferences p) {
        int n = 0;
        for (String clave : LISTAS) if (danado(p, clave, true)) n++;
        for (String clave : OBJETOS) if (danado(p, clave, false)) n++;
        return n;
    }

    private static boolean danado(SharedPreferences p, String clave, boolean lista) {
        String texto;
        try {
            texto = p.getString(clave, "");
            if (texto.isEmpty()) return false;
            if (lista) new JSONArray(texto); else new JSONObject(texto);
            return false;
        } catch (JSONException | ClassCastException error) {
            apartar(p, clave);
            return true;
        }
    }

    private static void apartar(SharedPreferences p, String clave) {
        SharedPreferences.Editor e = p.edit();
        try { e.putString(clave + "_apartado", p.getString(clave, "")); } catch (ClassCastException ignorada) { }
        e.remove(clave).commit();
    }

    /** Antes de armar las pantallas. Con cierres en cadena, además vacía las copias locales que pudieron causarlos. */
    static void alAbrir(Context c) {
        try {
            SharedPreferences datos = c.getSharedPreferences("estudio", 0), cierres = c.getSharedPreferences("cierres", 0);
            if (!cierres.getString("memoria_justa", "").isEmpty()) partes = 12;
            int n = guardado(datos);
            if (n > 0) Registro.anotar("reparado", n + " datos guardados que no se podían leer");
            if (!enCadena(cierres.getString("veces", ""), System.currentTimeMillis())) return;
            for (String clave : new String[]{"fichas", "sesion", "express"}) if (datos.contains(clave)) apartar(datos, clave);
            android.net.http.HttpResponseCache copias = android.net.http.HttpResponseCache.getInstalled();
            if (copias != null) try { copias.delete(); } catch (IOException ignorada) { }
            cierres.edit().remove("veces").commit();
            Registro.anotar("reparado", "la app se cerraba en cadena: abre con los datos locales limpios");
        } catch (RuntimeException error) {
            Registro.anotar("reparar", "falló al abrir: " + error);
        }
    }

    /** ¿Lo puede arreglar la PC? Un error propio (5xx) o una respuesta cortada; los avisos comunes (400, 404, 409) no. */
    static boolean deLaPc(Exception error) {
        return error instanceof JSONException
                || error instanceof Conexion.RespuestaError && ((Conexion.RespuestaError) error).estado >= 500;
    }

    /** Le pide a la PC que se revise, a lo sumo una vez por minuto. */
    static void pedirALaPc(Conexion c) {
        synchronized (Reparador.class) {
            long ahora = System.currentTimeMillis();
            if (ahora - ultimoPedido < DESCANSO) return;
            ultimoPedido = ahora;
        }
        try {
            c.pedir(RUTA, "{}".getBytes(StandardCharsets.UTF_8), "application/json; charset=utf-8", 100_000, 40_000);
        } catch (IOException | RuntimeException ignorada) { }   // PC sin conexión o con una versión anterior
    }

    /** El informe de la PC en palabras. */
    static String enPalabras(JSONObject r, int locales) {
        StringBuilder b = new StringBuilder();
        if (locales > 0) b.append("✓ App: ").append(locales).append(locales == 1 ? " dato guardado reparado" : " datos guardados reparados").append('\n');
        agregar(b, r == null ? null : r.optJSONArray("reparado"), "✓ ");
        agregar(b, r == null ? null : r.optJSONArray("pendiente"), "• ");
        return b.length() == 0 ? "Todo está bien: no hizo falta reparar nada." : b.toString().trim();
    }

    private static void agregar(StringBuilder b, JSONArray lista, String marca) {
        for (int i = 0; lista != null && i < lista.length(); i++) b.append(marca).append(lista.optString(i)).append('\n');
    }
}
