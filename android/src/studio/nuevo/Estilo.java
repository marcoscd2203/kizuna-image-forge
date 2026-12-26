package studio.nuevo;

import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.ColorFilter;
import android.graphics.DashPathEffect;
import android.graphics.LinearGradient;
import android.graphics.Outline;
import android.graphics.Paint;
import android.graphics.PixelFormat;
import android.graphics.RectF;
import android.graphics.Shader;
import android.graphics.Typeface;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.graphics.drawable.StateListDrawable;
import android.text.InputType;
import android.text.TextUtils;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewOutlineProvider;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

/** Paleta, tipografía y componentes de la interfaz (los mismos valores que app.css de la 1.45). */
final class Estilo {
    private Estilo() { }

    static final int FONDO = Color.rgb(0x0e, 0x0e, 0x14);
    static final int TARJETA = Color.rgb(0x17, 0x17, 0x1f);
    static final int BORDE = Color.rgb(0x2c, 0x2c, 0x39);
    static final int BORDE2 = Color.rgb(0x3a, 0x3a, 0x4a);
    static final int TEXTO = Color.rgb(0xec, 0xec, 0xf3);
    static final int SUAVE = Color.rgb(0x9a, 0x9a, 0xab);
    static final int ESTADO = Color.rgb(0xcf, 0xcf, 0xdb);
    static final int VIOLETA = Color.rgb(0x8b, 0x5c, 0xf6);
    static final int VIOLETA_CLARO = Color.rgb(0xa7, 0x8b, 0xfa);
    static final int LILA = Color.rgb(0xc4, 0xb5, 0xfd);
    static final int ROSA = Color.rgb(0xec, 0x48, 0x99);
    static final int CIAN = Color.rgb(0x22, 0xd3, 0xee);
    static final int OK = Color.rgb(0x3f, 0xb9, 0x50);
    /** El programa de PC está abierto y el motor apagado: no es una falla. */
    static final int AZUL = Color.rgb(0x58, 0xa6, 0xff);
    static final int ORO = Color.rgb(0xe3, 0xb3, 0x41);
    static final int ERROR = Color.rgb(0xf8, 0x51, 0x49);
    static final int SUPERFICIE2 = Color.rgb(0x21, 0x21, 0x2c);
    static final int CHICO_FONDO = Color.rgb(0x1c, 0x1c, 0x28);
    static final int ITEM = Color.rgb(0x1b, 0x1b, 0x27);
    static final int HOJA = Color.rgb(0x13, 0x13, 0x1c);
    static final int NAV = Color.rgb(0x10, 0x10, 0x18);
    static final int LINEA = Color.rgb(0x1f, 0x1f, 0x2c);
    static final int PELIGRO_TEXTO = Color.rgb(0xfe, 0xca, 0xca);
    static final int PELIGRO_FONDO = Color.rgb(0x3a, 0x16, 0x20);

    static final Typeface NORMAL = Typeface.create(Typeface.SANS_SERIF, 400, false);
    static final Typeface MEDIA = Typeface.create(Typeface.SANS_SERIF, 500, false);
    static final Typeface SEMI = Typeface.create(Typeface.SANS_SERIF, 600, false);
    static final Typeface FUERTE = Typeface.create(Typeface.SANS_SERIF, 650, false);
    static final Typeface NEGRITA = Typeface.create(Typeface.SANS_SERIF, 700, false);

    static int dp(Context c, float v) { return Math.round(v * c.getResources().getDisplayMetrics().density); }

    static int alfa(int color, float a) { return Color.argb(Math.round(a * 255), Color.red(color), Color.green(color), Color.blue(color)); }

    // Fondos ---------------------------------------------------------------------------------------------

    static GradientDrawable redondo(int color, float radio) {
        GradientDrawable d = new GradientDrawable();
        d.setColor(color);
        d.setCornerRadius(radio);
        return d;
    }

    static GradientDrawable borde(int color, int borde, int ancho, float radio) {
        GradientDrawable d = redondo(color, radio);
        d.setStroke(ancho, borde);
        return d;
    }

    static GradientDrawable punteado(int color, int borde, int ancho, float radio, float trazo) {
        GradientDrawable d = redondo(color, radio);
        d.setStroke(ancho, borde, trazo, trazo * 0.75f);
        return d;
    }

