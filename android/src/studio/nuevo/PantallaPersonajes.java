package studio.nuevo;

import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.text.InputType;
import android.view.Gravity;
import android.view.HapticFeedbackConstants;
import android.view.View;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.Iterator;
import java.util.List;
import java.util.Locale;
import java.util.function.BiConsumer;
import java.util.function.Consumer;

/** Pestaña Personajes: grilla de fichas, detalle, editor, Personaje express y el selector «+» de Crear. */
final class PantallaPersonajes {
    private final EstudioNativo e;
    private final Context c;
    private final ScrollView pagina;
    private final EditText buscar;
    private final Rejilla rejilla;
    private final EstadoVacio vacio;
    private final ArrayList<Celda> celdas = new ArrayList<>();
    private String firma = "";
    /** Filtro de la grilla: 0 todos, 1 con LoRA, 2 sin LoRA, 3 en Crear, 4 fijados. */
    private int filtro;
    private boolean recientes;
    private final TextView[] chipsFiltro = new TextView[5];
    private TextView chipOrden, contador;
    private static final String[] FILTROS = {"Todos", "Con LoRA", "Sin LoRA", "En Crear", "★ Fijados"};

    // Selector abierto («+» de Crear)
    private final ArrayList<Celda> filasSelector = new ArrayList<>();
    private TextView contadorSelector;

    // Express
    private Runnable sondeoExpress, sondeoRetrato;

    PantallaPersonajes(EstudioNativo estudio) {
        e = estudio;
        c = estudio.getContext();
        LinearLayout col = Estilo.columna(c);
        TextView nueva = Estilo.botonChico(c, "+ Nueva");
        nueva.setOnClickListener(v -> editar(null, null, null));
        col.addView(e.tituloPagina("Personajes", nueva));
        buscar = Estilo.buscador(c, "Buscar personaje…");
        buscar.addTextChangedListener(new PantallaCrear.Cambio(this::filtrar));
        col.addView(buscar, new LinearLayout.LayoutParams(-1, -2));

        // Filtros y orden: se recuerdan entre aperturas.
        filtro = Math.max(0, Math.min(FILTROS.length - 1, e.prefs.getInt("personajes_filtro", 0)));
        recientes = e.prefs.getBoolean("personajes_recientes", false);
        LinearLayout chips = Estilo.fila(c);
        chips.setPadding(0, dp(2), 0, dp(2));
        for (int i = 0; i < FILTROS.length; i++) {
            final int n = i;
            chipsFiltro[i] = Estilo.chip(c, FILTROS[i], i == filtro);
            chipsFiltro[i].setOnClickListener(v -> {
                Vibra.toque(v);
                filtro = n;
                e.prefs.edit().putInt("personajes_filtro", n).apply();
                for (int k = 0; k < chipsFiltro.length; k++) Estilo.marcarChip(chipsFiltro[k], k == filtro);
                filtrar();
            });
            chips.addView(chipsFiltro[i], i == 0 ? new LinearLayout.LayoutParams(-2, -2) : Estilo.margen(c, -2, -2, 0, 6));
        }
        android.widget.HorizontalScrollView hs = new android.widget.HorizontalScrollView(c);
        hs.setHorizontalScrollBarEnabled(false);
        hs.addView(chips);
        col.addView(hs, Estilo.arriba(c, 8));
        LinearLayout fo = Estilo.fila(c);
        contador = Estilo.nota(c, "");
        fo.addView(contador, Estilo.peso(c, 0));
        chipOrden = Estilo.chico(c, "");
        chipOrden.setContentDescription("Cambiar el orden de los personajes");
        chipOrden.setOnClickListener(v -> {
            Vibra.toque(v);
            recientes = !recientes;
            e.prefs.edit().putBoolean("personajes_recientes", recientes).apply();
            ordenar();
            filtrar();
        });
        fo.addView(chipOrden);
        col.addView(fo, Estilo.arriba(c, 6));

        LinearLayout express = Estilo.fila(c);
        express.setPadding(dp(14), dp(12), dp(14), dp(12));
        express.setClickable(true);
        express.setBackground(Estilo.tocable(new Estilo.Degradado(120, dp(16), Estilo.alfa(Estilo.VIOLETA, .16f), Estilo.alfa(Estilo.ROSA, .08f)), dp(16)));
        TextView icono = Estilo.texto(c, "⚡", 18, Color.WHITE, Estilo.NORMAL);
        icono.setGravity(Gravity.CENTER);
        icono.setBackground(Estilo.grad(c, dp(12)));
        express.addView(icono, new LinearLayout.LayoutParams(dp(40), dp(40)));
        LinearLayout textos = Estilo.columna(c);
        textos.addView(Estilo.texto(c, "Personaje express", 15, Estilo.TEXTO, Estilo.NEGRITA));
        TextView sub = Estilo.texto(c, "Busca un LoRA por nombre, con retrato y etiquetas si están disponibles", 12.5f, Estilo.SUAVE, Estilo.NORMAL);
        sub.setLineSpacing(0, 1.3f);
        textos.addView(sub, Estilo.arriba(c, 2));
        express.addView(textos, Estilo.peso(c, 12));
        express.addView(Estilo.texto(c, "›", 22, Estilo.SUAVE, Estilo.NORMAL), Estilo.margen(c, -2, -2, 0, 8));
        express.setOnClickListener(v -> abrirExpress(buscar.getText().toString().trim(), (ficha, retrato) -> editar(null, ficha, retrato), false));
        Estilo.presionable(express, .98f);
        LinearLayout.LayoutParams pe = Estilo.arriba(c, 12);
        pe.bottomMargin = dp(14);
        col.addView(express, pe);

        rejilla = new Rejilla(c, 104, 10, 0);
        col.addView(rejilla, new LinearLayout.LayoutParams(-1, -2));
        vacio = new EstadoVacio(c);
        col.addView(vacio, new LinearLayout.LayoutParams(-1, -2));
        pagina = e.pagina(col, true);
        pagina.setOnScrollChangeListener((v, x, y, ox, oy) -> rejilla.revisar());
    }

    View vista() { return pagina; }

    private int dp(float v) { return Estilo.dp(c, v); }

    void mostrada() { rejilla.post(rejilla::revisar); }

    // Grilla ---------------------------------------------------------------------------------------------

    void pintar() {
        StringBuilder f = new StringBuilder();
        for (JSONObject x : e.fichas) f.append(x.optString("id")).append(':').append(x.optInt("retrato_v")).append(':').append(x.optLong("creado")).append(':').append(x.optString("nombre")).append('|');
        if (!f.toString().equals(firma)) {
            firma = f.toString();
            rejilla.removeAllViews();
            celdas.clear();
            for (JSONObject x : e.fichas) {
                Celda celda = new Celda(x, false);
                celda.setOnClickListener(v -> detalle(x));
                celda.setOnLongClickListener(v -> { v.performHapticFeedback(HapticFeedbackConstants.LONG_PRESS); menuFicha(x); return true; });
                celdas.add(celda);
            }
            ordenar();
        }
        marcar();
        filtrar();
    }

    private void filtrar() {
        String q = buscar.getText().toString().trim().toLowerCase(Locale.ROOT);
        int visibles = 0;
        java.util.Set<String> fijas = fijadas();
        for (Celda x : celdas) {
            boolean ver = (q.isEmpty() || coincide(x.ficha, q)) && pasaFiltro(x.ficha, fijas);
            x.setVisibility(ver ? View.VISIBLE : View.GONE);
            if (ver) visibles++;
        }
        int total = celdas.size();
        contador.setText(visibles == total ? (total == 1 ? "1 personaje" : total + " personajes")
                : visibles + " de " + total + " personajes");
        chipOrden.setText(recientes ? "↓ Más nuevos" : "↓ A–Z");
        if (visibles > 0) vacio.ocultar();
        else if (!e.fichas.isEmpty() && q.isEmpty() && filtro != 0) vacio.mostrar(filtro == 4 ? "★" : "🔍",
                filtro == 4 ? "Todavía no fijaste personajes" : "Ningún personaje en «" + FILTROS[filtro] + "»",
                filtro == 4 ? "Mantené presionada una ficha y elegí «Fijar arriba»: queda primera y con su ★." : "Probá con otro filtro.",
                "Ver todos", () -> chipsFiltro[0].performClick());
        else if (e.fichas.isEmpty()) vacio.mostrar("👤", "Todavía no hay personajes",
                "Una ficha guarda cómo es un personaje para que salga igual en cada imagen.", "Crear la primera ficha", () -> editar(null, null, null));
        else vacio.mostrar("🔍", "Sin resultados", "Ningún personaje coincide con el nombre, la obra, las etiquetas o las LoRA.", null, null);
        rejilla.post(rejilla::revisar);
    }

    /** La búsqueda mira el nombre y también la obra, las etiquetas, las notas y las LoRA de la ficha. */
    private static boolean coincide(JSONObject f, String q) {
        if (f.optString("nombre").toLowerCase(Locale.ROOT).contains(q)) return true;
        String resto = (f.optString("danbooru") + " " + f.optString("positivo") + " " + f.optString("notas") + " " + lorasTexto(f))
                .toLowerCase(Locale.ROOT).replace('_', ' ');
        return resto.contains(q.replace('_', ' '));
    }

    private boolean pasaFiltro(JSONObject f, java.util.Set<String> fijas) {
        JSONArray l = f.optJSONArray("loras");
        boolean conLora = l != null && l.length() > 0;
        switch (filtro) {
            case 1: return conLora;
            case 2: return !conLora;
            case 3: return e.crear.enCrear(f);
            case 4: return fijas.contains(f.optString("id"));
            default: return true;
        }
    }

