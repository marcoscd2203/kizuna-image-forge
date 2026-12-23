package studio.nuevo;

import android.content.Context;
import android.content.SharedPreferences;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.Arrays;
import java.util.zip.GZIPInputStream;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.HttpURLConnection;
import java.net.InetAddress;
import java.net.SocketTimeoutException;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.Map;

import org.json.JSONException;
import org.json.JSONObject;

/** Datos de la vinculación y acceso HTTP al puente de la PC (Wi‑Fi de casa o dirección remota). */
final class Conexion {
    static final int PUERTO = 8870;
    static final int PUERTO_BUSQUEDA = 8871;
    static final int PUERTO_FUNNEL = 10000;
    static final String PREFERENCIAS = "puente";

    final SharedPreferences prefs;

    Conexion(Context context) {
        prefs = context.getApplicationContext().getSharedPreferences(PREFERENCIAS, Context.MODE_PRIVATE);
        instalarCache(context.getApplicationContext());
    }

    /** Caché HTTP en disco: miniaturas y vistas con versión no se vuelven a bajar (ni al reabrir la app),
     *  y las listas con ETag se revalidan con un 304 sin cuerpo. */
    private static synchronized void instalarCache(Context context) {
        if (android.net.http.HttpResponseCache.getInstalled() != null) return;
        try {
            android.net.http.HttpResponseCache.install(new java.io.File(context.getCacheDir(), "http"), 96L * 1024 * 1024);
        } catch (IOException ignorada) { }
    }

    String ip() { return prefs.getString("ipv4", ""); }
    String codigo() { return prefs.getString("codigo", ""); }
    String remota() { return prefs.getString("remota", ""); }
    String base() { return prefs.getString("base", ""); }
    String nombrePc() { return prefs.getString("nombre_pc", ""); }
    boolean vinculada() { return !ip().isEmpty() && !codigo().isEmpty() || !remota().isEmpty() && !codigo().isEmpty(); }

    void guardar(String ip, String codigo, String nombre) {
        prefs.edit().putString("ipv4", ip).putString("codigo", codigo).putString("nombre_pc", nombre == null ? "" : nombre)
                .putString("base", "http://" + ip + ":" + PUERTO).apply();
    }

    void guardarRemota(String url) { prefs.edit().putString("remota", normalizar(url)).apply(); }

    void usarBase(String base) { prefs.edit().putString("base", base).apply(); }

    void olvidarCodigo() { prefs.edit().remove("codigo").apply(); }

    /** Acepta «100.64.1.2», «pc.tail1234.ts.net», «http://…» o «https://…»; devuelve la URL base sin barra final. */
    static String normalizar(String texto) {
        String url = texto == null ? "" : texto.trim();
        if (url.isEmpty()) return "";
        if (!url.startsWith("http://") && !url.startsWith("https://")) {
            url = (url.matches("(?:[0-9]{1,3}\\.){3}[0-9]{1,3}") ? "http://" : "https://") + url;
        }
        while (url.endsWith("/")) url = url.substring(0, url.length() - 1);
        String sinEsquema = url.substring(url.indexOf("://") + 3);
        if (url.startsWith("http://") && !sinEsquema.contains(":")) url += ":" + PUERTO;
        return url;
    }

    /** La dirección de Tailscale con el puerto de Funnel que usa el programa, si se escribió sin puerto; si no, "". */
    static String conPuertoFunnel(String url) {
        return url.startsWith("https://") && url.endsWith(".ts.net") ? url + ":" + PUERTO_FUNNEL : "";
    }

    static boolean ipValida(String ip) {
        if (!ip.matches("(?:[0-9]{1,3}\\.){3}[0-9]{1,3}")) return false;
        for (String parte : ip.split("\\.")) if (Integer.parseInt(parte) > 255) return false;
        return true;
    }

    /** Código HTTP de /api/estado con el código dado, o 0 si no responde.
     *  Un 401 cuenta solo si lo marca este puente (X-Studio-Codigo); otro servidor no borra el código guardado. */
    static int comprobar(String base, String codigo, int espera) {
        HttpURLConnection conexion = null;
        try {
            conexion = (HttpURLConnection) new URL(base + "/api/estado").openConnection();
            conexion.setInstanceFollowRedirects(false);
            conexion.setConnectTimeout(espera);
            conexion.setReadTimeout(espera + 1500);
            conexion.setRequestProperty("X-Studio-Key", codigo);
            int estado = conexion.getResponseCode();
            if (estado == 401 && conexion.getHeaderField("X-Studio-Codigo") == null) return 0;
            return estado;
        } catch (IOException error) {
            return 0;
        } finally {
            if (conexion != null) conexion.disconnect();
        }
    }

