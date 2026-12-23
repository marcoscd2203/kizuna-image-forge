package studio.nuevo;

import android.animation.LayoutTransition;
import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.ColorFilter;
import android.graphics.Paint;
import android.graphics.PixelFormat;
import android.graphics.RadialGradient;
import android.graphics.Rect;
import android.graphics.Shader;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.StateListDrawable;
import android.text.Editable;
import android.text.InputFilter;
import android.text.InputType;
import android.text.SpannableStringBuilder;
import android.text.Spanned;
import android.text.TextWatcher;
import android.text.style.ForegroundColorSpan;
import android.text.style.StyleSpan;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.View;
import android.view.animation.DecelerateInterpolator;
import android.view.animation.OvershootInterpolator;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.json.JSONObject;

import java.util.ArrayList;
import java.util.Map;

/** Vinculación con la PC (como vincular.html): logo con anillos, PIN de 6 casillas, búsqueda en el Wi‑Fi y opciones avanzadas. */
final class VinculacionNativa extends ScrollView {
    // Paleta de base.css (pantallas de conexión).
    static final int FONDO = Color.rgb(0x0b, 0x0b, 0x12);
    static final int TARJETA = Color.rgb(0x15, 0x15, 0x1f);
    static final int CAMPO = Color.rgb(0x0e, 0x0e, 0x16);
    static final int BORDE = Color.rgb(0x26, 0x26, 0x36);
    static final int TEXTO = Color.rgb(0xf0, 0xf0, 0xf7);
    static final int SUAVE = Color.rgb(0xa4, 0xa4, 0xb8);
    static final int ERROR = Color.rgb(0xf8, 0x71, 0x71);
    static final int OK = Color.rgb(0x34, 0xd3, 0x99);

    private final Inicio inicio;
    private final Context c;
    private final Logo logo;
    private final EditText[] casillas = new EditText[6];
    private final EditText ip, remota;
    private final TextView buscar, conectar, mensaje;
    private final LinearLayout pcs, opciones, pin;
    private final TextView flecha;
    private final Runnable puntos = new Runnable() {
        int n;
        @Override public void run() {
            n = (n + 1) % 4;
            String base = buscando ? "Buscando" : "Conectando";
            TextView b = buscando ? buscar : conectar;
            b.setText(base + "...".substring(0, n) + "   ".substring(n));
            b.postDelayed(this, 380);
        }
    };
    private boolean buscando;
    private String nombrePc = "";
    private boolean repartiendo;

