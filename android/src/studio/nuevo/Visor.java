package studio.nuevo;

import android.animation.Animator;
import android.animation.AnimatorListenerAdapter;
import android.animation.ValueAnimator;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Outline;
import android.graphics.Paint;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.os.SystemClock;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.VelocityTracker;
import android.view.View;
import android.view.ViewOutlineProvider;
import android.view.ViewTreeObserver;
import android.view.animation.PathInterpolator;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.OverScroller;
import android.widget.SeekBar;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.text.DateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.Locale;

/**
 * Visor de imágenes a pantalla completa: se abre y se cierra desde la miniatura, pellizco con goma, arrastre con
 * inercia, doble toque (llena la pantalla), deslizar para cerrar, pase con la vecina, toque para ocultar los
 * controles, presentación y deshacer al borrar.
 */
final class Visor extends FrameLayout {
    private static final float ZOOM_MAX = 6f;
    private static final PathInterpolator CURVA = new PathInterpolator(.2f, .8f, .2f, 1f);
    private static final PathInterpolator SUAVE = new PathInterpolator(.22f, .8f, .24f, 1f);
    private static final long PRESENTACION_MS = 4000;

    private final EstudioNativo e;
    private final Context c;
    private final TextView nombre, posicion, zoomTexto, sinGuardar;
    private final ImageView favorito, anterior, siguiente;
    private final Iconos estrella;
    private final FrameLayout zona;
    private final ImageView img, vecina;
    private final LinearLayout barra, acciones;
    private final View fondoAccion;
    private final ColorDrawable fondo = new ColorDrawable(Color.BLACK);
    private final OverScroller lanzador;
    private int indice = -1;
    private boolean animando, cerrando, cromo = true, presentando;
    private String urlVecina;

    // Zoom y gestos
    private float s = 1, x, y;
    private float d0, s0, mx0, my0, x0, y0, mxU, myU;
    private float txI, tyI, arrX, arrY, tx, ty;
    private long toqueT, ultimoT;
    private float ultimoX, ultimoY;
    private int modo;            // 0 nada · 1 arrastre con zoom · 2 pase · 3 bajar para cerrar · 4 pellizco · -1 ignorar
    private boolean multiples, ignorarToque;
    private float dx, dxBase;
    private int dir;
    /** Índice al que va el pase en curso (-1 si no hay): un toque lo atrapa en el aire en vez de perderse. */
    private int paseDestino = -1;
    private VelocityTracker velocidad;
    private final RectF caja = new RectF(), clip = new RectF(), clipA = new RectF(), clipB = new RectF();
    private final float[] lim = new float[4], geo = new float[3];
    private final int[] loc = new int[2];
    private final Rect rect = new Rect();
    private float radio;
    private int pctMostrado = -1;
    private ValueAnimator transicion;
    /** Índice de la imagen que img ya muestra (en cualquier resolución); -1 si nada. */
    private int pintado = -1;
    private View celdaOculta;
    private final Runnable ocultarZoom, toqueSimple, pasoLanzar, avanzar;

    Visor(EstudioNativo estudio) {
        super(estudio.getContext());
        e = estudio;
        c = getContext();
        setBackground(fondo);
        setClickable(true);
        lanzador = new OverScroller(c);

        zona = new FrameLayout(c) {
            @Override public boolean onInterceptTouchEvent(MotionEvent ev) { return true; }
            @Override public boolean onTouchEvent(MotionEvent ev) { return tocarZona(ev); }
        };
        zona.setClipChildren(true);
        vecina = imagen();
        vecina.setVisibility(INVISIBLE);
        zona.addView(vecina, new LayoutParams(-1, -1));
        img = imagen();
        img.setPivotX(0);
        img.setPivotY(0);
        img.setOutlineProvider(new ViewOutlineProvider() {
            @Override public void getOutline(View v, Outline o) {
                o.setRoundRect(Math.round(clip.left), Math.round(clip.top), Math.round(clip.right), Math.round(clip.bottom), radio);
            }
        });
        zona.addView(img, new LayoutParams(-1, -1));
        addView(zona, new LayoutParams(-1, -1));

        // Barra superior sobre la imagen, con degradé para que se lea sobre cualquier fondo.
        barra = Estilo.fila(c);
        barra.setPadding(dp(10), dp(10), dp(10), dp(26));
        barra.setBackground(new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,
                new int[]{Color.argb(200, 0, 0, 0), Color.argb(110, 0, 0, 0), Color.TRANSPARENT}));
        ImageView cerrarB = redondo("cerrar", "Cerrar");
        cerrarB.setOnClickListener(v -> cerrar());
        barra.addView(cerrarB, new LinearLayout.LayoutParams(dp(42), dp(42)));
        LinearLayout titulos = Estilo.columna(c);
        nombre = Estilo.unaLinea(Estilo.texto(c, "", 14, Color.WHITE, Estilo.SEMI));
        posicion = Estilo.unaLinea(Estilo.texto(c, "", 11.5f, Color.argb(190, 255, 255, 255), Estilo.NORMAL));
        titulos.addView(nombre);
        titulos.addView(posicion);
        barra.addView(titulos, Estilo.peso(c, 12));
        // Etiqueta chica en la esquina de arriba, dentro de la barra (no suma alto ni tapa la imagen):
        // la imagen sigue en «Sin guardar» hasta tocar Guardar.
        sinGuardar = Estilo.texto(c, "⏳ Sin guardar", 10.5f, Color.WHITE, Estilo.SEMI);
        sinGuardar.setPadding(dp(7), dp(2), dp(7), dp(2));
        sinGuardar.setBackground(Estilo.redondo(Color.argb(190, 196, 120, 20), dp(999)));
        sinGuardar.setVisibility(GONE);
        LinearLayout.LayoutParams ps = new LinearLayout.LayoutParams(-2, -2);
        ps.gravity = Gravity.CENTER_VERTICAL;
        ps.leftMargin = dp(8);
        barra.addView(sinGuardar, ps);
        estrella = new Iconos("estrella", Color.WHITE, dp(22), dp(1.8f));
        favorito = redondo(null, "Favorito");
        favorito.setImageDrawable(estrella);
        favorito.setOnClickListener(v -> alternarFavorito());
        barra.addView(favorito, margenIzq(dp(42), 10));
        addView(barra, new LayoutParams(-1, -2, Gravity.TOP));

        anterior = flecha("izquierda", Gravity.START, "Anterior");
        siguiente = flecha("derecha", Gravity.END, "Siguiente");
        anterior.setOnClickListener(v -> mover(-1));
        siguiente.setOnClickListener(v -> mover(1));

        zoomTexto = Estilo.texto(c, "100%", 12, Color.WHITE, Estilo.SEMI);
        zoomTexto.setPadding(dp(10), dp(3), dp(10), dp(3));
        zoomTexto.setBackground(Estilo.redondo(Color.argb(160, 0, 0, 0), dp(999)));
        zoomTexto.setVisibility(GONE);
        LayoutParams pz = new LayoutParams(-2, -2, Gravity.TOP | Gravity.CENTER_HORIZONTAL);
        pz.topMargin = dp(70);
        addView(zoomTexto, pz);

        LinearLayout info = Estilo.botonIcono(c, "info", "Datos"), usar = Estilo.botonIcono(c, "usar", "Usar"),
                guardar = Estilo.botonIcono(c, "guardar", "Guardar"), compartir = Estilo.botonIcono(c, "compartir", "Compartir"),
                fondoB = Estilo.botonIcono(c, "fondo", "Fondo"), mas = Estilo.botonIcono(c, "mas", "Más");
        fondoAccion = fondoB;
        info.setOnClickListener(v -> { JSONObject i = item(); if (i != null) datos(i); });
        usar.setOnClickListener(v -> { JSONObject i = item(); if (i != null) usarAjustes(i, null); });
        guardar.setOnClickListener(v -> { JSONObject i = item(); if (i != null) guardarItem(i); });
        compartir.setOnClickListener(v -> { JSONObject i = item(); if (i != null) medio("compartir", i); });
        fondoB.setOnClickListener(v -> { JSONObject i = item(); if (i != null) menuFondo(i); });
        mas.setOnClickListener(v -> { JSONObject i = item(); if (i != null) menuMas(i); });
        acciones = Estilo.filaIconos(c, info, usar, guardar, compartir, fondoB, mas);
        acciones.setPadding(dp(8), dp(26), dp(8), dp(8));
        acciones.setBackground(new GradientDrawable(GradientDrawable.Orientation.BOTTOM_TOP,
                new int[]{Color.argb(235, 6, 6, 12), Color.argb(170, 6, 6, 12), Color.TRANSPARENT}));
        addView(acciones, new LayoutParams(-1, -2, Gravity.BOTTOM));