    /** Fichas fijadas arriba (solo en este teléfono). */
    java.util.Set<String> fijadas() { return new java.util.HashSet<>(e.prefs.getStringSet("fichas_fijadas", new java.util.HashSet<>())); }

    private void fijar(JSONObject f) {
        java.util.Set<String> s = fijadas();
        String id = f.optString("id");
        boolean quitar = s.contains(id);
        if (quitar) s.remove(id); else s.add(id);
        e.prefs.edit().putStringSet("fichas_fijadas", s).apply();
        e.tostada(quitar ? "«" + f.optString("nombre") + "» ya no está fijada." : "«" + f.optString("nombre") + "» queda fijada arriba.");
        ordenar();
        for (Celda x : celdas) x.marcar();
        filtrar();
    }

    /** Fijadas primero; después A–Z o las más nuevas. Reordena las celdas sin volver a crearlas. */
    private void ordenar() {
        java.util.Set<String> fijas = fijadas();
        java.text.Collator orden = java.text.Collator.getInstance(new Locale("es"));
        orden.setStrength(java.text.Collator.PRIMARY);
        java.util.Collections.sort(celdas, (a, b) -> {
            boolean fa = fijas.contains(a.ficha.optString("id")), fb = fijas.contains(b.ficha.optString("id"));
            if (fa != fb) return fa ? -1 : 1;
            if (recientes) {
                int d = Long.compare(b.ficha.optLong("creado"), a.ficha.optLong("creado"));
                if (d != 0) return d;
            }
            return orden.compare(a.ficha.optString("nombre"), b.ficha.optString("nombre"));
        });
        rejilla.removeAllViews();
        for (Celda x : celdas) rejilla.addView(x);
    }

    /** Copia el prompt de la ficha (el de Danbooru para Anima si está; si no, identidad y ropa) al portapapeles. */
    private void copiarPrompt(JSONObject f) {
        String texto = f.optString("danbooru").trim();
        if (texto.isEmpty()) texto = PantallaCrear.unir(f.optString("positivo"), f.optString("ropa"));
        android.content.ClipboardManager p = (android.content.ClipboardManager) c.getSystemService(Context.CLIPBOARD_SERVICE);
        if (p == null || texto.isEmpty()) { e.tostada("La ficha no tiene prompt para copiar."); return; }
        p.setPrimaryClip(android.content.ClipData.newPlainText(f.optString("nombre"), texto));
        e.tostada("Prompt de «" + f.optString("nombre") + "» copiado.");
    }

    /** Marca ✓ y orden en la grilla y en el selector abierto. */
    void marcar() {
        for (Celda x : celdas) x.marcar();
        for (Celda x : filasSelector) x.marcar();
        if (contadorSelector != null) contadorSelector.setText(e.crear.elegidos.size() + "/" + PantallaCrear.MAX_PERSONAJES + " elegidos");
    }

    /** ImageView con alto = ancho × proporción. */
    static final class Proporcional extends ImageView {
        private final float p;
        Proporcional(Context c, float altoSobreAncho) { super(c); p = altoSobreAncho; }
        @Override protected void onMeasure(int w, int h) {
            int ancho = MeasureSpec.getSize(w);
            setMeasuredDimension(ancho, Math.round(ancho * p));
        }
    }

    /** Ficha de la grilla (o fila del selector): retrato, nombre, orden y botón rápido para sumar o quitar. */
    private final class Celda extends FrameLayout implements Rejilla.Diferida {
        final JSONObject ficha;
        private final boolean fila;
        private final ImageView foto;
        private final TextView orden, sumar, nuevo;
        private TextView nombreVista;
        private boolean cargada;

        Celda(JSONObject f, boolean fila) {
            super(c);
            ficha = f;
            this.fila = fila;
            setClickable(true);
            setClipToOutline(true);
            LinearLayout cuerpo = fila ? Estilo.fila(c) : Estilo.columna(c);
            boolean con = f.optInt("retrato_v") > 0;
            if (con) {
                // El retrato ya viene cuadrado con su marco de neón y las esquinas transparentes: se muestra entero.
                foto = fila ? new ImageView(c) : new Proporcional(c, 1f);
                foto.setScaleType(ImageView.ScaleType.FIT_CENTER);
                foto.setBackground(Estilo.redondo(Color.rgb(0x1d, 0x1d, 0x2a), dp(fila ? 8 : 16)));
            } else foto = null;
            View retrato = con ? foto : letra(f, fila);
            if (fila) {
                setPadding(dp(6), dp(5), dp(74), dp(5));
                setMinimumHeight(dp(52));
                if (!con) {
                    retrato.setClipToOutline(true);
                    retrato.setBackground(Estilo.redondo(Color.rgb(0x1d, 0x1d, 0x2a), dp(10)));
                }
                cuerpo.addView(retrato, new LinearLayout.LayoutParams(dp(42), dp(42)));
                TextView n = Estilo.unaLinea(Estilo.texto(c, f.optString("nombre"), 14, Estilo.TEXTO, Estilo.NORMAL));
                nombreVista = n;
                cuerpo.addView(n, Estilo.peso(c, 10));
                nuevo = esNueva(f) ? marcaNuevo() : null;
                if (nuevo != null) {
                    LinearLayout.LayoutParams pn = new LinearLayout.LayoutParams(-2, dp(18));
                    pn.leftMargin = dp(6);
                    cuerpo.addView(nuevo, pn);
                }
            } else {
                setPadding(dp(4), dp(4), dp(4), 0);
                cuerpo.addView(retrato, new LinearLayout.LayoutParams(-1, -2));
                TextView n = Estilo.unaLinea(Estilo.texto(c, f.optString("nombre"), 12.5f, Estilo.TEXTO, Estilo.SEMI));
                n.setGravity(Gravity.CENTER);
                n.setPadding(dp(6), dp(3), dp(6), dp(8));
                nombreVista = n;
                cuerpo.addView(n, new LinearLayout.LayoutParams(-1, -2));
                nuevo = esNueva(f) ? marcaNuevo() : null;
            }
            addView(cuerpo, new LayoutParams(-1, -2, Gravity.CENTER_VERTICAL));
            if (nuevo != null && !fila) {   // arriba a la izquierda; si la ficha está en Crear, baja bajo el número
                LayoutParams pn = new LayoutParams(-2, dp(18), Gravity.START | Gravity.TOP);
                pn.leftMargin = dp(12);
                pn.topMargin = dp(12);
                addView(nuevo, pn);
            }
            orden = Estilo.texto(c, "", 11, Color.WHITE, Estilo.SEMI);
            orden.setGravity(Gravity.CENTER);
            orden.setMinWidth(dp(20));
            orden.setPadding(dp(5), 0, dp(5), 0);
            orden.setBackground(Estilo.redondo(Estilo.VIOLETA, dp(10)));
            LayoutParams po = fila ? new LayoutParams(-2, dp(20), Gravity.END | Gravity.CENTER_VERTICAL)
                    : new LayoutParams(-2, dp(20), Gravity.START | Gravity.TOP);
            if (fila) po.rightMargin = dp(44 - 74); else { po.leftMargin = dp(12); po.topMargin = dp(12); }
            addView(orden, po);
            sumar = Estilo.texto(c, "+", 17, Color.WHITE, Estilo.NORMAL);
            sumar.setGravity(Gravity.CENTER);
            sumar.setClickable(true);
            sumar.setOnClickListener(v -> e.crear.alternar(ficha));
            Estilo.presionable(sumar, .88f);
            LayoutParams ps = fila ? new LayoutParams(dp(28), dp(28), Gravity.END | Gravity.CENTER_VERTICAL)
                    : new LayoutParams(dp(28), dp(28), Gravity.END | Gravity.TOP);
            if (fila) ps.rightMargin = dp(8 - 74); else { ps.rightMargin = dp(12); ps.topMargin = dp(12); }
            addView(sumar, ps);
            if (fila) setClipToPadding(false);
            marcar();
        }

        /** «Nuevo» en las fichas creadas en los últimos 2 días (la PC guarda la fecha de alta en «creado»). */
        private boolean esNueva(JSONObject f) {
            long creado = f.optLong("creado");
            return creado > 0 && System.currentTimeMillis() / 1000 - creado < 2 * 86400;
        }

        private TextView marcaNuevo() {
            TextView t = Estilo.texto(c, "NUEVO", 9.5f, Color.WHITE, Estilo.SEMI);
            t.setGravity(Gravity.CENTER);
            t.setPadding(dp(7), 0, dp(7), 0);
            t.setBackground(Estilo.redondo(Estilo.ROSA, dp(9)));
            t.setContentDescription("Personaje nuevo");
            return t;
        }

        private View letra(JSONObject f, boolean fila) {
            String n = f.optString("nombre");
            TextView t = Estilo.texto(c, n.isEmpty() ? "?" : n.substring(0, 1).toUpperCase(Locale.ROOT), fila ? 16 : 32, Color.rgb(0x55, 0x55, 0x55), Estilo.NORMAL);
            t.setGravity(Gravity.CENTER);
            t.setBackgroundColor(Color.rgb(0x1d, 0x1d, 0x2a));
            if (!fila) {
                FrameLayout marco = new FrameLayout(c) {
                    @Override protected void onMeasure(int w, int h) {
                        int a = MeasureSpec.getSize(w);
                        super.onMeasure(w, MeasureSpec.makeMeasureSpec(a, MeasureSpec.EXACTLY));
                    }
                };
                marco.addView(t, new LayoutParams(-1, -1));
                return marco;
            }
            return t;
        }