    /** Toque: onda violeta suave sobre el fondo, como :active de la web. */
    static Drawable tocable(Drawable fondo, float radio) {
        GradientDrawable mascara = redondo(Color.WHITE, radio);
        return new RippleDrawable(ColorStateList.valueOf(alfa(VIOLETA, 0.22f)), fondo, mascara);
    }

    /** linear-gradient(120deg, violeta, rosa) con esquinas redondeadas. */
    static final class Degradado extends Drawable {
        private final Paint pintura = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final RectF caja = new RectF();
        private final int[] colores;
        private final float[] posiciones;
        private final float angulo;
        private float radio;
        private int alfa = 255;

        Degradado(float anguloCss, float radio, int... colores) {
            this.angulo = anguloCss;
            this.radio = radio;
            this.colores = colores;
            this.posiciones = null;
        }

        void radio(float r) { radio = r; invalidateSelf(); }

        @Override protected void onBoundsChange(android.graphics.Rect b) {
            caja.set(b);
            double a = Math.toRadians(angulo);
            float dx = (float) Math.sin(a), dy = (float) -Math.cos(a);
            float largo = Math.abs(b.width() * dx) + Math.abs(b.height() * dy);
            float cx = b.exactCenterX(), cy = b.exactCenterY();
            pintura.setShader(new LinearGradient(cx - dx * largo / 2, cy - dy * largo / 2, cx + dx * largo / 2, cy + dy * largo / 2,
                    colores, posiciones, Shader.TileMode.CLAMP));
        }

        @Override public void draw(Canvas canvas) { pintura.setAlpha(alfa); canvas.drawRoundRect(caja, radio, radio, pintura); }
        @Override public void setAlpha(int a) { alfa = a; invalidateSelf(); }
        @Override public void setColorFilter(ColorFilter f) { pintura.setColorFilter(f); }
        @Override public int getOpacity() { return PixelFormat.TRANSLUCENT; }
        @Override public void getOutline(Outline o) { o.setRoundRect(getBounds(), radio); }
    }

    static Degradado grad(Context c, float radio) { return new Degradado(120, radio, VIOLETA, ROSA); }

    /** Borde de 1 dp punteado o continuo, dibujado sobre cualquier fondo. */
    static final class Recuadro extends Drawable {
        private final Paint linea = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint relleno = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final RectF caja = new RectF();
        private final float radio;

        Recuadro(int fondo, int borde, float ancho, float radio, float trazo) {
            this.radio = radio;
            relleno.setColor(fondo);
            linea.setColor(borde);
            linea.setStyle(Paint.Style.STROKE);
            linea.setStrokeWidth(ancho);
            if (trazo > 0) linea.setPathEffect(new DashPathEffect(new float[]{trazo, trazo * 0.7f}, 0));
        }

        @Override protected void onBoundsChange(android.graphics.Rect b) {
            float m = linea.getStrokeWidth() / 2;
            caja.set(b.left + m, b.top + m, b.right - m, b.bottom - m);
        }
        @Override public void draw(Canvas canvas) {
            canvas.drawRoundRect(caja, radio, radio, relleno);
            canvas.drawRoundRect(caja, radio, radio, linea);
        }
        @Override public void setAlpha(int a) { }
        @Override public void setColorFilter(ColorFilter f) { }
        @Override public int getOpacity() { return PixelFormat.TRANSLUCENT; }
    }

    /** Sombra de color (box-shadow de la web) usando la elevación del sistema. */
    static void sombra(View v, int color, float elevacion, float radio) {
        v.setOutlineProvider(new ViewOutlineProvider() {
            @Override public void getOutline(View view, Outline outline) {
                outline.setRoundRect(0, 0, view.getWidth(), view.getHeight(), radio);
            }
        });
        v.setElevation(elevacion);
        v.setOutlineSpotShadowColor(color);
        v.setOutlineAmbientShadowColor(color);
    }

    /** Achica el control al tocarlo (transform: scale en :active). */
    static void presionable(View v, float escala) {
        v.setOnTouchListener((vista, e) -> {
            if (!vista.isEnabled()) return false;
            if (e.getActionMasked() == MotionEvent.ACTION_DOWN) vista.animate().scaleX(escala).scaleY(escala).setDuration(90).start();
            else if (e.getActionMasked() == MotionEvent.ACTION_UP || e.getActionMasked() == MotionEvent.ACTION_CANCEL)
                vista.animate().scaleX(1).scaleY(1).setDuration(140).start();
            return false;
        });
    }

