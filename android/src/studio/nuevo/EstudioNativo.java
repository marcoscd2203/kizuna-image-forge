package studio.nuevo;

import android.animation.ObjectAnimator;
import android.animation.ValueAnimator;
import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.graphics.ColorMatrix;
import android.graphics.ColorMatrixColorFilter;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.Shader;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.text.SpannableStringBuilder;
import android.text.Spanned;
import android.text.style.StyleSpan;
import android.view.Gravity;
import android.view.HapticFeedbackConstants;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.animation.OvershootInterpolator;
import android.view.animation.PathInterpolator;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.function.Consumer;

/** Estudio nativo: encabezado, pestañas, barra Generar, capas y estado compartido de todas las pantallas. */
final class EstudioNativo extends FrameLayout {
    static final String[] VISTAS = {"crear", "personajes", "escena", "galeria", "ajustes"};
    private static final String[] ICONOS = {"✨", "👤", "🎬", "🖼", "⚙️"};
    private static final String[] NOMBRES = {"Crear", "Personajes", "Escena", "Galería", "Ajustes"};
    /** Cartel de actualización: una vez por versión mientras la app está abierta (sessionStorage de la web). */
    private static long cartelMostrado = -1;

    final Inicio inicio;
    final ApiNativa api;
    final Imagenes img;
    final Capas capas;
    final Handler main = new Handler(Looper.getMainLooper());
    final SharedPreferences prefs;

    // Datos de la PC -------------------------------------------------------------------------------------
    final ArrayList<JSONObject> modelos = new ArrayList<>();
    final ArrayList<JSONObject> tamanos = new ArrayList<>();
    final ArrayList<JSONObject> fichas = new ArrayList<>();
    final ArrayList<JSONObject> escenaDef = new ArrayList<>();
    final ArrayList<JSONObject> prompts = new ArrayList<>();
    final ArrayList<JSONObject> escenas = new ArrayList<>();
    final ArrayList<String> samplers = new ArrayList<>();
    final ArrayList<String> schedulers = new ArrayList<>();
    final ArrayList<String> loras = new ArrayList<>();
    JSONObject perfiles = new JSONObject();
    JSONObject familias = new JSONObject();
    JSONObject info = new JSONObject();
    JSONObject estado;
    String aleatorio = "🎲 Aleatorio";
    String animacion = "aurora";
    String vista = "";

    // Pantallas ------------------------------------------------------------------------------------------
    final PantallaCrear crear;
    final PantallaPersonajes personajes;
    final PantallaEscena escena;
    final PantallaGaleria galeria;
    final PantallaAjustes ajustes;
    final Visor visor;

    private final FrameLayout paginas;
    private final View[] vistasPagina = new View[5];
    private final TextView[] pestanaIcono = new TextView[5];
    private final LineaArriba lineaPestanas = new LineaArriba();
    private LinearLayout barraPestanas;
    private android.animation.ValueAnimator deslizarPestana;
    private final TextView[] pestanaNombre = new TextView[5];
    private final View punto;
    private final TextView estadoTexto;
    private String estadoActual;
    private final ImageView encendido;
    private final Iconos iconoEncendido;
    private final LinearLayout barraGenerar;
    private final TextView generar, detener;
    private final LinearLayout bandaElegir;
    private final TextView bandaTexto;
    /** Banda visible en todas las pestañas mientras la PC entrena una LoRA (y al terminar). Toque: abre Entrenar. */
    private final LinearLayout bandaEntreno;
    private final TextView entrenoTexto;
    private final View entrenoRelleno;
    private String entrenoNombre = "";
    private boolean entrenoVisto;
    private final TextView tirar;
    private FrameLayout cartel;
    private ObjectAnimator latidoEncendido;
    private final Giro giroEncendido;
    /** Cambio de motor pedido desde el celular ("iniciando"/"apagando") hasta que la PC lo confirma. */
    private String transicion;
    private long transicionHasta;
    private boolean iniciado, iniciando, cerrado, sondeando;
    private boolean motorAntes, motorConocido;
    private long cambios = Long.MIN_VALUE, apkCodigo = -1;
    private int fallos, consulta;
    private int cantidadGenerar = 1;
    private boolean ocupado;

    private final Runnable sondeo = this::consultarEstado;

    EstudioNativo(Inicio inicio, ApiNativa api, String urlBase) {
        super(inicio);
        this.inicio = inicio;
        this.api = api;
        this.prefs = inicio.getSharedPreferences("estudio", 0);
        animacion = prefs.getString("animacion", "aurora");
        img = new Imagenes(api.conexion());
        setBackgroundColor(Estilo.FONDO);

        LinearLayout columna = Estilo.columna(inicio);
        addView(columna, new LayoutParams(-1, -1));

        // Encabezado ---------------------------------------------------------------------------------
        LinearLayout cabecera = Estilo.fila(inicio);
        cabecera.setPadding(dp(8), dp(4), dp(16), dp(4));
        cabecera.setBackgroundColor(Estilo.alfa(Estilo.FONDO, 0.96f));
        Logo logo = new Logo(inicio, Logo.ONDA, 3).foto(38f / 58f);
        logo.setClickable(true);
        logo.setContentDescription("Menú");
        logo.setOnClickListener(v -> { Vibra.clic(v); menuLogo(); });
        cabecera.addView(logo, new LinearLayout.LayoutParams(dp(58), dp(58)));
        LinearLayout titulo = Estilo.columna(inicio);
        TextView marca = Estilo.texto(inicio, "Kizuna Image Forge " + Actualizador.versionActual(inicio), 17, Estilo.TEXTO, Estilo.NEGRITA);
        marca.setLetterSpacing(-0.01f);
        titulo.addView(marca);
        LinearLayout linea = Estilo.fila(inicio);
        punto = new View(inicio);
        punto.setBackground(Estilo.redondo(Estilo.ORO, dp(5)));
        linea.addView(punto, new LinearLayout.LayoutParams(dp(9), dp(9)));
        // Más grande, más claro y con cifras de ancho fijo: el porcentaje no baila al avanzar.
        // Sin tope de renglones ni puntos suspensivos: si no entra en uno, sigue en el de abajo y el encabezado crece.
        estadoTexto = Estilo.texto(inicio, "Conectando…", 14, Estilo.ESTADO, Estilo.MEDIA);
        estadoTexto.addOnLayoutChangeListener((v, a, b, c, d, a0, b0, c0, d0) -> {
            if (c - a != c0 - a0) v.post(this::escribirEstado);   // primer dibujo, giro o pantalla partida
        });
        estadoTexto.setFontFeatureSettings("tnum");
        linea.addView(estadoTexto, Estilo.peso(inicio, 7));
        titulo.addView(linea, Estilo.arriba(inicio, 4));
        LinearLayout.LayoutParams pt = new LinearLayout.LayoutParams(0, -2, 1);
        pt.leftMargin = dp(2);
        cabecera.addView(titulo, pt);
        encendido = new ImageView(inicio);
        iconoEncendido = new Iconos("encendido", Estilo.SUAVE, dp(20), dp(2.2f));
        encendido.setImageDrawable(iconoEncendido);
        encendido.setScaleType(ImageView.ScaleType.CENTER);
        giroEncendido = new Giro(dp(3));
        encendido.setForeground(giroEncendido);
        encendido.setContentDescription("Encender o apagar el motor en la PC");
        encendido.setOnClickListener(v -> { efectoToque(); botonEncendido(); });
        Estilo.presionable(encendido, 0.86f);
        LinearLayout.LayoutParams pe = new LinearLayout.LayoutParams(dp(44), dp(44));
        pe.leftMargin = dp(10);
        cabecera.addView(encendido, pe);
        pintarEncendido("");
        columna.addView(cabecera, new LinearLayout.LayoutParams(-1, -2));

        bandaElegir = Estilo.fila(inicio);
        bandaElegir.setPadding(dp(14), dp(8), dp(14), dp(8));
        bandaElegir.setBackgroundColor(Color.rgb(0x2b, 0x21, 0x47));
        bandaTexto = Estilo.texto(inicio, "Elegí una imagen", 14, Estilo.TEXTO, Estilo.NORMAL);
        bandaElegir.addView(bandaTexto, Estilo.peso(inicio, 0));
        TextView cancelarElegir = Estilo.chico(inicio, "Cancelar");
        cancelarElegir.setOnClickListener(v -> cancelarEleccion());
        bandaElegir.addView(cancelarElegir);
        bandaElegir.setVisibility(GONE);
        columna.addView(bandaElegir, new LinearLayout.LayoutParams(-1, -2));

        bandaEntreno = Estilo.columna(inicio);
        bandaEntreno.setPadding(dp(14), dp(8), dp(14), dp(9));
        bandaEntreno.setBackground(Estilo.tocable(new android.graphics.drawable.ColorDrawable(Color.rgb(0x33, 0x2a, 0x14)), 0));
        bandaEntreno.setClickable(true);
        entrenoTexto = Estilo.unaLinea(Estilo.texto(inicio, "", 14, Estilo.ORO, Estilo.MEDIA));
        entrenoTexto.setFontFeatureSettings("tnum");
        bandaEntreno.addView(entrenoTexto);
        LinearLayout pista = Estilo.fila(inicio);
        pista.setBackground(Estilo.redondo(Estilo.SUPERFICIE2, dp(999)));
        entrenoRelleno = new View(inicio);
        entrenoRelleno.setBackground(Estilo.grad(inicio, dp(999)));
        pista.addView(entrenoRelleno, new LinearLayout.LayoutParams(0, dp(5), 0));
        pista.addView(new View(inicio), new LinearLayout.LayoutParams(0, dp(5), 1));
        bandaEntreno.addView(pista, Estilo.arriba(inicio, 6));
        bandaEntreno.setOnClickListener(v -> {
            if (!entrenando()) {
                entrenoVisto = true;
                bandaEntreno.setVisibility(GONE);
                JSONObject fin = estado == null ? null : estado.optJSONObject("entreno_terminado");
                if (fin != null) inicio.getSharedPreferences("seguimiento", Context.MODE_PRIVATE).edit()
                        .putString("entreno_visto", fin.optString("id")).apply();
            }
            new PantallaEntrenar(this).abrir();
        });
        bandaEntreno.setVisibility(GONE);
        columna.addView(bandaEntreno, new LinearLayout.LayoutParams(-1, -2));

        FrameLayout centro = new FrameLayout(inicio);
        columna.addView(centro, new LinearLayout.LayoutParams(-1, 0, 1));
        paginas = new FrameLayout(inicio);
        centro.addView(paginas, new LayoutParams(-1, -1));

        // Barra flotante «✦ Generar» -------------------------------------------------------------------
        barraGenerar = Estilo.fila(inicio);
        barraGenerar.setPadding(dp(16), dp(18), dp(16), dp(10));
        barraGenerar.setClipToPadding(false);
        barraGenerar.setClipChildren(false);
        GradientDrawable desvanecido = new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,
                new int[]{Estilo.alfa(Estilo.FONDO, 0f), Estilo.FONDO, Estilo.FONDO});
        barraGenerar.setBackground(desvanecido);
        generar = Estilo.boton(inicio, "✦ Generar");
        generar.setTextSize(16.5f);
        generar.setTypeface(Estilo.NEGRITA);
        generar.setMinHeight(dp(56));
        generar.setBackground(Estilo.tocable(Estilo.grad(inicio, dp(16)), dp(16)));
        Estilo.sombra(generar, Estilo.VIOLETA, dp(10), dp(16));
        // Como Estilo.presionable, pero un toque con el botón apagado explica por qué no genera.
        generar.setOnTouchListener((vista, ev) -> {
            int a = ev.getActionMasked();
            if (!vista.isEnabled()) {
                if (a == MotionEvent.ACTION_UP) explicarGenerarBloqueado();
                return true;
            }
            if (a == MotionEvent.ACTION_DOWN) vista.animate().scaleX(.98f).scaleY(.98f).setDuration(90).start();
            else if (a == MotionEvent.ACTION_UP || a == MotionEvent.ACTION_CANCEL) vista.animate().scaleX(1).scaleY(1).setDuration(140).start();
            return false;
        });
        generar.setOnClickListener(v -> {
            Vibra.fuerte(v);
            if (!"crear".equals(vista)) mostrarVista("crear");
            generarDesdeBarra();
        });
        barraGenerar.addView(generar, new LinearLayout.LayoutParams(0, dp(56), 1));
        detener = Estilo.texto(inicio, "■", 16, Estilo.ERROR, Estilo.NORMAL);
        detener.setGravity(Gravity.CENTER);
        detener.setClickable(true);
        detener.setContentDescription("Detener");
        detener.setBackground(Estilo.tocable(Estilo.borde(Estilo.SUPERFICIE2, Estilo.ERROR, dp(1), dp(16)), dp(16)));
        detener.setOnClickListener(v -> api.post("/api/detener", new JSONObject(), (r, b, e) -> {
            if (e != null) error(e); else tostada("Cancelando…");
        }));
        LinearLayout.LayoutParams pd = new LinearLayout.LayoutParams(dp(56), dp(56));
        pd.leftMargin = dp(10);
        barraGenerar.addView(detener, pd);
        detener.setVisibility(GONE);
        centro.addView(barraGenerar, new LayoutParams(-1, -2, Gravity.BOTTOM));

