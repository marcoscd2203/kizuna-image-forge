package studio.nuevo;

import android.content.Context;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.text.InputType;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.VelocityTracker;
import android.view.View;
import android.view.ViewConfiguration;
import android.view.ViewGroup;
import android.view.animation.DecelerateInterpolator;
import android.view.animation.PathInterpolator;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.util.ArrayList;
import java.util.List;
import java.util.function.Consumer;

/** Hojas inferiores apilables, tostadas y diálogos de confirmación (como .hoja y .tostada de la web). */
final class Capas extends FrameLayout {
    private static final PathInterpolator ENTRA = new PathInterpolator(.2f, .85f, .25f, 1f);
    private static final PathInterpolator SALE = new PathInterpolator(.4f, 0f, 1f, 1f);
    private final Context c;
    private final View fondo;
    private final Hoja hoja;
    private final LinearLayout contenido;
    private final TextView tostada;
    private final ArrayList<List<View>> pila = new ArrayList<>();
    private Runnable alCerrar;
    private boolean saliendo;
    private long tostadaHasta;
    private int margenInferior;

    Capas(Context c) {
        super(c);
        this.c = c;
        setClipChildren(false);
        fondo = new View(c);
        fondo.setBackgroundColor(Color.argb(140, 0, 0, 0));
        fondo.setVisibility(GONE);
        fondo.setOnClickListener(v -> cerrarHojas());
        addView(fondo, new LayoutParams(-1, -1));

        hoja = new Hoja(c);
        hoja.setVisibility(GONE);
        hoja.setFillViewport(false);
        hoja.setOverScrollMode(OVER_SCROLL_NEVER);
        hoja.setVerticalScrollBarEnabled(false);
        GradientDrawable f = new GradientDrawable();
        float r = Estilo.dp(c, 20);
        f.setCornerRadii(new float[]{r, r, r, r, 0, 0, 0, 0});
        f.setColor(Estilo.HOJA);
        f.setStroke(Estilo.dp(c, 1), Estilo.BORDE2);
        hoja.setBackground(f);
        hoja.setClipToOutline(true);
        LinearLayout interior = Estilo.columna(c);
        interior.setPadding(Estilo.dp(c, 16), Estilo.dp(c, 8), Estilo.dp(c, 16), Estilo.dp(c, 20));
        View asa = new View(c);
        asa.setBackground(Estilo.redondo(Color.rgb(0x3a, 0x3a, 0x4d), Estilo.dp(c, 4)));
        LinearLayout.LayoutParams pa = new LinearLayout.LayoutParams(Estilo.dp(c, 40), Estilo.dp(c, 4));
        pa.gravity = Gravity.CENTER_HORIZONTAL;
        pa.topMargin = Estilo.dp(c, 4);
        pa.bottomMargin = Estilo.dp(c, 12);
        interior.addView(asa, pa);
        contenido = Estilo.columna(c);
        interior.addView(contenido, new LinearLayout.LayoutParams(-1, -2));
        hoja.addView(interior, new ScrollView.LayoutParams(-1, -2));
        LayoutParams ph = new LayoutParams(-1, -2, Gravity.BOTTOM);
        addView(hoja, ph);

        tostada = Estilo.texto(c, "", 14, Estilo.TEXTO, Estilo.NORMAL);
        tostada.setPadding(Estilo.dp(c, 16), Estilo.dp(c, 10), Estilo.dp(c, 16), Estilo.dp(c, 10));
        tostada.setBackground(Estilo.borde(Color.rgb(0x24, 0x24, 0x3a), Estilo.BORDE2, Estilo.dp(c, 1), Estilo.dp(c, 12)));
        tostada.setElevation(Estilo.dp(c, 8));
        tostada.setGravity(Gravity.CENTER);
        tostada.setMaxWidth((int) (c.getResources().getDisplayMetrics().widthPixels * 0.9f));
        tostada.setVisibility(GONE);
        addView(tostada, new LayoutParams(-2, -2, Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL));
        margenTostada(Estilo.dp(c, 64 + 14));
    }