    // Texto ------------------------------------------------------------------------------------------------

    static TextView texto(Context c, CharSequence valor, float tam, int color, Typeface tipo) {
        TextView t = new TextView(c);
        t.setText(valor);
        t.setTextSize(TypedValue.COMPLEX_UNIT_SP, tam);
        t.setTextColor(color);
        t.setTypeface(tipo);
        t.setIncludeFontPadding(false);
        t.setLineSpacing(0, 1.12f);
        return t;
    }

    static TextView nota(Context c, CharSequence valor) {
        TextView t = texto(c, valor, 12, SUAVE, NORMAL);
        t.setLineSpacing(0, 1.25f);
        return t;
    }

    static TextView unaLinea(TextView t) {
        t.setSingleLine(true);
        t.setEllipsize(TextUtils.TruncateAt.END);
        return t;
    }

    /** .titulo-pagina h1 */
    static TextView tituloPagina(Context c, String valor) {
        TextView t = texto(c, valor, 26, TEXTO, NEGRITA);
        t.setLetterSpacing(-0.02f);
        return t;
    }

    /** .campo-titulo: etiqueta de sección de 15 sp en Crear. */
    static TextView campoTitulo(Context c, String valor) { return texto(c, valor, 15, TEXTO, FUERTE); }

    /** h3 de tarjeta. */
    static TextView h3(Context c, String valor) { return texto(c, valor, 16, TEXTO, NEGRITA); }

    // Botones ----------------------------------------------------------------------------------------------

    /** .boton: degradado violeta → rosa, 14 dp de radio, texto blanco 600. */
    static TextView boton(Context c, String valor) {
        TextView b = base(c, valor, 15, Color.WHITE, SEMI);
        b.setPadding(dp(c, 16), dp(c, 13), dp(c, 16), dp(c, 13));
        b.setBackground(tocable(grad(c, dp(c, 14)), dp(c, 14)));
        return b;
    }

    /** .boton.chico (píldora con degradado). */
    static TextView botonChico(Context c, String valor) {
        TextView b = base(c, valor, 14, Color.WHITE, SEMI);
        b.setPadding(dp(c, 14), dp(c, 9), dp(c, 14), dp(c, 9));
        b.setBackground(tocable(grad(c, dp(c, 999)), dp(c, 999)));
        return b;
    }

    /** .boton.secundario */
    static TextView secundario(Context c, String valor) {
        TextView b = base(c, valor, 15, TEXTO, MEDIA);
        b.setPadding(dp(c, 16), dp(c, 13), dp(c, 16), dp(c, 13));
        b.setBackground(tocable(borde(SUPERFICIE2, BORDE, dp(c, 1), dp(c, 14)), dp(c, 14)));
        return b;
    }

    /** .boton.secundario.chico */
    static TextView secundarioChico(Context c, String valor) {
        TextView b = base(c, valor, 14, TEXTO, MEDIA);
        b.setPadding(dp(c, 12), dp(c, 9), dp(c, 12), dp(c, 9));
        b.setBackground(tocable(borde(SUPERFICIE2, BORDE, dp(c, 1), dp(c, 12)), dp(c, 12)));
        return b;
    }

    /** .boton.peligro */
    static TextView peligro(Context c, String valor) {
        TextView b = base(c, valor, 15, PELIGRO_TEXTO, SEMI);
        b.setPadding(dp(c, 16), dp(c, 13), dp(c, 16), dp(c, 13));
        b.setBackground(tocable(redondo(PELIGRO_FONDO, dp(c, 14)), dp(c, 14)));
        return b;
    }

    /** .chico: botón chico de borde fino. */
    static TextView chico(Context c, String valor) {
        TextView b = base(c, valor, 13, TEXTO, NORMAL);
        b.setPadding(dp(c, 10), dp(c, 6), dp(c, 10), dp(c, 6));
        b.setBackground(tocable(borde(CHICO_FONDO, BORDE, dp(c, 1), dp(c, 10)), dp(c, 10)));
        return b;
    }

    static TextView chicoPeligro(Context c, String valor) {
        TextView b = chico(c, valor);
        b.setTextColor(PELIGRO_TEXTO);
        return b;
    }