        void marcar() {
            int i = e.crear.orden(ficha);
            boolean dentro = i >= 0;
            orden.setText(dentro ? String.valueOf(i + 1) : "");
            orden.setVisibility(dentro ? VISIBLE : GONE);
            if (nuevo != null && !fila) ((LayoutParams) nuevo.getLayoutParams()).topMargin = dp(dentro ? 36 : 12);
            sumar.setText(dentro ? "✓" : "+");
            sumar.setTextSize(dentro ? 14 : 17);
            sumar.setBackground(Estilo.redondo(dentro ? Estilo.VIOLETA : fila ? Color.rgb(0x26, 0x26, 0x36) : Color.argb(191, 15, 15, 25), dp(14)));
            String n = ficha.optString("nombre");
            if (nombreVista != null) nombreVista.setText(fijadas().contains(ficha.optString("id")) ? "★ " + n : n);
            sumar.setContentDescription(dentro ? "Quitar a " + n + " de Crear" : "Agregar a " + n + " a Crear");
            if (fila) setBackground(Estilo.tocable(dentro ? Estilo.borde(Estilo.alfa(Estilo.VIOLETA, .14f), Estilo.VIOLETA, dp(1), dp(12))
                    : Estilo.borde(Estilo.ITEM, Color.TRANSPARENT, dp(1), dp(12)), dp(12)));
            else setBackground(Estilo.tocable(dentro ? Estilo.borde(Estilo.alfa(Estilo.VIOLETA, .16f), Estilo.VIOLETA, dp(2), dp(18))
                    : Estilo.borde(Estilo.TARJETA, Color.TRANSPARENT, dp(1), dp(18)), dp(18)));
            setForeground(null);
        }

        @Override public void cargar() {
            if (cargada || foto == null) return;
            cargada = true;
            e.img.en(foto, e.retratoUrl(ficha, true), fila ? dp(84) : 360, () -> { if (foto.getDrawable() != null) foto.setBackground(null); });
        }

        @Override public void liberar() {
            if (!cargada || foto == null) return;
            cargada = false;
            Imagenes.soltar(foto);
        }
    }

    /** Fila con miniatura que se pide solo al acercarse a la pantalla (Rejilla.diferir). */
    private final class FilaRetrato extends LinearLayout implements Rejilla.Diferida {
        private final JSONObject ficha;
        private final ImageView foto;
        private boolean cargada;

        FilaRetrato(JSONObject f) {
            super(c);
            ficha = f;
            setOrientation(HORIZONTAL);
            setGravity(Gravity.CENTER_VERTICAL);
            setPadding(dp(8), dp(8), dp(8), dp(8));
            setClickable(true);
            setBackground(Estilo.tocable(Estilo.redondo(Estilo.ITEM, dp(12)), dp(12)));
            if (f.optInt("retrato_v") > 0) {
                foto = new ImageView(c);
                foto.setScaleType(ImageView.ScaleType.CENTER_CROP);
                foto.setClipToOutline(true);
                foto.setBackground(Estilo.redondo(Color.rgb(0x22, 0x22, 0x22), dp(8)));
                addView(foto, new LinearLayout.LayoutParams(dp(36), dp(36)));
            } else foto = null;
        }

        @Override public void cargar() {
            if (cargada || foto == null) return;
            cargada = true;
            e.img.en(foto, e.retratoUrl(ficha, true), dp(72), null);
        }

        @Override public void liberar() {
            if (!cargada || foto == null) return;
            cargada = false;
            Imagenes.soltar(foto);
        }
    }

    // Selector «+» de Crear ------------------------------------------------------------------------------