        // Pestañas -------------------------------------------------------------------------------------
        LinearLayout pestanas = Estilo.fila(inicio);
        barraPestanas = pestanas;
        pestanas.setBackground(lineaPestanas);
        for (int i = 0; i < VISTAS.length; i++) {
            final String destino = VISTAS[i];
            LinearLayout b = Estilo.columna(inicio);
            b.setGravity(Gravity.CENTER);
            b.setClickable(true);
            b.setBackground(Estilo.tocable(new GradientDrawable(), 0));
            b.setOnClickListener(v -> {
                if (destino.equals(vista)) { volverArriba(); return; }
                Vibra.clic(v);
                mostrarVista(destino);
            });
            pestanaIcono[i] = Estilo.texto(inicio, ICONOS[i], 19, Estilo.TEXTO, Estilo.NORMAL);
            pestanaIcono[i].setGravity(Gravity.CENTER);
            b.addView(pestanaIcono[i]);
            pestanaNombre[i] = Estilo.texto(inicio, NOMBRES[i], 11, Estilo.SUAVE, Estilo.NORMAL);
            pestanaNombre[i].setGravity(Gravity.CENTER);
            b.addView(pestanaNombre[i], Estilo.arriba(inicio, 3));
            pestanas.addView(b, new LinearLayout.LayoutParams(0, -1, 1));
        }
        columna.addView(pestanas, new LinearLayout.LayoutParams(-1, dp(64)));

        // Tirar para recargar ----------------------------------------------------------------------------
        tirar = Estilo.texto(inicio, "⟳", 22, Estilo.VIOLETA_CLARO, Estilo.NORMAL);
        tirar.setGravity(Gravity.CENTER);
        tirar.setBackground(Estilo.borde(Color.rgb(0x1c, 0x1a, 0x2e), Estilo.VIOLETA, dp(1), dp(21)));
        tirar.setElevation(dp(6));
        tirar.setAlpha(0f);
        LayoutParams ptir = new LayoutParams(dp(42), dp(42), Gravity.TOP | Gravity.CENTER_HORIZONTAL);
        addView(tirar, ptir);
        tirar.setTranslationY(-dp(52));

        // Capas: visor, hojas y tostadas ---------------------------------------------------------------
        capas = new Capas(inicio);
        visor = new Visor(this);
        visor.setVisibility(GONE);
        addView(visor, new LayoutParams(-1, -1));
        addView(capas, new LayoutParams(-1, -1));

        crear = new PantallaCrear(this);
        personajes = new PantallaPersonajes(this);
        escena = new PantallaEscena(this);
        galeria = new PantallaGaleria(this);
        ajustes = new PantallaAjustes(this);
        vistasPagina[0] = crear.vista();
        vistasPagina[1] = personajes.vista();
        vistasPagina[2] = escena.vista();
        vistasPagina[3] = galeria.vista();
        vistasPagina[4] = ajustes.vista();
        for (View v : vistasPagina) { v.setVisibility(GONE); paginas.addView(v, new LayoutParams(-1, -1)); }
        aplicarAnimacion(animacion);