    /** Distancia de la tostada al borde inferior (encima de la barra de pestañas). */
    void margenTostada(int px) {
        margenInferior = px;
        LayoutParams p = (LayoutParams) tostada.getLayoutParams();
        p.bottomMargin = px;
        tostada.setLayoutParams(p);
    }

    boolean hojaAbierta() { return hoja.getVisibility() == VISIBLE && !saliendo; }

    /** Abre una hoja con este contenido; si ya hay una abierta, la apila (Atrás vuelve a la anterior). */
    void hoja(View... vistas) {
        ocultarTeclado();
        if (saliendo) { hoja.animate().cancel(); fondo.animate().cancel(); terminarSalida(); }
        boolean nueva = hoja.getVisibility() != VISIBLE;
        if (!nueva) {
            ArrayList<View> previas = new ArrayList<>();
            for (int i = 0; i < contenido.getChildCount(); i++) previas.add(contenido.getChildAt(i));
            pila.add(previas);
            cambiarContenido(vistas, 1);
            return;
        }
        poner(vistas);
        hoja.setVisibility(VISIBLE);
        fondo.setVisibility(VISIBLE);
        hoja.scrollTo(0, 0);
        fondo.animate().cancel();
        fondo.setAlpha(0);
        fondo.animate().alpha(1).setDuration(220).start();
        hoja.animate().cancel();
        hoja.setTranslationY(getResources().getDisplayMetrics().heightPixels);
        hoja.post(() -> {
            hoja.setTranslationY(hoja.getHeight());
            hoja.animate().translationY(0).setDuration(300).setInterpolator(ENTRA).start();
        });
    }

    /**
     * Cambia el contenido de la hoja abierta (apilar o volver): el contenido se desliza hacia el lado
     * y la hoja acompaña el cambio de alto en lugar de saltar.
     */
    private void cambiarContenido(View[] vistas, int lado) {
        int antes = hoja.getHeight();
        poner(vistas);
        hoja.scrollTo(0, 0);
        contenido.animate().cancel();
        contenido.setAlpha(0f);
        contenido.setTranslationX(lado * Estilo.dp(c, 28));
        contenido.animate().alpha(1).translationX(0).setDuration(240).setInterpolator(ENTRA).start();
        hoja.post(() -> {
            int ahora = hoja.getHeight();
            if (antes <= 0 || ahora == antes || saliendo) return;
            // La hoja está anclada abajo: si crece, el borde de arriba sube suave en lugar de saltar.
            if (ahora < antes) return;
            hoja.animate().cancel();
            hoja.setTranslationY(ahora - antes);
            hoja.animate().translationY(0).setDuration(260).setInterpolator(ENTRA).start();
        });
    }

    void alCerrarHojas(Runnable r) { alCerrar = r; }

    private void poner(View... vistas) {
        contenido.removeAllViews();
        for (View v : vistas) {
            if (v == null) continue;
            if (v.getParent() instanceof ViewGroup) ((ViewGroup) v.getParent()).removeView(v);
            ViewGroup.LayoutParams p = v.getLayoutParams();
            contenido.addView(v, p instanceof LinearLayout.LayoutParams ? p : new LinearLayout.LayoutParams(-1, -2));
        }
    }

    /** Cierra la hoja de arriba: vuelve a la anterior o baja la hoja. */
    void cerrarHoja() {
        ocultarTeclado();
        if (!pila.isEmpty()) {
            List<View> previas = pila.remove(pila.size() - 1);
            cambiarContenido(previas.toArray(new View[0]), -1);
            return;
        }
        bajarHoja(200);
    }

    /** Baja la hoja desde donde esté (también si se la venía arrastrando). */
    private void bajarHoja(long ms) {
        if (hoja.getVisibility() != VISIBLE || saliendo) return;
        saliendo = true;
        hoja.animate().cancel();
        fondo.animate().cancel();
        hoja.animate().translationY(Math.max(hoja.getHeight(), 1)).setDuration(ms).setInterpolator(SALE)
                .withEndAction(this::terminarSalida).start();
        fondo.animate().alpha(0).setDuration(ms).start();
    }

    void cerrarHojas() { pila.clear(); cerrarHoja(); }