    void abrirSelector() {
        if (e.fichas.isEmpty()) { e.tostada("Todavía no hay fichas: creálas en Personajes."); e.mostrarVista("personajes"); return; }
        filasSelector.clear();
        LinearLayout cab = Estilo.fila(c);
        cab.addView(Estilo.h3(c, "Personajes en Crear"), Estilo.peso(c, 0));
        contadorSelector = Estilo.texto(c, "", 12, Estilo.SUAVE, Estilo.NORMAL);
        cab.addView(contadorSelector);
        EditText b = Estilo.buscador(c, "Buscar personaje…");
        LinearLayout lista = Estilo.columna(c);
        for (JSONObject f : e.fichas) {
            Celda fila = new Celda(f, true);
            fila.setOnClickListener(v -> e.crear.alternar(f));
            filasSelector.add(fila);
            LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1, -2);
            p.topMargin = dp(4);
            lista.addView(fila, p);
        }
        b.addTextChangedListener(new PantallaCrear.Cambio(() -> {
            String q = b.getText().toString().trim().toLowerCase(Locale.ROOT);
            for (Celda x : filasSelector) x.setVisibility(q.isEmpty() || x.ficha.optString("nombre").toLowerCase(Locale.ROOT).contains(q) ? View.VISIBLE : View.GONE);
            lista.post(() -> Rejilla.revisarLista(lista));
        }));
        // Las miniaturas de la lista se piden al acercarse a la pantalla, no todas al abrir.
        Rejilla.diferir(lista);
        LinearLayout botones = Estilo.fila(c);
        TextView listo = Estilo.boton(c, "Listo"), quitar = Estilo.secundarioChico(c, "Quitar todos");
        listo.setOnClickListener(v -> e.capas.cerrarHojas());
        quitar.setOnClickListener(v -> e.crear.quitarTodos());
        botones.addView(listo, new LinearLayout.LayoutParams(-2, -2));
        botones.addView(quitar, Estilo.margen(c, -2, -2, 0, 8));
        marcar();
        e.capas.alCerrarHojas(() -> { filasSelector.clear(); contadorSelector = null; });
        e.capas.hoja(cab, e.capas.espacio(10), b, e.capas.espacio(6), lista, e.capas.espacio(12), botones);
    }

    // Detalle --------------------------------------------------------------------------------------------

    private void detalle(JSONObject f) {
        ArrayList<View> v = new ArrayList<>();
        if (f.optInt("retrato_v") > 0) {
            ImageView r = new ImageView(c);
            r.setAdjustViewBounds(true);
            r.setScaleType(ImageView.ScaleType.FIT_CENTER);
            r.setClipToOutline(true);
            r.setBackground(Estilo.redondo(Color.rgb(0x1d, 0x1d, 0x2a), dp(14)));
            r.setMinimumHeight(dp(200));
            r.setMaxHeight(Math.round(c.getResources().getDisplayMetrics().heightPixels * .5f));
            e.img.en(r, e.retratoUrl(f, false), 1024, () -> { r.setMinimumHeight(0); if (r.getDrawable() != null) r.setBackground(null); });
            r.setOnLongClickListener(x -> { x.performHapticFeedback(HapticFeedbackConstants.LONG_PRESS); menuFicha(f); return true; });
            LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1, -2);
            r.setLayoutParams(p);
            v.add(r);
            v.add(e.capas.espacio(10));
        }
        v.add(Estilo.texto(c, f.optString("nombre"), 22, Estilo.TEXTO, Estilo.NEGRITA));
        String[][] bloques = {{"Identidad", f.optString("positivo")}, {"Ropa", f.optString("ropa")}, {"Trajes alternativos", f.optString("trajes")}, {"Prompt Danbooru (Anima)", f.optString("danbooru")},
                {"WAI / Illustrious", f.optString("illustrious")},
                {"Negativo", f.optString("negativo")}, {"Negativo de ropa", f.optString("ropa_negativo")}, {"LoRA", lorasTexto(f)}, {"Notas", f.optString("notas")}};
        for (String[] b : bloques) {
            if (b[1].trim().isEmpty()) continue;
            v.add(e.capas.espacio(8));
            v.add(Estilo.bloque(c, b[0], b[1]));
        }
        Capas.Flujo botones = new Capas.Flujo(c, dp(8));
        boolean dentro = e.crear.enCrear(f);
        TextView alternar = Estilo.boton(c, dentro ? "Quitar de Crear" : "Agregar a Crear");
        alternar.setOnClickListener(x -> { boolean agregar = !e.crear.enCrear(f); if (e.crear.alternar(f)) { e.capas.cerrarHojas(); if (agregar) e.mostrarVista("crear"); } });
        TextView solo = Estilo.secundarioChico(c, "Usar solo este");
        solo.setOnClickListener(x -> e.crear.usarSolo(f));
        TextView editar = Estilo.secundarioChico(c, "Editar");
        editar.setOnClickListener(x -> editar(f, null, null));
        TextView retrato = Estilo.secundarioChico(c, "Retrato…");
        retrato.setOnClickListener(x -> menuRetrato(f));
        TextView duplicar = Estilo.secundarioChico(c, "Duplicar");
        duplicar.setOnClickListener(x -> duplicar(f));
        TextView borrar = Estilo.secundarioChico(c, "Borrar");
        borrar.setTextColor(Estilo.PELIGRO_TEXTO);
        borrar.setOnClickListener(x -> borrar(f));
        for (TextView t : new TextView[]{alternar, solo, editar, retrato, duplicar, borrar}) botones.addView(t);
        v.add(e.capas.espacio(14));
        v.add(botones);
        e.capas.hoja(v.toArray(new View[0]));
    }

    private static String lorasTexto(JSONObject f) {
        JSONArray l = f.optJSONArray("loras");
        ArrayList<String> s = new ArrayList<>();
        if (l != null) for (int i = 0; i < l.length(); i++) {
            JSONObject x = l.optJSONObject(i);
            if (x == null) continue;
            String n = x.optString("nombre");
            s.add(n.substring(n.lastIndexOf('/') + 1) + " · " + PantallaCrear.numero(x.opt("fuerza")));
        }
        return PantallaCrear.join("\n", s);
    }

    private void menuRetrato(JSONObject f) {
        e.capas.menu("Retrato de " + f.optString("nombre"), new String[]{"🎨 Pintar uno nuevo desde la ficha", "📷 Foto del teléfono", "🖼 Desde la galería de la PC"}, null, i -> {
            if (i == 0) pintarRetrato(f);
            else if (i == 1) retratoDelTelefono(f);
            else retratoDesdeGaleria(f);
        });
    }

    /** Foto del teléfono → retrato de la ficha (reducida a 1024 px). */
    private void retratoDelTelefono(JSONObject f) {
        elegirFoto(jpeg -> subirRetrato(f.optString("id"), jpeg, () -> { e.capas.cerrarHojas(); e.tostada("Retrato actualizado."); }));
    }

    private void retratoDesdeGaleria(JSONObject f) {
        e.capas.cerrarHojas();
        e.galeria.elegir("Elegí el retrato de " + f.optString("nombre"), item -> retratoDeGaleria(f, item.optString("ruta"), true));
    }

    private void elegirFoto(Consumer<byte[]> listo) {
        e.inicio.elegirImagenNativa(datos -> {
            if (datos == null) return;
            byte[] jpeg = PantallaCrear.reducir(datos, 1024);
            if (jpeg == null) { e.tostada("No se pudo leer la imagen."); return; }
            listo.accept(jpeg);
        });
    }

    private void subirRetrato(String id, byte[] jpeg, Runnable listo) {
        e.api.postBytes("/api/personajes/retrato?id=" + EstudioNativo.enc(id), jpeg, "image/jpeg", (r, b, err) -> {
            if (err != null) { e.error(err); return; }
            e.cargarPersonajes(listo);
        });
    }

    private void duplicar(JSONObject f) {
        e.api.post("/api/personajes/duplicar", EstudioNativo.obj("id", f.optString("id")), (r, b, err) -> {
            if (err != null) { e.error(err); return; }
            e.capas.cerrarHojas();
            e.cargarPersonajes(() -> e.tostada("Ficha duplicada."));
        });
    }

    private void borrar(JSONObject f) {
        e.capas.confirmar("Borrar ficha", "Se borra «" + f.optString("nombre") + "» y su retrato.", "Borrar", true,
                () -> e.api.post("/api/personajes/borrar", EstudioNativo.obj("id", f.optString("id")), (r, b, err) -> {
                    if (err != null) { e.error(err); return; }
                    e.capas.cerrarHojas();
                    e.cargarPersonajes(() -> e.tostada("Ficha borrada."));
                }));
    }

    /** Mantener presionado el retrato de una ficha (grilla o detalle): todas sus acciones en un menú. */
    private void menuFicha(JSONObject f) {
        boolean dentro = e.crear.enCrear(f), con = f.optInt("retrato_v") > 0;
        boolean fija = fijadas().contains(f.optString("id"));
        String[] textos = {"👤 Ver ficha", con ? "🔍 Ver retrato" : null, "✏️ Editar", "🎨 Pintar retrato nuevo", "📷 Cambiar retrato: foto del teléfono",
                "🖼 Cambiar retrato: galería de la PC", dentro ? "➖ Quitar de Crear" : "➕ Agregar a Crear", "⭐ Usar solo este",
                "⧉ Duplicar", "🗑 Borrar", fija ? "📌 Quitar de fijados" : "📌 Fijar arriba", "📋 Copiar prompt"};
        // En pantalla: lo más usado arriba y Borrar siempre al final.
        int[] orden = {0, 1, 7, 6, 2, 10, 11, 3, 4, 5, 8, 9};
        String[] enOrden = new String[orden.length];
        boolean[] peligro = new boolean[orden.length];
        for (int k = 0; k < orden.length; k++) { enOrden[k] = textos[orden[k]]; peligro[k] = orden[k] == 9; }
        e.capas.menu(f.optString("nombre"), enOrden, peligro, k -> {
            e.capas.cerrarHoja();
            int i = orden[k];
            switch (i) {
                case 0: detalle(f); break;
                case 1: verRetrato(f); break;
                case 2: editar(f, null, null); break;
                case 3: pintarRetrato(f); break;
                case 4: retratoDelTelefono(f); break;
                case 5: retratoDesdeGaleria(f); break;
                case 6: { boolean agregar = !e.crear.enCrear(f); if (e.crear.alternar(f) && agregar) { e.capas.cerrarHojas(); e.mostrarVista("crear"); } break; }
                case 7: e.crear.usarSolo(f); break;
                case 8: duplicar(f); break;
                case 10: fijar(f); break;
                case 11: copiarPrompt(f); break;
                default: borrar(f);
            }
        });
    }

    /** Creador de retratos: la PC pinta varias opciones desde la ficha (rasgos, traje, personalidad) y se elige una. */
    private void pintarRetrato(JSONObject f) {
        e.capas.cerrarHojas();
        String id = f.optString("id");
        LinearLayout caja = Estilo.columna(c);
        caja.addView(Estilo.h3(c, "Retrato nuevo de " + f.optString("nombre")));
        TextView texto = Estilo.nota(c, "Preparando el motor…");
        texto.setTextSize(13);
        caja.addView(texto, Estilo.arriba(c, 8));
        FrameLayout barra = barra(0);
        caja.addView(barra, barra.getLayoutParams());
        ((LinearLayout.LayoutParams) barra.getLayoutParams()).topMargin = dp(8);
        LinearLayout opciones = Estilo.fila(c);
        caja.addView(opciones, Estilo.arriba(c, 12));
        TextView guardar = Estilo.boton(c, "Guardar el elegido");
        guardar.setEnabled(false);
        guardar.setAlpha(.45f);
        caja.addView(guardar, Estilo.arriba(c, 14));
        TextView cancelar = Estilo.secundario(c, "Cancelar");
        caja.addView(cancelar, Estilo.arriba(c, 8));
        int[] elegido = {-1}, trabajo = {0};
        cancelar.setOnClickListener(x -> {
            sondeoRetrato = null;
            e.api.post("/api/retratos/cancelar", new JSONObject(), (a, b, err) -> { });
            e.capas.cerrarHojas();
        });
        guardar.setOnClickListener(x -> {
            if (elegido[0] < 0) return;
            guardar.setEnabled(false);
            e.api.post("/api/retratos/guardar", EstudioNativo.obj("id", id, "n", elegido[0]), (r, b, err) -> {
                if (err != null) { guardar.setEnabled(true); e.error(err); return; }
                e.cargarPersonajes(() -> { e.capas.cerrarHojas(); e.tostada("Retrato actualizado; el anterior quedó guardado en la PC."); });
            });
        });
        e.capas.hoja(caja);
        e.api.post("/api/retratos/pintar", EstudioNativo.obj("ids", new JSONArray().put(id), "cantidad", 3), (res, b, err) -> {
            if (err != null) { texto.setText(err.getMessage()); return; }
            trabajo[0] = res.optInt("trabajo");
            sondeoRetrato = new Runnable() {
                @Override public void run() {
                    if (sondeoRetrato != this) return;
                    if (!caja.isAttachedToWindow()) { sondeoRetrato = null; return; }
                    e.api.get("/api/retratos/estado", (d, b2, err2) -> {
                        if (sondeoRetrato != this) return;
                        if (err2 != null) { texto.setText(err2.getMessage()); e.luego(this, 1500); return; }
                        int total = Math.max(1, d.optInt("total")), hechas = d.optInt("hechas");
                        anchoBarra(barra, hechas * 100 / total);
                        JSONArray errores = d.optJSONArray("errores");
                        texto.setText(errores != null && errores.length() > 0 ? errores.optString(0) : d.optString("texto"));
                        JSONArray fichas = d.optJSONArray("fichas");
                        int listas = fichas == null || fichas.length() == 0 ? 0 : fichas.optJSONObject(0).optInt("opciones");
                        for (int n = opciones.getChildCount(); n < listas; n++) {
                            final int numero = n;
                            ImageView v = new ImageView(c);
                            v.setScaleType(ImageView.ScaleType.CENTER_CROP);
                            v.setClipToOutline(true);
                            v.setBackground(Estilo.redondo(Color.rgb(0x1d, 0x1d, 0x2a), dp(10)));
                            v.setPadding(dp(3), dp(3), dp(3), dp(3));
                            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, dp(150), 1);
                            lp.setMargins(n == 0 ? 0 : dp(6), 0, 0, 0);
                            opciones.addView(v, lp);
                            e.img.en(v, "/api/retratos/imagen?id=" + EstudioNativo.enc(id) + "&n=" + n + "&t=" + trabajo[0], 512, null);
                            v.setOnClickListener(x -> {
                                elegido[0] = numero;
                                for (int k = 0; k < opciones.getChildCount(); k++)
                                    opciones.getChildAt(k).setBackground(Estilo.redondo(k == numero ? Estilo.VIOLETA : Color.rgb(0x1d, 0x1d, 0x2a), dp(10)));
                                guardar.setEnabled(true);
                                guardar.setAlpha(1f);
                            });
                        }
                        if (d.optBoolean("activo")) e.luego(this, 1200);
                        else {
                            sondeoRetrato = null;
                            if (listas > 0 && elegido[0] < 0) texto.setText("Tocá la opción que más te guste y guardala.");
                            cancelar.setText("Cerrar");
                        }
                    });
                }
            };
            e.luego(sondeoRetrato, 1000);
        });
    }

    private void verRetrato(JSONObject f) {
        ImageView r = new ImageView(c);
        r.setAdjustViewBounds(true);
        r.setScaleType(ImageView.ScaleType.FIT_CENTER);
        r.setClipToOutline(true);
        r.setBackground(Estilo.redondo(Color.rgb(0x1d, 0x1d, 0x2a), dp(14)));
        r.setMinimumHeight(dp(200));
        r.setMaxHeight(Math.round(c.getResources().getDisplayMetrics().heightPixels * .7f));
        r.setLayoutParams(new LinearLayout.LayoutParams(-1, -2));
        e.img.en(r, e.retratoUrl(f, false), 1024, () -> { r.setMinimumHeight(0); if (r.getDrawable() != null) r.setBackground(null); });
        r.setOnLongClickListener(x -> { x.performHapticFeedback(HapticFeedbackConstants.LONG_PRESS); menuFicha(f); return true; });
        e.capas.hoja(Estilo.texto(c, f.optString("nombre"), 18, Estilo.TEXTO, Estilo.NEGRITA), e.capas.espacio(10), r);
    }

    private void retratoDeGaleria(JSONObject f, String ruta, boolean volver) {
        e.api.post("/api/personajes/retrato-galeria", EstudioNativo.obj("id", f.optString("id"), "ruta", ruta), (r, b, err) -> {
            if (err != null) { e.error(err); return; }
            e.cargarPersonajes(() -> {
                e.tostada(volver ? "Retrato actualizado." : "Retrato de " + f.optString("nombre") + " actualizado.");
                if (volver) e.mostrarVista("personajes");
            });
        });
    }

    /** Visor → Más → Usar como retrato de… */
    void elegirFichaPara(JSONObject item) {
        EditText b = Estilo.buscador(c, "Buscar personaje");
        LinearLayout lista = Estilo.columna(c);
        Runnable pintar = () -> {
            for (int k = 0; k < lista.getChildCount(); k++)
                if (lista.getChildAt(k) instanceof Rejilla.Diferida) ((Rejilla.Diferida) lista.getChildAt(k)).liberar();
            lista.removeAllViews();
            String q = b.getText().toString().trim().toLowerCase(Locale.ROOT);
            int n = 0;
            for (JSONObject f : e.fichas) {
                if (!q.isEmpty() && !f.optString("nombre").toLowerCase(Locale.ROOT).contains(q)) continue;
                if (++n > 80) break;
                FilaRetrato fila = new FilaRetrato(f);
                fila.addView(Estilo.unaLinea(Estilo.texto(c, f.optString("nombre"), 14, Estilo.TEXTO, Estilo.NORMAL)), Estilo.peso(c, 10));
                fila.setOnClickListener(v -> { e.capas.cerrarHojas(); retratoDeGaleria(f, item.optString("ruta"), false); });
                LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1, -2);
                p.topMargin = dp(6);
                lista.addView(fila, p);
            }
        };
        b.addTextChangedListener(new PantallaCrear.Cambio(() -> { pintar.run(); lista.post(() -> Rejilla.revisarLista(lista)); }));
        pintar.run();
        Rejilla.diferir(lista);
        e.capas.hoja(Estilo.h3(c, "Usar como retrato de…"), e.capas.espacio(10), b, e.capas.espacio(8), lista);
    }

    // Editor ---------------------------------------------------------------------------------------------

    private static final String[][] CAMPOS = {{"nombre", "Nombre", "0"}, {"positivo", "Identidad (rasgos)", "3"}, {"ropa", "Ropa", "2"}, {"trajes", "Trajes alternativos (Escena · «Nombre: etiquetas» por línea)", "3"},
            {"danbooru", "Prompt Danbooru (Anima · se arma solo)", "2"}, {"negativo", "Negativo", "2"}, {"ropa_negativo", "Negativo de ropa", "2"}};

    /** Suma la primera LoRA de esa sección (WAI / Illustrious o el resto) que la ficha todavía no tenga. */
    private void agregarLora(ArrayList<JSONObject> loras, boolean wai, Runnable pintar) {
        HashSet<String> ya = new HashSet<>();
        for (JSONObject l : loras) ya.add(l.optString("nombre"));
        for (String n : e.loras) {
            if (ya.contains(n) || wai != "checkpoint".equals(e.familias.optString(n))) continue;
            loras.add(EstudioNativo.obj("nombre", n, "fuerza", 0.8));
            pintar.run();
            return;
        }
        e.tostada(wai ? "No hay más LoRA de Illustrious instaladas." : "No hay más LoRA instaladas.");
    }

    private void editar(JSONObject f, JSONObject fichaExpress, String retratoInicial) {
        JSONObject ficha;
        if (f != null) ficha = EstudioNativo.copia(f);
        else {
            ficha = EstudioNativo.obj("nombre", "", "positivo", "", "ropa", "", "trajes", "", "danbooru", "", "negativo", "", "ropa_negativo", "",
                    "loras", new JSONArray(), "notas", "");
            if (fichaExpress != null) for (Iterator<String> k = fichaExpress.keys(); k.hasNext(); ) { String n = k.next(); EstudioNativo.poner(ficha, n, fichaExpress.opt(n)); }
        }
        final ArrayList<JSONObject> loras = new ArrayList<>(EstudioNativo.lista(ficha.optJSONArray("loras")));
        // retrato nuevo: URL de Personaje express o foto del teléfono (se aplica al guardar)
        final String[] retrato = {retratoInicial == null ? "" : retratoInicial};
        final byte[][] foto = {null};
        final boolean conRetrato = f != null && f.optInt("retrato_v") > 0;
        LinearLayout vistaRetrato = Estilo.columna(c);
        Runnable[] pintarRetrato = new Runnable[1];
        Runnable[] menuEditor = new Runnable[1];
        pintarRetrato[0] = () -> {
            vistaRetrato.removeAllViews();
            boolean nuevo = foto[0] != null || !retrato[0].isEmpty();
            LinearLayout r = Estilo.fila(c);
            ImageView iv = new ImageView(c);
            boolean marco = foto[0] == null && retrato[0].isEmpty() && conRetrato;   // retrato de la PC: entero, con su neón
            iv.setScaleType(marco ? ImageView.ScaleType.FIT_CENTER : ImageView.ScaleType.CENTER_CROP);
            iv.setClipToOutline(!marco);
            iv.setBackground(marco ? null : Estilo.redondo(Estilo.ITEM, dp(10)));
            if (foto[0] != null) iv.setImageBitmap(Imagenes.decodificar(foto[0], dp(160)));
            else if (!retrato[0].isEmpty()) e.img.en(iv, imagenExpress(retrato[0], 160), dp(84), null);
            else if (conRetrato) e.img.en(iv, e.retratoUrl(f, true), dp(84), null);
            iv.setContentDescription("Cambiar retrato");
            iv.setOnClickListener(x -> menuEditor[0].run());
            iv.setOnLongClickListener(x -> { x.performHapticFeedback(HapticFeedbackConstants.LONG_PRESS); menuEditor[0].run(); return true; });
            r.addView(iv, new LinearLayout.LayoutParams(dp(80), dp(80)));
            LinearLayout textos = Estilo.columna(c);
            textos.addView(Estilo.nota(c, foto[0] != null ? (conRetrato ? "Foto nueva: reemplaza el retrato actual al guardar." : "Foto nueva: queda de retrato al guardar.")
                    : nuevo ? (conRetrato ? "Reemplaza el retrato actual al guardar." : "Retrato elegido en Personaje express.")
                    : conRetrato ? "Retrato actual." : "Sin retrato."));
            TextView cambiar = Estilo.secundarioChico(c, conRetrato || nuevo ? "Cambiar retrato…" : "Elegir retrato…");
            cambiar.setOnClickListener(x -> menuEditor[0].run());
            textos.addView(cambiar, Estilo.margen(c, -2, -2, 6, 0));
            r.addView(textos, Estilo.peso(c, 10));
            if (nuevo) {
                TextView quitar = Estilo.chico(c, "✕");
                quitar.setContentDescription("Descartar el retrato nuevo");
                quitar.setOnClickListener(v -> { retrato[0] = ""; foto[0] = null; pintarRetrato[0].run(); });
                r.addView(quitar, Estilo.margen(c, -2, -2, 0, 10));
            }
            LinearLayout.LayoutParams p = Estilo.arriba(c, 4);
            p.bottomMargin = dp(8);
            vistaRetrato.addView(r, p);
        };
        pintarRetrato[0].run();

        final java.util.HashMap<String, EditText> campos = new java.util.HashMap<>();
        ArrayList<View> v = new ArrayList<>();
        v.add(Estilo.h3(c, f != null ? "Editar ficha" : "Nueva ficha"));
        v.add(e.capas.espacio(8));
        v.add(vistaRetrato);
        TextView buscarLora = Estilo.secundarioChico(c, "🔎 Buscar LoRA…");
        LinearLayout.LayoutParams pb = new LinearLayout.LayoutParams(-2, -2);
        pb.topMargin = dp(4);
        buscarLora.setLayoutParams(pb);
        v.add(buscarLora);
        for (String[] k : CAMPOS) {
            int filas = Integer.parseInt(k[2]);
            EditText campo = filas == 0 ? Estilo.campo(c, "", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_WORDS) : Estilo.area(c, "", filas);
            campo.setText(ficha.optString(k[0]));
            campos.put(k[0], campo);
            v.add(etiqueta(k[1]));
            v.add(campo);
        }
        v.add(etiqueta("LoRA (Anima)"));
        LinearLayout lorasCaja = Estilo.columna(c), lorasWai = Estilo.columna(c);
        v.add(lorasCaja);
        Runnable[] pintarLoras = new Runnable[1];
        pintarLoras[0] = () -> {
            lorasCaja.removeAllViews();
            lorasWai.removeAllViews();
            for (JSONObject l : new ArrayList<>(loras)) {
                // una sola lista en la ficha; en pantalla, cada LoRA en la sección de su familia
                boolean wai = "checkpoint".equals(e.familias.optString(l.optString("nombre")));
                LinearLayout fila = Estilo.fila(c);
                Selector s = new Selector(c, e.capas).titulo("LoRA");
                ArrayList<String[]> ops = new ArrayList<>();
                ArrayList<String> nombres = new ArrayList<>(e.loras);
                String actual = l.optString("nombre");
                if (!actual.isEmpty() && !nombres.contains(actual)) nombres.add(actual);
                for (String n : nombres) {
                    String fam = e.familias.optString(n, "");
                    if (wai != "checkpoint".equals(fam)) continue;
                    ops.add(new String[]{n, PantallaCrear.nombreLora(n) + (fam.isEmpty() ? "" : " · " + fam)});
                }
                s.opciones(ops);
                s.poner(actual);
                s.alCambiar(x -> EstudioNativo.poner(l, "nombre", x));
                fila.addView(s, new LinearLayout.LayoutParams(0, -2, 1));
                EditText fuerza = Estilo.numero(c, "", true);
                fuerza.setText(PantallaCrear.numero(l.opt("fuerza")));
                fuerza.setGravity(Gravity.CENTER);
                fuerza.addTextChangedListener(new PantallaCrear.Cambio(() -> {
                    double d;
                    try { d = Double.parseDouble(fuerza.getText().toString()); } catch (Exception x) { d = 0; }
                    EstudioNativo.poner(l, "fuerza", d);
                }));
                fila.addView(fuerza, Estilo.margen(c, dp(76), -2, 0, 6));
                TextView quitar = Estilo.chico(c, "✕");
                quitar.setOnClickListener(x -> { loras.remove(l); pintarLoras[0].run(); });
                fila.addView(quitar, Estilo.margen(c, dp(38), dp(46), 0, 6));
                LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1, -2);
                p.bottomMargin = dp(6);
                (wai ? lorasWai : lorasCaja).addView(fila, p);
            }
        };
        pintarLoras[0].run();
        TextView agregar = Estilo.chico(c, "+ Agregar LoRA");
        agregar.setOnClickListener(x -> agregarLora(loras, false, pintarLoras[0]));
        agregar.setLayoutParams(new LinearLayout.LayoutParams(-2, -2));
        v.add(agregar);
        v.add(e.capas.espacio(16));
        v.add(Estilo.h3(c, "WAI / Illustrious"));
        v.add(Estilo.nota(c, "Se usa sola al elegir WAI en Crear. Si borrás las etiquetas, se arman de nuevo al guardar."));
        EditText wai = Estilo.area(c, "", 3);
        wai.setText(ficha.optString("illustrious"));
        campos.put("illustrious", wai);
        v.add(etiqueta("Etiquetas"));
        v.add(wai);
        v.add(etiqueta("LoRA para WAI / Illustrious"));
        v.add(lorasWai);
        TextView agregarWai = Estilo.chico(c, "+ Agregar LoRA");
        agregarWai.setOnClickListener(x -> agregarLora(loras, true, pintarLoras[0]));
        agregarWai.setLayoutParams(new LinearLayout.LayoutParams(-2, -2));
        v.add(agregarWai);
        v.add(e.capas.espacio(8));
        EditText notas = Estilo.area(c, "", 2);
        notas.setText(ficha.optString("notas"));
        campos.put("notas", notas);
        v.add(etiqueta("Notas"));
        v.add(notas);
        TextView mensaje = Estilo.texto(c, "", 14, Estilo.ERROR, Estilo.NORMAL);
        v.add(e.capas.espacio(8));
        v.add(mensaje);
        LinearLayout botones = Estilo.fila(c);
        TextView guardar = Estilo.boton(c, "Guardar"), cancelar = Estilo.secundario(c, "Cancelar");
        botones.addView(guardar, new LinearLayout.LayoutParams(-2, -2));
        botones.addView(cancelar, Estilo.margen(c, -2, -2, 0, 8));
        v.add(e.capas.espacio(12));
        v.add(botones);

        buscarLora.setOnClickListener(x -> abrirExpress(campos.get("nombre").getText().toString().trim(), (encontrada, url) -> {
            for (String k : new String[]{"nombre", "positivo", "ropa", "danbooru"}) {
                EditText campo = campos.get(k);
                if (campo.getText().toString().trim().isEmpty() && !encontrada.optString(k).isEmpty()) campo.setText(encontrada.optString(k));
            }
            ArrayList<String> presentes = new ArrayList<>();
            for (JSONObject l : loras) presentes.add(l.optString("nombre"));
            for (JSONObject l : EstudioNativo.lista(encontrada.optJSONArray("loras")))
                if (!presentes.contains(l.optString("nombre"))) loras.add(EstudioNativo.obj("nombre", l.optString("nombre"), "fuerza", l.opt("fuerza")));
            ArrayList<String> n = new ArrayList<>();
            if (!notas.getText().toString().trim().isEmpty()) n.add(notas.getText().toString().trim());
            if (!encontrada.optString("notas").isEmpty()) n.add(encontrada.optString("notas"));
            notas.setText(PantallaCrear.join("\n\n", n));
            if (url != null && !url.isEmpty() && !(f != null && f.optInt("retrato_v") > 0) && retrato[0].isEmpty()) retrato[0] = url;
            pintarLoras[0].run();
            pintarRetrato[0].run();
        }, true));
        cancelar.setOnClickListener(x -> e.capas.cerrarHoja());
        // después(ficha guardada): lo que sigue al guardar (abrir la galería para elegir el retrato)
        Consumer<Consumer<JSONObject>> guardarFicha = despues -> {
            for (java.util.Map.Entry<String, EditText> k : campos.entrySet()) EstudioNativo.poner(ficha, k.getKey(), k.getValue().getText().toString());
            JSONArray l = new JSONArray();
            for (JSONObject y : loras) if (!y.optString("nombre").isEmpty()) l.put(y);
            EstudioNativo.poner(ficha, "loras", l);
            Estilo.habilitar(guardar, false);
            e.api.post("/api/personajes/guardar", EstudioNativo.obj("ficha", ficha), (r, b, err) -> {
                if (err != null) { Estilo.habilitar(guardar, true); mensaje.setText(err.getMessage()); return; }
                JSONObject guardada = r.optJSONObject("ficha");
                String id = guardada == null ? f == null ? "" : f.optString("id") : guardada.optString("id");
                Runnable fin = () -> {
                    e.capas.cerrarHojas();
                    if (despues != null && guardada != null) e.cargarPersonajes(() -> despues.accept(guardada));
                    else e.cargarPersonajes(null);
                };
                if (foto[0] != null) {
                    e.api.postBytes("/api/personajes/retrato?id=" + EstudioNativo.enc(id), foto[0], "image/jpeg", (r2, b2, err2) -> {
                        fin.run();
                        e.capas.tostada(err2 == null ? "Ficha guardada con el retrato nuevo." : "Ficha guardada sin retrato: " + err2.getMessage(), 4000);
                    });
                } else if (!retrato[0].isEmpty()) {
                    e.api.post("/api/express/retrato", EstudioNativo.obj("id", id, "url", retrato[0]), (r2, b2, err2) -> {
                        fin.run();
                        e.capas.tostada(err2 == null ? "Ficha guardada." : "Ficha guardada sin retrato: " + err2.getMessage(), 4000);
                    });
                } else { fin.run(); if (despues == null) e.tostada("Ficha guardada."); }
            });
        };
        guardar.setOnClickListener(x -> guardarFicha.accept(null));
        menuEditor[0] = () -> {
            boolean nuevo = foto[0] != null || !retrato[0].isEmpty();
            e.capas.menu("Retrato", new String[]{"📷 Foto del teléfono", "🖼 Desde la galería de la PC (guarda la ficha primero)",
                    nuevo ? "↺ Descartar el retrato nuevo" : null}, null, i -> {
                e.capas.cerrarHoja();
                if (i == 0) elegirFoto(jpeg -> { foto[0] = jpeg; retrato[0] = ""; pintarRetrato[0].run(); });
                else if (i == 1) guardarFicha.accept(guardada -> e.galeria.elegir("Elegí el retrato de " + guardada.optString("nombre"),
                        item -> retratoDeGaleria(guardada, item.optString("ruta"), true)));
                else { foto[0] = null; retrato[0] = ""; pintarRetrato[0].run(); }
            });
        };
        e.capas.hoja(v.toArray(new View[0]));
    }

    private TextView etiqueta(String t) {
        TextView l = Estilo.texto(c, t, 13.5f, Estilo.SUAVE, Estilo.MEDIA);
        l.setPadding(0, dp(10), 0, dp(4));
        return l;
    }

    // Personaje express ----------------------------------------------------------------------------------

    static String imagenExpress(String url, int ancho) { return "/api/express/imagen?url=" + EstudioNativo.enc(url) + "&w=" + ancho; }

    static String tamanoTexto(long b) {
        if (b <= 0) return "";
        if (b >= 1073741824L) return String.format(Locale.ROOT, "%.1f GB", b / 1073741824.0);
        if (b >= 1048576L) return Math.round(b / 1048576.0) + " MB";
        return Math.max(1, Math.round(b / 1024.0)) + " KB";
    }

    private static String unirNoVacios(String sep, String... p) {
        ArrayList<String> l = new ArrayList<>();
        for (String s : p) if (s != null && !s.isEmpty()) l.add(s);
        return PantallaCrear.join(sep, l);
    }

    /** Abre Personaje express. listo(ficha, urlRetrato) recibe la ficha armada por la PC. */
    private void abrirExpress(String consultaInicial, BiConsumer<JSONObject, String> listo, boolean completando) {
        SharedPreferences prefs = e.prefs;
        JSONObject guardadas;
        try { guardadas = new JSONObject(prefs.getString("express", "{}")); } catch (Exception x) { guardadas = new JSONObject(); }
        LinearLayout caja = Estilo.columna(c);
        EditText consulta = Estilo.buscador(c, "Nombre del personaje");
        consulta.setText(consultaInicial == null ? "" : consultaInicial);
        final Runnable[] alElegir = {null};
        View sugerencias = Sugerencias.enganchar(e, consulta, nombre -> { if (alElegir[0] != null) alElegir[0].run(); });
        Selector familia = new Selector(c, e.capas).titulo("Familia");
        ArrayList<String[]> fo = new ArrayList<>();
        fo.add(new String[]{"", "Anima e WAI / Illustrious"});
        fo.add(new String[]{"anima", "Solo Anima"});
        fo.add(new String[]{"checkpoint", "Solo WAI / Illustrious"});
        familia.opciones(fo);
        familia.poner(guardadas.optString("familia", ""));
        String[][] fuentes = {{"civitai", "Civitai"}, {"huggingface", "Hugging Face"}, {"loraai", "LoRA AI"}};
        JSONArray elegidasAntes = guardadas.optJSONArray("fuentes");
        ArrayList<CheckBox> marcas = new ArrayList<>();
        for (String[] f : fuentes) {
            boolean si = elegidasAntes == null;
            if (elegidasAntes != null) for (int i = 0; i < elegidasAntes.length(); i++) si |= f[0].equals(elegidasAntes.optString(i));
            CheckBox m = Estilo.interruptor(c, f[1], si);
            m.setTag(f[0]);
            marcas.add(m);
        }
        TextView estado = Estilo.nota(c, "");
        estado.setTextSize(13);
        LinearLayout lista = Estilo.columna(c);
        final int[] turno = {0};
        final ArrayList<JSONObject> resultados = new ArrayList<>();
        Runnable[] busqueda = new Runnable[1];
        java.util.function.Consumer<JSONObject>[] detalle = new java.util.function.Consumer[1];

        Runnable buscarAhora = () -> {
            String texto = consulta.getText().toString().trim();
            if (texto.isEmpty()) { consulta.requestFocus(); return; }
            JSONArray elegidas = new JSONArray();
            for (CheckBox m : marcas) if (m.isChecked()) elegidas.put(m.getTag());
            prefs.edit().putString("express", EstudioNativo.obj("familia", familia.valor(), "fuentes", elegidas).toString()).apply();
            int t = ++turno[0];
            estado.setTextColor(Estilo.SUAVE);
            estado.setText("Buscando en la PC…");
            lista.removeAllViews();
            lista.addView(barra(-1), Estilo.arriba(c, 8));
            e.capas.ocultarTeclado();
            e.api.post("/api/express/buscar", EstudioNativo.obj("consulta", texto, "familia", familia.valor(), "fuentes", elegidas), (r, b, err) -> {
                if (t != turno[0]) return;
                lista.removeAllViews();
                if (err != null) { estado.setTextColor(Estilo.ERROR); estado.setText(err.getMessage()); return; }
                resultados.clear();
                resultados.addAll(EstudioNativo.lista(r.optJSONArray("resultados")));
                ArrayList<String> partes = new ArrayList<>();
                partes.add(resultados.isEmpty() ? "Sin LoRA compatibles." : resultados.size() + " LoRA compatibles.");
                if (!r.optBoolean("clave")) partes.add("Sin clave de Civitai en la PC: algunas descargas la piden.");
                JSONObject errores = r.optJSONObject("errores");
                if (errores != null) for (Iterator<String> k = errores.keys(); k.hasNext(); ) { String n = k.next(); partes.add(n + ": " + errores.optString(n)); }
                estado.setText(PantallaCrear.join(" ", partes));
                for (JSONObject x : resultados) lista.addView(itemExpress(x, () -> detalle[0].accept(x)), Estilo.arriba(c, 6));
                JSONObject paginas = r.optJSONObject("paginas");
                String tensor = paginas == null ? "" : paginas.optString("Tensor.Art", "");
                if (!tensor.isEmpty()) {
                    TextView o = Estilo.opcion(c, "Buscar en Tensor.Art (abre el navegador)", false);
                    o.setOnClickListener(x -> e.inicio.abrirUrlNativa(tensor));
                    lista.addView(o);
                }
            });
        };

        busqueda[0] = () -> {
            caja.removeAllViews();
            caja.addView(Estilo.h3(c, completando ? "Buscar LoRA" : "Personaje express"));
            TextView n = Estilo.nota(c, "La PC busca la LoRA, la descarga a ComfyUI y arma la ficha. Después podés revisarla antes de guardar.");
            n.setTextSize(13);
            caja.addView(n, Estilo.arriba(c, 6));
            LinearLayout f = Estilo.fila(c);
            quitarPadre(consulta);
            f.addView(consulta, new LinearLayout.LayoutParams(0, -2, 1));
            TextView buscar = Estilo.botonChico(c, "Buscar");
            buscar.setOnClickListener(x -> buscarAhora.run());
            f.addView(buscar, Estilo.margen(c, -2, -2, 0, 8));
            caja.addView(f, Estilo.arriba(c, 10));
            quitarPadre(sugerencias);
            caja.addView(sugerencias, Estilo.arriba(c, 8));
            quitarPadre(familia);
            caja.addView(familia, Estilo.arriba(c, 8));
            Capas.Flujo m = new Capas.Flujo(c, dp(10));
            for (CheckBox x : marcas) { quitarPadre(x); m.addView(x); }
            caja.addView(m, Estilo.arriba(c, 6));
            quitarPadre(estado);
            caja.addView(estado, Estilo.arriba(c, 6));
            quitarPadre(lista);
            caja.addView(lista, Estilo.arriba(c, 4));
        };
        consulta.setOnEditorActionListener((x, a, ev) -> { buscarAhora.run(); return true; });
        alElegir[0] = buscarAhora;

        detalle[0] = r -> {
            caja.removeAllViews();
            final String[] retrato = {r.optJSONArray("imagenes") != null && r.optJSONArray("imagenes").length() > 0 ? r.optJSONArray("imagenes").optString(0) : ""};
            TextView volver = Estilo.chico(c, "‹ Resultados");
            volver.setOnClickListener(x -> busqueda[0].run());
            caja.addView(volver, new LinearLayout.LayoutParams(-2, -2));
            caja.addView(Estilo.h3(c, r.optString("nombre")), Estilo.arriba(c, 10));
            TextView nota = Estilo.nota(c, unirNoVacios(" · ", r.optString("fuente_nombre"), r.optString("base"),
                    r.optString("version").isEmpty() ? "" : "versión " + r.optString("version"),
                    r.optString("autor").isEmpty() ? "" : "por " + r.optString("autor"), tamanoTexto(r.optLong("tamano"))));
            nota.setTextSize(13);
            caja.addView(nota, Estilo.arriba(c, 6));
            if (r.optBoolean("instalada")) {
                TextView ok = Estilo.nota(c, "✓ Ya está instalada en la PC: no se descarga de nuevo.");
                ok.setTextColor(Estilo.OK);
                caja.addView(ok, Estilo.arriba(c, 6));
            }
            if (!r.optString("archivo").isEmpty()) caja.addView(Estilo.bloque(c, "Archivo", r.optString("archivo")), Estilo.arriba(c, 8));
            if (!r.optString("activacion").isEmpty()) caja.addView(Estilo.bloque(c, "Activación", r.optString("activacion")), Estilo.arriba(c, 8));
            JSONArray imgs = r.optJSONArray("imagenes");
            if (imgs != null && imgs.length() > 0) {
                caja.addView(etiqueta("Retrato (tocá para elegir o quitar)"));
                Rejilla g = new Rejilla(c, 90, 6, 4f / 3f);
                ArrayList<FrameLayout> botones = new ArrayList<>();
                for (int i = 0; i < imgs.length(); i++) {
                    String url = imgs.optString(i);
                    FrameLayout b = new FrameLayout(c);
                    b.setClipToOutline(true);
                    b.setBackground(Estilo.redondo(Color.rgb(0x1a, 0x1a, 0x26), dp(6)));
                    ImageView iv = new ImageView(c);
                    iv.setScaleType(ImageView.ScaleType.CENTER_CROP);
                    e.img.en(iv, imagenExpress(url, 320), 320, null);
                    b.addView(iv, new FrameLayout.LayoutParams(-1, -1));
                    TextView marca = Estilo.texto(c, "✓", 13, Color.WHITE, Estilo.NORMAL);
                    marca.setGravity(Gravity.CENTER);
                    marca.setBackground(Estilo.redondo(Estilo.VIOLETA, dp(10)));
                    FrameLayout.LayoutParams pm = new FrameLayout.LayoutParams(dp(20), dp(20));
                    pm.leftMargin = dp(6);
                    pm.topMargin = dp(4);
                    b.addView(marca, pm);
                    b.setTag(url);
                    b.setClickable(true);
                    b.setOnClickListener(x -> {
                        retrato[0] = retrato[0].equals(url) ? "" : url;
                        for (FrameLayout o : botones) marcarRetrato(o, retrato[0]);
                    });
                    botones.add(b);
                    g.addView(b);
                    marcarRetrato(b, retrato[0]);
                }
                caja.addView(g, Estilo.arriba(c, 2));
            }
            LinearLayout bot = Estilo.fila(c);
            TextView crear = Estilo.boton(c, completando ? "Completar ficha" : "Crear ficha");
            TextView pagina = Estilo.secundarioChico(c, "Página");
            pagina.setOnClickListener(x -> e.inicio.abrirUrlNativa(r.optString("pagina")));
            bot.addView(crear, new LinearLayout.LayoutParams(-2, -2));
            if (!r.optString("pagina").isEmpty()) bot.addView(pagina, Estilo.margen(c, -2, -2, 0, 8));
            caja.addView(bot, Estilo.arriba(c, 14));
            crear.setOnClickListener(x -> crearExpress(caja, r, retrato[0], consulta.getText().toString().trim(), listo, () -> detalle[0].accept(r)));
        };

        busqueda[0].run();
        e.capas.alCerrarHojas(this::pararExpress);
        e.capas.hoja(caja);
        if (!consulta.getText().toString().trim().isEmpty()) buscarAhora.run();
    }

    private void marcarRetrato(FrameLayout b, String elegido) {
        boolean si = elegido.equals(b.getTag());
        b.getChildAt(1).setVisibility(si ? View.VISIBLE : View.GONE);
        b.setForeground(si ? Estilo.borde(Color.TRANSPARENT, Estilo.VIOLETA, dp(3), dp(6)) : null);
    }

    private static void quitarPadre(View v) {
        if (v.getParent() instanceof android.view.ViewGroup) ((android.view.ViewGroup) v.getParent()).removeView(v);
    }

    private LinearLayout itemExpress(JSONObject r, Runnable tocar) {
        LinearLayout f = Estilo.fila(c);
        f.setPadding(dp(8), dp(8), dp(8), dp(8));
        f.setClickable(true);
        f.setBackground(Estilo.tocable(Estilo.borde(Color.rgb(0x1a, 0x1a, 0x26), Estilo.BORDE, dp(1), dp(12)), dp(12)));
        JSONArray imgs = r.optJSONArray("imagenes");
        if (imgs != null && imgs.length() > 0) {
            ImageView iv = new ImageView(c);
            iv.setScaleType(ImageView.ScaleType.CENTER_CROP);
            iv.setClipToOutline(true);
            iv.setBackground(Estilo.redondo(Estilo.ITEM, dp(8)));
            e.img.en(iv, imagenExpress(imgs.optString(0), 128), 144, null);
            f.addView(iv, new LinearLayout.LayoutParams(dp(56), dp(72)));
        } else {
            TextView t = Estilo.texto(c, "?", 20, Color.rgb(0x55, 0x55, 0x55), Estilo.NORMAL);
            t.setGravity(Gravity.CENTER);
            t.setBackground(Estilo.redondo(Color.rgb(0x1d, 0x1d, 0x2a), dp(8)));
            f.addView(t, new LinearLayout.LayoutParams(dp(56), dp(72)));
        }
        LinearLayout t = Estilo.columna(c);
        t.addView(Estilo.unaLinea(Estilo.texto(c, r.optString("nombre"), 14, Estilo.TEXTO, Estilo.SEMI)));
        t.addView(Estilo.texto(c, unirNoVacios(" · ", "anima".equals(r.optString("familia")) ? "Anima" : "WAI / Illustrious",
                r.optString("base"), r.optString("fuente_nombre"), tamanoTexto(r.optLong("tamano"))), 12, Estilo.SUAVE, Estilo.NORMAL), Estilo.arriba(c, 2));
        if (r.optBoolean("instalada")) t.addView(Estilo.texto(c, "✓ Instalada en la PC", 12, Estilo.OK, Estilo.NORMAL), Estilo.arriba(c, 2));
        f.addView(t, Estilo.peso(c, 10));
        f.setOnClickListener(v -> tocar.run());
        return f;
    }

    /** Barra de progreso: avance < 0 = indeterminada (brillo que corre). */
    private FrameLayout barra(int avance) {
        FrameLayout b = new FrameLayout(c);
        b.setBackground(Estilo.redondo(Color.rgb(0x22, 0x22, 0x32), dp(3)));
        b.setClipToOutline(true);
        View relleno = new View(c);
        relleno.setBackground(Estilo.grad(c, dp(3)));
        b.addView(relleno, new FrameLayout.LayoutParams(avance < 0 ? dp(90) : 0, -1));
        b.setLayoutParams(new LinearLayout.LayoutParams(-1, dp(6)));
        if (avance < 0) b.post(() -> {
            android.animation.ObjectAnimator a = android.animation.ObjectAnimator.ofFloat(relleno, "translationX", -dp(90), b.getWidth());
            a.setDuration(1200);
            a.setRepeatCount(android.animation.ValueAnimator.INFINITE);
            if (relleno.isAttachedToWindow()) a.start();
            // Sin esto seguía animando para siempre con la hoja ya cerrada: procesador y batería, y la vista retenida.
            relleno.addOnAttachStateChangeListener(new View.OnAttachStateChangeListener() {
                @Override public void onViewAttachedToWindow(View v) { a.start(); }
                @Override public void onViewDetachedFromWindow(View v) { a.cancel(); }
            });
        });
        return b;
    }

    private void anchoBarra(FrameLayout b, int pct) {
        View r = b.getChildAt(0);
        FrameLayout.LayoutParams p = (FrameLayout.LayoutParams) r.getLayoutParams();
        p.width = Math.round(b.getWidth() * Math.max(0, Math.min(100, pct)) / 100f);
        r.setLayoutParams(p);
    }

    private void crearExpress(LinearLayout caja, JSONObject r, String retrato, String consulta, BiConsumer<JSONObject, String> listo, Runnable volver) {
        caja.removeAllViews();
        caja.addView(Estilo.h3(c, r.optString("nombre")));
        TextView texto = Estilo.nota(c, "Preparando…");
        texto.setTextSize(13);
        caja.addView(texto, Estilo.arriba(c, 8));
        FrameLayout barra = barra(0);
        caja.addView(barra, barra.getLayoutParams());
        ((LinearLayout.LayoutParams) barra.getLayoutParams()).topMargin = dp(8);
        TextView error = Estilo.texto(c, "", 14, Estilo.ERROR, Estilo.NORMAL);
        caja.addView(error, Estilo.arriba(c, 8));
        TextView cancelar = Estilo.secundario(c, "Cancelar");
        caja.addView(cancelar, Estilo.margen(c, -2, -2, 12, 0));
        cancelar.setOnClickListener(x -> {
            pararExpress();
            e.api.post("/api/express/cancelar", new JSONObject(), (a, b, err) -> { });
            volver.run();
        });
        e.api.post("/api/express/crear", EstudioNativo.obj("id", r.opt("id"), "consulta", consulta, "retrato", retrato), (res, b, err) -> {
            if (err != null) { error.setText(err.getMessage()); return; }
            sondeoExpress = new Runnable() {
                @Override public void run() {
                    if (sondeoExpress != this) return;
                    e.api.get("/api/express/estado", (d, b2, err2) -> {
                        if (sondeoExpress != this) return;
                        if (err2 != null) { texto.setText(err2.getMessage()); e.luego(this, 800); return; }
                        String fase = d.optString("fase");
                        if ("descargando".equals(fase)) {
                            long total = d.optLong("total"), avance = d.optLong("avance");
                            anchoBarra(barra, total > 0 ? (int) Math.min(100, avance * 100 / total) : 0);
                            texto.setText("Descargando la LoRA en la PC… " + tamanoTexto(avance) + (total > 0 ? " de " + tamanoTexto(total) : ""));
                        } else if ("armando".equals(fase)) {
                            anchoBarra(barra, 100);
                            texto.setText("Armando la ficha y el prompt Danbooru…");
                        } else if ("listo".equals(fase)) {
                            sondeoExpress = null;
                            e.api.get("/api/loras", (l, b3, err3) -> {
                                if (err3 == null) {
                                    EstudioNativo.llenar(e.loras, l.optJSONArray("loras"));
                                    if (l.optJSONObject("familias") != null) e.familias = l.optJSONObject("familias");
                                }
                                e.capas.alCerrarHojas(null);
                                e.capas.cerrarHoja();
                                JSONObject ficha = d.optJSONObject("ficha") == null ? new JSONObject() : d.optJSONObject("ficha");
                                e.main.postDelayed(() -> listo.accept(ficha, d.optString("retrato", "")), 220);
                            });
                            return;
                        } else if ("error".equals(fase)) {
                            sondeoExpress = null;
                            error.setText(d.optString("error"));
                            texto.setText("");
                            return;
                        } else { sondeoExpress = null; return; }
                        e.luego(this, 800);
                    });
                }
            };
            sondeoExpress.run();
        });
    }

    private void pararExpress() { sondeoExpress = null; }

    void cerrar() { pararExpress(); }

    @SuppressWarnings("unused")
    private static List<String> nada() { return null; }
}