    /** .chip / .chip-opcion */
    static TextView chip(Context c, String valor, boolean activa) {
        TextView b = base(c, valor, 13.5f, activa ? Color.WHITE : TEXTO, activa ? FUERTE : NORMAL);
        b.setGravity(Gravity.START | Gravity.CENTER_VERTICAL);
        b.setPadding(dp(c, 13), dp(c, 8), dp(c, 13), dp(c, 8));
        b.setBackground(tocable(activa ? grad(c, dp(c, 999)) : borde(SUPERFICIE2, BORDE2, dp(c, 1), dp(c, 999)), dp(c, 999)));
        presionable(b, 0.95f);
        return b;
    }

    /** Cambia un chip ya creado entre activo e inactivo, con el mismo aspecto que chip(). */
    static void marcarChip(TextView b, boolean activa) {
        Context c = b.getContext();
        b.setTextColor(activa ? Color.WHITE : TEXTO);
        b.setTypeface(activa ? FUERTE : NORMAL);
        b.setBackground(tocable(activa ? grad(c, dp(c, 999)) : borde(SUPERFICIE2, BORDE2, dp(c, 1), dp(c, 999)), dp(c, 999)));
    }

    /** .opcion: fila de menú de hoja. */
    static TextView opcion(Context c, String valor, boolean peligro) {
        TextView b = texto(c, valor, 15, peligro ? ERROR : TEXTO, NORMAL);
        b.setPadding(dp(c, 4), dp(c, 13), dp(c, 4), dp(c, 13));
        b.setBackground(tocable(new Linea(LINEA, dp(c, 1)), 0));
        b.setClickable(true);
        return b;
    }

    private static TextView base(Context c, String valor, float tam, int color, Typeface tipo) {
        TextView b = texto(c, valor, tam, color, tipo);
        b.setGravity(Gravity.CENTER);
        b.setClickable(true);
        b.setFocusable(true);
        b.setSingleLine(true);
        b.setEllipsize(TextUtils.TruncateAt.END);
        return b;
    }

    /** Opacidad .45 cuando está deshabilitado. */
    static void habilitar(View v, boolean si) {
        v.setEnabled(si);
        v.setAlpha(si ? 1f : 0.45f);
    }

    /** Línea inferior de 1 dp (border-bottom). */
    static final class Linea extends Drawable {
        private final Paint p = new Paint();
        private final int alto;
        Linea(int color, int alto) { p.setColor(color); this.alto = alto; }
        @Override public void draw(Canvas canvas) {
            android.graphics.Rect b = getBounds();
            canvas.drawRect(b.left, b.bottom - alto, b.right, b.bottom, p);
        }
        @Override public void setAlpha(int a) { }
        @Override public void setColorFilter(ColorFilter f) { }
        @Override public int getOpacity() { return PixelFormat.TRANSLUCENT; }
    }

    // Campos -----------------------------------------------------------------------------------------------

    /** input/textarea: fondo de tarjeta, borde fino que se vuelve violeta al enfocar, radio 14. */
    static EditText campo(Context c, String pista, int tipo) {
        EditText e = new EditText(c);
        e.setHint(pista);
        e.setTextColor(TEXTO);
        e.setHintTextColor(alfa(SUAVE, 0.75f));
        e.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        e.setTypeface(NORMAL);
        e.setInputType(tipo);
        e.setSingleLine(true);
        e.setPadding(dp(c, 12), dp(c, 12), dp(c, 12), dp(c, 12));
        e.setBackground(fondoCampo(c, dp(c, 14)));
        e.setHighlightColor(alfa(VIOLETA, 0.4f));
        e.setTextCursorDrawable(cursor(c));
        return e;
    }

