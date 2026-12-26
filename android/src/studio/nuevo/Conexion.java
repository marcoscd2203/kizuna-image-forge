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

    /** Mientras el teléfono pasa de una red a otra (Wi‑Fi ↔ datos) y se elige la ruta: hasta cuándo, en ms. */
    private static volatile long cambiandoHasta;

    final SharedPreferences prefs;
    private final android.net.ConnectivityManager redes;

    /** Para las pruebas en la PC (pruebas/test_apk_red.py), sin Android. */
    Conexion(SharedPreferences prefs) { this.prefs = prefs; redes = null; }

    Conexion(Context context) {
        redes = context.getApplicationContext().getSystemService(android.net.ConnectivityManager.class);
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

    private static long ahora() { return System.nanoTime() / 1_000_000; }
    /** Con tope: si la elección de ruta no termina, los pedidos dejan de esperarla. */
    static void cambiando(boolean si) { cambiandoHasta = si ? ahora() + 20_000 : 0; }
    static boolean cambiando() { return cambiandoHasta != 0 && ahora() < cambiandoHasta; }

    /** Solo datos móviles: la PC de casa no se alcanza por su IP ni por difusión. Con VPN o Wi‑Fi, puede que sí. */
    private boolean porDatos() {
        if (redes == null) return false;
        try {
            android.net.NetworkCapabilities c = redes.getNetworkCapabilities(redes.getActiveNetwork());
            return c != null && c.hasTransport(android.net.NetworkCapabilities.TRANSPORT_CELLULAR)
                    && !c.hasTransport(android.net.NetworkCapabilities.TRANSPORT_WIFI)
                    && !c.hasTransport(android.net.NetworkCapabilities.TRANSPORT_VPN);
        } catch (RuntimeException ignorada) {
            return false;
        }
    }

    /** Orden en que se prueban las rutas: con datos móviles, primero la de internet (la local tarda en fallar). */
    static String[] orden(String local, String remota, String conPuerto, boolean datos) {
        return datos && !remota.isEmpty() ? new String[]{remota, conPuerto, local} : new String[]{local, remota, conPuerto};
    }

    /** Elige la ruta que responde: primero el Wi‑Fi de casa, después la dirección remota; con datos, al revés. */
    String elegirRuta() {
        String codigo = codigo();
        if (codigo.isEmpty()) return null;
        String local = ip().isEmpty() ? "" : "http://" + ip() + ":" + PUERTO;
        String remota = remota();
        String conPuerto = conPuertoFunnel(remota);
        boolean datos = porDatos();
        String[] rutas = orden(local, remota, conPuerto, datos);
        int ultimo = 0;
        for (String ruta : rutas) {
            if (ruta.isEmpty()) continue;
            int estado = comprobar(ruta, codigo, ruta == local ? 1800 : 5000);
            if (estado == 200) {
                if (ruta == conPuerto) guardarRemota(ruta);   // faltaba el puerto: queda corregida
                usarBase(ruta);
                return ruta;
            }
            if (estado == 401 || estado == 429) ultimo = estado;
            if (ruta == local && estado == 0 && !datos) {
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

    /** No se llegó a la PC o se cortó a mitad de camino. El mensaje es para mostrar; el detalle queda en la causa. */
    static final class SinRed extends IOException {
        /** El pedido no llegó a salir: se puede repetir sin riesgo de hacerlo dos veces. */
        final boolean sinEnviar;
        SinRed(IOException causa) {
            super(causa instanceof SocketTimeoutException ? "La PC tardó demasiado en responder. Probá de nuevo."
                    : "Se cortó la conexión con la PC. Probá de nuevo.", causa);
            sinEnviar = causa instanceof java.net.ConnectException || causa instanceof java.net.NoRouteToHostException
                    || causa instanceof java.net.UnknownHostException;
        }
    }

    /** Como «pedir», pero si la red cambió en el medio (Wi‑Fi ↔ datos) espera la ruta nueva y lo repite una vez.
     *  Lo que cambia algo en la PC se repite solo si no llegó a salir. */
    byte[] pedirFirme(String ruta, byte[] cuerpo, String tipo, int limite, int espera) throws IOException {
        String base = base();
        try {
            return pedir(ruta, cuerpo, tipo, limite, espera);
        } catch (SinRed corte) {
            if (cuerpo != null && !corte.sinEnviar || !esperarRuta(base)) throw corte;
            return pedir(ruta, cuerpo, tipo, limite, espera);
        }
    }

    /** El corte puede llegar antes que el aviso de Android: da un segundo y después espera a que se elija la ruta.
     *  Devuelve si hay algo nuevo para probar. */
    private boolean esperarRuta(String antes) {
        long limite = ahora() + 1000;
        boolean cambio = false;
        while (base().equals(antes)) {
            boolean ahoraCambia = cambiando();
            if (cambio && !ahoraCambia) return true;   // se revisó y la ruta sigue siendo la misma
            cambio |= ahoraCambia;
            if (!cambio && ahora() > limite) return false;
            try { Thread.sleep(100); } catch (InterruptedException fin) { Thread.currentThread().interrupt(); return false; }
        }
        return true;
    }

    /** Pide algo al puente con el código guardado. */
    byte[] pedir(String ruta, byte[] cuerpo, String tipo, int limite) throws IOException {
        return pedir(ruta, cuerpo, tipo, limite, 30000);
    }

    /** Igual, esperando la respuesta hasta «espera» ms (la búsqueda en otras fuentes etiqueta cada imagen). */
    byte[] pedir(String ruta, byte[] cuerpo, String tipo, int limite, int espera) throws IOException {
        long inicio = ahora();
        try {
            byte[] datos = pedirAhora(ruta, cuerpo, tipo, limite, espera);
            long ms = ahora() - inicio;
            if (cuerpo != null || ms > 5000) anotar(ruta, cuerpo, "bien", ms);
            return datos;
        } catch (IOException | RuntimeException error) {
            Throwable causa = error instanceof SinRed && error.getCause() != null ? error.getCause() : error;
            anotar(ruta, cuerpo, "falló " + causa.getClass().getSimpleName()
                    + (error instanceof RespuestaError ? " " + ((RespuestaError) error).estado + " " + error.getMessage() : ""), ahora() - inicio);
            throw error;
        }
    }

    /** Al registro: la ruta sin su consulta (puede llevar lo que se escribió) y por dónde fue. */
    private void anotar(String ruta, byte[] cuerpo, String resultado, long ms) {
        if (ruta.startsWith("/api/registro") || ruta.startsWith("/api/diag")) return;
        int consulta = ruta.indexOf('?');
        Registro.anotar("pedido", (cuerpo == null ? "GET " : "POST ") + (consulta < 0 ? ruta : ruta.substring(0, consulta)) + " "
                + resultado + " por " + via(base()) + (ms > 1000 ? " en " + ms / 1000 + " s" : ""));
    }

    static String via(String base) { return base.startsWith("https://") ? "internet" : base.isEmpty() ? "ninguna" : "red local"; }

    private byte[] pedirAhora(String ruta, byte[] cuerpo, String tipo, int limite, int espera) throws IOException {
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
                    if (datos.size() + leidos > limite) throw new Demasiado();
                    datos.write(bloque, 0, leidos);
                }
                return datos.resultado();
            }
            // Sin disconnect(): con la respuesta leída entera, la conexión vuelve al grupo y el próximo pedido
            // la reutiliza (sin otro saludo TCP ni TLS, lo que más pesa por internet).
        } catch (RespuestaError error) {
            throw error;
        } catch (Demasiado | RuntimeException error) {
            conexion.disconnect();
            throw error;
        } catch (IOException error) {
            conexion.disconnect();
            throw new SinRed(error);   // nunca el texto crudo de Java («Failed to connect to /192.168…»)
        }
    }

    private static final class Demasiado extends IOException {
        Demasiado() { super("Respuesta demasiado grande."); }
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