    private void terminarSalida() {
        saliendo = false;
        hoja.setTranslationY(0);
        contenido.setAlpha(1f);
        contenido.setTranslationX(0);
        hoja.setVisibility(GONE);
        fondo.setVisibility(GONE);
        contenido.removeAllViews();
        pila.clear();
        Runnable r = alCerrar;
        alCerrar = null;
        if (r != null) r.run();
    }

    void ocultarTeclado() {
        InputMethodManager imm = (InputMethodManager) c.getSystemService(Context.INPUT_METHOD_SERVICE);
        if (imm != null) imm.hideSoftInputFromWindow(getWindowToken(), 0);
    }

    // Tostadas ---------------------------------------------------------------------------------------------

    void tostada(String texto) { tostada(texto, 2600); }

    void tostada(String texto, int ms) {
        if (texto == null || texto.isEmpty()) return;
        ponerTostada(texto, ms, null);
    }

    /** Tostada con una acción tocable (p. ej. «Deshacer»); dura más para dar tiempo a tocarla. */
    void tostada(String texto, String accion, Runnable alTocar) {
        android.text.SpannableStringBuilder sb = new android.text.SpannableStringBuilder(texto).append("   ");
        int ini = sb.length();
        sb.append(accion);
        sb.setSpan(new android.text.style.ForegroundColorSpan(Estilo.VIOLETA_CLARO), ini, sb.length(), 0);
        sb.setSpan(new android.text.style.StyleSpan(android.graphics.Typeface.BOLD), ini, sb.length(), 0);
        ponerTostada(sb, 5200, alTocar);
    }

    private void ponerTostada(CharSequence texto, int ms, Runnable alTocar) {
        tostada.setText(texto);
        if (alTocar == null) { tostada.setOnClickListener(null); tostada.setClickable(false); }
        else tostada.setOnClickListener(v -> {
            tostadaHasta = 0;
            tostada.setOnClickListener(null);
            tostada.setClickable(false);
            tostada.animate().alpha(0).setDuration(150).withEndAction(() -> tostada.setVisibility(GONE)).start();
            alTocar.run();
        });
        tostadaHasta = System.currentTimeMillis() + ms;
        tostada.bringToFront();
        tostada.animate().cancel();
        if (tostada.getVisibility() != VISIBLE) {
            tostada.setVisibility(VISIBLE);
            tostada.setAlpha(0f);
            tostada.setTranslationY(Estilo.dp(c, 10));
            tostada.setScaleX(.96f);
            tostada.setScaleY(.96f);
        }
        tostada.animate().alpha(1).translationY(0).scaleX(1).scaleY(1).setDuration(200)
                .setInterpolator(new DecelerateInterpolator()).start();
        postDelayed(() -> {
            if (System.currentTimeMillis() < tostadaHasta) return;
            tostada.animate().alpha(0).translationY(Estilo.dp(c, 6)).setDuration(180).withEndAction(() -> {
                if (System.currentTimeMillis() >= tostadaHasta) tostada.setVisibility(GONE);
            }).start();
        }, ms + 20);
    }

    // Diálogos ---------------------------------------------------------------------------------------------

    void confirmar(String titulo, String texto, String accion, boolean peligro, Runnable si) {
        TextView t = Estilo.texto(c, titulo, 18, Estilo.TEXTO, Estilo.NEGRITA);
        TextView n = Estilo.nota(c, texto);
        n.setTextSize(14);
        LinearLayout botones = Estilo.fila(c);
        TextView ok = peligro ? Estilo.peligro(c, accion) : Estilo.boton(c, accion);
        TextView no = Estilo.secundario(c, "Cancelar");
        botones.addView(ok, new LinearLayout.LayoutParams(-2, -2));
        botones.addView(no, Estilo.margen(c, -2, -2, 0, 8));
        ok.setOnClickListener(v -> { cerrarHoja(); si.run(); });
        no.setOnClickListener(v -> cerrarHoja());
        hoja(t, espacio(10), n, espacio(12), botones);
    }

