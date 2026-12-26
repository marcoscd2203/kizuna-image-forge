package studio.nuevo;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.os.Handler;
import android.os.Looper;
import android.util.LruCache;
import android.widget.ImageView;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.function.Consumer;

/** Carga de imágenes del puente: caché en memoria, decodificación fuera del hilo principal y fundido al aparecer. */
final class Imagenes {
    private static final int ETIQUETA = 0x7f0e0001;
    private final Conexion conexion;
    private final Handler principal = new Handler(Looper.getMainLooper());
    /** Pila (LIFO): lo último pedido es lo que está en pantalla ahora; lo que quedó atrás al desplazarse espera. */
    private final java.util.concurrent.ThreadPoolExecutor hilos = new java.util.concurrent.ThreadPoolExecutor(4, 4, 30,
            java.util.concurrent.TimeUnit.SECONDS, new java.util.concurrent.LinkedBlockingDeque<Runnable>() {
                @Override public boolean offer(Runnable r) { return offerFirst(r); }
            }, new java.util.concurrent.ThreadPoolExecutor.DiscardPolicy());   // ya cerrado: se descarta, no cierra la app
    private final HashMap<String, Pedido> enCurso = new HashMap<>();
    private final LruCache<String, Bitmap> cache;
    /** Último uso de cada entrada de la caché (solo en el hilo principal). */
    private final HashMap<String, Long> usos = new HashMap<>();
    /** Lo que no se usó en este tiempo se suelta en la limpieza periódica. */
    private static final long VENCE = 3 * 60_000L, CADA = 60_000L;
    private final Runnable limpieza = new Runnable() {
        @Override public void run() { vencer(); principal.postDelayed(this, CADA); }
    };

    /** Pedido en curso: quiénes esperan el bitmap. Si solo esperan vistas que ya muestran otra cosa, no se descarga. */
    private static final class Pedido {
        final ArrayList<Consumer<Bitmap>> esperando = new ArrayList<>();
        final ArrayList<java.lang.ref.WeakReference<ImageView>> vistas = new ArrayList<>();
        volatile boolean libre;   // alguien sin vista (visor, referencia) lo quiere sí o sí
        final String ruta;
        Pedido(String ruta) { this.ruta = ruta; }
        /** Se consulta en el hilo principal. */
        boolean interesa() {
            if (libre) return true;
            for (java.lang.ref.WeakReference<ImageView> w : vistas) {
                ImageView v = w.get();
                if (v != null && ruta.equals(v.getTag(ETIQUETA))) return true;
            }
            return false;
        }
    }

    /** Rutas que la PC respondió 404 (borrada o movida): el visor no reintenta y avisa. */
    private final java.util.Set<String> ausentes = java.util.Collections.newSetFromMap(new java.util.concurrent.ConcurrentHashMap<>());
    boolean ausente(String ruta) { return ausentes.contains(ruta); }

    Imagenes(Conexion conexion) {
        this.conexion = conexion;
        int kb = (int) (Runtime.getRuntime().maxMemory() / 1024 / Reparador.partes);
        cache = new LruCache<String, Bitmap>(kb) {
            @Override protected int sizeOf(String k, Bitmap b) { return b.getByteCount() / 1024; }
            @Override protected void entryRemoved(boolean desalojo, String k, Bitmap viejo, Bitmap nuevo) {
                if (nuevo == null) usos.remove(k);
            }
        };
        principal.postDelayed(limpieza, CADA);
    }

    Bitmap enCache(String ruta, int limite) { return tomar(ruta + "#" + limite); }

    private Bitmap tomar(String clave) {
        Bitmap b = cache.get(clave);
        if (b != null) usos.put(clave, android.os.SystemClock.uptimeMillis());
        return b;
    }

    /** Suelta las imágenes que nadie miró en los últimos minutos. */
    private void vencer() {
        long ahora = android.os.SystemClock.uptimeMillis();
        for (String k : new ArrayList<>(cache.snapshot().keySet())) {
            Long u = usos.get(k);
            if (u == null || ahora - u > VENCE) cache.remove(k);
        }
    }

    /** La app pasó a segundo plano o se cerró: al volver, las imágenes se piden de nuevo al puente. */
    void vaciar() { cache.evictAll(); usos.clear(); }

    void olvidar(String prefijo) {
        for (String k : new ArrayList<>(cache.snapshot().keySet())) if (k.startsWith(prefijo)) cache.remove(k);
    }

    /** Pide el bitmap (lado mayor ≤ límite) y lo entrega en el hilo principal; null si falla. */
    void bitmap(String ruta, int limite, Consumer<Bitmap> listo) { pedir(ruta, limite, null, listo); }

    private void pedir(String ruta, int limite, ImageView vista, Consumer<Bitmap> listo) {
        String clave = ruta + "#" + limite;
        Bitmap b = tomar(clave);
        if (b != null) { listo.accept(b); return; }
        Pedido p = enCurso.get(clave);
        boolean nuevo = p == null;
        if (nuevo) { p = new Pedido(ruta); enCurso.put(clave, p); }
        p.esperando.add(listo);
        if (vista != null) p.vistas.add(new java.lang.ref.WeakReference<>(vista)); else p.libre = true;
        if (nuevo) lanzar(clave, limite, p);
    }