    static EditText area(Context c, String pista, int filas) {
        EditText e = campo(c, pista, InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        e.setSingleLine(false);
        e.setMinLines(filas);
        e.setMaxLines(filas + 6);
        e.setGravity(Gravity.TOP | Gravity.START);
        e.setLineSpacing(0, 1.18f);
        e.setHorizontallyScrolling(false);
        return e;
    }

    static EditText numero(Context c, String pista, boolean decimal) {
        int tipo = InputType.TYPE_CLASS_NUMBER | (decimal ? InputType.TYPE_NUMBER_FLAG_DECIMAL | InputType.TYPE_NUMBER_FLAG_SIGNED : 0);
        return campo(c, pista, tipo);
    }

    /** .buscador: píldora con lupa. */
    static EditText buscador(Context c, String pista) {
        EditText e = campo(c, pista, InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        e.setPadding(dp(c, 40), dp(c, 12), dp(c, 14), dp(c, 12));
        StateListDrawable s = new StateListDrawable();
        s.addState(new int[]{android.R.attr.state_focused}, new ConLupa(c, borde(TARJETA, VIOLETA, dp(c, 1), dp(c, 999))));
        s.addState(new int[]{}, new ConLupa(c, borde(TARJETA, BORDE, dp(c, 1), dp(c, 999))));
        e.setBackground(s);
        e.setImeOptions(android.view.inputmethod.EditorInfo.IME_ACTION_SEARCH);
        return e;
    }

    static Drawable fondoCampo(Context c, float radio) {
        StateListDrawable s = new StateListDrawable();
        s.addState(new int[]{android.R.attr.state_focused}, borde(TARJETA, VIOLETA, dp(c, 1), radio));
        s.addState(new int[]{-android.R.attr.state_enabled}, borde(alfa(TARJETA, 0.5f), alfa(BORDE, 0.6f), dp(c, 1), radio));
        s.addState(new int[]{}, borde(TARJETA, BORDE, dp(c, 1), radio));
        return s;
    }

    private static Drawable cursor(Context c) {
        GradientDrawable d = new GradientDrawable();
        d.setColor(VIOLETA_CLARO);
        d.setSize(dp(c, 2), dp(c, 20));
        return d;
    }

    /** Fondo de buscador con el símbolo ⌕ a la izquierda. */
    private static final class ConLupa extends Drawable {
        private final Drawable fondo;
        private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final float d;
        ConLupa(Context c, Drawable fondo) {
            this.fondo = fondo;
            d = c.getResources().getDisplayMetrics().density;
            p.setColor(SUAVE);
            p.setStyle(Paint.Style.STROKE);
            p.setStrokeWidth(1.8f * d);
            p.setStrokeCap(Paint.Cap.ROUND);
        }
        @Override protected void onBoundsChange(android.graphics.Rect b) { fondo.setBounds(b); }
        @Override public void draw(Canvas canvas) {
            fondo.draw(canvas);
            android.graphics.Rect b = getBounds();
            float cx = b.left + 20 * d, cy = b.exactCenterY() - 1 * d;
            canvas.drawCircle(cx, cy, 5.5f * d, p);
            canvas.drawLine(cx + 4 * d, cy + 4 * d, cx + 8 * d, cy + 8 * d, p);
        }
        @Override public boolean isStateful() { return true; }
        @Override protected boolean onStateChange(int[] s) { return fondo.setState(s); }
        @Override public void setAlpha(int a) { }
        @Override public void setColorFilter(ColorFilter f) { }
        @Override public int getOpacity() { return PixelFormat.TRANSLUCENT; }
    }

    /** .interruptor: casilla violeta con su texto. */
    static CheckBox interruptor(Context c, String valor, boolean marcado) {
        CheckBox b = new CheckBox(c);
        b.setText(valor);
        b.setTextColor(TEXTO);
        b.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        b.setTypeface(NORMAL);
        b.setChecked(marcado);
        b.setButtonTintList(new ColorStateList(new int[][]{{android.R.attr.state_checked}, {}}, new int[]{VIOLETA, SUAVE}));
        b.setPadding(dp(c, 6), 0, 0, 0);
        b.setMinHeight(dp(c, 40));
        return b;
    }

    // Bloques ----------------------------------------------------------------------------------------------

    /** .tarjeta: fondo, borde fino, radio 18, relleno 14. */
    static LinearLayout tarjeta(Context c) {
        LinearLayout l = columna(c);
        l.setPadding(dp(c, 14), dp(c, 14), dp(c, 14), dp(c, 14));
        l.setBackground(borde(TARJETA, BORDE, dp(c, 1), dp(c, 18)));
        return l;
    }

    static LinearLayout columna(Context c) {
        LinearLayout l = new LinearLayout(c);
        l.setOrientation(LinearLayout.VERTICAL);
        return l;
    }

    static LinearLayout fila(Context c) {
        LinearLayout l = new LinearLayout(c);
        l.setOrientation(LinearLayout.HORIZONTAL);
        l.setGravity(Gravity.CENTER_VERTICAL);
        return l;
    }

    /** .dato: etiqueta a la izquierda y valor a la derecha con línea inferior. */
    static LinearLayout dato(Context c, String etiqueta, TextView valor) {
        LinearLayout f = fila(c);
        f.setPadding(0, dp(c, 7), 0, dp(c, 7));
        f.setBackground(new Linea(Color.rgb(0x1e, 0x1e, 0x2a), dp(c, 1)));
        f.addView(texto(c, etiqueta, 14, SUAVE, NORMAL), new LinearLayout.LayoutParams(-2, -2));
        valor.setGravity(Gravity.END);
        valor.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        valor.setTypeface(MEDIA);
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(0, -2, 1);
        p.leftMargin = dp(c, 10);
        f.addView(valor, p);
        return f;
    }

    /** .bloque: título chico y texto en caja. */
    static LinearLayout bloque(Context c, String titulo, String valor) {
        LinearLayout l = columna(c);
        if (valor == null || valor.trim().isEmpty()) { l.setVisibility(View.GONE); return l; }
        l.addView(texto(c, titulo, 12, SUAVE, MEDIA));
        TextView t = texto(c, valor.trim(), 13, TEXTO, NORMAL);
        t.setTextIsSelectable(true);
        t.setLineSpacing(0, 1.25f);
        t.setPadding(dp(c, 8), dp(c, 8), dp(c, 8), dp(c, 8));
        t.setBackground(redondo(ITEM, dp(c, 10)));
        l.addView(t, margen(c, -1, -2, 3, 0));
        return l;
    }

    // Márgenes ---------------------------------------------------------------------------------------------

    static LinearLayout.LayoutParams margen(Context c, int ancho, int alto, float arriba, float izquierda) {
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(ancho, alto);
        p.topMargin = dp(c, arriba);
        p.leftMargin = dp(c, izquierda);
        return p;
    }

    static LinearLayout.LayoutParams arriba(Context c, float arriba) { return margen(c, -1, -2, arriba, 0); }

    static LinearLayout.LayoutParams peso(Context c, float izquierda) {
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(0, -2, 1);
        p.leftMargin = dp(c, izquierda);
        return p;
    }

    /** Botón Generar: degradado con sombra o gris apagado (:disabled de .barra-generar). */
    /** setText solo si el texto cambió: evita relayouts en cada consulta de estado. */
    static void fijarTexto(TextView t, CharSequence texto) {
        if (!android.text.TextUtils.equals(t.getText(), texto)) t.setText(texto);
    }

    static void habilitarGenerar(TextView b, boolean si) {
        if (b.isEnabled() == si && b.getTag() != null) return;
        b.setTag(Boolean.TRUE);
        Context c = b.getContext();
        b.setEnabled(si);
        b.setBackground(tocable(si ? grad(c, dp(c, 16)) : redondo(SUPERFICIE2, dp(c, 16)), dp(c, 16)));
        b.setTextColor(si ? Color.WHITE : Color.rgb(0x61, 0x61, 0x6f));
        if (si) sombra(b, VIOLETA, dp(c, 10), dp(c, 16)); else b.setElevation(0);
    }

    /** Botón de .iconos-acciones: ícono de trazo arriba y texto chico abajo. */
    static LinearLayout botonIcono(Context c, String icono, String valor) {
        LinearLayout b = columna(c);
        b.setGravity(Gravity.CENTER);
        b.setClickable(true);
        b.setFocusable(true);
        b.setPadding(0, dp(c, 8), 0, dp(c, 7));
        b.setBackground(tocable(new GradientDrawable(), dp(c, 12)));
        android.widget.ImageView i = new android.widget.ImageView(c);
        i.setImageDrawable(new Iconos(icono, TEXTO, dp(c, 22), dp(c, 1.8f)));
        b.addView(i, new LinearLayout.LayoutParams(dp(c, 22), dp(c, 22)));
        TextView t = unaLinea(texto(c, valor, 11.5f, SUAVE, NORMAL));
        t.setGravity(Gravity.CENTER);
        b.addView(t, margen(c, -2, -2, 3, 0));
        presionable(b, 0.94f);
        return b;
    }

    /** Fila de .iconos-acciones con columnas iguales. */
    static LinearLayout filaIconos(Context c, View... botones) {
        LinearLayout f = fila(c);
        for (View b : botones) f.addView(b, new LinearLayout.LayoutParams(0, -2, 1));
        return f;
    }
}