    /** Como confirmar (acción de peligro), con una casilla desmarcada; {@code detalle} se ve solo al marcarla. */
    void confirmarConCasilla(String titulo, String texto, String casilla, String detalle, String accion, Consumer<Boolean> si) {
        TextView t = Estilo.texto(c, titulo, 18, Estilo.TEXTO, Estilo.NEGRITA);
        TextView n = Estilo.nota(c, texto);
        n.setTextSize(14);
        android.widget.CheckBox marca = Estilo.interruptor(c, casilla, false);
        TextView d = Estilo.nota(c, detalle);
        d.setTextColor(Estilo.PELIGRO_TEXTO);
        d.setVisibility(View.GONE);
        marca.setOnCheckedChangeListener((v, si2) -> d.setVisibility(si2 ? View.VISIBLE : View.GONE));
        LinearLayout botones = Estilo.fila(c);
        TextView ok = Estilo.peligro(c, accion), no = Estilo.secundario(c, "Cancelar");
        botones.addView(ok, new LinearLayout.LayoutParams(-2, -2));
        botones.addView(no, Estilo.margen(c, -2, -2, 0, 8));
        ok.setOnClickListener(v -> { boolean m = marca.isChecked(); cerrarHoja(); si.accept(m); });
        no.setOnClickListener(v -> cerrarHoja());
        hoja(t, espacio(10), n, espacio(10), marca, d, espacio(12), botones);
    }

    /** Como confirmarConCasilla, con opciones de una sola elección (la primera ya marcada); sin opciones o sin casilla no se ven. */
    void confirmarConOpciones(String titulo, String texto, String[] opciones, String detalleOpciones, String casilla,
                              String detalle, String accion, java.util.function.BiConsumer<Integer, Boolean> si) {
        TextView t = Estilo.texto(c, titulo, 18, Estilo.TEXTO, Estilo.NEGRITA);
        TextView n = Estilo.nota(c, texto);
        n.setTextSize(14);
        android.widget.RadioGroup grupo = null;
        TextView nota = null;
        if (opciones.length > 0) {
            grupo = new android.widget.RadioGroup(c);
            for (int i = 0; i < opciones.length; i++) {
                android.widget.RadioButton b = new android.widget.RadioButton(c);
                b.setId(i + 1);
                b.setText(opciones[i]);
                b.setTextColor(Estilo.TEXTO);
                b.setTextSize(14);
                b.setButtonTintList(new android.content.res.ColorStateList(
                        new int[][]{{android.R.attr.state_checked}, {}}, new int[]{Estilo.VIOLETA, Estilo.SUAVE}));
                b.setMinHeight(Estilo.dp(c, 44));
                grupo.addView(b, new android.widget.RadioGroup.LayoutParams(-1, -2));
            }
            grupo.check(1);
            nota = Estilo.nota(c, detalleOpciones);
        }
        android.widget.CheckBox marca = casilla == null ? null : Estilo.interruptor(c, casilla, false);
        TextView d = casilla == null ? null : Estilo.nota(c, detalle);
        if (marca != null) {
            d.setTextColor(Estilo.PELIGRO_TEXTO);
            d.setVisibility(View.GONE);
            marca.setOnCheckedChangeListener((v, si2) -> d.setVisibility(si2 ? View.VISIBLE : View.GONE));
        }
        LinearLayout botones = Estilo.fila(c);
        TextView ok = Estilo.peligro(c, accion), no = Estilo.secundario(c, "Cancelar");
        botones.addView(ok, new LinearLayout.LayoutParams(-2, -2));
        botones.addView(no, Estilo.margen(c, -2, -2, 0, 8));
        final android.widget.RadioGroup elegidas = grupo;
        ok.setOnClickListener(v -> {
            int i = elegidas == null ? -1 : elegidas.getCheckedRadioButtonId() - 1;
            boolean m = marca != null && marca.isChecked();
            cerrarHoja();
            si.accept(i, m);
        });
        no.setOnClickListener(v -> cerrarHoja());
        hoja(t, espacio(10), n, grupo == null ? null : espacio(8), grupo, nota, marca == null ? null : espacio(10), marca, d,
                espacio(12), botones);
    }

    void pedirTexto(String titulo, String valor, String accion, List<String> sugerencias, Consumer<String> listo) {
        pedirTexto(titulo, valor, accion, sugerencias, null, listo);
    }