    private void lanzar(String clave, int limite, Pedido p) {
        hilos.execute(() -> {
            // Antes de descargar, confirmar en el hilo principal que alguien la sigue mostrando.
            java.util.concurrent.CountDownLatch espera = new java.util.concurrent.CountDownLatch(1);
            boolean[] sigue = {true};
            principal.post(() -> {
                if (!p.interesa()) { sigue[0] = false; enCurso.remove(clave); }
                espera.countDown();
            });
            try { espera.await(); } catch (InterruptedException x) { return; }
            if (!sigue[0]) return;
            Bitmap res = null;
            try {
                byte[] datos = conexion.pedirFirme(p.ruta, null, null, 60_000_000, 30000);
                try { res = decodificar(datos, limite); }
                catch (OutOfMemoryError sinMemoria) {
                    // Sin memoria: se vacía la caché (en el hilo principal) y se reintenta una vez.
                    java.util.concurrent.CountDownLatch vacia = new java.util.concurrent.CountDownLatch(1);
                    principal.post(() -> { cache.evictAll(); vacia.countDown(); });
                    vacia.await();
                    System.gc();
                    try { res = decodificar(datos, limite); } catch (OutOfMemoryError otra) { res = null; }
                }
            }
            catch (Conexion.RespuestaError http) { if (http.estado == 404) ausentes.add(p.ruta); }
            catch (Exception ignorada) { }
            if (res != null) ausentes.remove(p.ruta);
            Bitmap fin = res;
            principal.post(() -> {
                if (fin != null) { cache.put(clave, fin); usos.put(clave, android.os.SystemClock.uptimeMillis()); }
                Pedido q = enCurso.remove(clave);
                if (q != null) for (Consumer<Bitmap> c : q.esperando) c.accept(fin);
            });
        });
    }

    /** La vista deja de mostrar lo que pidió (celda que se alejó): si nadie más lo quiere, el pedido se descarta. */
    static void soltar(ImageView vista) {
        vista.setTag(ETIQUETA, null);
        vista.animate().cancel();
        vista.setImageDrawable(null);
    }

    /** Pone la imagen en la vista si sigue mostrando la misma ruta; con fundido si no estaba en caché. */
    void en(ImageView vista, String ruta, int limite, Runnable cargada) {
        vista.setTag(ETIQUETA, ruta);
        Bitmap b = enCache(ruta, limite);
        if (b != null) {
            vista.animate().cancel();
            vista.setImageBitmap(b);
            vista.setAlpha(1f);
            vista.setScaleX(1f);
            vista.setScaleY(1f);
            if (cargada != null) cargada.run();
            return;
        }
        vista.setImageDrawable(null);
        pedir(ruta, limite, vista, bmp -> {
            if (!ruta.equals(vista.getTag(ETIQUETA))) return;
            if (bmp != null) {
                vista.setImageBitmap(bmp);
                vista.setAlpha(0f);
                vista.setScaleX(1.06f);
                vista.setScaleY(1.06f);
                vista.animate().alpha(1f).scaleX(1f).scaleY(1f).setDuration(380).start();
            }
            if (cargada != null) cargada.run();
        });
    }

    static Bitmap decodificar(byte[] datos, int limite) {
        if (datos == null || datos.length == 0) return null;
        BitmapFactory.Options m = new BitmapFactory.Options();
        m.inJustDecodeBounds = true;
        BitmapFactory.decodeByteArray(datos, 0, datos.length, m);
        int escala = 1;
        while (m.outWidth / (escala * 2) >= limite || m.outHeight / (escala * 2) >= limite) escala *= 2;
        BitmapFactory.Options o = new BitmapFactory.Options();
        o.inSampleSize = escala;
        // inSampleSize solo baja en potencias de 2: el resto se ajusta en la misma decodificación
        // (inDensity/inTargetDensity), así el bitmap ocupa lo justo y no hasta 4 veces más.
        int lado = Math.max(m.outWidth, m.outHeight) / escala;
        if (lado > limite * 1.15f && limite > 0) {
            o.inScaled = true;
            o.inDensity = lado;
            o.inTargetDensity = limite;
        }
        Bitmap b = BitmapFactory.decodeByteArray(datos, 0, datos.length, o);
        // La densidad queda como la de cualquier bitmap decodificado sin escala (no cambia el tamaño al dibujarlo).
        if (b != null && o.inScaled && o.inDensity > 0) b.setDensity(android.content.res.Resources.getSystem().getDisplayMetrics().densityDpi);
        return b;
    }

    void recortar(int nivel) {
        if (nivel >= android.content.ComponentCallbacks2.TRIM_MEMORY_BACKGROUND) cache.evictAll();
        else if (nivel >= android.content.ComponentCallbacks2.TRIM_MEMORY_RUNNING_LOW) cache.trimToSize(cache.maxSize() / 2);
    }

    void cerrar() { principal.removeCallbacks(limpieza); hilos.shutdownNow(); vaciar(); }
}