    /** Elige la ruta que responde: primero el Wi‑Fi de casa, después la dirección remota. */
    String elegirRuta() {
        String codigo = codigo();
        if (codigo.isEmpty()) return null;
        String local = ip().isEmpty() ? "" : "http://" + ip() + ":" + PUERTO;
        String remota = remota();
        String[] rutas = {local, remota, conPuertoFunnel(remota)};
        int ultimo = 0;
        for (String ruta : rutas) {
            if (ruta.isEmpty()) continue;
            int estado = comprobar(ruta, codigo, ruta == local ? 1800 : 5000);
            if (estado == 200) {
                if (ruta == rutas[2]) guardarRemota(ruta);   // faltaba el puerto: queda corregida
                usarBase(ruta);
                return ruta;
            }
            if (estado == 401 || estado == 429) ultimo = estado;
            if (ruta == local && estado == 0) {
                // La IP de la PC pudo cambiar en el Wi‑Fi: la busca por difusión antes de salir a internet.
                String nueva = buscarDeNuevo(codigo);
                if (nueva != null) return nueva;
            }
        }
        if (ultimo == 401) return "401";
        if (ultimo == 429) return "429";
        return null;
    }

    /** Busca la PC en el Wi‑Fi (UDP 8871); si responde con el código guardado, actualiza la IP. */
    private String buscarDeNuevo(String codigo) {
        Map<String, String> pcs = buscar();
        String nombre = nombrePc();
        for (Map.Entry<String, String> pc : pcs.entrySet()) {
            if (pc.getKey().equals(ip()) || !nombre.isEmpty() && !nombre.equals(pc.getValue()) && pcs.size() > 1) continue;
            String ruta = "http://" + pc.getKey() + ":" + PUERTO;
            if (comprobar(ruta, codigo, 1800) == 200) {
                prefs.edit().putString("ipv4", pc.getKey()).putString("base", ruta).apply();
                return ruta;
            }
        }
        return null;
    }

    /** Pide algo al puente con el código guardado. */
    byte[] pedir(String ruta, byte[] cuerpo, String tipo, int limite) throws IOException {
        return pedir(ruta, cuerpo, tipo, limite, 30000);
    }

    /** Igual, esperando la respuesta hasta «espera» ms (la búsqueda en otras fuentes etiqueta cada imagen). */
    byte[] pedir(String ruta, byte[] cuerpo, String tipo, int limite, int espera) throws IOException {
        String base = base();
        if (base.isEmpty()) throw new IOException("Sin conexión con la PC.");
        HttpURLConnection conexion = (HttpURLConnection) new URL(base + ruta).openConnection();
        conexion.setInstanceFollowRedirects(false);
        if (cuerpo != null) conexion.setUseCaches(false);
        conexion.setConnectTimeout(4000);
        conexion.setReadTimeout(espera);
        conexion.setRequestProperty("X-Studio-Key", codigo());
        conexion.setRequestProperty("Accept-Encoding", "gzip");
        try {
            if (cuerpo != null) {
                conexion.setRequestMethod("POST");
                conexion.setDoOutput(true);
                conexion.setRequestProperty("Content-Type", tipo == null ? "application/json" : tipo);
                conexion.setFixedLengthStreamingMode(cuerpo.length);
                try (OutputStream salida = conexion.getOutputStream()) { salida.write(cuerpo); }
            }
            int estado = conexion.getResponseCode();
            if (estado >= 300) throw new RespuestaError(estado, mensajeError(conexion));
            boolean comprimida = "gzip".equalsIgnoreCase(conexion.getContentEncoding());
            long largo = conexion.getContentLengthLong();
            int capacidad = !comprimida && largo > 0 && largo <= limite ? (int) largo : Math.min(limite, 65536);
            try (InputStream respuesta = conexion.getInputStream();
                 InputStream entrada = comprimida ? new GZIPInputStream(respuesta) : respuesta;
                 BufferRespuesta datos = new BufferRespuesta(capacidad)) {
                byte[] bloque = new byte[65536];
                int leidos;
                while ((leidos = entrada.read(bloque)) != -1) {
                    if (datos.size() + leidos > limite) throw new IOException("Respuesta demasiado grande.");
                    datos.write(bloque, 0, leidos);
                }
                return datos.resultado();
            }
            // Sin disconnect(): con la respuesta leída entera, la conexión vuelve al grupo y el próximo pedido
            // la reutiliza (sin otro saludo TCP ni TLS, lo que más pesa por internet).
        } catch (RespuestaError error) {
            throw error;
        } catch (IOException | RuntimeException error) {
            conexion.disconnect();
            throw error;
        }
    }