        ocultarZoom = () -> zoomTexto.animate().alpha(0).setDuration(200).withEndAction(() -> zoomTexto.setVisibility(GONE)).start();
        toqueSimple = () -> cromo(!cromo);
        pasoLanzar = new Runnable() {
            @Override public void run() {
                if (!lanzador.computeScrollOffset()) return;
                x = lanzador.getCurrX();
                y = lanzador.getCurrY();
                ponerTransformacion();
                img.postOnAnimation(this);
            }
        };
        avanzar = this::avanzarPresentacion;
    }

    private int dp(float v) { return Estilo.dp(c, v); }

    /**
     * Con la navegación por gestos, deslizar desde el borde era «Atrás» y cerraba el visor a mitad de un pase.
     * Se reserva el centro de cada borde (el sistema admite hasta 200 dp por lado) para pasar de imagen.
     */
    @Override protected void onLayout(boolean cambio, int l, int t, int r, int b) {
        super.onLayout(cambio, l, t, r, b);
        if (!cambio || android.os.Build.VERSION.SDK_INT < 29) return;
        int w = r - l, h = b - t, alto = Math.min(h, dp(200)), ancho = dp(40), arriba = (h - alto) / 2;
        ArrayList<Rect> zonas = new ArrayList<>();
        zonas.add(new Rect(0, arriba, ancho, arriba + alto));
        zonas.add(new Rect(w - ancho, arriba, w, arriba + alto));
        setSystemGestureExclusionRects(zonas);
    }

    private LinearLayout.LayoutParams margenIzq(int lado, int margen) {
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(lado, lado);
        p.leftMargin = dp(margen);
        return p;
    }

    private ImageView imagen() {
        ImageView i = new ImageView(c);
        i.setScaleType(ImageView.ScaleType.FIT_CENTER);
        return i;
    }

    /** Botón circular translúcido con un ícono de trazo. */
    private ImageView redondo(String icono, String descripcion) {
        ImageView b = new ImageView(c);
        if (icono != null) b.setImageDrawable(new Iconos(icono, Color.WHITE, dp(22), dp(1.8f)));
        b.setScaleType(ImageView.ScaleType.CENTER);
        b.setContentDescription(descripcion);
        b.setClickable(true);
        b.setBackground(Estilo.tocable(Estilo.redondo(Color.argb(120, 20, 20, 32), dp(21)), dp(21)));
        Estilo.presionable(b, .9f);
        return b;
    }

    private ImageView flecha(String icono, int lado, String descripcion) {
        ImageView f = redondo(icono, descripcion);
        f.setBackground(Estilo.tocable(Estilo.redondo(Color.argb(140, 15, 15, 25), dp(23)), dp(23)));
        LayoutParams p = new LayoutParams(dp(46), dp(46), Gravity.CENTER_VERTICAL | lado);
        p.leftMargin = dp(10);
        p.rightMargin = dp(10);
        addView(f, p);
        return f;
    }

    private int limite() {
        android.util.DisplayMetrics m = getResources().getDisplayMetrics();
        return Math.max(m.widthPixels, m.heightPixels);
    }

    private static String url(JSONObject item) {
        return "/api/galeria/archivo?t=vista&ruta=" + EstudioNativo.enc(item.optString("ruta")) + "&v=" + item.optLong("fecha");
    }

    private ArrayList<JSONObject> items() { return e.galeria.items; }

    private JSONObject item() { return indice >= 0 && indice < items().size() ? items().get(indice) : null; }

    private int total() { return Math.max(e.galeria.total, items().size()); }

    private boolean quieto() { return "ninguna".equals(e.animacion); }

    // Abrir y cerrar -------------------------------------------------------------------------------------

    void abrir(int i) {
        boolean ya = getVisibility() == VISIBLE && !cerrando;
        terminarTransicion();
        indice = i;
        if (ya) { pintar(); return; }
        prepararApertura();
        pintar();
        alMedir(() -> {
            if (!quieto() && e.galeria.rectMiniatura(indice, rect, false) && geometria(rect)) desdeMiniatura();
            else aparecer();
        });
    }

    void abrirUnico(String u) {
        terminarTransicion();
        indice = -1;
        boolean ya = getVisibility() == VISIBLE && !cerrando;
        if (!ya) prepararApertura();
        zoomReiniciar(false);
        img.setAlpha(1f);
        img.setImageDrawable(null);
        pintado = -1;
        cargarGrande(u, -1, 2);
        nombre.setText("Última imagen");
        posicion.setText("");
        sinGuardar.setVisibility(GONE);
        favorito.setVisibility(INVISIBLE);
        acciones.setVisibility(GONE);
        pintarFlechas();
        if (!ya) alMedir(this::aparecer);
    }

    private void prepararApertura() {
        // Un cierre en curso (fundido a 0 con terminarCierre al final) no debe ocultar la nueva apertura.
        animate().cancel();
        if (cerrando) terminarCierre();
        cerrando = false;
        cromo = true;
        // Si se cerró con los controles ocultos (toque simple) quedaban en alfa 0 y corridos 18 dp al reabrir.
        for (View v : new View[]{barra, acciones}) { v.animate().cancel(); v.setTranslationY(0); }
        cromoAlfa(1);
        barra.setVisibility(VISIBLE);
        acciones.setVisibility(VISIBLE);
        setVisibility(VISIBLE);
        setAlpha(1);
    }

    /** Corre r justo antes del próximo dibujo (ya medido y sin un cuadro intermedio). */
    private void alMedir(Runnable r) {
        getViewTreeObserver().addOnPreDrawListener(new ViewTreeObserver.OnPreDrawListener() {
            @Override public boolean onPreDraw() {
                getViewTreeObserver().removeOnPreDrawListener(this);
                r.run();
                return true;
            }
        });
    }

    /** Apertura sin miniatura: fundido y un leve acercamiento. */
    private void aparecer() {
        if (quieto()) return;
        animando = true;
        setAlpha(0);
        zona.setScaleX(.94f);
        zona.setScaleY(.94f);
        zona.animate().scaleX(1).scaleY(1).setDuration(260).setInterpolator(SUAVE).start();
        animate().alpha(1).setDuration(200).withEndAction(() -> { animando = false; fondo.setAlpha(255); zona.setAlpha(1f); }).start();
    }

    /** La imagen sale de su miniatura en la grilla y crece hasta ocupar la pantalla. */
    private void desdeMiniatura() {
        float k = geo[0];
        s = 1; x = 0; y = 0;
        img.setScaleX(k); img.setScaleY(k);
        img.setTranslationX(geo[1]); img.setTranslationY(geo[2]);
        clip.set(clipB);
        radio = dp(6) / k;
        img.setClipToOutline(true);
        img.invalidateOutline();
        fondo.setAlpha(0);
        cromoAlfa(0);
        ocultarCelda(indice);
        clipB.set(0, 0, zona.getWidth(), zona.getHeight());
        animarA(1, 0, 0, clipB, 0, 1, 1, 340, () -> { img.setClipToOutline(false); fondo.setAlpha(255); mostrarCelda(); });
    }

    void cerrar() {
        if (getVisibility() != VISIBLE || cerrando) return;
        pararPresentacion();
        terminarTransicion();
        detenerLanzamiento();
        removeCallbacks(toqueSimple);
        // Atrás a mitad de un pase: se termina el pase y se cierra desde la imagen a la que se iba.
        // Un rebote en curso no pelea con la animación de cierre: esa sale desde donde está la imagen.
        if (paseDestino >= 0) atraparPase();
        img.animate().cancel();
        vecina.animate().cancel();
        vecina.setVisibility(INVISIBLE);
        dx = 0; dir = 0; dxBase = 0;
        cerrando = true;
        animando = true;
        int este = indice;
        if (!quieto() && este >= 0 && e.galeria.rectMiniatura(este, rect, true) && geometria(rect)) {
            if (!img.getClipToOutline()) {
                clip.set(0, 0, zona.getWidth(), zona.getHeight());
                radio = 0;
                img.setClipToOutline(true);
                img.invalidateOutline();
            }
            ocultarCelda(este);
            animarA(geo[0], geo[1], geo[2], clipB, dp(6) / geo[0], 0, 0, 300, this::terminarCierre);
        } else if (quieto()) terminarCierre();
        else animate().alpha(0).setDuration(170).withEndAction(this::terminarCierre).start();
    }

    private void terminarCierre() {
        setVisibility(GONE);
        setAlpha(1);
        img.animate().cancel();
        img.setClipToOutline(false);
        img.setImageDrawable(null);
        img.setAlpha(1f);
        pintado = -1;
        vecina.animate().cancel();
        vecina.setImageDrawable(null);
        vecina.setVisibility(INVISIBLE);
        vecina.setAlpha(1f);
        urlVecina = null;
        s = 1; x = 0; y = 0;
        ponerTransformacion();
        fondo.setAlpha(255);
        cromoAlfa(1);
        zona.setScaleX(1); zona.setScaleY(1);
        mostrarCelda();
        animando = false;
        cerrando = false;
        dx = 0; dir = 0; dxBase = 0; paseDestino = -1;
    }

    private void ocultarCelda(int i) {
        mostrarCelda();
        View v = e.galeria.celda(i);
        if (v != null) { v.animate().cancel(); v.setAlpha(0f); celdaOculta = v; }
    }

    private void mostrarCelda() {
        if (celdaOculta != null) celdaOculta.setAlpha(1f);
        celdaOculta = null;
    }

    /**
     * Calcula la transformación que deja la imagen cubriendo el rectángulo de pantalla r (como la miniatura
     * CENTER_CROP): geo = {escala, x, y} y en clipB el recorte en coordenadas de la imagen.
     */
    private boolean geometria(Rect r) {
        if (zona.getWidth() == 0) return false;
        zona.getLocationOnScreen(loc);
        float l = r.left - loc[0], t = r.top - loc[1], w = r.width(), h = r.height();
        contenido(caja);
        if (caja.width() <= 0 || caja.height() <= 0 || w <= 0) return false;
        float k = Math.max(w / caja.width(), h / caja.height());
        float gx = l + w / 2 - caja.centerX() * k, gy = t + h / 2 - caja.centerY() * k;
        geo[0] = k; geo[1] = gx; geo[2] = gy;
        clipB.set((l - gx) / k, (t - gy) / k, (l + w - gx) / k, (t + h - gy) / k);
        return true;
    }

    /** Anima escala, posición, recorte redondeado, fondo y controles desde lo que hay ahora. */
    private void animarA(float s1, float x1, float y1, RectF clipFin, float radioFin, float fondoFin, float cromoFin,
                         long dur, Runnable fin) {
        final float sA = img.getScaleX(), xA = img.getTranslationX(), yA = img.getTranslationY();
        final float fA = fondo.getAlpha() / 255f, cA = barra.getAlpha(), rA = radio;
        clipA.set(clip);
        final RectF destino = new RectF(clipFin);
        animando = true;
        transicion = ValueAnimator.ofFloat(0, 1);
        transicion.setDuration(dur);
        transicion.setInterpolator(CURVA);
        transicion.addUpdateListener(a -> {
            float t = (float) a.getAnimatedValue();
            float sc = sA + (s1 - sA) * t;
            img.setScaleX(sc); img.setScaleY(sc);
            img.setTranslationX(xA + (x1 - xA) * t);
            img.setTranslationY(yA + (y1 - yA) * t);
            clip.set(clipA.left + (destino.left - clipA.left) * t, clipA.top + (destino.top - clipA.top) * t,
                    clipA.right + (destino.right - clipA.right) * t, clipA.bottom + (destino.bottom - clipA.bottom) * t);
            radio = rA + (radioFin - rA) * t;
            img.invalidateOutline();
            fondo.setAlpha(Math.round(255 * (fA + (fondoFin - fA) * t)));
            cromoAlfa(cA + (cromoFin - cA) * t);
            if (cerrando && celdaOculta == null && indice >= 0) {
                View v = e.galeria.celda(indice);
                if (v != null) { v.setAlpha(0f); celdaOculta = v; }
            }
        });
        transicion.addListener(new AnimatorListenerAdapter() {
            boolean cancelada;
            @Override public void onAnimationCancel(Animator a) { cancelada = true; }
            @Override public void onAnimationEnd(Animator a) {
                transicion = null;
                if (!cerrando) animando = false;
                if (!cancelada || cerrando) fin.run();
            }
        });
        transicion.start();
    }

    private void terminarTransicion() {
        if (transicion != null) transicion.end();
    }

    // Controles (toque simple los oculta) -----------------------------------------------------------------

    private void cromo(boolean ver) {
        cromo = ver;
        for (View v : new View[]{barra, acciones}) {
            if (v == acciones && indice < 0) continue;
            v.animate().cancel();
            if (ver) {
                v.setVisibility(VISIBLE);
                v.animate().alpha(1).translationY(0).setDuration(220).setInterpolator(SUAVE).start();
            } else {
                float dy = v == barra ? -dp(18) : dp(18);
                v.animate().alpha(0).translationY(dy).setDuration(200).setInterpolator(SUAVE)
                        .withEndAction(() -> { if (!cromo) v.setVisibility(INVISIBLE); }).start();
            }
        }
        pintarFlechas();
    }

    /** Alfa de los controles durante gestos y transiciones (respeta si están ocultos). */
    private void cromoAlfa(float a) {
        float k = cromo ? a : 0;
        barra.setAlpha(k);
        acciones.setAlpha(k);
        anterior.setAlpha(k);
        siguiente.setAlpha(k);
    }

    private void pintar() {
        JSONObject item = item();
        if (item == null) { cerrar(); return; }
        zoomReiniciar(false);
        img.setAlpha(1f);
        img.setVisibility(VISIBLE);
        zona.setAlpha(1f);
        if (transicion == null) img.setClipToOutline(false);
        // El grupo de descargas atiende primero lo último pedido: vecinas grandes, luego sus miniaturas
        // (así el pase nunca desliza un cuadro vacío), luego la actual grande y, primero de todo, su miniatura.
        for (int d : new int[]{2, -1, 1}) {
            int n = indice + d;
            if (n >= 0 && n < items().size()) e.img.bitmap(url(items().get(n)), limite(), bmp -> { });
        }
        for (int d : new int[]{-1, 1}) {
            int n = indice + d;
            if (n >= 0 && n < items().size()) e.img.bitmap(e.galeria.miniaturaUrl(items().get(n)), 320, bmp -> { });
        }
        String u = url(item);
        Bitmap b = e.img.enCache(u, limite());
        if (b != null) { img.setImageBitmap(b); pintado = indice; }
        else {
            // Mientras llega la grande: lo que ya se ve de esta imagen o su miniatura; nunca un hueco negro.
            final int este = indice;
            cargarGrande(u, este, 2);
            String mu = e.galeria.miniaturaUrl(item);
            Bitmap m = e.img.enCache(mu, 320);
            if (pintado != indice || img.getDrawable() == null) {
                img.setImageBitmap(m);
                if (m == null) e.img.bitmap(mu, 320, bmp -> {
                    if (indice == este && bmp != null && !cerrando && e.img.enCache(u, limite()) == null) img.setImageBitmap(bmp);
                });
            }
            pintado = indice;
        }
        if (indice >= items().size() - 4) e.galeria.cargarMas();
        nombre.setText(item.optString("nombre"));
        posicion.setText((indice + 1) + " de " + total());
        sinGuardar.setVisibility(PantallaGaleria.sinGuardar(item.optString("ruta")) ? VISIBLE : GONE);
        favorito.setVisibility(VISIBLE);
        boolean fav = item.optBoolean("favorito");
        estrella.rellenar(fav);
        estrella.color(fav ? Estilo.ORO : Color.WHITE);
        fondoAccion.setVisibility(VISIBLE);
        acciones.setVisibility(cromo ? VISIBLE : INVISIBLE);
        pintarFlechas();
    }

    /** Trae la imagen grande; si la descarga falla, reintenta (antes quedaba la pantalla en negro). */
    private void cargarGrande(String u, int este, int intentos) {
        e.img.bitmap(u, limite(), bmp -> {
            if (indice != este || cerrando || getVisibility() != VISIBLE) return;
            if (bmp != null) { img.setImageBitmap(bmp); img.setAlpha(1f); }
            else if (e.img.ausente(u)) e.tostada("La imagen ya no está en la PC: se borró o se movió.");
            else if (intentos > 0) postDelayed(() -> cargarGrande(u, este, intentos - 1), 600);
        });
    }

    private void pintarFlechas() {
        boolean unico = indice < 0, zoom = s > 1.01f;
        anterior.setVisibility(!cromo || unico || zoom || indice <= 0 ? INVISIBLE : VISIBLE);
        siguiente.setVisibility(!cromo || unico || zoom || indice >= total() - 1 ? INVISIBLE : VISIBLE);
    }

    // Zoom -----------------------------------------------------------------------------------------------

    /** Rectángulo que ocupa la imagen (FIT_CENTER) dentro de la zona, sin zoom. */
    private void contenido(RectF r) {
        float w = zona.getWidth(), h = zona.getHeight();
        Drawable d = img.getDrawable();
        int iw = d == null ? 0 : d.getIntrinsicWidth(), ih = d == null ? 0 : d.getIntrinsicHeight();
        if (iw <= 0 || ih <= 0 || w <= 0 || h <= 0) { r.set(0, 0, w, h); return; }
        float k = Math.min(w / iw, h / ih), cw = iw * k, ch = ih * k;
        r.set((w - cw) / 2, (h - ch) / 2, (w + cw) / 2, (h + ch) / 2);
    }

    /** Límites de x e y para la escala dada: la imagen nunca deja hueco; si es más chica que la pantalla, centrada. */
    private void limites(float sc) {
        float w = zona.getWidth(), h = zona.getHeight();
        contenido(caja);
        if (caja.width() * sc <= w) lim[0] = lim[1] = w / 2 - caja.centerX() * sc;
        else { lim[0] = w - caja.right * sc; lim[1] = -caja.left * sc; }
        if (caja.height() * sc <= h) lim[2] = lim[3] = h / 2 - caja.centerY() * sc;
        else { lim[2] = h - caja.bottom * sc; lim[3] = -caja.top * sc; }
    }

    private void limitar() {
        limites(s);
        x = Math.max(lim[0], Math.min(lim[1], x));
        y = Math.max(lim[2], Math.min(lim[3], y));
    }

    /** Resistencia elástica al pasarse del borde (como en iOS): cuanto más lejos, menos avanza. */
    private float goma(float v, float min, float max, float dimension) {
        if (v < min) return min - resistencia(min - v, dimension);
        if (v > max) return max + resistencia(v - max, dimension);
        return v;
    }

    private static float resistencia(float d, float dimension) {
        return (1 - 1 / (d * .55f / Math.max(1, dimension) + 1)) * dimension;
    }

    private void ponerTransformacion() {
        img.setScaleX(s); img.setScaleY(s); img.setTranslationX(x); img.setTranslationY(y);
    }

    private void aplicar(boolean animar) {
        if (animar && !quieto()) img.animate().scaleX(s).scaleY(s).translationX(x).translationY(y).setDuration(320)
                .setInterpolator(SUAVE).start();
        else { img.animate().cancel(); ponerTransformacion(); }
        if (s > 1.01f || zoomTexto.getVisibility() == VISIBLE) {
            int pct = Math.round(s * 100);
            if (pct != pctMostrado) { pctMostrado = pct; zoomTexto.setText(pct + "%"); }
            zoomTexto.animate().cancel();
            zoomTexto.setAlpha(1f);
            zoomTexto.setVisibility(VISIBLE);
            removeCallbacks(ocultarZoom);
            postDelayed(ocultarZoom, 900);
        }
        pintarFlechas();
    }

    private void zoomEn(float escala, float px, float py, boolean animar) {
        float ns = Math.max(1, Math.min(ZOOM_MAX, escala));
        x = px - (px - x) * (ns / s);
        y = py - (py - y) * (ns / s);
        s = ns;
        limitar();
        aplicar(animar);
    }

    private void zoomReiniciar(boolean animar) { detenerLanzamiento(); s = 1; x = 0; y = 0; aplicar(animar); }

    /** Doble toque: si la imagen deja bandas, llena la pantalla; si no, acerca 2,5×. */
    private void dobleToque(float px, float py) {
        if (s > 1.01f) { zoomReiniciar(true); return; }
        contenido(caja);
        float cubrir = Math.max(zona.getWidth() / Math.max(1, caja.width()), zona.getHeight() / Math.max(1, caja.height()));
        zoomEn(cubrir > 1.25f && cubrir < 4f ? cubrir : 2.5f, px, py, true);
    }

    private void lanzar(float vx, float vy) {
        limites(s);
        int over = dp(36);
        lanzador.fling(Math.round(x), Math.round(y), Math.round(vx), Math.round(vy),
                Math.round(lim[0]), Math.round(lim[1]), Math.round(lim[2]), Math.round(lim[3]), over, over);
        img.postOnAnimation(pasoLanzar);
    }

    private void detenerLanzamiento() {
        lanzador.forceFinished(true);
        img.removeCallbacks(pasoLanzar);
    }

    private boolean tocarZona(MotionEvent ev) {
        // Un toque durante el fundido de la presentación también la detiene.
        boolean detuvo = presentando && ev.getActionMasked() == MotionEvent.ACTION_DOWN;
        if (detuvo) pararPresentacion();
        boolean abajo = ev.getActionMasked() == MotionEvent.ACTION_DOWN;
        if ((animando && !(abajo && paseDestino >= 0)) || cerrando) {
            // Un gesto que empieza durante una apertura o un fundido se descarta entero: antes, al terminar la
            // animación, sus movimientos seguían con el punto de partida y la velocidad del gesto anterior.
            if (abajo) { modo = -1; multiples = false; ignorarToque = true; }
            return true;
        }
        if (velocidad == null) velocidad = VelocityTracker.obtain();
        if (abajo) velocidad.clear();
        velocidad.addMovement(ev);
        switch (ev.getActionMasked()) {
            case MotionEvent.ACTION_DOWN:
                ignorarToque = detuvo;
                pararPresentacion();
                detenerLanzamiento();
                float base = 0;
                if (s > 1.01f || img.getScaleX() > 1.01f) {
                    // Si venía de una animación de zoom (también la que vuelve a 1×), se sigue desde donde está la
                    // imagen: antes, tocar mientras se alejaba la dejaba a medio camino y desplazada.
                    img.animate().cancel();
                    s = img.getScaleX(); x = img.getTranslationX(); y = img.getTranslationY();
                } else base = atraparPase();
                modo = 0;
                multiples = false;
                tx = txI = ev.getX(); ty = tyI = ev.getY();
                arrX = x; arrY = y;
                toqueT = SystemClock.uptimeMillis();
                dxBase = base;
                if (base != 0) {
                    // El dedo agarra las imágenes donde están: se sigue deslizando sin salto ni toque perdido.
                    ignorarToque = true;
                    removeCallbacks(toqueSimple);
                    colocar(base);
                }
                return true;
            case MotionEvent.ACTION_POINTER_DOWN:
                if (ev.getPointerCount() > 2) return true;  // un tercer dedo no hace saltar el pellizco
                if (ev.getPointerCount() == 2 && modo != -1) {
                    if (modo == 2 || dx != 0) volverPase();
                    if (modo == 3) volverDeCerrar();
                    multiples = true;
                    modo = 4;
                    removeCallbacks(toqueSimple);
                    d0 = distancia(ev);
                    s0 = s;
                    mxU = mx0 = (ev.getX(0) + ev.getX(1)) / 2;
                    myU = my0 = (ev.getY(0) + ev.getY(1)) / 2;
                    x0 = x; y0 = y;
                }
                return true;
            case MotionEvent.ACTION_MOVE: {
                if (modo == 4 && ev.getPointerCount() >= 2) { pellizcar(ev); return true; }
                if (multiples || modo == -1) return true;
                float mdx = ev.getX() - txI, mdy = ev.getY() - tyI;
                if (modo == 0) {
                    if (Math.hypot(mdx, mdy) < dp(8)) return true;
                    if (dxBase != 0) modo = 2;
                    else if (s > 1.01f) modo = 1;
                    // Un pase algo diagonal sigue siendo pase (antes, pasada la diagonal, bajaba para cerrar).
                    else if (Math.abs(mdx) > Math.abs(mdy) * .7f && indice >= 0) modo = 2;
                    else modo = 3;
                    removeCallbacks(toqueSimple);
                    // Arranca desde acá: sin el salto de la distancia mínima.
                    txI = ev.getX(); tyI = ev.getY();
                    mdx = 0; mdy = 0;
                }
                if (modo == 1) {
                    limites(s);
                    x = goma(arrX + mdx, lim[0], lim[1], zona.getWidth());
                    y = goma(arrY + mdy, lim[2], lim[3], zona.getHeight());
                    ponerTransformacion();
                } else if (modo == 2) colocar(dxBase + mdx);
                else if (modo == 3) arrastrarCerrar(mdx, mdy);
                return true;
            }
            case MotionEvent.ACTION_POINTER_UP:
                if (ev.getPointerCount() == 2 && modo == 4) {
                    modo = -1;
                    finPellizco();
                }
                return true;
            case MotionEvent.ACTION_UP: {
                velocidad.computeCurrentVelocity(1000);
                float vx = velocidad.getXVelocity(), vy = velocidad.getYVelocity();
                float ux = ev.getX(), uy = ev.getY();
                int m = modo;
                modo = 0;
                dxBase = 0;
                if (m == 1) { lanzar(vx, vy); return true; }
                if (m == 0 && dx != 0) { volverPase(); return true; }  // se atrapó un pase y se soltó sin mover
                if (m == 2) {
                    float umbral = Math.min(zona.getWidth() * .18f, dp(90));
                    float aFavor = -vx * dir;
                    if (dir != 0 && ((Math.abs(dx) > umbral && aFavor > -dp(300)) || aFavor > dp(450))) completarPase(dir, Math.abs(vx));
                    else volverPase();
                    return true;
                }
                if (m == 3) {
                    float mdy = uy - tyI, h = zona.getHeight();
                    boolean mismo = Math.signum(vy) == Math.signum(mdy);
                    if ((Math.abs(mdy) > h * .14f && (mismo || Math.abs(vy) < dp(300))) || (mismo && Math.abs(vy) > dp(900))) cerrar();
                    else volverDeCerrar();
                    return true;
                }
                if (!multiples && !ignorarToque && Math.hypot(ux - tx, uy - ty) < dp(12) && SystemClock.uptimeMillis() - toqueT < 350) {
                    long ahora = SystemClock.uptimeMillis();
                    if (ahora - ultimoT < 280 && Math.hypot(ux - ultimoX, uy - ultimoY) < dp(40)) {
                        ultimoT = 0;
                        removeCallbacks(toqueSimple);
                        dobleToque(ux, uy);
                    } else {
                        ultimoT = ahora; ultimoX = ux; ultimoY = uy;
                        removeCallbacks(toqueSimple);
                        postDelayed(toqueSimple, 280);
                    }
                }
                return true;
            }
            case MotionEvent.ACTION_CANCEL:
                dxBase = 0;
                if (modo == 2 || (modo == 0 && dx != 0)) volverPase();
                if (modo == 3) volverDeCerrar();
                if (modo == 1) lanzar(0, 0);
                modo = 0;
                return true;
            default:
                return true;
        }
    }

    private void pellizcar(MotionEvent ev) {
        float mx = (ev.getX(0) + ev.getX(1)) / 2, my = (ev.getY(0) + ev.getY(1)) / 2;
        mxU = mx; myU = my;
        float r = s0 * distancia(ev) / Math.max(1, d0);
        // Goma en los dos extremos: se puede pasar un poco y vuelve al soltar.
        float ns = r < 1 ? 1 - (1 - r) * .5f : r > ZOOM_MAX ? ZOOM_MAX + (r - ZOOM_MAX) * .3f : r;
        ns = Math.max(.45f, ns);
        x = mx - (mx0 - x0) * (ns / s0);
        y = my - (my0 - y0) * (ns / s0);
        s = ns;
        if (s >= 1) {
            limites(s);
            x = goma(x, lim[0], lim[1], zona.getWidth());
            y = goma(y, lim[2], lim[3], zona.getHeight());
        }
        aplicar(false);
        if (s < 1) {
            // Achicar por debajo de 1× adelanta el cierre: el fondo se aclara.
            float a = Math.max(0, Math.min(1, (s - .55f) / .45f));
            fondo.setAlpha(Math.round(255 * a));
            cromoAlfa(a);
        }
    }

    private void finPellizco() {
        if (s < .78f) { cerrar(); return; }
        if (s < 1) {
            zoomReiniciar(true);
            animarFondo(1);
            return;
        }
        if (s > ZOOM_MAX) { zoomEn(ZOOM_MAX, mxU, myU, true); return; }
        float ox = x, oy = y;
        limitar();
        if (ox != x || oy != y) aplicar(true);
    }

    private void animarFondo(float hasta) {
        float desde = fondo.getAlpha() / 255f;
        ValueAnimator a = ValueAnimator.ofFloat(desde, hasta);
        a.setDuration(240);
        a.addUpdateListener(v -> { float f = (float) v.getAnimatedValue(); fondo.setAlpha(Math.round(255 * f)); cromoAlfa(f); });
        a.start();
    }

    private static float distancia(MotionEvent ev) { return (float) Math.hypot(ev.getX(0) - ev.getX(1), ev.getY(0) - ev.getY(1)); }

    // Deslizar para cerrar -------------------------------------------------------------------------------

    private void arrastrarCerrar(float mdx, float mdy) {
        float w = zona.getWidth(), h = zona.getHeight();
        float p = Math.min(1, Math.abs(mdy) / (h * .5f));
        float sc = 1 - .3f * p;
        img.setScaleX(sc); img.setScaleY(sc);
        img.setTranslationX((1 - sc) * w / 2 + mdx);
        img.setTranslationY((1 - sc) * h / 2 + mdy);
        float a = 1 - Math.min(1, Math.abs(mdy) / (h * .4f));
        fondo.setAlpha(Math.round(255 * a));
        cromoAlfa(a);
    }

    private void volverDeCerrar() {
        clip.set(0, 0, zona.getWidth(), zona.getHeight());
        clipB.set(clip);
        radio = 0;
        animarA(1, 0, 0, clipB, 0, 1, 1, 280, () -> { });
    }

    // Pase entre imágenes --------------------------------------------------------------------------------

    private void colocar(float d) {
        float ancho = zona.getWidth() + dp(24);
        int nd = d < 0 ? 1 : -1;
        int n = indice + nd;
        boolean hay = n >= 0 && n < items().size();
        float real = hay ? d : goma(d, 0, 0, zona.getWidth() * .5f);
        img.setTranslationX(real);
        if (hay && d != 0) {
            ponerVecina(items().get(n));
            vecina.setVisibility(VISIBLE);
            vecina.setTranslationX(real + nd * ancho);
            dir = nd;
        } else { vecina.setVisibility(INVISIBLE); dir = 0; }
        dx = real;
    }

    private void ponerVecina(JSONObject item) {
        String u = url(item);
        if (u.equals(urlVecina)) return;
        urlVecina = u;
        Bitmap b = e.img.enCache(u, limite());
        if (b != null) { vecina.setImageBitmap(b); return; }
        String mu = e.galeria.miniaturaUrl(item);
        Bitmap m = e.img.enCache(mu, 320);
        vecina.setImageBitmap(m);
        e.img.bitmap(u, limite(), bmp -> { if (u.equals(urlVecina) && bmp != null) vecina.setImageBitmap(bmp); });
        if (m == null) e.img.bitmap(mu, 320, bmp -> {
            if (u.equals(urlVecina) && bmp != null && e.img.enCache(u, limite()) == null) vecina.setImageBitmap(bmp);
        });
    }

    private void volverPase() {
        float ancho = zona.getWidth() + dp(24);
        int d = dir;
        img.animate().translationX(0).setDuration(280).setInterpolator(CURVA).start();
        if (d != 0) vecina.animate().translationX(d * ancho).setDuration(280).setInterpolator(CURVA)
                .withEndAction(() -> { if (!animando && modo != 2) vecina.setVisibility(INVISIBLE); }).start();
        dx = 0;
        dir = 0;
    }

    /** Completa el pase; la duración sigue la velocidad del dedo (un lanzamiento rápido termina rápido). */
    private void completarPase(int d, float velocidadX) {
        int nuevo = indice + d;
        if (nuevo < 0 || nuevo >= items().size() || animando) { volverPase(); return; }
        animando = true;
        paseDestino = nuevo;
        float ancho = zona.getWidth() + dp(24);
        ponerVecina(items().get(nuevo));
        if (dir == 0) vecina.setTranslationX(dx + d * ancho);
        vecina.setVisibility(VISIBLE);
        float resto = ancho - Math.abs(dx);
        long dur = quieto() ? 1 : velocidadX > dp(300)
                ? Math.max(140, Math.min(320, Math.round(resto / velocidadX * 1000 * 1.6f)))
                : Math.round(200 + 140 * (resto / ancho));
        img.animate().translationX(-d * ancho).setDuration(dur).setInterpolator(CURVA).start();
        vecina.animate().translationX(0).setDuration(dur).setInterpolator(CURVA).withEndAction(() -> mostrarVecina(nuevo)).start();
    }

    /** La vecina ya está en su lugar: pasa a ser la imagen actual. */
    private void mostrarVecina(int nuevo) {
        paseDestino = -1;
        indice = nuevo;
        Drawable dv = vecina.getDrawable();
        img.animate().cancel();
        img.setTranslationX(0);
        img.setAlpha(1f);
        if (dv instanceof android.graphics.drawable.BitmapDrawable && ((android.graphics.drawable.BitmapDrawable) dv).getBitmap() != null) {
            img.setImageBitmap(((android.graphics.drawable.BitmapDrawable) dv).getBitmap());
            pintado = nuevo;
        }
        pintar();
        vecina.setVisibility(INVISIBLE);
        vecina.setAlpha(1f);
        urlVecina = null;
        animando = false;
        fondo.setAlpha(255);
        dx = 0;
        dir = 0;
    }

    /**
     * Al apoyar el dedo con un pase o un rebote en curso, los frena donde están y devuelve el corrimiento de la
     * imagen actual (0 si estaba quieta). Si el pase iba a la vecina, esa ya pasa a ser la actual.
     */
    private float atraparPase() {
        float t;
        if (paseDestino >= 0) {
            t = vecina.getTranslationX();
            int n = paseDestino;
            vecina.animate().cancel();
            img.animate().cancel();
            mostrarVecina(n);
        } else {
            t = img.getTranslationX();
            if (Math.abs(t) < 1) return 0;
            img.animate().cancel();
            vecina.animate().cancel();
        }
        return Math.abs(t) < 1 ? 0 : t;
    }

    private void mover(int paso) {
        int nuevo = indice + paso;
        if (nuevo < 0 || animando) return;
        if (nuevo >= items().size() && items().size() < e.galeria.total) {
            // Se pide la próxima tanda una sola vez: si no llegó nada (sin red), no se reintenta sin fin.
            final int antes = items().size();
            e.galeria.cargar(false, () -> { if (items().size() > antes && getVisibility() == VISIBLE) mover(paso); });
            return;
        }
        if (nuevo >= items().size()) return;
        dx = 0;
        dir = 0;
        completarPase(paso, 0);
    }

    // Presentación ---------------------------------------------------------------------------------------

    private void iniciarPresentacion() {
        if (indice < 0) return;
        presentando = true;
        removeCallbacks(avanzar);
        zoomReiniciar(true);
        cromo(false);
        setKeepScreenOn(true);
        e.tostada("Presentación · tocá la imagen para salir.");
        postDelayed(avanzar, PRESENTACION_MS);
    }

    private void pararPresentacion() {
        if (!presentando) return;
        presentando = false;
        removeCallbacks(avanzar);
        setKeepScreenOn(false);
        cromo(true);
    }

    private void avanzarPresentacion() {
        if (!presentando || getVisibility() != VISIBLE) return;
        int nuevo = indice + 1;
        if (nuevo >= total()) { pararPresentacion(); e.tostada("Fin de la presentación."); return; }
        if (nuevo >= items().size()) { e.galeria.cargarMas(); postDelayed(avanzar, 700); return; }
        if (!animando) fundido(nuevo);
        postDelayed(avanzar, PRESENTACION_MS);
    }

    /** Fundido cruzado con un leve acercamiento (la vecina queda debajo y la actual se desvanece). */
    private void fundido(int nuevo) {
        animando = true;
        ponerVecina(items().get(nuevo));
        vecina.animate().cancel();
        vecina.setTranslationX(0);
        vecina.setAlpha(1f);
        vecina.setScaleX(1.03f);
        vecina.setScaleY(1.03f);
        vecina.setVisibility(VISIBLE);
        vecina.animate().scaleX(1).scaleY(1).setDuration(900).setInterpolator(SUAVE).start();
        img.animate().alpha(0).setDuration(quieto() ? 1 : 700).setInterpolator(SUAVE).withEndAction(() -> {
            vecina.animate().cancel();
            vecina.setScaleX(1); vecina.setScaleY(1);
            mostrarVecina(nuevo);
        }).start();
    }

    // Acciones -------------------------------------------------------------------------------------------

    private void alternarFavorito() {
        JSONObject item = item();
        if (item == null) return;
        boolean valor = !item.optBoolean("favorito");
        // Respuesta inmediata con un pulso; si la PC falla, se vuelve atrás.
        EstudioNativo.poner(item, "favorito", valor);
        pintar();
        favorito.animate().cancel();
        favorito.setScaleX(.7f); favorito.setScaleY(.7f);
        favorito.animate().scaleX(1).scaleY(1).setDuration(380).setInterpolator(new android.view.animation.OvershootInterpolator(3f)).start();
        e.galeria.repintarMarcas();
        e.api.post("/api/galeria/favorito", EstudioNativo.obj("ruta", item.optString("ruta"), "valor", valor), (r, b, x) -> {
            if (x == null) return;
            e.error(x);
            EstudioNativo.poner(item, "favorito", !valor);
            if (item == item()) pintar();
            e.galeria.repintarMarcas();
        });
    }

    /** Guardar: si estaba sin guardar pasa a la galería de la PC, y se guarda en el teléfono. */
    private void guardarItem(JSONObject item) {
        e.galeria.conservar(new JSONArray().put(item.optString("ruta")), rutas -> {
            String nueva = rutas.optString(0, item.optString("ruta"));
            if (!nueva.equals(item.optString("ruta"))) {
                EstudioNativo.poner(item, "ruta", nueva);
                int barra = nueva.lastIndexOf('/');
                EstudioNativo.poner(item, "carpeta", barra < 0 ? "" : nueva.substring(0, barra));
                if (item == item()) pintar();
            }
            e.guardarEnTelefono(EstudioNativo.obj("ruta", nueva));
        });
    }

    private void medio(String accion, JSONObject item) {
        e.inicio.mediosNativos(accion, EstudioNativo.obj("ruta", item.optString("ruta")), r -> {
            if (r.has("error")) e.tostada(r.optString("error"));
            else if ("guardar".equals(accion)) e.tostada("Guardada en Imágenes › Kizuna Image Forge.");
            else if ("copiar".equals(accion)) e.tostada("Imagen copiada.");
        });
    }

    private void menuFondo(JSONObject item) {
        String[] destinos = {"inicio", "bloqueo", "ambos"};
        e.capas.menu("Poner como fondo", new String[]{"Pantalla de inicio", "Pantalla de bloqueo", "Ambas"}, null, i -> {
            e.capas.cerrarHojas();
            e.inicio.mediosNativos("fondo", EstudioNativo.obj("ruta", item.optString("ruta"), "destino", destinos[i]), r ->
                    e.tostada(r.has("error") ? r.optString("error") : "Fondo actualizado."));
        });
    }

    private void menuMas(JSONObject item) {
        String[] op = {"🖼 Copiar imagen", "📋 Copiar prompt", "▶ Presentación desde acá", "✂️ Reencuadrar y guardar copia", "👤 Usar como retrato de…",
                "📁 Mover a carpeta…", "🗑 Mover a la papelera"};
        e.capas.menu(item.optString("nombre"), op, new boolean[]{false, false, false, false, false, false, true}, i -> {
            switch (i) {
                case 0: e.capas.cerrarHojas(); medio("copiar", item); break;
                case 1: e.capas.cerrarHojas(); copiarPrompt(item); break;
                case 2: e.capas.cerrarHojas(); iniciarPresentacion(); break;
                case 3: e.capas.cerrarHojas(); reencuadrar(item); break;
                case 4: e.personajes.elegirFichaPara(item); break;
                case 5:
                    e.capas.cerrarHojas();
                    e.capas.pedirTexto("Mover a la carpeta", item.optString("carpeta"), "Mover", e.galeria.carpetas, carpeta ->
                            e.api.post("/api/galeria/mover", EstudioNativo.obj("rutas", new JSONArray().put(item.optString("ruta")), "carpeta", carpeta), (r, b, x) -> {
                                if (x != null) { e.error(x); return; }
                                e.tostada("Imagen movida.");
                                cerrar();
                                e.galeria.cargar(true, null);
                            }));
                    break;
                default:
                    e.capas.cerrarHojas();
                    borrar(item);
            }
        });
    }

    private void copiarPrompt(JSONObject item) {
        e.api.get("/api/galeria/info?ruta=" + EstudioNativo.enc(item.optString("ruta")), (info, b, x) -> {
            if (x != null) { e.error(x); return; }
            copiar("Prompt", info.optString("positivo"));
        });
    }

    private void copiar(String que, String texto) {
        if (texto == null || texto.trim().isEmpty()) { e.tostada("Esta imagen no tiene " + que.toLowerCase(Locale.ROOT) + " guardado."); return; }
        ClipboardManager cm = (ClipboardManager) c.getSystemService(Context.CLIPBOARD_SERVICE);
        if (cm == null) return;
        cm.setPrimaryClip(ClipData.newPlainText(que, texto));
        e.tostada(que + " copiado.");
    }

    /** A la papelera sin preguntar, con «Deshacer» en la tostada. */
    private void borrar(JSONObject item) {
        final int pos = items().indexOf(item);
        e.api.post("/api/galeria/borrar", EstudioNativo.obj("rutas", new JSONArray().put(item.optString("ruta"))), (r, b, x) -> {
            if (x != null) { e.error(x); return; }
            JSONArray en = r.optJSONArray("papelera");
            String enPapelera = en != null && en.length() > 0 ? en.optString(0) : item.optString("ruta");
            boolean fav = item.optBoolean("favorito");
            e.crear.imagenesBorradas(java.util.Collections.singletonList(item.optString("nombre")));
            int i = items().indexOf(item);
            boolean eraActual = i >= 0 && i == indice;
            if (i >= 0) e.galeria.quitar(i);
            if (getVisibility() == VISIBLE && !cerrando && indice >= 0) {
                if (items().isEmpty()) cerrar();
                else if (!eraActual) {
                    // Se pasó a otra imagen mientras se borraba: solo se corrige la posición.
                    if (i >= 0 && i < indice) indice--;
                    if (indice >= items().size()) indice = items().size() - 1;
                    posicion.setText((indice + 1) + " de " + total());
                    pintarFlechas();
                } else {
                    if (indice >= items().size()) indice = items().size() - 1;
                    pintar();
                    if (!quieto()) {
                        img.setAlpha(0f);
                        img.setTranslationY(dp(18));
                        img.animate().alpha(1).translationY(0).setDuration(300).setInterpolator(SUAVE).start();
                    }
                }
            }
            e.capas.tostada("Movida a la papelera.", "DESHACER", () -> deshacerBorrado(item, pos, enPapelera, fav));
        });
    }

    private void deshacerBorrado(JSONObject item, int pos, String enPapelera, boolean fav) {
        e.api.post("/api/galeria/restaurar", EstudioNativo.obj("rutas", new JSONArray().put(enPapelera)), (r, b, x) -> {
            if (x != null) { e.error(x); return; }
            if (fav) e.api.post("/api/galeria/favorito", EstudioNativo.obj("ruta", item.optString("ruta"), "valor", true), (a, bb, xx) -> { });
            int en = e.galeria.reinsertar(pos, item);
            if (getVisibility() == VISIBLE && !cerrando && indice >= 0 && en >= 0) { indice = en; pintar(); }
            e.tostada("Imagen restaurada.");
        });
    }

    private void datos(JSONObject item) {
        e.api.get("/api/galeria/info?ruta=" + EstudioNativo.enc(item.optString("ruta")), (info, b, x) -> {
            if (x != null) { e.error(x); return; }
            ArrayList<View> v = new ArrayList<>();
            v.add(Estilo.h3(c, info.optString("nombre")));
            v.add(e.capas.espacio(6));
            agregarDato(v, "Tamaño", info.optInt("ancho") > 0 ? info.optInt("ancho") + " × " + info.optInt("alto") : "");
            String m = info.optString("modelo");
            agregarDato(v, "Modelo", m.substring(m.lastIndexOf('/') + 1));
            org.json.JSONArray arreglos = info.optJSONArray("correcciones");
            if (arreglos != null) {
                StringBuilder que = new StringBuilder();
                for (int i = 0; i < arreglos.length(); i++) que.append(i == 0 ? "" : ", ").append(arreglos.optString(i));
                agregarDato(v, "Corregida sola", que.toString());
            }
            agregarDato(v, "Semilla", texto(info, "semilla"));
            agregarDato(v, "Pasos", texto(info, "pasos"));
            agregarDato(v, "CFG", texto(info, "cfg"));
            agregarDato(v, "Sampler", info.optString("sampler"));
            agregarDato(v, "Scheduler", info.optString("scheduler"));
            JSONArray lr = info.optJSONArray("loras");
            ArrayList<String> l = new ArrayList<>();
            if (lr != null) for (int i = 0; i < lr.length(); i++) l.add(lr.optString(i));
            agregarDato(v, "LoRA", PantallaCrear.join(", ", l));
            JSONObject cn = info.optJSONObject("controlnet");
            if (cn != null) {
                String cm = cn.optString("modelo");
                agregarDato(v, "ControlNet", cm.substring(cm.lastIndexOf('/') + 1) + " · " + PantallaCrear.numero(cn.opt("fuerza")));
            }
            String fecha = DateFormat.getDateTimeInstance(DateFormat.SHORT, DateFormat.MEDIUM, new Locale("es"))
                    .format(new Date(info.optLong("fecha") * 1000));
            agregarDato(v, "Archivo", String.format(Locale.ROOT, "%.1f MB · ", info.optLong("bytes") / 1048576.0) + fecha);
            for (String[] bl : new String[][]{{"Prompt positivo", info.optString("positivo")}, {"Prompt negativo", info.optString("negativo")}}) {
                if (bl[1].trim().isEmpty()) continue;
                v.add(e.capas.espacio(8));
                v.add(Estilo.bloque(c, bl[0], bl[1]));
            }
            if (!info.optString("positivo").isEmpty()) {
                TextView usar = Estilo.boton(c, "Usar estos ajustes"), copiarB = Estilo.secundario(c, "Copiar prompt");
                usar.setOnClickListener(z -> usarAjustes(item, info));
                copiarB.setOnClickListener(z -> copiar("Prompt", info.optString("positivo")));
                // En dos líneas si no entran: en teléfonos de 360 dp «Copiar prompt» quedaba al borde.
                Capas.Flujo fila = new Capas.Flujo(c, dp(8));
                fila.addView(usar);
                fila.addView(copiarB);
                v.add(e.capas.espacio(14));
                v.add(fila);
            }
            e.capas.hoja(v.toArray(new View[0]));
        });
    }

    private static String texto(JSONObject o, String k) {
        return o.has(k) && !o.isNull(k) ? PantallaCrear.numero(o.opt(k)) : "";
    }

    private void agregarDato(ArrayList<View> v, String t, String valor) {
        if (valor == null || valor.isEmpty()) return;
        v.add(Estilo.dato(c, t, Estilo.texto(c, valor, 14, Estilo.TEXTO, Estilo.MEDIA)));
    }

    private void usarAjustes(JSONObject item, JSONObject info) {
        if (info != null) { e.crear.usarAjustes(info); return; }
        e.api.get("/api/galeria/info?ruta=" + EstudioNativo.enc(item.optString("ruta")), (i, b, x) -> {
            if (x != null) e.error(x); else e.crear.usarAjustes(i);
        });
    }

    // Reencuadre -----------------------------------------------------------------------------------------

    private void reencuadrar(JSONObject item) {
        String[][] proporciones = {{"Original", "0"}, {"1:1", "1"}, {"3:4", "0.75"}, {"4:3", "1.3333333"}, {"9:16", "0.5625"}, {"16:9", "1.7777778"}, {"2:3", "0.6666667"}};
        Recorte recorte = new Recorte();
        Capas.Flujo chips = new Capas.Flujo(c, dp(6));
        SeekBar zoom = new SeekBar(c);
        zoom.setMax(70);
        zoom.setProgress(70);
        zoom.setProgressTintList(android.content.res.ColorStateList.valueOf(Estilo.VIOLETA));
        zoom.setThumbTintList(android.content.res.ColorStateList.valueOf(Estilo.VIOLETA_CLARO));
        TextView guardar = Estilo.boton(c, "Guardar copia"), cancelar = Estilo.secundario(c, "Cancelar");
        Estilo.habilitar(guardar, false);
        Runnable[] pintarChips = new Runnable[1];
        pintarChips[0] = () -> {
            chips.removeAllViews();
            for (String[] p : proporciones) {
                float v = Float.parseFloat(p[1]);
                TextView ch = Estilo.chip(c, p[0], Math.abs(v - recorte.proporcion) < 0.001f);
                ch.setOnClickListener(z -> { recorte.proporcion = v; pintarChips[0].run(); recorte.calcular(true); });
                chips.addView(ch);
            }
        };
        pintarChips[0].run();
        zoom.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            @Override public void onProgressChanged(SeekBar b, int p, boolean u) { recorte.zoom = (30 + p) / 100f; recorte.calcular(false); }
            @Override public void onStartTrackingTouch(SeekBar b) { }
            @Override public void onStopTrackingTouch(SeekBar b) { }
        });
        cancelar.setOnClickListener(z -> e.capas.cerrarHoja());
        guardar.setOnClickListener(z -> {
            if (recorte.original == null) return;
            Estilo.habilitar(guardar, false);
            Bitmap o = recorte.original;
            RectF k = new RectF(recorte.caja);
            new Thread(() -> {
                byte[] png = null;
                try {
                    Bitmap corte = Bitmap.createBitmap(o, Math.round(k.left), Math.round(k.top),
                            Math.max(1, Math.min(o.getWidth() - Math.round(k.left), Math.round(k.width()))),
                            Math.max(1, Math.min(o.getHeight() - Math.round(k.top), Math.round(k.height()))));
                    ByteArrayOutputStream s = new ByteArrayOutputStream();
                    corte.compress(Bitmap.CompressFormat.PNG, 100, s);
                    png = s.toByteArray();
                } catch (Throwable ignorada) { }
                byte[] fin = png;
                e.main.post(() -> {
                    if (fin == null) { e.tostada("No se pudo recortar la imagen."); Estilo.habilitar(guardar, true); return; }
                    e.api.postBytes("/api/galeria/copia?ruta=" + EstudioNativo.enc(item.optString("ruta")), fin, "image/png", (r, b, x) -> {
                        if (x != null) { e.error(x); Estilo.habilitar(guardar, true); return; }
                        e.tostada("Copia guardada en la galería.");
                        e.capas.cerrarHojas();
                        cerrar();
                        e.galeria.cargar(true, null);
                    });
                });
            }).start();
        });
        e.api.imagen("/api/galeria/archivo?ruta=" + EstudioNativo.enc(item.optString("ruta")), (r, bytes, x) -> {
            if (x != null || bytes == null) { e.tostada("No se pudo abrir la imagen original."); return; }
            new Thread(() -> {
                Bitmap b = null;
                try {
                    BitmapFactory.Options o = new BitmapFactory.Options();
                    o.inMutable = false;
                    b = BitmapFactory.decodeByteArray(bytes, 0, bytes.length, o);
                } catch (Throwable ignorada) { }
                Bitmap fin = b;
                e.main.post(() -> {
                    if (fin == null) { e.tostada("No se pudo abrir la imagen original."); return; }
                    recorte.poner(fin);
                    Estilo.habilitar(guardar, true);
                });
            }).start();
        });
        LinearLayout botones = Estilo.fila(c);
        botones.addView(guardar, new LinearLayout.LayoutParams(-2, -2));
        botones.addView(cancelar, Estilo.margen(c, -2, -2, 0, 8));
        TextView zl = Estilo.texto(c, "Zoom", 13.5f, Estilo.SUAVE, Estilo.MEDIA);
        TextView nota = Estilo.nota(c, "Arrastrá el marco. La original no se modifica.");
        recorte.setLayoutParams(new LinearLayout.LayoutParams(-1, -2));
        e.capas.hoja(Estilo.h3(c, "Reencuadrar"), e.capas.espacio(8), chips, e.capas.espacio(10), recorte, e.capas.espacio(10), zl, zoom, nota,
                e.capas.espacio(12), botones);
    }

    /** Imagen con el marco de recorte que se arrastra (coordenadas de la original). */
    private final class Recorte extends View {
        Bitmap original;
        float proporcion = 0, zoom = 1;
        final RectF caja = new RectF();
        private final Paint pintura = new Paint(Paint.FILTER_BITMAP_FLAG), marco = new Paint(Paint.ANTI_ALIAS_FLAG), sombra = new Paint();
        private final RectF destino = new RectF();
        private float ax, ay, cx0, cy0;

        Recorte() {
            super(c);
            marco.setStyle(Paint.Style.STROKE);
            marco.setColor(Color.WHITE);
            marco.setStrokeWidth(dp(2));
            sombra.setColor(Color.argb(140, 0, 0, 0));
            setMinimumHeight(dp(200));
        }

        void poner(Bitmap b) { original = b; requestLayout(); post(() -> calcular(true)); }

        @Override protected void onMeasure(int w, int h) {
            int ancho = MeasureSpec.getSize(w);
            int alto = original == null ? dp(240) : Math.round(ancho * original.getHeight() / (float) original.getWidth());
            alto = Math.min(alto, Math.round(getResources().getDisplayMetrics().heightPixels * .5f));
            setMeasuredDimension(ancho, alto);
        }

        private float escala() {
            if (original == null || getWidth() == 0) return 0;
            return Math.min(getWidth() / (float) original.getWidth(), getHeight() / (float) original.getHeight());
        }

        void calcular(boolean centrar) {
            if (original == null) return;
            float W = original.getWidth(), H = original.getHeight();
            float a = proporcion > 0 ? proporcion : W / H;
            float w = W, h = W / a;
            if (h > H) { h = H; w = H * a; }
            float cx = centrar ? W / 2 : caja.centerX(), cy = centrar ? H / 2 : caja.centerY();
            float cw = Math.round(w * zoom), ch = Math.round(h * zoom);
            caja.set(0, 0, cw, ch);
            mover(cx - cw / 2, cy - ch / 2);
        }

        void mover(float nx, float ny) {
            float w = caja.width(), h = caja.height();
            nx = Math.round(Math.max(0, Math.min(original.getWidth() - w, nx)));
            ny = Math.round(Math.max(0, Math.min(original.getHeight() - h, ny)));
            caja.set(nx, ny, nx + w, ny + h);
            invalidate();
        }

        @Override protected void onDraw(Canvas canvas) {
            if (original == null) return;
            float k = escala();
            float ox = (getWidth() - original.getWidth() * k) / 2, oy = (getHeight() - original.getHeight() * k) / 2;
            destino.set(ox, oy, ox + original.getWidth() * k, oy + original.getHeight() * k);
            canvas.drawBitmap(original, null, destino, pintura);
            float l = ox + caja.left * k, t = oy + caja.top * k, r = ox + caja.right * k, b = oy + caja.bottom * k;
            canvas.drawRect(destino.left, destino.top, destino.right, t, sombra);
            canvas.drawRect(destino.left, b, destino.right, destino.bottom, sombra);
            canvas.drawRect(destino.left, t, l, b, sombra);
            canvas.drawRect(r, t, destino.right, b, sombra);
            canvas.drawRect(l, t, r, b, marco);
        }

        @Override public boolean onTouchEvent(MotionEvent ev) {
            if (original == null) return false;
            switch (ev.getActionMasked()) {
                case MotionEvent.ACTION_DOWN:
                    getParent().requestDisallowInterceptTouchEvent(true);
                    ax = ev.getX(); ay = ev.getY(); cx0 = caja.left; cy0 = caja.top;
                    return true;
                case MotionEvent.ACTION_MOVE: {
                    float k = escala();
                    if (k > 0) mover(cx0 + (ev.getX() - ax) / k, cy0 + (ev.getY() - ay) / k);
                    return true;
                }
                default:
                    return true;
            }
        }
    }
}