    VinculacionNativa(Inicio inicio, String motivo) {
        super(inicio);
        this.inicio = inicio;
        c = inicio;
        setFillViewport(true);
        setBackground(new Fondo());
        LinearLayout col = Estilo.columna(c);
        col.setGravity(Gravity.CENTER_HORIZONTAL);
        col.setPadding(dp(18), dp(40), dp(18), dp(24));
        addView(col, new LayoutParams(-1, -2));
        LinearLayout main = Estilo.columna(c);
        col.addView(main, new LinearLayout.LayoutParams(Math.min(dp(420), getResources().getDisplayMetrics().widthPixels - dp(36)), -2));

        boolean reciente = heroReciente();
        logo = hero(c, main);
        TextView h = titulo(c);
        main.addView(h, Estilo.arriba(c, 0));
        TextView sub = Estilo.texto(c, "Vamos a conectar tu celular con la PC", 14, SUAVE, Estilo.NORMAL);
        sub.setGravity(Gravity.CENTER);
        LinearLayout.LayoutParams ps = Estilo.arriba(c, 6);
        ps.bottomMargin = dp(26);
        main.addView(sub, ps);

        LinearLayout t = tarjeta(c);
        main.addView(t, new LinearLayout.LayoutParams(-1, -2));
        t.addView(Estilo.texto(c, "Vincula tu celular", 18, TEXTO, Estilo.NEGRITA));
        t.addView(parrafo(c, "Escribe el código de tu PC. Solo se pide una vez: después la app se conecta sola."), Estilo.arriba(c, 6));

        pin = Estilo.fila(c);
        pin.setGravity(Gravity.CENTER);
        // Las 6 casillas piden 316 dp: en teléfonos de 360 dp la tarjeta deja 288 y la última quedaba cortada.
        int interior = Math.min(dp(420), getResources().getDisplayMetrics().widthPixels - dp(36)) - dp(36);
        int hueco = Math.min(dp(8), interior / 40), lado = Math.min(dp(46), (interior - 5 * hueco) / 6);
        for (int i = 0; i < 6; i++) {
            casillas[i] = casilla(i);
            LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(lado, dp(58));
            if (i > 0) p.leftMargin = hueco;
            pin.addView(casillas[i], p);
        }
        t.addView(pin, Estilo.arriba(c, 14));

        LinearLayout pista = Estilo.fila(c);
        pista.setGravity(Gravity.TOP);
        pista.setPadding(dp(12), dp(10), dp(12), dp(10));
        pista.setBackground(Estilo.redondo(Color.rgb(0x1d, 0x1d, 0x29), dp(12)));
        pista.addView(Estilo.texto(c, "💡", 13, SUAVE, Estilo.NORMAL));
        SpannableStringBuilder sp = new SpannableStringBuilder("Lo ves en la PC: ");
        int a = sp.length();
        sp.append("Kizuna Image Forge › Ajustes › Celular");
        sp.setSpan(new StyleSpan(android.graphics.Typeface.BOLD), a, sp.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        sp.setSpan(new ForegroundColorSpan(TEXTO), a, sp.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        sp.append(".");
        TextView pt = Estilo.texto(c, sp, 13, SUAVE, Estilo.NORMAL);
        pt.setLineSpacing(0, 1.3f);
        pista.addView(pt, Estilo.peso(c, 10));
        t.addView(pista, Estilo.arriba(c, 14));

        buscar = boton(c, "Buscar PC en el Wi‑Fi", true);
        buscar.setOnClickListener(v -> buscar());
        t.addView(buscar, Estilo.margen(c, -1, -2, 14, 0));
        pcs = Estilo.columna(c);
        t.addView(pcs, new LinearLayout.LayoutParams(-1, -2));
        conectar = boton(c, "Conectar", false);
        conectar.setOnClickListener(v -> conectar());
        t.addView(conectar, Estilo.margen(c, -1, -2, 14, 0));
        mensaje = Estilo.texto(c, "", 14, SUAVE, Estilo.NORMAL);
        t.addView(mensaje, Estilo.arriba(c, 12));
        View linea = new View(c);
        linea.setBackgroundColor(BORDE);
        LinearLayout.LayoutParams pl = new LinearLayout.LayoutParams(-1, dp(1));
        pl.topMargin = dp(16);
        pl.bottomMargin = dp(10);
        t.addView(linea, pl);
        LinearLayout avanzadas = Estilo.fila(c);
        avanzadas.setGravity(Gravity.CENTER);
        avanzadas.setPadding(dp(6), dp(8), dp(6), dp(8));
        avanzadas.setClickable(true);
        avanzadas.setBackground(Estilo.tocable(new android.graphics.drawable.GradientDrawable(), dp(10)));
        avanzadas.addView(Estilo.texto(c, "⚙️ Opciones avanzadas", 14, SUAVE, Estilo.NORMAL));
        flecha = Estilo.texto(c, "▾", 14, SUAVE, Estilo.NORMAL);
        LinearLayout.LayoutParams pf = new LinearLayout.LayoutParams(-2, -2);
        pf.leftMargin = dp(6);
        avanzadas.addView(flecha, pf);
        t.addView(avanzadas, new LinearLayout.LayoutParams(-1, -2));
        opciones = Estilo.columna(c);
        opciones.setVisibility(GONE);
        avanzadas.setOnClickListener(v -> desplegar(opciones.getVisibility() != VISIBLE));
        opciones.addView(etiqueta(c, "🏠 IP de la PC en el Wi‑Fi de casa"));
        ip = campo(c, "192.168.0.10", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        ip.setKeyListener(android.text.method.DigitsKeyListener.getInstance("0123456789."));
        opciones.addView(ip, new LinearLayout.LayoutParams(-1, -2));
        opciones.addView(etiqueta(c, "🌐 Dirección por internet (HTTPS)"));
        remota = campo(c, "https://mi-pc.tailnet.ts.net:10000", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        opciones.addView(remota, new LinearLayout.LayoutParams(-1, -2));
        TextView n = parrafo(c, "La IP se completa sola al buscar la PC. La dirección por internet sirve fuera de casa, por ejemplo con Tailscale.");
        n.setTextSize(12);
        opciones.addView(n, Estilo.arriba(c, 8));
        t.addView(opciones, new LinearLayout.LayoutParams(-1, -2));
        TextWatcher revisar = new PantallaCrear.Cambio(this::revisar);
        ip.addTextChangedListener(revisar);
        remota.addTextChangedListener(revisar);

        TextView pie = pie(c, "🔒 En casa se conecta directo por el Wi‑Fi; fuera de casa, por internet con HTTPS cifrado.");
        col.addView(pie, Estilo.arriba(c, 24));
        // Despliegues suaves dentro de la tarjeta (opciones, PCs encontradas, mensajes).
        LayoutTransition lt = new LayoutTransition();
        lt.enableTransitionType(LayoutTransition.CHANGING);
        lt.setDuration(220);
        t.setLayoutTransition(lt);
        // Entrada escalonada: el logo crece solo; título, subtítulo, tarjeta y pie suben en cascada.
        View[] cascada = reciente ? new View[]{t} : new View[]{h, sub, t, pie};
        for (int i = 0; i < cascada.length; i++) {
            View v = cascada[i];
            v.setAlpha(0f);
            v.setTranslationY(dp(i == 2 ? 36 : 18));
            v.animate().alpha(1f).translationY(0).setStartDelay(160 + i * 90L).setDuration(i == 2 ? 520 : 420)
                    .setInterpolator(new DecelerateInterpolator(2f)).start();
        }

        // Datos guardados ----------------------------------------------------------------------------------
        if ("codigo".equals(motivo)) mostrar("El código de la PC cambió. Escribí el nuevo.", ERROR);
        ip.setText(inicio.ipNativa());
        remota.setText(inicio.remotaNativa());
        String guardado = inicio.codigoNativo();
        if (guardado.matches("[0-9]{6}") && !"codigo".equals(motivo)) {
            repartiendo = true;
            for (int i = 0; i < 6; i++) casillas[i].setText(String.valueOf(guardado.charAt(i)));
            repartiendo = false;
        }
        if (!inicio.remotaNativa().isEmpty()) { opciones.setVisibility(VISIBLE); flecha.setRotation(180); }
        revisar();
        if (inicio.ipNativa().isEmpty() && inicio.remotaNativa().isEmpty()) post(this::buscar);
        postDelayed(() -> { if (codigo().length() < 6) enfocar(casillas[codigo().length()]); }, 650);
    }

    private int dp(float v) { return Estilo.dp(c, v); }

    @Override protected void onDetachedFromWindow() {
        marcarHero();
        buscar.removeCallbacks(puntos);
        conectar.removeCallbacks(puntos);
        super.onDetachedFromWindow();
    }

    // Piezas compartidas con la pantalla sin conexión ---------------------------------------------------

    /** .hero: logo flotante de 104 dp en 150 dp con tres anillos que laten mientras busca. */
    private static long ultimoHero;

    /** true si otra pantalla con el logo grande se mostró hace menos de 4 s (no repetir la entrada). */
    static void marcarHero() { ultimoHero = android.os.SystemClock.uptimeMillis(); }

    static boolean heroReciente() { return android.os.SystemClock.uptimeMillis() - ultimoHero < 4000; }

    static Logo hero(Context c, LinearLayout destino) {
        Logo l = new Logo(c, Logo.ANILLOS, 5).foto(104f / 150f);
        if (heroReciente()) l.sinEntrada();
        ultimoHero = android.os.SystemClock.uptimeMillis();
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(Estilo.dp(c, 150), Estilo.dp(c, 150));
        p.gravity = Gravity.CENTER_HORIZONTAL;
        p.bottomMargin = Estilo.dp(c, 10);
        destino.addView(l, p);
        return l;
    }

    static TextView titulo(Context c) {
        TextView h = Estilo.texto(c, "Kizuna Image Forge", 26, TEXTO, Estilo.NEGRITA);
        h.setGravity(Gravity.CENTER);
        return h;
    }

    static LinearLayout tarjeta(Context c) {
        LinearLayout t = Estilo.columna(c);
        t.setPadding(Estilo.dp(c, 18), Estilo.dp(c, 20), Estilo.dp(c, 18), Estilo.dp(c, 20));
        t.setBackground(Estilo.borde(TARJETA, BORDE, Estilo.dp(c, 1), Estilo.dp(c, 22)));
        return t;
    }

    static TextView parrafo(Context c, String t) {
        TextView p = Estilo.texto(c, t, 14, SUAVE, Estilo.NORMAL);
        p.setLineSpacing(0, 1.35f);
        return p;
    }

    static TextView pie(Context c, String t) {
        TextView p = Estilo.texto(c, t, 12, Color.rgb(0x8a, 0x8a, 0xa0), Estilo.NORMAL);
        p.setGravity(Gravity.CENTER);
        p.setLineSpacing(0, 1.35f);
        p.setMaxWidth(Estilo.dp(c, 420));
        return p;
    }

    /** .boton (degradado horizontal) o .boton.secundario, a lo ancho. */
    static TextView boton(Context c, String t, boolean secundario) {
        TextView b = Estilo.texto(c, t, 16, secundario ? TEXTO : Color.WHITE, Estilo.SEMI);
        b.setGravity(Gravity.CENTER);
        b.setPadding(Estilo.dp(c, 15), Estilo.dp(c, 15), Estilo.dp(c, 15), Estilo.dp(c, 15));
        b.setClickable(true);
        b.setBackground(Estilo.tocable(secundario ? Estilo.borde(Color.rgb(0x20, 0x20, 0x2d), BORDE, Estilo.dp(c, 1), Estilo.dp(c, 16))
                : new Estilo.Degradado(90, Estilo.dp(c, 16), Estilo.VIOLETA, Estilo.ROSA), Estilo.dp(c, 16)));
        Estilo.presionable(b, .98f);
        return b;
    }

    static TextView etiqueta(Context c, String t) {
        TextView l = Estilo.texto(c, t, 13, SUAVE, Estilo.NORMAL);
        l.setPadding(0, Estilo.dp(c, 12), 0, Estilo.dp(c, 6));
        return l;
    }

    static EditText campo(Context c, String pista, int tipo) {
        EditText e = Estilo.campo(c, pista, tipo);
        e.setBackground(fondoCampo(c, Estilo.dp(c, 12)));
        return e;
    }

    static Drawable fondoCampo(Context c, int radio) {
        StateListDrawable s = new StateListDrawable();
        s.addState(new int[]{android.R.attr.state_focused}, Estilo.borde(CAMPO, Estilo.VIOLETA, Estilo.dp(c, 1), radio));
        s.addState(new int[]{}, Estilo.borde(CAMPO, BORDE, Estilo.dp(c, 1), radio));
        return s;
    }

    /** Fondo de body: dos manchas radiales sobre el fondo oscuro. */
    static final class Fondo extends Drawable {
        private final Paint base = new Paint(), a = new Paint(Paint.ANTI_ALIAS_FLAG), b = new Paint(Paint.ANTI_ALIAS_FLAG);
        Fondo() { base.setColor(FONDO); }
        @Override protected void onBoundsChange(Rect r) {
            float w = Math.max(1, r.width()), h = Math.max(1, r.height());
            a.setShader(new RadialGradient(r.exactCenterX(), r.top - h * .1f, Math.max(w * 1.2f, h * .6f) * .6f,
                    new int[]{Color.rgb(0x1c, 0x18, 0x30), Color.argb(0, 0x1c, 0x18, 0x30)}, new float[]{0, 1}, Shader.TileMode.CLAMP));
            b.setShader(new RadialGradient(r.right, r.bottom + h * .1f, Math.max(w * .8f, h * .5f) * .6f,
                    new int[]{Color.rgb(0x2a, 0x14, 0x24), Color.argb(0, 0x2a, 0x14, 0x24)}, new float[]{0, 1}, Shader.TileMode.CLAMP));
        }
        @Override public void draw(Canvas canvas) {
            Rect r = getBounds();
            canvas.drawRect(r, base);
            canvas.drawRect(r, a);
            canvas.drawRect(r, b);
        }
        @Override public void setAlpha(int x) { }
        @Override public void setColorFilter(ColorFilter f) { }
        @Override public int getOpacity() { return PixelFormat.OPAQUE; }
    }

    // PIN ------------------------------------------------------------------------------------------------

    private EditText casilla(int i) {
        EditText e = new EditText(c);
        e.setTextSize(24);
        e.setTypeface(Estilo.NEGRITA);
        e.setTextColor(TEXTO);
        e.setGravity(Gravity.CENTER);
        e.setPadding(0, 0, 0, 0);
        e.setInputType(InputType.TYPE_CLASS_NUMBER);
        e.setFilters(new InputFilter[]{new InputFilter.LengthFilter(6)});
        e.setBackground(fondoCasilla(false, false));
        e.setContentDescription("Dígito " + (i + 1));
        e.setImeOptions(i == 5 ? EditorInfo.IME_ACTION_DONE : EditorInfo.IME_ACTION_NEXT);
        e.setOnEditorActionListener((v, a, ev) -> { if (i == 5) { conectar(); return true; } return false; });
        e.addTextChangedListener(new TextWatcher() {
            @Override public void beforeTextChanged(CharSequence s, int a, int b, int d) { }
            @Override public void onTextChanged(CharSequence s, int a, int b, int d) { }
            @Override public void afterTextChanged(Editable s) {
                if (repartiendo) return;
                String digitos = s.toString().replaceAll("\\D", "");
                if (digitos.length() > 1) { repartir(digitos, i); return; }
                if (!digitos.equals(s.toString())) { repartiendo = true; e.setText(digitos); repartiendo = false; }
                if (!digitos.isEmpty()) latido(e);
                if (!digitos.isEmpty() && i < 5) enfocar(casillas[i + 1]);
                revisar();
                if (!digitos.isEmpty() && i == 5) autoConectar();
            }
        });
        e.setOnKeyListener((v, codigo, ev) -> {
            if (ev.getAction() == KeyEvent.ACTION_DOWN && codigo == KeyEvent.KEYCODE_DEL && e.getText().length() == 0 && i > 0) {
                repartiendo = true;
                casillas[i - 1].setText("");
                repartiendo = false;
                enfocar(casillas[i - 1]);
                revisar();
                return true;
            }
            if (ev.getAction() == KeyEvent.ACTION_DOWN && codigo == KeyEvent.KEYCODE_ENTER) { conectar(); return true; }
            return false;
        });
        return e;
    }

    private void repartir(String digitos, int desde) {
        repartiendo = true;
        for (int j = desde; j < 6; j++) {
            if (digitos.isEmpty()) break;
            casillas[j].setText(digitos.substring(0, 1));
            digitos = digitos.substring(1);
        }
        repartiendo = false;
        int vacia = 5;
        for (int j = 0; j < 6; j++) if (casillas[j].getText().length() == 0) { vacia = j; break; }
        enfocar(casillas[vacia]);
        revisar();
        for (int j = desde; j < 6; j++) {
            EditText e = casillas[j];
            if (e.getText().length() > 0) e.postDelayed(() -> latido(e), (j - desde) * 45L);
        }
        autoConectar();
    }

    /** Fondo de cada casilla: con foco (violeta), llena (violeta suave), vacía; verde al vincular y rojo al fallar. */
    private Drawable fondoCasilla(boolean llena, boolean marcada) {
        int radio = dp(14), ancho = dp(1);
        StateListDrawable s = new StateListDrawable();
        if (marcada) return Estilo.borde(Estilo.alfa(colorMarca, .12f), colorMarca, dp(2), radio);
        s.addState(new int[]{android.R.attr.state_focused}, Estilo.borde(Estilo.alfa(Estilo.VIOLETA, .10f), Estilo.VIOLETA, dp(2), radio));
        s.addState(new int[]{}, llena ? Estilo.borde(Color.rgb(0x16, 0x14, 0x24), Estilo.alfa(Estilo.VIOLETA, .55f), ancho, radio)
                : Estilo.borde(CAMPO, BORDE, ancho, radio));
        return s;
    }

    private int colorMarca = OK;

    private void pintarCasillas(Integer marca) {
        if (marca != null) colorMarca = marca;
        for (EditText e : casillas) e.setBackground(fondoCasilla(e.getText().length() > 0, marca != null));
    }

    /** Pequeño salto al escribir un dígito. */
    private void latido(View v) {
        v.animate().cancel();
        v.setScaleX(1.14f);
        v.setScaleY(1.14f);
        v.animate().scaleX(1f).scaleY(1f).setDuration(260).setInterpolator(new OvershootInterpolator(3f)).start();
    }

    /** Sacudida horizontal del PIN cuando el código no sirve. */
    private void sacudir() {
        pin.animate().cancel();
        float d = dp(10);
        float[] pasos = {-d, d, -d * .7f, d * .7f, -d * .35f, 0};
        pin.setTranslationX(0);
        Runnable[] paso = new Runnable[1];
        int[] k = {0};
        paso[0] = () -> {
            if (k[0] >= pasos.length) return;
            pin.animate().translationX(pasos[k[0]++]).setDuration(55).withEndAction(paso[0]).start();
        };
        paso[0].run();
    }

    /** Completar el código con la PC ya elegida conecta sola, sin tocar el botón. */
    private void autoConectar() {
        if (codigo().length() == 6 && conectar.isEnabled()) postDelayed(() -> {
            if (codigo().length() == 6 && conectar.isEnabled()) {
                InputMethodManager imm = (InputMethodManager) c.getSystemService(Context.INPUT_METHOD_SERVICE);
                if (imm != null) imm.hideSoftInputFromWindow(getWindowToken(), 0);
                conectar();
            }
        }, 280);
    }

    private void desplegar(boolean abrir) {
        opciones.setVisibility(abrir ? VISIBLE : GONE);
        flecha.animate().rotation(abrir ? 180 : 0).setDuration(220).start();
        if (abrir) {
            opciones.setAlpha(0f);
            opciones.animate().alpha(1f).setDuration(260).setStartDelay(60).start();
            postDelayed(() -> smoothScrollTo(0, getChildAt(0).getHeight()), 260);
        }
    }

    private void enfocar(EditText e) {
        e.requestFocus();
        e.setSelection(e.getText().length());
        InputMethodManager imm = (InputMethodManager) c.getSystemService(Context.INPUT_METHOD_SERVICE);
        if (imm != null) imm.showSoftInput(e, 0);
    }

    private String codigo() {
        StringBuilder b = new StringBuilder();
        for (EditText e : casillas) b.append(e.getText().toString());
        return b.toString();
    }

    private void revisar() {
        if (!marcadas) pintarCasillas(null);
        boolean si = codigo().length() == 6 && (!ip.getText().toString().trim().isEmpty() || !remota.getText().toString().trim().isEmpty());
        Estilo.habilitar(conectar, si);
    }

    private boolean marcadas;

    private void mostrar(String texto, int color) {
        mensaje.setText(texto);
        mensaje.setTextColor(color);
        if (!texto.isEmpty()) {
            mensaje.setAlpha(0f);
            mensaje.setTranslationY(dp(6));
            mensaje.animate().alpha(1f).translationY(0).setDuration(240).start();
        }
    }

    // Búsqueda y vinculación -----------------------------------------------------------------------------

    private void buscar() {
        Estilo.habilitar(buscar, false);
        buscando = true;
        buscar.removeCallbacks(puntos);
        puntos.run();
        mostrar("", SUAVE);
        logo.latiendo(true);
        inicio.buscarPCsNativo(encontradas -> {
            logo.latiendo(false);
            buscar.removeCallbacks(puntos);
            buscando = false;
            pcs.removeAllViews();
            ArrayList<TextView> botones = new ArrayList<>();
            int n = 0;
            for (Map.Entry<String, String> pc : encontradas.entrySet()) {
                LinearLayout b = Estilo.columna(c);
                b.setPadding(dp(14), dp(11), dp(14), dp(11));
                b.setClickable(true);
                TextView nombre = Estilo.texto(c, pc.getValue(), 15, TEXTO, Estilo.SEMI);
                b.addView(nombre);
                b.addView(Estilo.texto(c, pc.getKey(), 12, SUAVE, Estilo.NORMAL), Estilo.arriba(c, 2));
                b.setTag(pc.getKey());
                String clave = pc.getKey(), valor = pc.getValue();
                b.setOnClickListener(v -> elegir(clave, valor, b));
                pcs.addView(b, Estilo.arriba(c, 8));
                b.setAlpha(0f);
                b.setTranslationY(dp(10));
                b.animate().alpha(1f).translationY(0).setStartDelay(n * 70L).setDuration(300).start();
                botones.add(nombre);
                if (n++ == 0) elegir(clave, valor, b);
            }
            if (encontradas.isEmpty()) logo.error();
            if (encontradas.isEmpty()) mostrar("No apareció ninguna PC. Revisá que Kizuna Image Forge esté abierto y en el mismo Wi‑Fi, o escribí la IP en Opciones avanzadas.", ERROR);
            Estilo.habilitar(buscar, true);
            buscar.setText("Buscar PC en el Wi‑Fi");
        });
    }

    private void elegir(String direccion, String nombre, View boton) {
        for (int i = 0; i < pcs.getChildCount(); i++) {
            View b = pcs.getChildAt(i);
            boolean elegida = b == boton;
            b.setBackground(Estilo.tocable(Estilo.borde(elegida ? Estilo.alfa(Estilo.VIOLETA, .12f) : Color.rgb(0x1a, 0x1a, 0x26),
                    elegida ? Estilo.VIOLETA : BORDE, dp(elegida ? 2 : 1), dp(14)), dp(14)));
        }
        ip.setText(direccion);
        nombrePc = nombre;
        revisar();
        String cod = codigo();
        if (cod.length() < 6) enfocar(casillas[cod.length()]);
    }

    private void conectar() {
        if (!conectar.isEnabled()) return;
        Estilo.habilitar(conectar, false);
        conectar.removeCallbacks(puntos);
        puntos.run();
        mostrar("", SUAVE);
        marcadas = false;
        pintarCasillas(null);
        logo.latiendo(true);
        JSONObject d = EstudioNativo.obj("ip", ip.getText().toString().trim(), "remota", remota.getText().toString().trim(),
                "codigo", codigo(), "nombre", nombrePc);
        inicio.vincularNativo(d, error -> {
            logo.latiendo(false);
            conectar.removeCallbacks(puntos);
            if (error == null || error.isEmpty()) {
                logo.listo(true);
                marcadas = true;
                pintarCasillas(OK);
                for (int i = 0; i < 6; i++) { EditText e = casillas[i]; e.postDelayed(() -> latido(e), i * 50L); }
                conectar.setText("✓ Vinculada");
                mostrar("¡Vinculada! Abriendo el estudio…", OK);
                return;
            }
            logo.error();
            marcadas = true;
            pintarCasillas(ERROR);
            sacudir();
            postDelayed(() -> { marcadas = false; pintarCasillas(null); }, 1400);
            mostrar(error, ERROR);
            conectar.setText("Conectar");
            revisar();
        });
    }
}