    /** Evita la copia extra de toByteArray cuando Content-Length permitió reservar el tamaño exacto. */
    private static final class BufferRespuesta extends ByteArrayOutputStream {
        BufferRespuesta(int capacidad) { super(capacidad); }

        byte[] resultado() {
            return count == buf.length ? buf : Arrays.copyOf(buf, count);
        }
    }

    JSONObject pedirJson(String ruta) throws IOException {
        try {
            return new JSONObject(new String(pedir(ruta, null, null, 4_000_000), StandardCharsets.UTF_8));
        } catch (JSONException error) {
            throw new IOException("Respuesta inesperada de la PC.");
        }
    }

    static final class RespuestaError extends IOException {
        final int estado;
        RespuestaError(int estado) { this(estado, null); }

        RespuestaError(int estado, String mensaje) {
            super(estado == 401 ? "El código de la PC cambió."
                    : mensaje != null && !mensaje.isEmpty() ? mensaje : "La PC respondió HTTP " + estado + ".");
            this.estado = estado;
        }
    }

    /** Texto de {"error": …} que manda el puente con los 4xx/5xx, si lo hay. */
    private static String mensajeError(HttpURLConnection conexion) {
        try (InputStream entrada = conexion.getErrorStream()) {
            if (entrada == null) return null;
            InputStream datos = "gzip".equalsIgnoreCase(conexion.getContentEncoding()) ? new GZIPInputStream(entrada) : entrada;
            ByteArrayOutputStream salida = new ByteArrayOutputStream();
            byte[] bloque = new byte[8192];
            int n;
            while ((n = datos.read(bloque)) != -1 && salida.size() < 65536) salida.write(bloque, 0, n);
            return new org.json.JSONObject(new String(salida.toByteArray(), StandardCharsets.UTF_8)).optString("error", null);
        } catch (Exception ignorada) {
            return null;
        }
    }

    /** Busca PCs con Kizuna Image Forge en la red local: {IPv4: nombre}. */
    static Map<String, String> buscar() {
        Map<String, String> encontradas = new LinkedHashMap<>();
        try (DatagramSocket socket = new DatagramSocket()) {
            socket.setBroadcast(true);
            socket.setSoTimeout(600);
            byte[] pregunta = "ANIME_STUDIO_NUEVO?".getBytes(StandardCharsets.US_ASCII);
            for (int intento = 0; intento < 3 && encontradas.isEmpty(); intento++) {
                socket.send(new DatagramPacket(pregunta, pregunta.length, InetAddress.getByName("255.255.255.255"),
                        PUERTO_BUSQUEDA));
                long hasta = System.currentTimeMillis() + 1400;
                while (System.currentTimeMillis() < hasta) {
                    byte[] buffer = new byte[512];
                    DatagramPacket respuesta = new DatagramPacket(buffer, buffer.length);
                    try {
                        socket.receive(respuesta);
                    } catch (SocketTimeoutException espera) {
                        continue;
                    }
                    try {
                        JSONObject datos = new JSONObject(new String(buffer, 0, respuesta.getLength(), StandardCharsets.UTF_8));
                        if ("anime-studio-nuevo".equals(datos.optString("app"))) {
                            encontradas.put(respuesta.getAddress().getHostAddress(), datos.optString("nombre", "PC"));
                        }
                    } catch (JSONException ignorada) { }
                }
            }
        } catch (IOException ignorada) { }
        return encontradas;
    }

    static String codigoLimpio(String texto) {
        return texto == null ? "" : texto.trim().toLowerCase(Locale.ROOT).replaceAll("\\s", "");
    }
}