        String destino = android.net.Uri.parse(urlBase).getFragment();
        boolean irEntrenar = "entrenar".equals(destino);
        mostrarVista(destino == null || destino.isEmpty() || irEntrenar ? "crear" : destino);
        iniciar();
        if (PantallaEntrenar.compartida != null || irEntrenar) main.postDelayed(this::abrirEntrenar, 900);
        else main.postDelayed(() -> { if (!capas.hojaAbierta()) Novedades.alAbrir(getContext(), prefs, capas); }, 1200);
    }

    /** Abre la hoja de Entrenar (si llegó una imagen compartida, la identifica al abrir). */
    void abrirEntrenar() {
        if (cerrado || abriendoEntrenar) return;   // el aviso y la vuelta a la app la pedían a la vez: dos hojas
        abriendoEntrenar = true;
        if (capas.hojaAbierta()) capas.cerrarHoja();
        main.postDelayed(() -> {
            abriendoEntrenar = false;
            if (!cerrado) new PantallaEntrenar(this).abrir();
        }, 260);
    }

    private boolean abriendoEntrenar;
    boolean abriendoEntrenar() { return abriendoEntrenar; }

    int dp(float v) { return Estilo.dp(getContext(), v); }

    private void cancelarEleccion() { galeria.terminarEleccion(); }

    private void generarDesdeBarra() { crear.generar(null, -1); }

    // Navegación ---------------------------------------------------------------------------------------

    void mostrarVista(String nombre) {
        int nuevo = indiceVista(nombre);
        if (nuevo < 0) { nombre = "crear"; nuevo = 0; }
        int antes = indiceVista(vista);
        if (!nombre.equals(vista)) Registro.anotar("pantalla", nombre);
        vista = nombre;
        for (int i = 0; i < vistasPagina.length; i++) {
            boolean activa = i == nuevo;
            vistasPagina[i].setVisibility(activa ? VISIBLE : GONE);
            pestanaNombre[i].setTextColor(activa ? Estilo.TEXTO : Estilo.SUAVE);
            gris(pestanaIcono[i], !activa);
        }
        View v = vistasPagina[nuevo];
        if (antes >= 0 && antes != nuevo && !"ninguna".equals(animacion)) {
            v.animate().cancel();
            v.setAlpha(0f);
            v.setTranslationX(Math.signum(nuevo - antes) * dp(24));
            v.setTranslationY(dp(6));
            v.animate().alpha(1).translationX(0).translationY(0).setDuration("minimal".equals(animacion) ? 220 : 280)
                    .setInterpolator(new PathInterpolator(.2f, .85f, .25f, 1f)).start();
            TextView ic = pestanaIcono[nuevo];
            ic.animate().cancel();
            ic.setScaleX(.82f); ic.setScaleY(.82f);
            ic.setTranslationY(dp(2));
            ic.animate().scaleX(1).scaleY(1).translationY(0).setDuration(320)
                    .setInterpolator(new android.view.animation.OvershootInterpolator(2.2f)).start();
        } else { v.setAlpha(1f); v.setTranslationX(0); v.setTranslationY(0); }
        moverIndicador(nuevo, antes >= 0 && antes != nuevo && !"ninguna".equals(animacion));
        boolean conGenerar = nuevo <= 2;
        mostrarBarraGenerar(conGenerar, antes >= 0 && !"ninguna".equals(animacion));
        capas.margenTostada(dp(conGenerar ? 64 + 76 + 14 : 64 + 14));
        if (nuevo == 3) galeria.mostrada();
        if (nuevo == 4) ajustes.mostrada();
        if (nuevo == 1) personajes.mostrada();
    }

    /** Muestra u oculta la barra Generar deslizándola desde abajo. */
    private void mostrarBarraGenerar(boolean si, boolean animar) {
        boolean visible = barraGenerar.getVisibility() == VISIBLE && barraGenerar.getTag() == null;
        if (si == visible) return;
        barraGenerar.animate().cancel();
        if (!animar) {
            barraGenerar.setTag(null);
            barraGenerar.setAlpha(1f); barraGenerar.setTranslationY(0);
            barraGenerar.setVisibility(si ? VISIBLE : GONE);
            return;
        }
        if (si) {
            barraGenerar.setTag(null);
            if (barraGenerar.getVisibility() != VISIBLE) { barraGenerar.setAlpha(0f); barraGenerar.setTranslationY(dp(40)); }
            barraGenerar.setVisibility(VISIBLE);
            barraGenerar.animate().alpha(1).translationY(0).setDuration(260)
                    .setInterpolator(new PathInterpolator(.2f, .85f, .25f, 1f)).start();
        } else {
            barraGenerar.setTag("saliendo");
            barraGenerar.animate().alpha(0).translationY(dp(40)).setDuration(180).withEndAction(() -> {
                barraGenerar.setTag(null);
                barraGenerar.setVisibility(GONE);
                barraGenerar.setAlpha(1f); barraGenerar.setTranslationY(0);
            }).start();
        }
    }

    /** Desliza la pastilla de la barra de pestañas hasta la pestaña elegida. */
    private void moverIndicador(int destino, boolean animar) {
        if (deslizarPestana != null) deslizarPestana.cancel();
        if (!animar || barraPestanas == null) { lineaPestanas.pos = destino; if (barraPestanas != null) barraPestanas.invalidate(); return; }
        deslizarPestana = android.animation.ValueAnimator.ofFloat(lineaPestanas.pos, destino);
        deslizarPestana.setDuration(320);
        deslizarPestana.setInterpolator(new PathInterpolator(.2f, .85f, .25f, 1f));
        deslizarPestana.addUpdateListener(a -> { lineaPestanas.pos = (float) a.getAnimatedValue(); barraPestanas.invalidate(); });
        deslizarPestana.start();
    }

    /** Tocar otra vez la pestaña activa: subir suavemente al principio. */
    private void volverArriba() {
        View d = desplazable();
        if (d instanceof ScrollView) ((ScrollView) d).smoothScrollTo(0, 0);
        else if (d instanceof android.widget.AbsListView) ((android.widget.AbsListView) d).smoothScrollToPosition(0);
        else if (d != null) d.scrollTo(0, 0);
    }

    private static int indiceVista(String nombre) {
        for (int i = 0; i < VISTAS.length; i++) if (VISTAS[i].equals(nombre)) return i;
        return -1;
    }

    private void gris(TextView t, boolean si) {
        if (si) {
            ColorMatrix m = new ColorMatrix();
            m.setSaturation(0.4f);
            Paint p = new Paint();
            p.setColorFilter(new ColorMatrixColorFilter(m));
            t.setLayerType(LAYER_TYPE_HARDWARE, p);
        } else t.setLayerType(LAYER_TYPE_NONE, null);
    }

    /** Vista desplazable de la pestaña actual (para tirar a recargar y volver arriba). */
    private View desplazable() {
        int i = indiceVista(vista);
        return i < 0 ? null : vistasPagina[i];
    }

    /** Página desplazable estándar con el relleno de main (12 dp) y lugar para la barra Generar. */
    ScrollView pagina(View contenido, boolean conGenerar) {
        ScrollView s = new ScrollView(getContext());
        s.setFillViewport(true);
        s.setClipToPadding(false);
        s.setVerticalScrollBarEnabled(false);
        s.setPadding(dp(12), dp(12), dp(12), dp(conGenerar ? 12 + 76 + 8 : 12));
        s.addView(contenido, new ScrollView.LayoutParams(-1, -2));
        return s;
    }

    /** Fila con el título grande de la pestaña y un control opcional a la derecha (.titulo-pagina). */
    LinearLayout tituloPagina(String titulo, View derecha) {
        LinearLayout f = Estilo.fila(getContext());
        f.setPadding(0, dp(4), 0, dp(12));
        f.addView(Estilo.tituloPagina(getContext(), titulo), Estilo.peso(getContext(), 0));
        if (derecha != null) f.addView(derecha);
        return f;
    }

    void bandaElegir(String texto) {
        if (texto == null) { bandaElegir.setVisibility(GONE); return; }
        bandaTexto.setText(texto);
        bandaElegir.setVisibility(VISIBLE);
    }

    // Avisos -------------------------------------------------------------------------------------------

    void tostada(String texto) { capas.tostada(texto); }

    /** Guarda en Imágenes › Kizuna Image Forge del teléfono. Si alguna ya estaba guardada, pregunta antes:
     *  Reemplazar, Hacer una copia o Cancelar. */
    void guardarEnTelefono(JSONObject datos) {
        inicio.mediosNativos("guardar", datos, r -> {
            if (r.has("error")) { tostada(r.optString("error")); return; }
            int repetidas = r.optInt("repetidas"), total = Math.max(1, r.optInt("total", 1));
            if (!r.has("guardadas")) {
                String titulo = total == 1 ? "Ya guardaste esta imagen en el teléfono"
                        : repetidas == total ? "Ya guardaste estas " + total + " imágenes en el teléfono"
                        : "Ya guardaste " + repetidas + " de estas " + total + " imágenes en el teléfono";
                capas.menu(titulo, new String[]{"Reemplazar", "Hacer una copia", "Cancelar"}, null, i -> {
                    capas.cerrarHoja();
                    if (i == 2) return;
                    poner(datos, "si_existe", i == 0 ? "reemplazar" : "copia");
                    guardarEnTelefono(datos);
                });
                return;
            }
            int guardadas = r.optInt("guardadas");
            String donde = " en Imágenes › Kizuna Image Forge.";
            String modo = r.optString("si_existe");
            if (guardadas == 1 && repetidas == 1) tostada(("reemplazar".equals(modo) ? "Reemplazada" : "Copia guardada") + donde);
            else if (guardadas == 1) tostada("Guardada" + donde);
            else if (repetidas > 0) tostada(guardadas + " guardadas" + donde + " " + repetidas
                    + ("reemplazar".equals(modo) ? (repetidas == 1 ? " reemplazada." : " reemplazadas.") : (repetidas == 1 ? " como copia." : " como copias.")));
            else tostada(guardadas + " guardadas" + donde);
        });
    }

    void error(Exception e) {
        String m = e == null ? null : e.getMessage();
        if (e instanceof org.json.JSONException) m = "La PC respondió algo inesperado.";
        if (e instanceof Conexion.SinRed && Conexion.cambiando()) return;   // lo cuenta el estado de arriba
        Registro.anotar("error a la vista", (m == null ? "" : m) + (e == null ? "" : " [" + e.getClass().getSimpleName() + "]"));
        capas.tostada(m == null || m.isEmpty() ? "No se pudo completar." : m, 4000);
        if (e instanceof Conexion.RespuestaError && ((Conexion.RespuestaError) e).estado == 401) sesionVencida();
    }

    private long ultimoReintento;
    private void sesionVencida() {
        if (System.currentTimeMillis() - ultimoReintento < 15000) return;
        ultimoReintento = System.currentTimeMillis();
        inicio.accionNativa("reintentar", new JSONObject());
    }

    // Carga inicial ------------------------------------------------------------------------------------

    private void iniciar() {
        if (iniciando || cerrado) return;
        iniciando = true;
        Espera espera = new Espera(2, () -> {
            if (cerrado) return;
            if (perfiles.length() == 0 || escenaDef.isEmpty() && tamanos.isEmpty()) { iniciando = false; consultarEstado(); return; }
            crear.datosBase();
            escena.pintar();
            api.get("/api/crear/sesion", (remota, b, e) -> {
                JSONObject sesion = e == null && remota != null && remota.optLong("version") > 0 ? remota : null;
                if (sesion != null) { crear.versionSesion = sesion.optLong("version"); prefs.edit().putString("sesion", sesion.toString()).apply(); }
                else sesion = sesionLocal();
                JSONObject s = sesion;
                Espera todo = new Espera(4, () -> {
                    iniciado = true;
                    iniciando = false;
                    consultarEstado();
                    main.postDelayed(() -> { if (!mostrarCartelActualizacion(null)) pedirPermisoInstalar(); }, 1200);
                });
                cargarModelos(s, todo::listo);
                cargarPersonajes(todo::listo);
                cargarMovil(todo::listo);
                cargarInfo(todo::listo);
            });
        });
        api.get("/api/perfiles", (r, b, e) -> {
            if (e != null) { estadoActual = e.getMessage(); escribirEstado(); espera.listo(); return; }
            perfiles = r.optJSONObject("perfiles") == null ? new JSONObject() : r.optJSONObject("perfiles");
            llenar(samplers, r.optJSONArray("samplers"));
            llenar(schedulers, r.optJSONArray("schedulers"));
            tamanos.clear();
            JSONArray t = r.optJSONArray("tamanos");
            if (t != null) for (int i = 0; i < t.length(); i++) if (t.optJSONObject(i) != null) tamanos.add(t.optJSONObject(i));
            espera.listo();
        });
        cargarEscena(espera::listo);
    }

    /** Lee las categorías de Escena (con las opciones agregadas, editadas o eliminadas por el usuario). */
    void cargarEscena(Runnable despues) {
        api.get("/api/escena", (r, b, e) -> {
            if (e == null) {
                escenaDef.clear();
                JSONArray o = r.optJSONArray("opciones");
                if (o != null) for (int i = 0; i < o.length(); i++) if (o.optJSONObject(i) != null) escenaDef.add(o.optJSONObject(i));
                aleatorio = r.optString("aleatorio", "🎲 Aleatorio");
            }
            if (despues != null) despues.run();
        });
    }

    JSONObject sesionLocal() {
        try { return new JSONObject(prefs.getString("sesion", "{}")); } catch (Exception e) { return new JSONObject(); }
    }

    static void llenar(List<String> destino, JSONArray datos) {
        destino.clear();
        if (datos != null) for (int i = 0; i < datos.length(); i++) destino.add(datos.optString(i));
    }

    void cargarModelos(JSONObject sesion, Runnable fin) {
        Espera e = new Espera(2, () -> {   // modelos y LoRA
            crear.modelosCargados(sesion);
            ajustes.modelosCargados();
            if (fin != null) fin.run();
        });
        api.get("/api/modelos", (r, b, x) -> {
            modelos.clear();
            JSONArray m = x == null ? r.optJSONArray("modelos") : null;
            if (m != null) for (int i = 0; i < m.length(); i++) if (m.optJSONObject(i) != null) modelos.add(m.optJSONObject(i));
            e.listo();
        });
        api.get("/api/loras", (r, b, x) -> {
            if (x == null) {
                llenar(loras, r.optJSONArray("loras"));
                familias = r.optJSONObject("familias") == null ? new JSONObject() : r.optJSONObject("familias");
            }
            e.listo();
        });
    }

    void cargarPersonajes(Runnable fin) {
        if (fichas.isEmpty()) {
            try {
                JSONArray guardadas = new JSONArray(prefs.getString("fichas", "[]"));
                if (guardadas.length() > 0) mostrarFichas(guardadas);
            } catch (Exception ignorada) { }
        }
        api.get("/api/personajes", (r, b, e) -> {
            if (e == null && r.optJSONArray("personajes") != null) {
                prefs.edit().putString("fichas", r.optJSONArray("personajes").toString()).apply();
                mostrarFichas(r.optJSONArray("personajes"));
            } else if (e != null && iniciado) error(e);
            if (fin != null) fin.run();
        });
    }

    private void mostrarFichas(JSONArray lista) {
        fichas.clear();
        for (int i = 0; i < lista.length(); i++) if (lista.optJSONObject(i) != null) fichas.add(lista.optJSONObject(i));
        final java.text.Collator orden = java.text.Collator.getInstance(new java.util.Locale("es"));
        Collections.sort(fichas, (a, b) -> orden.compare(a.optString("nombre"), b.optString("nombre")));
        crear.fichasCargadas();
        personajes.pintar();
    }

    JSONObject ficha(String id) {
        for (JSONObject f : fichas) if (f.optString("id").equals(id)) return f;
        return null;
    }

    void cargarMovil(Runnable fin) {
        api.get("/api/movil", (r, b, e) -> {
            if (e == null) {
                prompts.clear();
                escenas.clear();
                JSONArray p = r.optJSONArray("prompts"), s = r.optJSONArray("escenas");
                if (p != null) for (int i = 0; i < p.length(); i++) if (p.optJSONObject(i) != null) prompts.add(p.optJSONObject(i));
                if (s != null) for (int i = 0; i < s.length(); i++) if (s.optJSONObject(i) != null) escenas.add(s.optJSONObject(i));
                escena.pintarGuardadas();
            }
            if (fin != null) fin.run();
        });
    }

    void cargarInfo(Runnable fin) {
        api.get("/api/info", (r, b, e) -> {
            if (e == null) {
                info = r;
                String remota = r.optString("remota", "");
                if (!remota.isEmpty()) {
                    JSONObject c = inicio.accionNativa("conexion", new JSONObject());
                    if (!remota.equals(c.optString("remota"))) {
                        JSONObject d = new JSONObject();
                        try { d.put("remota", remota); } catch (Exception ignorada) { }
                        inicio.accionNativa("guardar_remota", d);
                    }
                }
                ajustes.infoCargada();
                pintarEstado(estado, null);
            }
            if (fin != null) fin.run();
        });
    }

    void recargarTodo() {
        Espera e = new Espera(4, () -> {
            if (galeria.cargada()) galeria.cargar(true, null);
            tostada("Datos actualizados.");
        });
        cargarModelos(sesionLocal(), e::listo);
        cargarPersonajes(e::listo);
        cargarMovil(e::listo);
        cargarInfo(e::listo);
    }

    String retratoUrl(JSONObject f, boolean chico) {
        return "/api/retrato?id=" + enc(f.optString("id")) + (chico ? "&t=chico" : "") + "&f=webp&v=" + f.optInt("retrato_v");
    }

    static String enc(String s) {
        try { return java.net.URLEncoder.encode(s == null ? "" : s, "UTF-8").replace("+", "%20"); }
        catch (Exception e) { return ""; }
    }

    // Estado de la PC ------------------------------------------------------------------------------------

    void consultarEstado() {
        main.removeCallbacks(sondeo);
        if (cerrado || sondeando || oculto) return;
        sondeando = true;
        int esta = ++consulta;
        api.get("/api/estado", (r, b, e) -> {
            if (esta != consulta) return;   // salió por la red anterior: ya hay otra en camino
            sondeando = false;
            if (cerrado) return;
            if (e != null) {
                fallos++;
                if (fallos >= 2 && e instanceof Conexion.SinRed) inicio.buscarRuta();
                estado = null;
                pintarEstado(null, e.getMessage());
                if (e instanceof Conexion.RespuestaError && ((Conexion.RespuestaError) e).estado == 401) sesionVencida();
            } else {
                fallos = 0;
                estado = r;
                if (!iniciado && !iniciando) iniciar();
                pintarEstado(r, null);
                JSONObject t = r.optJSONObject("trabajo");
                if (t != null) crear.mostrarTrabajo(t);
                String ft = t == null ? "" : t.optString("estado");
                Actualizador.estadoPC(getContext(), "en_cola".equals(ft) || "generando".equals(ft) || "cancelando".equals(ft));
                long c = r.optLong("cambios", Long.MIN_VALUE);
                if (cambios != Long.MIN_VALUE && c != cambios) {
                    cargarPersonajes(crear::sincronizarSesion);
                    cargarMovil(null);
                    if (galeria.cargada()) {
                        if ("galeria".equals(vista) && !galeria.seleccionando()) galeria.cargar(true, null);
                        else galeria.sucia();
                    }
                }
                if (cambios == Long.MIN_VALUE && r.optBoolean("motor") && modelos.isEmpty() && iniciado) cargarModelos(sesionLocal(), null);
                cambios = c;
                long apk = r.optLong("apk_codigo", -1);
                if (apk > 0 && apk != apkCodigo) {
                    long antes = apkCodigo;
                    apkCodigo = apk;
                    if (antes > 0) avisarActualizacion();
                }
            }
            long espera = ocupado || transicion != null ? 1500 : 5000;
            if (!oculto) main.postDelayed(sondeo, Math.min(espera * Math.max(1, fallos), 30000));
        });
    }

    /** La app no se ve: nada consulta a la PC por su cuenta (de los avisos se ocupa Seguimiento, mucho más espaciado). */
    private boolean oculto;
    private final java.util.LinkedHashSet<Runnable> alVolver = new java.util.LinkedHashSet<>();

    /** Para lo que se repite solo: con la app oculta queda en espera y corre una vez al volver. */
    void luego(Runnable tarea, long ms) {
        sinLuego(tarea);
        main.postDelayed(new Turno(tarea), tarea, ms);
    }

    void sinLuego(Runnable tarea) {
        if (tarea == null) return;   // con null, Android borraría todo lo pendiente de la app
        main.removeCallbacksAndMessages(tarea);
        alVolver.remove(tarea);
    }

    private final class Turno implements Runnable {
        final Runnable tarea;
        Turno(Runnable tarea) { this.tarea = tarea; }
        @Override public void run() { if (oculto) alVolver.add(tarea); else tarea.run(); }
    }

    private void pintarEstado(JSONObject e, String error) {
        int color;
        String texto;
        boolean abierto = false;   // programa de PC abierto con el motor apagado: en azul
        String trans = transicionActual(e);
        if (trans != null && e != null) { color = Estilo.ORO; texto = "apagando".equals(trans) ? "Apagando el motor…" : "Motor iniciando…"; }
        else if (e == null && Conexion.cambiando()) { color = Estilo.ORO; texto = "Cambiando de red…"; }
        else if (e == null) { color = Estilo.ERROR; texto = error == null ? "Sin conexión con la PC" : error; }
        else if (e.optBoolean("motor")) {
            color = Estilo.OK;
            JSONObject t = e.optJSONObject("trabajo");
            String f = t == null ? "" : t.optString("estado");
            texto = "en_cola".equals(f) ? "En cola en la PC…" : "generando".equals(f) ? "Generando…" : "cancelando".equals(f) ? "Cancelando…" : "PC lista";
        } else {
            String modo = e.optString("modo_motor");
            abierto = programaSinMotor(e);
            color = abierto ? Estilo.AZUL : Estilo.ORO;
            texto = "iniciando".equals(modo) ? "Motor iniciando…" : "fallo".equals(modo) ? "El motor falló al iniciar"
                    : e.optBoolean("solo_puente") ? "Programa de PC cerrado" : "Programa abierto · motor apagado";
        }
        String entreno = textoEntrenamiento(e);
        pintarEntreno(e);
        // El puente manda "trabajo" siempre (también en reposo): solo un lote activo tapa el aviso de entrenamiento.
        JSONObject lote = entreno == null ? null : e.optJSONObject("trabajo");
        String fase = lote == null ? "" : lote.optString("estado");
        boolean loteActivo = "en_cola".equals(fase) || "generando".equals(fase) || "cancelando".equals(fase);
        boolean aviso = entreno != null && trans == null && !loteActivo;
        if (aviso) { color = Estilo.ORO; texto = entreno; }
        ((GradientDrawable) punto.getBackground()).setColor(color);
        // Avisos (entrenando, motor apagado, error) en su color; el estado normal en gris claro.
        int tinta = color == Estilo.OK ? Estilo.ESTADO : color;
        if (estadoTexto.getCurrentTextColor() != tinta) estadoTexto.setTextColor(tinta);
        estadoActual = texto;
        escribirEstado();
        boolean motor = e != null && e.optBoolean("motor");
        if (!ocupado) Estilo.habilitarGenerar(generar, motor && entreno == null);
        if (motorConocido && !motorAntes && motor) cargarModelos(sesionLocal(), null);
        if (e != null) { motorAntes = motor; motorConocido = true; }
        pintarEncendido(trans != null ? trans : e == null ? "" : motor ? "on" : abierto ? "abierto" : "off");
        ajustes.estadoMotor(e == null ? "Sin conexión" : motor ? "Encendido" : texto, e != null, motor);
    }

    /** Escribe el estado entero; el nombre de la PC solo si entra en el mismo renglón. */
    private void escribirEstado() {
        if (estadoActual == null) return;
        int ancho = estadoTexto.getWidth() - estadoTexto.getPaddingLeft() - estadoTexto.getPaddingRight();
        Estilo.fijarTexto(estadoTexto, LineaEstado.armar(info.optString("pc", ""), estadoActual, ancho,
                t -> estadoTexto.getPaint().measureText(t)));
    }

    /** El programa está abierto en la PC y el motor, apagado (ni arrancando ni con una falla). */
    static boolean programaSinMotor(JSONObject e) {
        if (e == null || e.optBoolean("motor") || e.optBoolean("solo_puente")) return false;
        String modo = e.optString("modo_motor");
        return !"iniciando".equals(modo) && !"fallo".equals(modo);
    }

    boolean motorEncendido() { return estado != null && estado.optBoolean("motor"); }

    /** La PC entrena una LoRA: la placa no alcanza para generar a la vez. Texto con el avance, o null. */
    private static String textoEntrenamiento(JSONObject e) {
        JSONObject t = e == null ? null : e.optJSONObject("entrenando");
        if (t == null) return null;
        String nombre = t.optString("nombre", "");
        int paso = t.optInt("paso"), total = t.optInt("total");
        // El porcentaje va primero: si la pantalla es angosta, lo que se corta es el nombre.
        if (total <= 0) return nombre.isEmpty() ? "Entrenando una LoRA…" : "Entrenando «" + nombre + "»…";
        return "Entrenando " + paso * 100 / total + " % · " + paso + "/" + total + (nombre.isEmpty() ? "" : " · " + nombre);
    }

    /** Banda de entrenamiento: avance con barra mientras corre; al terminar avisa una vez «LoRA lista». */
    private void pintarEntreno(JSONObject e) {
        JSONObject t = e == null ? null : e.optJSONObject("entrenando");
        JSONObject prep = e == null ? null : e.optJSONObject("preparando_lora");
        if (t != null || prep != null) Seguimiento.entreno(inicio);   // aviso fijo y «LoRA lista» con la app cerrada
        if (t == null && prep != null) {
            String nombre = prep.optString("nombre");
            entrenoNombre = nombre;
            entrenoVisto = false;
            int cola = e.optInt("cola_loras");
            Estilo.fijarTexto(entrenoTexto, (prep.optBoolean("pausado") ? "⏸ En pausa · " : "⏳ Preparando ")
                    + (nombre.isEmpty() ? "una LoRA" : "«" + nombre + "»") + " · " + prep.optString("etapa", "buscando imágenes…")
                    + (cola > 0 ? " · " + cola + " en cola" : "") + "  ›");
            float avance = prep.has("pct") ? Math.max(0.02f, Math.min(1f, (float) prep.optDouble("pct") / 100f)) : 0.02f;
            ((LinearLayout.LayoutParams) entrenoRelleno.getLayoutParams()).weight = avance;
            View resto = ((LinearLayout) entrenoRelleno.getParent()).getChildAt(1);
            ((LinearLayout.LayoutParams) resto.getLayoutParams()).weight = 1f - avance;
            ((View) entrenoRelleno.getParent()).setVisibility(VISIBLE);
            entrenoRelleno.requestLayout();
            bandaEntreno.setVisibility(VISIBLE);
            return;
        }
        if (t != null) {
            entrenoNombre = t.optString("nombre", "");
            entrenoVisto = false;
            int paso = t.optInt("paso"), total = t.optInt("total");
            String nombre = entrenoNombre.isEmpty() ? "una LoRA" : "«" + entrenoNombre + "»";
            String texto = total <= 0 ? "🧠 Preparando el entrenamiento de " + nombre + "…"
                    : paso >= total ? "🧠 " + nombre + " entrenada · generando la muestra…"
                    : "🧠 Entrenando " + nombre + " · " + paso * 100 / total + " % (" + paso + "/" + total + ")";
            Estilo.fijarTexto(entrenoTexto, texto + "  ›");
            float avance = total > 0 ? Math.min(1f, paso / (float) total) : 0.02f;
            ((LinearLayout.LayoutParams) entrenoRelleno.getLayoutParams()).weight = avance;
            View resto = ((LinearLayout) entrenoRelleno.getParent()).getChildAt(1);
            ((LinearLayout.LayoutParams) resto.getLayoutParams()).weight = 1f - avance;
            ((View) entrenoRelleno.getParent()).setVisibility(VISIBLE);
            entrenoRelleno.requestLayout();
            bandaEntreno.setVisibility(VISIBLE);
        } else if (e != null && finSinVer(e.optJSONObject("entreno_terminado"))) {
            // Terminó (con la app abierta o cerrada, hasta un día atrás): queda el aviso hasta que lo toque.
            JSONObject fin = e.optJSONObject("entreno_terminado");
            String nombre = fin.optString("nombre", entrenoNombre);
            nombre = nombre.isEmpty() ? "la LoRA" : "«" + nombre + "»";
            Estilo.fijarTexto(entrenoTexto, fin.optBoolean("ok")
                    ? "✅ " + nombre + " quedó lista" + (fin.optBoolean("muestra") ? " · tocá para ver la muestra  ›" : " · tocá para ver  ›")
                    : "⚠️ No se pudo entrenar " + nombre + " · tocá para ver qué pasó  ›");
            ((View) entrenoRelleno.getParent()).setVisibility(GONE);
            bandaEntreno.setVisibility(VISIBLE);
        } else if (e != null && !entrenoNombre.isEmpty() && !entrenoVisto && !e.has("entreno_terminado")) {
            // PC vieja sin el dato del resultado: el aviso de antes.
            Estilo.fijarTexto(entrenoTexto, "✅ Terminó el entrenamiento de «" + entrenoNombre + "» · tocá para ver  ›");
            ((View) entrenoRelleno.getParent()).setVisibility(GONE);
            bandaEntreno.setVisibility(VISIBLE);
        } else if (e != null) bandaEntreno.setVisibility(GONE);
    }

    /** Un entrenamiento terminado que todavía no se tocó en la franja (los de hace más de un día ya no avisan). */
    private boolean finSinVer(JSONObject fin) {
        if (fin == null || fin.optString("id").isEmpty()
                || System.currentTimeMillis() / 1000 - fin.optLong("fin") > 86_400) return false;
        return !fin.optString("id").equals(inicio.getSharedPreferences("seguimiento", Context.MODE_PRIVATE)
                .getString("entreno_visto", ""));
    }

    boolean entrenando() { return estado != null && estado.optJSONObject("entrenando") != null; }

    /** Con el programa de PC cerrado (Salir o Apagar) queda solo el puente, que lo puede volver a abrir. */
    boolean soloPuente() { return estado != null && estado.optBoolean("solo_puente"); }

    /** Con el motor encendido: apagar solo el motor (el programa sigue abierto) o todo. Una PC vieja solo sabe apagar todo. */
    void elegirApagado() {
        if (!info.optBoolean("apagar_solo_motor")) { confirmarApagado("Apagar la PC", "Apagando la app en la PC…"); return; }
        capas.menu("Apagar", new String[]{"🔌 Solo el motor · el programa sigue abierto",
                "⏻ El programa y el motor"}, new boolean[]{false, true}, i -> {
            capas.cerrarHojas();
            if (i == 0) apagarMotor();
            else main.postDelayed(() -> confirmarApagado("Apagar el programa", "Apagando la app en la PC…"), 260);
        });
    }

    /** Cierra ComfyUI y libera la placa; el programa de PC queda abierto. Si está generando, pregunta antes. */
    void apagarMotor() {
        if (!info.optBoolean("apagar_solo_motor")) { confirmarApagado("Apagar motor", "Apagando el motor…"); return; }
        Runnable apagar = () -> motor("apagar", "Apagando el motor · el programa sigue abierto…", 1500, false, "seguir", true);
        if (!ocupado) { apagar.run(); return; }
        main.postDelayed(() -> capas.confirmar("Apagar motor", "Hay una imagen generándose: se corta al apagar el motor.",
                "Apagar", true, apagar), 260);
    }

    /** Con el programa de PC cerrado: abrirlo con el motor o solo el programa, sin ocupar la placa de video. */
    void elegirApertura() {
        capas.menu("Abrir el programa de PC", new String[]{"⚡ Programa y motor · listo para generar",
                "🖥 Solo el programa · motor apagado"}, null, i -> {
            capas.cerrarHojas();
            if (i == 0) motor("iniciar", "Abriendo el programa de PC y el motor…", 3000, false); else abrirPc();
        });
    }

    /** Abre el programa en la bandeja de la PC con el motor apagado; se enciende después con el botón de encendido. */
    void abrirPc() {
        api.post("/api/movil/pc", obj("accion", "abrir"), (r, b, e) -> {
            if (e != null) error(e); else tostada("Abriendo el programa de PC con el motor apagado…");
            main.postDelayed(this::consultarEstado, 4000);
        });
    }

    /** Lo llama Crear con cada estado del trabajo: habilita Generar y muestra ■ mientras hay algo que detener. */
    void ocupado(boolean activo) {
        boolean antes = ocupado;
        ocupado = activo;
        Estilo.habilitarGenerar(generar, !activo && motorEncendido() && !entrenando());
        if (activo && detener.getVisibility() != VISIBLE) {
            detener.setVisibility(VISIBLE);
            detener.setScaleX(.85f); detener.setScaleY(.85f); detener.setAlpha(0f);
            detener.animate().scaleX(1).scaleY(1).alpha(1).setDuration(250).setInterpolator(new PathInterpolator(.2f, .85f, .25f, 1f)).start();
        } else if (!activo) detener.setVisibility(GONE);
        if (activo && !antes) { main.removeCallbacks(sondeo); if (!oculto) main.postDelayed(sondeo, 1500); }
    }

    /** Toque sobre Generar desactivado: dice qué lo bloquea en vez de no hacer nada. */
    private void explicarGenerarBloqueado() {
        String texto, codigo;
        if (ocupado) { texto = "Ya hay una generación en curso. Esperá a que termine o tocá ■ para detenerla."; codigo = "ocupado"; }
        else if (estado == null) { texto = "Sin conexión con la PC. Revisá la conexión del teléfono."; codigo = "sinpc"; }
        else if (entrenando()) { texto = "La PC está entrenando una LoRA y la placa no alcanza para generar a la vez. Esperá a que termine."; codigo = "entrenando"; }
        else if ("iniciando".equals(modoEncendido)) { texto = "El motor todavía está iniciando en la PC…"; codigo = "iniciando"; }
        else if ("apagando".equals(modoEncendido)) { texto = "El motor se está apagando."; codigo = "apagando"; }
        else { texto = "El motor está apagado. Abrí el menú y tocá ⚡ Iniciar motor."; codigo = "apagado"; }
        rechazoGenerar(texto, codigo);
    }

    /** Generar no pudo salir: vibra, sacude el botón, avisa arriba y lo anota en el registro de la PC. */
    void rechazoGenerar(String texto, String codigo) {
        generar.performHapticFeedback(Build.VERSION.SDK_INT >= 30 ? HapticFeedbackConstants.REJECT : HapticFeedbackConstants.LONG_PRESS);
        float d = dp(9);
        ObjectAnimator sacudida = ObjectAnimator.ofFloat(generar, "translationX", 0, -d, d, -d * .7f, d * .7f, -d * .35f, d * .35f, 0);
        sacudida.setDuration(420);
        sacudida.start();
        capas.tostada(texto, 4500);
        api.get("/api/diag/gen_" + codigo, (r, b, x) -> { });
    }

    void habilitarGenerarSiLibre() { if (!ocupado) Estilo.habilitarGenerar(generar, motorEncendido() && !entrenando()); }

    void cantidadGenerar(int n, boolean semillaFija) {
        cantidadGenerar = n;
        SpannableStringBuilder s = new SpannableStringBuilder("✦ Generar");
        if (n > 1) {
            int i = s.length();
            s.append(" · ").append(String.valueOf(n));
            s.setSpan(new StyleSpan(android.graphics.Typeface.BOLD), i, s.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        }
        if (semillaFija) s.append(" · semilla fija");
        generar.setText(s);
    }

    private String modoEncendido;

    /**
     * Modo que se muestra mientras el motor cambia: el pedido desde el celular o el "iniciando" que informa la PC.
     * Al confirmarse el cambio (o vencer el plazo) se descarta y, si salió bien, el botón festeja con anillos.
     */
    private String transicionActual(JSONObject e) {
        if (transicion != null) {
            boolean motor = e != null && e.optBoolean("motor");
            boolean listo = e != null && ("iniciando".equals(transicion) ? motor : !motor && !"iniciando".equals(e.optString("modo_motor")));
            if (listo || System.currentTimeMillis() > transicionHasta) {
                String fin = transicion;
                transicion = null;
                if (listo) main.post(() -> festejar("iniciando".equals(fin) ? Estilo.OK : Estilo.ERROR));
            }
        }
        if (transicion != null) return transicion;
        return e != null && !e.optBoolean("motor") && "iniciando".equals(e.optString("modo_motor")) ? "iniciando" : null;
    }

    /** Se llama en cada consulta de estado: solo rehace fondo, sombra y animaciones si cambió el modo. */
    private void pintarEncendido(String modo) {
        if (modo.equals(modoEncendido)) return;
        modoEncendido = modo;
        boolean cambiando = "iniciando".equals(modo) || "apagando".equals(modo);
        int color = "on".equals(modo) ? Estilo.OK : "abierto".equals(modo) ? Estilo.AZUL : "off".equals(modo) || "apagando".equals(modo) ? Estilo.ERROR
                : "iniciando".equals(modo) ? Estilo.ORO : Estilo.SUAVE;
        int bordeColor = modo.isEmpty() ? Estilo.BORDE : cambiando ? Estilo.BORDE2 : color;
        encendido.setBackground(Estilo.tocable(Estilo.borde(Estilo.TARJETA, bordeColor, dp(2), dp(22)), dp(22)));
        iconoEncendido.color(color);
        giroEncendido.modo(modo, color);
        if (modo.isEmpty()) encendido.setElevation(0);
        else Estilo.sombra(encendido, color, cambiando ? dp(4) : dp(8), dp(22));
        if (latidoEncendido != null) {
            latidoEncendido.cancel();
            latidoEncendido = null;
            encendido.setAlpha(1f);
            encendido.setScaleX(1f);
            encendido.setScaleY(1f);
        }
        if (cambiando) {
            encendido.animate().cancel();
            // encendiendo: el botón respira hacia afuera; apagando: se apaga y se encoge un poco
            boolean apaga = "apagando".equals(modo);
            latidoEncendido = ObjectAnimator.ofPropertyValuesHolder(encendido,
                    android.animation.PropertyValuesHolder.ofFloat("alpha", 1f, apaga ? .45f : .7f),
                    android.animation.PropertyValuesHolder.ofFloat("scaleX", 1f, apaga ? .9f : 1.07f),
                    android.animation.PropertyValuesHolder.ofFloat("scaleY", 1f, apaga ? .9f : 1.07f));
            latidoEncendido.setDuration(apaga ? 900 : 650);
            latidoEncendido.setRepeatCount(ValueAnimator.INFINITE);
            latidoEncendido.setRepeatMode(ValueAnimator.REVERSE);
            latidoEncendido.setInterpolator(new PathInterpolator(.45f, 0f, .55f, 1f));
            latidoEncendido.start();
        }
    }

    /** El cambio de motor terminó bien: vibración y anillos del color final. */
    private void festejar(int color) {
        if (Build.VERSION.SDK_INT >= 30) encendido.performHapticFeedback(HapticFeedbackConstants.CONFIRM);
        encendido.animate().cancel();
        encendido.setScaleX(1.18f);
        encendido.setScaleY(1.18f);
        encendido.animate().scaleX(1).scaleY(1).setDuration(450).setInterpolator(new OvershootInterpolator(2.5f)).start();
        anillos(color, 3, dp(40));
    }

    /** Respuesta inmediata al tocar el botón: vibración corta, rebote y un anillo de luz que se expande. */
    private void efectoToque() {
        encendido.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY);
        encendido.animate().cancel();
        encendido.setScaleX(.86f);
        encendido.setScaleY(.86f);
        encendido.animate().scaleX(1).scaleY(1).setDuration(380).setInterpolator(new OvershootInterpolator(3.2f)).start();
        int color = "on".equals(modoEncendido) ? Estilo.OK : "abierto".equals(modoEncendido) ? Estilo.AZUL : "off".equals(modoEncendido) || "apagando".equals(modoEncendido) ? Estilo.ERROR
                : "iniciando".equals(modoEncendido) ? Estilo.ORO : Estilo.VIOLETA_CLARO;
        anillos(color, 2, dp(26));
    }

    /** Anillos de luz que salen del botón de encendido y se desvanecen (en la capa de la ventana, sin recortarse). */
    private void anillos(int color, int cuantos, int alcance) {
        View raiz = encendido.getRootView();
        if (!(raiz instanceof ViewGroup) || encendido.getWidth() == 0) return;
        int[] a = new int[2], b = new int[2];
        encendido.getLocationInWindow(a);
        raiz.getLocationInWindow(b);
        int cx = a[0] - b[0] + encendido.getWidth() / 2, cy = a[1] - b[1] + encendido.getHeight() / 2;
        int r0 = encendido.getWidth() / 2;
        for (int i = 0; i < cuantos; i++) {
            GradientDrawable anillo = new GradientDrawable();
            anillo.setShape(GradientDrawable.OVAL);
            anillo.setColor(Color.TRANSPARENT);
            anillo.setStroke(dp(i == 0 ? 3 : 2), color);
            anillo.setBounds(cx - r0, cy - r0, cx + r0, cy + r0);
            ((ViewGroup) raiz).getOverlay().add(anillo);
            ValueAnimator an = ValueAnimator.ofFloat(0f, 1f);
            an.setDuration(520 + i * 160L);
            an.setStartDelay(i * 110L);
            an.setInterpolator(new PathInterpolator(.2f, .7f, .3f, 1f));
            an.addUpdateListener(x -> {
                float f = (float) x.getAnimatedValue();
                int r = (int) (r0 + alcance * f);
                anillo.setBounds(cx - r, cy - r, cx + r, cy + r);
                anillo.setAlpha((int) (235 * (1f - f)));
            });
            an.addListener(new android.animation.AnimatorListenerAdapter() {
                @Override public void onAnimationEnd(android.animation.Animator x) { ((ViewGroup) raiz).getOverlay().remove(anillo); }
            });
            an.start();
        }
    }

    /** Mismo apagado que el botón de encendido del programa de PC, con el mismo check para apagar también el puente. */
    static final String AVISO_APAGAR = "Se cierran todos los procesos de la app en la PC y se libera la memoria que ocupan: "
            + "el programa, ComfyUI, lo que esté generando y las instalaciones en curso. ";

    /** Con «Servicios en segundo plano» desactivado en la PC, el puente se cierra con el programa: no hay qué elegir. */
    void confirmarApagado(String titulo, String aviso) {
        String cuerpo = avisoEntrenador() + AVISO_APAGAR;
        String[][] entrenador = opcionesEntrenador();
        if (estado != null && !estado.optBoolean("segundo_plano", true)) {
            capas.confirmarConOpciones(titulo, cuerpo + "El puente móvil también se cierra, porque «Servicios en segundo plano» está "
                    + "desactivado en la PC: para volver a conectarte hay que abrir el programa allá.", textos(entrenador), DETALLE_ENTRENADOR, null, null, "Apagar",
                    (i, tambien) -> motor("apagar", aviso, 1500, false, modo(entrenador, i)));
            return;
        }
        capas.confirmarConOpciones(titulo, cuerpo + "El puente móvil queda activo para volver a encender todo desde acá.",
                textos(entrenador), DETALLE_ENTRENADOR,
                "Apagar también el puente móvil",
                "Perdés la conexión hasta que se abra el programa en la PC o se reinicie Windows.", "Apagar",
                (i, tambien) -> motor("apagar", aviso, 1500, tambien, modo(entrenador, i)));
    }

    private static final String DETALLE_ENTRENADOR = "Detener un entrenamiento en curso pierde lo avanzado. Lo que todavía "
            + "no empezó a entrenar queda guardado y sigue cuando abras el programa.";

    /** {modo, texto} de lo que se puede hacer con el entrenador al apagar (igual que windows/entrenamiento.py). */
    private String[][] opcionesEntrenador() {
        if (estado == null) return new String[0][];
        boolean corre = estado.optJSONObject("entrenando") != null, prepara = estado.optJSONObject("preparando_lora") != null;
        int esperan = estado.optInt("cola_loras") + (corre && prepara ? 1 : 0);
        if ((corre || prepara) && esperan > 0) return new String[][]{
                {"seguir", "Seguir entrenando hasta terminar la cola"},
                {"actual", "Detener el que está en curso y seguir con la cola"},
                {"cola", "Terminar el que está en curso y detener la cola"},
                {"todo", "Detener todo"}};
        if (corre || prepara) return new String[][]{
                {"seguir", "Seguir con el entrenamiento"}, {"todo", "Detener el entrenamiento"}};
        if (esperan > 0) return new String[][]{{"seguir", "Seguir con la cola"}, {"todo", "Detener la cola"}};
        return new String[0][];
    }

    private static String[] textos(String[][] opciones) {
        String[] r = new String[opciones.length];
        for (int i = 0; i < r.length; i++) r[i] = opciones[i][1];
        return r;
    }

    private static String modo(String[][] opciones, int i) {
        return i >= 0 && i < opciones.length ? opciones[i][0] : "seguir";
    }

    /** Con un entrenamiento en curso, preparándose o en cola: apagar no lo corta, sigue solo en la PC. */
    private String avisoEntrenador() {
        JSONObject t = estado == null ? null : estado.optJSONObject("entrenando");
        JSONObject p = estado == null ? null : estado.optJSONObject("preparando_lora");
        int cola = estado == null ? 0 : estado.optInt("cola_loras");
        if (t == null && p == null && cola <= 0) return "";
        String nombre = t != null ? t.optString("nombre") : p != null ? p.optString("nombre") : "";
        return "🧠 Hay un entrenamiento en curso" + (nombre.isEmpty() ? "" : ": «" + nombre + "»")
                + (cola > 0 ? " y " + cola + " en cola" : "")
                + ". Lo que siga se entrena solo en la PC, usando la placa y la memoria, y al terminar el entrenador se "
                + "cierra.\n\n";
    }

    private void botonEncendido() {
        if (estado == null) { tostada("Sin conexión con la PC."); return; }
        if (!info.optBoolean("motor_remoto")) { tostada("La PC no permite manejar el motor desde el celular."); return; }
        if (estado.optBoolean("motor"))
            elegirApagado();
        else if (estado.optBoolean("solo_puente")) elegirApertura();
        else motor("iniciar", "Encendiendo el motor en la PC…", 800, false);
    }

    /** Motor desde Ajustes o el menú del logo (mismos textos que la web). */
    void motor(String accion) {
        motor(accion, "iniciar".equals(accion) ? "Iniciando el motor en la PC…" : "Apagando el motor…", 1500, false);
    }

    private void motor(String accion, String aviso, int espera, boolean puente) {
        motor(accion, aviso, espera, puente, "seguir");
    }

    private void motor(String accion, String aviso, int espera, boolean puente, String entrenador) {
        motor(accion, aviso, espera, puente, entrenador, false);
    }

    private void motor(String accion, String aviso, int espera, boolean puente, String entrenador, boolean soloMotor) {
        if (Build.VERSION.SDK_INT >= 30) encendido.performHapticFeedback(HapticFeedbackConstants.CONFIRM);
        transicion = "iniciar".equals(accion) ? "iniciando" : "apagando";
        transicionHasta = System.currentTimeMillis() + ("iniciar".equals(accion) ? 240000 : 90000);
        pintarEncendido(transicion);  // anima hasta que la PC confirme el estado nuevo
        api.post("/api/movil/motor", obj("accion", accion, "puente", puente, "entrenador", entrenador, "solo_motor", soloMotor), (r, b, e) -> {
            if (e != null) { transicion = null; error(e); } else tostada(aviso);
            main.postDelayed(this::consultarEstado, espera);
        });
    }

    // Menú del logo --------------------------------------------------------------------------------------

    private void menuLogo() {
        boolean motorOn = motorEncendido();
        boolean remoto = info.optBoolean("motor_remoto");
        String[] op = {"✨ Crear", "👤 Personajes", "🎬 Escena", "★ Favoritos", "🖼 Galería", "📝 Prompts guardados",
                "🧠 Entrenar LoRA", "🔄 Recargar modelos y fichas", remoto ? (motorOn ? "🔌 Apagar motor" : "⚡ Iniciar motor") : null,
                soloPuente() ? "🖥 Abrir solo el programa (motor apagado)" : null, "📖 Instructivo", "🆕 Novedades", "⚙️ Ajustes",
                remoto && !soloPuente() && (!motorOn || info.optBoolean("apagar_solo_motor")) ? "⏻ Apagar el programa" : null};
        capas.menu("Kizuna Image Forge", op, null, i -> {
            capas.cerrarHojas();
            switch (i) {
                case 0: mostrarVista("crear"); break;
                case 1: mostrarVista("personajes"); break;
                case 2: mostrarVista("escena"); break;
                case 3: mostrarVista("galeria"); galeria.soloFavoritos(); break;
                case 4: mostrarVista("galeria"); break;
                case 5: mostrarVista("crear"); main.postDelayed(crear::abrirPromptsGuardados, 260); break;
                case 6: main.postDelayed(() -> new PantallaEntrenar(this).abrir(), 260); break;
                case 7: recargarTodo(); break;
                case 8: if (motorOn) apagarMotor(); else motor("iniciar"); break;
                case 9: abrirPc(); break;
                case 10: main.postDelayed(() -> Instructivo.abrir(getContext(), ""), 200); break;
                case 11: main.postDelayed(() -> Novedades.abrir(getContext(), capas), 260); break;
                case 13: main.postDelayed(() -> confirmarApagado("Apagar el programa", "Apagando la app en la PC…"), 260); break;
                default: mostrarVista("ajustes"); break;
            }
        });
    }

    // Animaciones ----------------------------------------------------------------------------------------

    void aplicarAnimacion(String estilo) {
        animacion = estilo;
        prefs.edit().putString("animacion", estilo).apply();
        crear.estiloAnimacion(estilo);
    }

    // Actualizaciones ------------------------------------------------------------------------------------

    private void avisarActualizacion() {
        inicio.accionNativa("revisar_actualizacion", new JSONObject());
        inicio.consultarActualizacionNativa(a -> { if (a.optBoolean("disponible")) mostrarCartelActualizacion(a); });
    }

    // Barrita de progreso de la actualización automática (arriba, debajo del encabezado) ----------------
    private LinearLayout barraInst;
    private TextView barraInstTexto;
    private View barraInstRelleno;
    private int barraInstAncho;

    private void mostrarBarraInstalacion(String version) {
        android.content.Context c = getContext();
        if (barraInst == null) {
            barraInst = Estilo.columna(c);
            barraInst.setPadding(dp(14), dp(10), dp(14), dp(12));
            barraInst.setBackground(Estilo.borde(Color.argb(240, 0x18, 0x18, 0x24), Estilo.BORDE, dp(1), dp(14)));
            barraInst.setElevation(dp(8));
            barraInst.setOnClickListener(v -> {
                if (Actualizador.faltaElToque(getContext())) inicio.actualizarNativa(this::progresoActualizacion, true);
            });
            barraInstTexto = Estilo.texto(c, "", 13, Estilo.TEXTO, Estilo.NORMAL);
            barraInst.addView(barraInstTexto);
            FrameLayout pista = new FrameLayout(c);
            pista.setBackground(Estilo.redondo(Color.rgb(0x22, 0x22, 0x32), dp(3)));
            pista.setClipToOutline(true);
            barraInstRelleno = new View(c);
            barraInstRelleno.setBackground(Estilo.grad(c, dp(3)));
            barraInstRelleno.setPivotX(0);
            barraInstRelleno.setScaleX(0);
            pista.addView(barraInstRelleno, new FrameLayout.LayoutParams(-1, -1));
            barraInst.addView(pista, Estilo.margen(c, -1, dp(6), 8, 0));
            FrameLayout.LayoutParams p = new FrameLayout.LayoutParams(-1, -2, Gravity.TOP);
            p.leftMargin = p.rightMargin = dp(12);
            p.topMargin = dp(70);
            addView(barraInst, p);
        }
        barraInstAncho = 0;
        barraInstRelleno.setScaleX(0);
        barraInstTexto.setTextColor(Estilo.TEXTO);
        barraInstTexto.setText(version == null || version.isEmpty() ? "Preparando la descarga…" : "Versión " + version + ": preparando la descarga…");
        barraInst.animate().cancel();
        barraInst.setVisibility(VISIBLE);
        barraInst.setAlpha(0f);
        barraInst.setTranslationY(-dp(12));
        barraInst.animate().alpha(1).translationY(0).setDuration(260).start();
        barraInst.bringToFront();
    }

    /** La barrita acompaña toda instalación en curso (cartel, Ajustes o la automática), no solo tras «Más tarde». */
    private void pintarBarraInstalacion(String etapa, int avance) {
        boolean activa = "descargando".equals(etapa) || "instalando".equals(etapa) || "esperando".equals(etapa) || "listo".equals(etapa)
                || "silenciosa".equals(etapa) || "segundo_plano".equals(etapa);
        if (activa && (barraInst == null || barraInst.getVisibility() != VISIBLE)) mostrarBarraInstalacion(cartelVersion);
        if (barraInst == null || barraInst.getVisibility() != VISIBLE) return;
        if ("descargando".equals(etapa)) {
            if (avance == barraInstAncho) return;
            barraInstAncho = avance;
            barraInstRelleno.animate().scaleX(avance / 100f).setDuration(120).start();
            Estilo.fijarTexto(barraInstTexto, "Descargando la actualización… " + avance + "%");
        } else if ("instalando".equals(etapa)) {
            barraInstRelleno.animate().scaleX(1f).setDuration(120).start();
            barraInstTexto.setText("Verificada. Tocá «Actualizar» en el instalador de Android.");
        } else if ("silenciosa".equals(etapa)) {
            barraInstRelleno.animate().scaleX(1f).setDuration(120).start();
            barraInstTexto.setText("Instalando… La app se cierra y te avisa cuando termina.");
        } else if ("segundo_plano".equals(etapa)) {
            barraInstRelleno.animate().scaleX(1f).setDuration(120).start();
            barraInstTexto.setText("Lista. Se instala sola cuando salgas de la app. Tocá acá para hacerlo ahora.");
        } else if ("listo".equals(etapa)) {
            barraInstRelleno.animate().scaleX(1f).setDuration(120).start();
            barraInstTexto.setText("Descargada. Tocá acá para abrir el instalador.");
        } else if ("esperando".equals(etapa)) {
            barraInstRelleno.animate().scaleX(1f).setDuration(120).start();
            barraInstTexto.setText("Lista. Se instala cuando termine lo que se está generando.");
        } else if (etapa.startsWith("error:")) {
            barraInstTexto.setTextColor(Estilo.ERROR);
            barraInstTexto.setText(etapa.substring(6));
            main.postDelayed(() -> {
                if (barraInst == null) return;
                barraInst.animate().alpha(0).setDuration(260).withEndAction(() -> {
                    barraInst.setVisibility(GONE);
                    barraInstTexto.setTextColor(Estilo.TEXTO);
                }).start();
            }, 5000);
        }
    }

    /** Cartel al entrar (o al publicarse otra versión). Devuelve si se va a mostrar. */
    private boolean mostrarCartelActualizacion(JSONObject datos) {
        if (datos == null) {
            inicio.consultarActualizacionNativa(a -> {
                if (!a.optBoolean("disponible") || a.optLong("codigo") == cartelMostrado) pedirPermisoInstalar();
                else cartel(a);
            });
            return true;
        }
        if (!datos.optBoolean("disponible") || datos.optLong("codigo") == cartelMostrado) return false;
        cartel(datos);
        return true;
    }

    private void pedirPermisoInstalar() {
        if (prefs.getBoolean("permiso_instalar_pedido", false)) return;
        inicio.consultarActualizacionNativa(a -> {
            if (a.has("error") || a.optBoolean("permiso")) return;
            prefs.edit().putBoolean("permiso_instalar_pedido", true).apply();
            capas.confirmar("Actualizaciones automáticas",
                    "Para que cada versión nueva que publique la PC se instale sola en segundo plano, Android pide permitir «Instalar apps desconocidas» para Kizuna Image Forge. Se pide una sola vez.",
                    "Permitir", false, () -> inicio.accionNativa("permiso_instalar", new JSONObject()));
        });
    }

    private TextView cartelTexto, cartelBoton;
    private View cartelProgreso, cartelBarra;

    private void cartel(JSONObject a) {
        if (cartel != null) removeView(cartel);
        android.content.Context c = getContext();
        cartel = new FrameLayout(c);
        cartel.setBackgroundColor(Color.argb(184, 8, 8, 14));
        cartel.setClickable(true);
        cartel.setPadding(dp(22), dp(22), dp(22), dp(22));
        FrameLayout marco = new FrameLayout(c);
        marco.setBackground(new Estilo.Degradado(120, dp(27), Estilo.VIOLETA, Estilo.ROSA));
        marco.getBackground().setAlpha(178);
        marco.setPadding(dp(1), dp(1), dp(1), dp(1));
        Estilo.sombra(marco, Color.BLACK, dp(20), dp(27));
        LinearLayout caja = Estilo.columna(c);
        caja.setGravity(Gravity.CENTER_HORIZONTAL);
        caja.setPadding(dp(22), dp(22), dp(22), dp(18));
        caja.setBackground(new FondoCartel());
        marco.addView(caja, new LayoutParams(-1, -2));
        LayoutParams pm = new LayoutParams(Math.min(dp(360), getWidth() > 0 ? getWidth() - dp(44) : dp(360)), -2, Gravity.CENTER);
        cartel.addView(marco, pm);

        Logo logo = new Logo(c, Logo.ANILLOS, 5).foto(86f / 120f);
        logo.latiendo(true);
        caja.addView(logo, new LinearLayout.LayoutParams(dp(120), dp(120)));
        TextView etiqueta = Estilo.texto(c, "✦ NUEVA VERSIÓN", 12, Estilo.VIOLETA_CLARO, Estilo.NEGRITA);
        etiqueta.setLetterSpacing(0.06f);
        etiqueta.setPadding(dp(10), dp(4), dp(10), dp(4));
        etiqueta.setBackground(Estilo.redondo(Color.argb(41, 139, 92, 246), dp(999)));
        caja.addView(etiqueta, Estilo.margen(c, -2, -2, 2, 0));
        TextView h2 = Estilo.texto(c, "Kizuna Image Forge " + a.optString("version"), 24, Color.WHITE, Estilo.NEGRITA);
        h2.setLetterSpacing(-0.02f);
        h2.setGravity(Gravity.CENTER);
        h2.addOnLayoutChangeListener((v, l, t, r, b, ol, ot, or, ob) -> {
            float ancho = h2.getPaint().measureText(h2.getText().toString());
            float x0 = (h2.getWidth() - ancho) / 2;
            h2.getPaint().setShader(new LinearGradient(x0, 0, x0 + ancho, h2.getHeight() * 0.6f, Estilo.VIOLETA, Estilo.ROSA, Shader.TileMode.CLAMP));
        });
        caja.addView(h2, Estilo.margen(c, -1, -2, 10, 0));
        cartelTexto = Estilo.texto(c, a.optBoolean("instalando") ? "Se está instalando en segundo plano…"
                : "Tenés la " + a.optString("actual") + ". La nueva versión se descarga desde tu PC, se verifica y se instala"
                + (a.optBoolean("permiso") ? " sola." : ". Android va a pedir permitir instalar desde Kizuna Image Forge (una sola vez)."),
                14, Estilo.SUAVE, Estilo.NORMAL);
        cartelTexto.setGravity(Gravity.CENTER);
        cartelTexto.setLineSpacing(0, 1.3f);
        caja.addView(cartelTexto, Estilo.margen(c, -1, -2, 6, 0));
        FrameLayout progreso = new FrameLayout(c);
        progreso.setBackground(Estilo.redondo(Color.rgb(0x22, 0x22, 0x32), dp(4)));
        cartelBarra = new View(c);
        cartelBarra.setBackground(Estilo.grad(c, dp(4)));
        progreso.addView(cartelBarra, new LayoutParams(0, -1));
        progreso.setVisibility(a.optBoolean("instalando") ? VISIBLE : GONE);
        cartelProgreso = progreso;
        caja.addView(progreso, Estilo.margen(c, -1, dp(8), 14, 0));
        cartelBoton = Estilo.boton(c, "✦ Actualizar ahora");
        cartelBoton.setTextSize(16.5f);
        cartelBoton.setTypeface(Estilo.NEGRITA);
        cartelBoton.setBackground(Estilo.tocable(Estilo.grad(c, dp(16)), dp(16)));
        Estilo.sombra(cartelBoton, Estilo.VIOLETA, dp(10), dp(16));
        Estilo.habilitar(cartelBoton, !a.optBoolean("instalando"));
        cartelVersion = a.optString("version");
        // Con «Instalar sola» y el permiso, la actualización ya arranca (o ya estaba en curso): el cartel muestra su avance.
        cartelEnCurso = a.optBoolean("instalando") || a.optBoolean("automatica") && a.optBoolean("permiso");
        if (cartelEnCurso) {
            Estilo.habilitar(cartelBoton, false);
            cartelBoton.setText(a.optBoolean("instalando") ? "Instalando…" : "Descargando…");
            progreso.setVisibility(VISIBLE);
            inicio.actualizarNativa(this::progresoActualizacion, false);   // arranca o se engancha a la que está en curso
        }
        caja.addView(cartelBoton, Estilo.margen(c, -1, dp(54), 12, 0));
        TextView luego = Estilo.texto(c, "Más tarde", 15, Estilo.SUAVE, Estilo.SEMI);
        luego.setGravity(Gravity.CENTER);
        luego.setPadding(0, dp(10), 0, dp(10));
        luego.setClickable(true);
        caja.addView(luego, Estilo.margen(c, -1, -2, 8, 0));
        final long codigo = a.optLong("codigo");
        luego.setOnClickListener(v -> cerrarCartel(codigo));
        cartelPermiso = a.optBoolean("permiso");
        if (!cartelPermiso && !cartelEnCurso) cartelBoton.setText("✦ Permitir y actualizar");
        cartelBoton.setOnClickListener(v -> {
            if (!cartelPermiso) {
                // Primero el permiso (pantalla de Android); al volver a la app, la actualización arranca sola.
                actualizarAlVolver = true;
                inicio.accionNativa("permiso_instalar", new JSONObject());
                return;
            }
            cartelEnCurso = true;
            Estilo.habilitar(cartelBoton, false);
            cartelBoton.setText("Descargando…");
            cartelProgreso.setVisibility(VISIBLE);
            inicio.actualizarNativa(this::progresoActualizacion, true);
        });
        addView(cartel, new LayoutParams(-1, -1));
        cartel.setAlpha(0f);
        cartel.animate().alpha(1).setDuration(250).start();
        marco.setTranslationY(dp(18));
        marco.setScaleX(.96f); marco.setScaleY(.96f); marco.setAlpha(0f);
        marco.animate().translationY(0).scaleX(1).scaleY(1).alpha(1).setDuration(350).setInterpolator(new OvershootInterpolator(1.2f)).start();
    }

    private String cartelVersion = "";
    private boolean cartelPermiso, actualizarAlVolver;
    private boolean cartelEnCurso;

    private void cerrarCartel(long codigo) {
        cartelMostrado = codigo;
        if (cartel == null) return;
        // «Más tarde» con la descarga en marcha: el avance sigue en la barrita de arriba.
        if (cartelEnCurso && (barraInst == null || barraInst.getVisibility() != VISIBLE)) mostrarBarraInstalacion(cartelVersion);
        View c = cartel;
        cartel = null;
        c.animate().alpha(0).setDuration(200).withEndAction(() -> removeView(c)).start();
    }

    /** Descargada y verificada, pero Android no mostró el instalador (o se cerró): queda un botón para abrirlo. */
    private void ofrecerInstalador() {
        if (!cerrado && Inicio.visible && Actualizador.faltaElToque(getContext())) progresoActualizacion("listo:100");
    }

    /** Avance del actualizador ("fase:avance"): lo muestra el cartel y Ajustes → Actualizaciones. */
    void progresoActualizacion(String fase) {
        int corte = fase.lastIndexOf(':');
        String etapa = corte < 0 ? fase : fase.substring(0, corte);
        int avance = 0;
        try { avance = Integer.parseInt(corte < 0 ? "0" : fase.substring(corte + 1)); } catch (Exception ignorada) { }
        ajustes.progresoActualizacion(etapa, avance);
        pintarBarraInstalacion(etapa, avance);
        if ("instalando".equals(etapa)) main.postDelayed(this::ofrecerInstalador, 4000);
        if (cartel == null) return;
        if ("listo".equals(etapa)) {
            anchoBarra(100);
            cartelBoton.setText("Abrir el instalador");
            Estilo.habilitar(cartelBoton, true);
            cartelTexto.setText("Ya está descargada y verificada. Abrí el instalador de Android y tocá «Actualizar».");
            return;
        }
        if ("descargando".equals(etapa)) {
            cartelProgreso.setVisibility(VISIBLE);
            anchoBarra(avance);
            cartelBoton.setText("Descargando… " + avance + "%");
        } else if ("instalando".equals(etapa)) {
            anchoBarra(100);
            cartelBoton.setText("Instalando…");
            cartelTexto.setText("Verificada. Tocá «Actualizar» en el instalador de Android.");
        } else if ("silenciosa".equals(etapa)) {
            anchoBarra(100);
            cartelBoton.setText("Instalando…");
            cartelTexto.setText("Verificada. La app se cierra y te avisa cuando termina.");
        } else if ("segundo_plano".equals(etapa)) {
            anchoBarra(100);
            cartelBoton.setText("Instalar ahora");
            Estilo.habilitar(cartelBoton, true);
            cartelTexto.setText("Lista. Se instala sola cuando salgas de la app.");
        } else if ("esperando".equals(etapa)) {
            anchoBarra(100);
            cartelBoton.setText("Esperando…");
            cartelTexto.setText("Verificada. Se instala cuando termine lo que se está generando en la PC.");
        } else if (etapa.startsWith("error:")) {
            cartelTexto.setText(etapa.substring(6));
            cartelEnCurso = false;
            if (etapa.contains("Instalar apps desconocidas")) cartelPermiso = false;
            Estilo.habilitar(cartelBoton, true);
            cartelBoton.setText(cartelPermiso ? "✦ Reintentar" : "✦ Permitir y actualizar");
        }
    }

    private void anchoBarra(int pct) {
        View padre = (View) cartelBarra.getParent();
        ViewGroup.LayoutParams p = cartelBarra.getLayoutParams();
        p.width = Math.round(padre.getWidth() * Math.max(0, Math.min(100, pct)) / 100f);
        cartelBarra.setLayoutParams(p);
    }

    private final class FondoCartel extends android.graphics.drawable.Drawable {
        private final Paint base = new Paint(Paint.ANTI_ALIAS_FLAG), v = new Paint(Paint.ANTI_ALIAS_FLAG), r = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final android.graphics.RectF caja = new android.graphics.RectF();
        FondoCartel() { base.setColor(Estilo.TARJETA); }
        @Override protected void onBoundsChange(android.graphics.Rect b) {
            caja.set(b);
            v.setShader(new android.graphics.RadialGradient(b.exactCenterX(), b.top, Math.max(1, b.width() * 0.9f),
                    new int[]{Color.argb(71, 139, 92, 246), Color.TRANSPARENT}, new float[]{0, .65f}, Shader.TileMode.CLAMP));
            r.setShader(new android.graphics.RadialGradient(b.right, b.bottom, Math.max(1, b.width() * 0.7f),
                    new int[]{Color.argb(41, 236, 72, 153), Color.TRANSPARENT}, new float[]{0, .7f}, Shader.TileMode.CLAMP));
        }
        @Override public void draw(android.graphics.Canvas c) {
            float rr = dp(26);
            c.drawRoundRect(caja, rr, rr, base);
            c.drawRoundRect(caja, rr, rr, v);
            c.drawRoundRect(caja, rr, rr, r);
        }
        @Override public void setAlpha(int a) { }
        @Override public void setColorFilter(android.graphics.ColorFilter f) { }
        @Override public int getOpacity() { return android.graphics.PixelFormat.TRANSLUCENT; }
    }

    // Tirar hacia abajo para recargar ------------------------------------------------------------------

    private float tirarY0 = -1, tirarX0, tirado;

    @Override public boolean dispatchTouchEvent(MotionEvent e) {
        View pagina = desplazable();
        boolean bloqueado = capas.hojaAbierta() || visor.getVisibility() == VISIBLE || cartel != null || pagina == null
                || pagina.canScrollVertically(-1);
        switch (e.getActionMasked()) {
            case MotionEvent.ACTION_DOWN:
                tirarY0 = bloqueado || e.getPointerCount() != 1 ? -1 : e.getY();
                tirarX0 = e.getX();
                tirado = 0;
                break;
            case MotionEvent.ACTION_MOVE:
                if (tirarY0 < 0) break;
                float dy = e.getY() - tirarY0, dx = e.getX() - tirarX0;
                if (pagina != null && pagina.canScrollVertically(-1) || tirado == 0 && Math.abs(dx) > Math.abs(dy)) { tirarY0 = -1; pintarTirar(0); break; }
                tirado = Math.max(0, dy * 0.5f);
                pintarTirar(tirado);
                break;
            case MotionEvent.ACTION_UP:
            case MotionEvent.ACTION_CANCEL:
                if (tirarY0 >= 0) soltarTirar();
                tirarY0 = -1;
                break;
            default: break;
        }
        return super.dispatchTouchEvent(e);
    }

    private Boolean tirarListo;

    private void pintarTirar(float d) {
        tirar.animate().cancel();
        float umbral = dp(78);
        tirar.setAlpha(Math.min(1, d / dp(40)));
        tirar.setTranslationY(Math.min(d, umbral + dp(30)) - dp(52) + dp(12));
        tirar.setRotation(d / getResources().getDisplayMetrics().density * 3);
        boolean listo = d >= umbral;
        if (tirarListo != null && tirarListo == listo) return;
        tirarListo = listo;
        tirar.setBackground(listo ? Estilo.redondo(Estilo.VIOLETA, dp(21)) : Estilo.borde(Color.rgb(0x1c, 0x1a, 0x2e), Estilo.VIOLETA, dp(1), dp(21)));
        tirar.setTextColor(listo ? Color.WHITE : Estilo.VIOLETA_CLARO);
    }

    private void soltarTirar() {
        if (tirado >= dp(78)) {
            tirar.animate().translationY(dp(24)).setDuration(280).start();
            ObjectAnimator giro = ObjectAnimator.ofFloat(tirar, "rotation", tirar.getRotation(), tirar.getRotation() + 720);
            giro.setDuration(1400);
            giro.start();
            recargarTodo();
            main.postDelayed(() -> tirar.animate().alpha(0).translationY(-dp(52)).setDuration(280).start(), 1200);
        } else tirar.animate().alpha(0).translationY(-dp(52)).rotation(0).setDuration(280).start();
        tirado = 0;
    }

    // Ciclo de vida (lo llama Inicio) --------------------------------------------------------------------

    void mostrarSeccion(String seccion) {
        if ("entrenar".equals(seccion)) abrirEntrenar();   // desde el aviso de una LoRA
        else mostrarVista(seccion);
    }

    /** Atrás: cierra lo que esté arriba; devuelve false si no queda nada. */
    boolean volver() {
        if (capas.hojaAbierta()) { capas.cerrarHoja(); return true; }
        if (cartel != null) { cerrarCartel(cartelMostrado); return true; }
        if (visor.getVisibility() == VISIBLE) { visor.cerrar(); return true; }
        if (galeria.volver()) return true;
        if (!"crear".equals(vista)) { mostrarVista("crear"); return true; }
        return false;
    }

    void cerrar() {
        cerrado = true;
        main.removeCallbacksAndMessages(null);
        crear.cerrar();
        personajes.cerrar();
        img.cerrar();
    }

    void suspender() { oculto = true; main.removeCallbacks(sondeo); }

    void reanudar() {
        if (cerrado) return;
        oculto = false;
        img.volver();
        java.util.ArrayList<Runnable> pendientes = new java.util.ArrayList<>(alVolver);
        alVolver.clear();
        for (Runnable r : pendientes) r.run();
        consultarEstado();
        if (actualizarAlVolver && cartel != null) {
            inicio.consultarActualizacionNativa(a -> {
                if (!a.optBoolean("permiso") || cartel == null) return;
                actualizarAlVolver = false;
                cartelPermiso = true;
                cartelTexto.setText("Permiso concedido. La nueva versión se descarga desde tu PC, se verifica y se instala sola.");
                cartelBoton.performClick();
            });
        }
        if ("ajustes".equals(vista)) ajustes.mostrada();
        main.postDelayed(this::ofrecerInstalador, 600);   // volvió sin instalar: que se pueda abrir otra vez
        PantallaEntrenar.alVolver(this);   // una identificación terminada en segundo plano: se pregunta ahora
    }

    boolean cerrado() { return cerrado; }

    void estadoConexion(boolean conectado) {
        if (!conectado) pintarEstado(null, "Sin conexión con la PC");
        else consultarEstado();
    }

    void redCambiando() {
        if (!cerrado) pintarEstado(null, null);
    }

    /** Ya hay ruta para la red nueva: consulta enseguida, sin esperar lo que quedó colgado en la anterior. */
    void redLista() {
        if (cerrado) return;
        fallos = 0;
        consulta++;
        sondeando = false;
        consultarEstado();
        if (iniciado) cargarInfo(null);   // Ajustes muestra si va por Wi‑Fi o por internet
    }

    /** Cuenta callbacks y corre la acción cuando terminaron todos. */
    static final class Espera {
        private int faltan;
        private final Runnable fin;
        Espera(int n, Runnable fin) { faltan = n; this.fin = fin; }
        void listo() { if (--faltan == 0) fin.run(); }
    }

    private final class LineaArriba extends android.graphics.drawable.Drawable {
        private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final android.graphics.RectF r = new android.graphics.RectF();
        float pos;
        @Override public void draw(android.graphics.Canvas c) {
            android.graphics.Rect b = getBounds();
            p.setColor(Estilo.NAV);
            c.drawRect(b, p);
            p.setColor(Estilo.LINEA);
            c.drawRect(b.left, b.top, b.right, b.top + dp(1), p);
            // Pastilla de la pestaña activa: fondo tenue detrás del icono y raya violeta arriba.
            float ancho = b.width() / (float) VISTAS.length;
            float cx = b.left + ancho * (pos + .5f);
            r.set(cx - dp(28), b.top + dp(7), cx + dp(28), b.top + dp(37));
            p.setColor(Estilo.alfa(Estilo.VIOLETA, .16f));
            c.drawRoundRect(r, dp(15), dp(15), p);
            r.set(cx - dp(16), b.top, cx + dp(16), b.top + dp(3));
            p.setColor(Estilo.VIOLETA_CLARO);
            c.drawRoundRect(r, dp(1.5f), dp(1.5f), p);
        }
        @Override public void setAlpha(int a) { }
        @Override public void setColorFilter(android.graphics.ColorFilter f) { }
        @Override public int getOpacity() { return android.graphics.PixelFormat.OPAQUE; }
    }

    static List<JSONObject> lista(JSONArray a) {
        ArrayList<JSONObject> l = new ArrayList<>();
        if (a != null) for (int i = 0; i < a.length(); i++) if (a.optJSONObject(i) != null) l.add(a.optJSONObject(i));
        return l;
    }

    static void poner(JSONObject o, String k, Object v) {
        try { o.put(k, v); } catch (Exception ignorada) { }
    }

    static JSONObject obj(Object... kv) {
        JSONObject o = new JSONObject();
        for (int i = 0; i + 1 < kv.length; i += 2) poner(o, String.valueOf(kv[i]), kv[i + 1]);
        return o;
    }

    static JSONObject copia(JSONObject o) {
        try { return o == null ? new JSONObject() : new JSONObject(o.toString()); } catch (Exception e) { return new JSONObject(); }
    }

}