    /** {@code debajo} arma una vista que va justo debajo del campo (p. ej. el autocompletado de nombres). */
    void pedirTexto(String titulo, String valor, String accion, List<String> sugerencias,
                    java.util.function.Function<EditText, View> debajo, Consumer<String> listo) {
        TextView t = Estilo.texto(c, titulo, 18, Estilo.TEXTO, Estilo.NEGRITA);
        EditText campo = Estilo.campo(c, "", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        campo.setText(valor == null ? "" : valor);
        campo.setSelection(campo.getText().length());
        campo.setImeOptions(EditorInfo.IME_ACTION_DONE);
        Flujo chips = null;
        if (sugerencias != null && !sugerencias.isEmpty()) {
            chips = new Flujo(c, Estilo.dp(c, 6));
            for (String s : sugerencias) {
                TextView chip = Estilo.chip(c, s.isEmpty() ? "(principal)" : s, false);
                chip.setOnClickListener(v -> { campo.setText(s); campo.setSelection(s.length()); });
                chips.addView(chip);
            }
        }
        LinearLayout botones = Estilo.fila(c);
        TextView ok = Estilo.boton(c, accion), no = Estilo.secundario(c, "Cancelar");
        botones.addView(ok, new LinearLayout.LayoutParams(-2, -2));
        botones.addView(no, Estilo.margen(c, -2, -2, 0, 8));
        Runnable aceptar = () -> { String v = campo.getText().toString().trim(); cerrarHoja(); listo.accept(v); };
        ok.setOnClickListener(v -> aceptar.run());
        no.setOnClickListener(v -> cerrarHoja());
        campo.setOnEditorActionListener((v, a, e) -> { aceptar.run(); return true; });
        View extra = debajo == null ? null : debajo.apply(campo);
        hoja(t, espacio(10), campo, extra == null ? null : espacio(8), extra, chips == null ? null : espacio(8), chips, espacio(12), botones);
        campo.postDelayed(() -> {
            campo.requestFocus();
            InputMethodManager imm = (InputMethodManager) c.getSystemService(Context.INPUT_METHOD_SERVICE);
            if (imm != null) imm.showSoftInput(campo, 0);
        }, 320);
    }

    /** Menú de opciones (.opcion) en una hoja con título. */
    void menu(String titulo, String[] textos, boolean[] peligro, Consumer<Integer> elegido) {
        ArrayList<View> vistas = new ArrayList<>();
        if (titulo != null) { vistas.add(Estilo.texto(c, titulo, 18, Estilo.TEXTO, Estilo.NEGRITA)); vistas.add(espacio(6)); }
        for (int i = 0; i < textos.length; i++) {
            if (textos[i] == null) continue;
            final int n = i;
            TextView o = Estilo.opcion(c, textos[i], peligro != null && peligro[i]);
            o.setOnClickListener(v -> { Vibra.toque(v); elegido.accept(n); });
            vistas.add(o);
        }
        hoja(vistas.toArray(new View[0]));
    }

    View espacio(float alto) {
        View v = new View(c);
        v.setLayoutParams(new LinearLayout.LayoutParams(1, Estilo.dp(c, alto)));
        return v;
    }

    /** ScrollView de la hoja: como mucho el 88 % del alto disponible. */
    private final class Hoja extends ScrollView {
        private final int umbral;
        private float y0, x0;
        private boolean arrastrando;
        private VelocityTracker vel;

        Hoja(Context c) { super(c); umbral = ViewConfiguration.get(c).getScaledTouchSlop(); }

        @Override public boolean onInterceptTouchEvent(MotionEvent ev) {
            if (saliendo) return true;
            switch (ev.getActionMasked()) {
                case MotionEvent.ACTION_DOWN:
                    y0 = ev.getRawY(); x0 = ev.getRawX();
                    arrastrando = false;
                    break;
                case MotionEvent.ACTION_MOVE: {
                    float dy = ev.getRawY() - y0, dx = ev.getRawX() - x0;
                    if (!arrastrando && getScrollY() <= 0 && dy > umbral * 1.5f && dy > Math.abs(dx) * 1.4f) {
                        arrastrando = true;
                        y0 = ev.getRawY();
                        animate().cancel();
                        ocultarTeclado();
                        return true;
                    }
                    break;
                }
                default: break;
            }
            return !arrastrando ? super.onInterceptTouchEvent(ev) : true;
        }

        @Override public boolean onTouchEvent(MotionEvent ev) {
            if (!arrastrando) {
                if (ev.getActionMasked() == MotionEvent.ACTION_MOVE && getScrollY() <= 0 && ev.getRawY() - y0 > umbral * 1.5f
                        && !canScrollVertically(-1)) {
                    arrastrando = true;
                    y0 = ev.getRawY();
                    animate().cancel();
                } else return super.onTouchEvent(ev);
            }
            if (vel == null) vel = VelocityTracker.obtain();
            vel.addMovement(ev);
            float dy = Math.max(0, ev.getRawY() - y0);
            switch (ev.getActionMasked()) {
                case MotionEvent.ACTION_MOVE:
                    setTranslationY(dy);
                    fondo.setAlpha(1f - Math.min(1f, dy / Math.max(1f, getHeight())) * .9f);
                    return true;
                case MotionEvent.ACTION_UP:
                case MotionEvent.ACTION_CANCEL: {
                    arrastrando = false;
                    vel.computeCurrentVelocity(1000);
                    float vy = vel.getYVelocity();
                    vel.recycle();
                    vel = null;
                    boolean lanzar = vy > Estilo.dp(c, 900);
                    if (ev.getActionMasked() == MotionEvent.ACTION_UP && (dy > getHeight() * .25f || lanzar) && vy > -Estilo.dp(c, 300)) {
                        pila.clear();
                        long ms = lanzar ? 160 : 210;
                        bajarHoja(ms);
                    } else {
                        animate().translationY(0).setDuration(260).setInterpolator(ENTRA).start();
                        fondo.animate().alpha(1).setDuration(200).start();
                    }
                    return true;
                }
                default: return true;
            }
        }

        @Override protected void onMeasure(int w, int h) {
            int disponible = MeasureSpec.getSize(h);
            int max = (int) ((disponible > 0 ? disponible : getResources().getDisplayMetrics().heightPixels) * 0.88f);
            super.onMeasure(w, MeasureSpec.makeMeasureSpec(max, MeasureSpec.AT_MOST));
        }
    }

    /** Fila que se parte en varias líneas (flex-wrap) para chips. */
    static final class Flujo extends ViewGroup {
        private final int hueco;
        Flujo(Context c, int hueco) { super(c); this.hueco = hueco; }

        @Override protected void onMeasure(int wSpec, int hSpec) {
            int ancho = MeasureSpec.getSize(wSpec);
            int x = 0, y = 0, altoFila = 0;
            for (int i = 0; i < getChildCount(); i++) {
                View v = getChildAt(i);
                if (v.getVisibility() == GONE) continue;
                v.measure(MeasureSpec.makeMeasureSpec(ancho, MeasureSpec.AT_MOST), MeasureSpec.makeMeasureSpec(0, MeasureSpec.UNSPECIFIED));
                if (x > 0 && x + v.getMeasuredWidth() > ancho) { x = 0; y += altoFila + hueco; altoFila = 0; }
                x += v.getMeasuredWidth() + hueco;
                altoFila = Math.max(altoFila, v.getMeasuredHeight());
            }
            setMeasuredDimension(ancho, y + altoFila);
        }

        @Override protected void onLayout(boolean cambio, int l, int t, int r, int b) {
            int ancho = r - l, x = 0, y = 0, altoFila = 0;
            for (int i = 0; i < getChildCount(); i++) {
                View v = getChildAt(i);
                if (v.getVisibility() == GONE) continue;
                if (x > 0 && x + v.getMeasuredWidth() > ancho) { x = 0; y += altoFila + hueco; altoFila = 0; }
                v.layout(x, y, x + v.getMeasuredWidth(), y + v.getMeasuredHeight());
                x += v.getMeasuredWidth() + hueco;
                altoFila = Math.max(altoFila, v.getMeasuredHeight());
            }
        }
    }
}
