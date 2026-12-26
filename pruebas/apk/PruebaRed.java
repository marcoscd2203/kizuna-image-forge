package studio.nuevo;

import java.lang.reflect.Proxy;
import java.net.ServerSocket;
import java.net.Socket;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicInteger;

/** Corre en la PC la conexión de la APK (Conexion.java) con un cambio de red simulado. La lanza test_apk_red.py. */
public final class PruebaRed {
    static final Map<String, Object> datos = new ConcurrentHashMap<>();

    static android.content.SharedPreferences prefs() {
        ClassLoader c = PruebaRed.class.getClassLoader();
        Object[] editor = new Object[1];
        editor[0] = Proxy.newProxyInstance(c, new Class<?>[]{android.content.SharedPreferences.Editor.class}, (p, m, a) -> {
            if (m.getName().startsWith("put")) datos.put((String) a[0], a[1]);
            return m.getReturnType() == void.class ? null : m.getReturnType() == boolean.class ? (Object) true : editor[0];
        });
        return (android.content.SharedPreferences) Proxy.newProxyInstance(c, new Class<?>[]{android.content.SharedPreferences.class},
                (p, m, a) -> m.getName().equals("edit") ? editor[0] : datos.getOrDefault(a[0], a[1]));
    }

    /** Un puente mínimo: responde «hola» o, si corta, lee el pedido y cierra sin responder. */
    static int puente(AtomicInteger pedidos, boolean corta) throws Exception {
        ServerSocket s = new ServerSocket(0, 50, java.net.InetAddress.getByName("127.0.0.1"));
        Thread t = new Thread(() -> {
            while (true) try (Socket c = s.accept()) {
                c.setSoTimeout(300);
                byte[] b = new byte[8192];
                try { while (c.getInputStream().read(b) > 0) { } } catch (java.net.SocketTimeoutException fin) { }
                pedidos.incrementAndGet();
                if (!corta) c.getOutputStream().write("HTTP/1.1 200 OK\r\nContent-Length: 4\r\nConnection: close\r\n\r\nhola".getBytes());
            } catch (Exception ignorada) { }
        });
        t.setDaemon(true);
        t.start();
        return s.getLocalPort();
    }

    static void ver(boolean bien, String que) { if (!bien) throw new AssertionError(que); }

    static void cambiarEn(Conexion c, String base) {
        Conexion.cambiando(true);
        new Thread(() -> {
            try { Thread.sleep(700); } catch (InterruptedException x) { }
            if (base != null) c.usarBase(base);
            Conexion.cambiando(false);
        }).start();
    }

    public static void main(String[] args) throws Exception {
        System.setProperty("sun.net.http.retryPost", "false");
        ver(Conexion.orden("L", "R", "P", true)[0].equals("R"), "con datos, primero internet");
        ver(Conexion.orden("L", "R", "P", false)[0].equals("L"), "con Wi-Fi, primero la casa");
        ver(Conexion.orden("L", "", "", true)[0].equals("L"), "sin dirección remota queda la local");

        int muerto;
        try (ServerSocket s = new ServerSocket(0)) { muerto = s.getLocalPort(); }
        AtomicInteger vivos = new AtomicInteger(), cortados = new AtomicInteger();
        String vieja = "http://127.0.0.1:" + muerto, nueva = "http://127.0.0.1:" + puente(vivos, false),
                corta = "http://127.0.0.1:" + puente(cortados, true);
        Conexion c = new Conexion(prefs());
        c.guardar("127.0.0.1", "000000", "PC");

        // Wi-Fi → datos con un pedido en el aire: espera la ruta nueva y sale bien, sin error.
        for (byte[] cuerpo : new byte[][]{null, "{}".getBytes()}) {
            c.usarBase(vieja);
            cambiarEn(c, nueva);
            ver(new String(c.pedirFirme("/api/estado", cuerpo, null, 1000, 5000)).equals("hola"), "se repite por la ruta nueva");
        }
        ver(vivos.get() == 2, "una vez cada uno");

        // Cortado después de enviado: consultar se repite; lo que cambia algo en la PC, no.
        c.usarBase(corta);
        cambiarEn(c, nueva);
        ver(new String(c.pedirFirme("/api/estado", null, null, 1000, 5000)).equals("hola"), "la consulta cortada se repite");
        c.usarBase(corta);
        cambiarEn(c, nueva);
        int antes = vivos.get();
        try { c.pedirFirme("/api/generar", "{}".getBytes(), null, 1000, 5000); ver(false, "tenía que avisar"); }
        catch (Conexion.SinRed e) { ver(!e.sinEnviar && vivos.get() == antes, "no se manda dos veces"); }
        Thread.sleep(900);

        // Sin conexión de verdad: avisa enseguida, con un texto claro y sin la dirección ni inglés.
        c.usarBase(vieja);
        long t = System.nanoTime();
        try { c.pedirFirme("/api/estado", null, null, 1000, 5000); ver(false, "tenía que fallar"); }
        catch (Conexion.SinRed e) { ver(e.getMessage().equals("Se cortó la conexión con la PC. Probá de nuevo."), e.getMessage()); }
        ver((System.nanoTime() - t) / 1_000_000 < 6000, "sin esperar de más");
        System.out.println("BIEN");
    }
}
