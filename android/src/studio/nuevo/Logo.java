package studio.nuevo;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.BitmapShader;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.RadialGradient;
import android.graphics.RectF;
import android.graphics.Shader;
import android.graphics.SweepGradient;
import android.os.SystemClock;
import android.view.View;

import java.io.InputStream;

/**
 * Logo circular que flota y respira (como .logo-boton y .hero de la web).
 * Modo ONDA: una onda violeta que se expande cada 3,2 s (encabezado).
 * Modo ANILLOS (vinculación y cartel): entra con un rebote, un aro violeta→rosa gira despacio alrededor;
 * mientras «latiendo» gira rápido y laten tres anillos; al vincular se dibuja un aro verde con un pulso,
 * y un error lo hace destellar en rojo.
 */
final class Logo extends View {
    static final int ONDA = 0, ANILLOS = 1;
    private static Bitmap imagen;

    private final int modo;
    private final float flota;
    private final Paint foto = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
    private final Paint halo = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint anillo = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint listo = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint aro = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint alerta = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Matrix giro = new Matrix();
    private final RectF caja = new RectF();
    private float angulo;
    private long ultimoCuadro;
    private long verdeDesde, errorDesde = -1;
    private final Matrix matriz = new Matrix();
    private long inicio = SystemClock.uptimeMillis();
    /** El logo del encabezado flota tres vueltas y descansa: redibujarlo siempre gastaba un cuarto de núcleo con la app quieta.
     *  Al terminar una vuelta está justo en su lugar, así que frena sin salto. */
    private static final long VUELTA = 3200, PASEO = 3 * VUELTA;
    private boolean latiendo;
    private boolean verde;
    private float radioFoto;
    private int colorHalo = Color.argb(0x66, 0x40, 0xc8, 0xff);

    /** Logo decodificado una sola vez para toda la app. */
    static Bitmap imagen(Context c) {
        if (imagen == null) {
            try (InputStream in = c.getAssets().open("logo.png")) { imagen = BitmapFactory.decodeStream(in); }
            catch (Exception ignorada) { }
        }
        return imagen;
    }

    Logo(Context c, int modo, float flotaDp) {
        super(c);
        this.modo = modo;
        this.flota = flotaDp * getResources().getDisplayMetrics().density;
        imagen(c);
        if (imagen != null) foto.setShader(new BitmapShader(imagen, Shader.TileMode.CLAMP, Shader.TileMode.CLAMP));
        anillo.setStyle(Paint.Style.STROKE);
        anillo.setStrokeWidth(2 * getResources().getDisplayMetrics().density);
        anillo.setColor(Estilo.VIOLETA);
        listo.setStyle(Paint.Style.STROKE);
        listo.setStrokeWidth(3.5f * getResources().getDisplayMetrics().density);
        listo.setColor(Color.rgb(0x34, 0xd3, 0x99));
        listo.setStrokeCap(Paint.Cap.ROUND);
        float d = getResources().getDisplayMetrics().density;
        aro.setStyle(Paint.Style.STROKE);
        aro.setStrokeWidth(3 * d);
        aro.setStrokeCap(Paint.Cap.ROUND);
        alerta.setStyle(Paint.Style.STROKE);
        alerta.setStrokeWidth(3 * d);
        alerta.setColor(Color.rgb(0xf8, 0x71, 0x71));
        latiendo = modo == ONDA;
    }

    /** Diámetro de la foto respecto del lado de la vista (0..1). */
    Logo foto(float fraccion) { radioFoto = fraccion; return this; }

    void latiendo(boolean si) { latiendo = si; invalidate(); }

    /** Sin la entrada con rebote (cuando reemplaza a otra pantalla que ya mostraba el logo). */
    Logo sinEntrada() { saltarEntrada = true; return this; }
    private boolean saltarEntrada;

    /** Vinculada: aro verde alrededor (body.listo). */
    void listo(boolean si) {
        if (si && !verde) verdeDesde = SystemClock.uptimeMillis();
        verde = si;
        invalidate();
    }

    /** Código rechazado o PC sin respuesta: destello rojo del aro. */
    void error() { errorDesde = SystemClock.uptimeMillis(); invalidate(); }

    @Override protected void onSizeChanged(int w, int h, int ow, int oh) {
        float r = Math.min(w, h) * (radioFoto > 0 ? radioFoto : 1f) / 2f;
        if (imagen != null) {
            float s = (2 * r) / Math.min(imagen.getWidth(), imagen.getHeight());
            matriz.setScale(s, s);
            matriz.postTranslate(w / 2f - imagen.getWidth() * s / 2f, h / 2f - imagen.getHeight() * s / 2f);
            foto.getShader().setLocalMatrix(matriz);
        }
        halo.setShader(new RadialGradient(w / 2f, h / 2f, r * 1.55f, new int[]{colorHalo, colorHalo, Color.TRANSPARENT},
                new float[]{0f, 0.62f, 1f}, Shader.TileMode.CLAMP));
        aro.setShader(new SweepGradient(w / 2f, h / 2f,
                new int[]{Color.TRANSPARENT, Estilo.alfa(Estilo.VIOLETA, .35f), Estilo.VIOLETA, Estilo.ROSA, Color.TRANSPARENT},
                new float[]{0f, .25f, .6f, .9f, 1f}));
    }

    @Override protected void onDraw(Canvas canvas) {
        long t = SystemClock.uptimeMillis() - inicio;
        boolean descansa = modo == ONDA && t >= PASEO;
        if (descansa) t = PASEO;
        float w = getWidth(), h = getHeight(), cx = w / 2f, cy = h / 2f;
        float r = Math.min(w, h) * (radioFoto > 0 ? radioFoto : 1f) / 2f;
        // Ondas / anillos (debajo de la foto)
        if (modo == ONDA) {
            float f = (t % 3200) / 3200f;
            if (f < 0.6f) {
                float k = easeOut(f / 0.6f);
                anillo.setAlpha(Math.round(255 * 0.55f * (1 - k)));
                canvas.drawCircle(cx, cy + flotacion(t), (r + 3 * getResources().getDisplayMetrics().density) * (0.95f + 0.5f * k), anillo);
            }
        } else if (latiendo) {
            for (int i = 0; i < 3; i++) {
                long ti = t - i * 700L;
                if (ti < 0) continue;
                float k = easeOut((ti % 2100) / 2100f);
                anillo.setAlpha(Math.round(255 * 0.7f * (1 - k)));
                canvas.drawCircle(cx, cy, r * (0.95f + 0.8f * k), anillo);
            }
        }
        float den = getResources().getDisplayMetrics().density;
        // Entrada: aparece creciendo con un leve rebote (0,7 s).
        float entrada = modo == ANILLOS && !saltarEntrada ? Math.min(1f, t / 700f) : 1f;
        float escala = modo == ANILLOS ? 0.6f + 0.4f * rebote(entrada) : 1f;
        if (modo == ANILLOS && verde) {
            // Pulso verde al vincular (una sola onda).
            long tv = SystemClock.uptimeMillis() - verdeDesde;
            if (tv < 900) {
                float k = easeOut(tv / 900f);
                anillo.setColor(Color.rgb(0x34, 0xd3, 0x99));
                anillo.setAlpha(Math.round(255 * 0.8f * (1 - k)));
                canvas.drawCircle(cx, cy, r * (1f + 0.9f * k), anillo);
                anillo.setColor(Estilo.VIOLETA);
            }
        }
        float dy = flotacion(t);
        canvas.save();
        canvas.translate(0, dy);
        if (escala != 1f) canvas.scale(escala, escala, cx, cy);
        int capa = entrada < 1f ? canvas.saveLayerAlpha(0, 0, w, h, Math.round(255 * entrada)) : -1;
        canvas.drawCircle(cx, cy, r * 1.55f, halo);
        float ra = r + 6 * den;
        caja.set(cx - ra, cy - ra, cx + ra, cy + ra);
        if (modo == ANILLOS) {
            // Aro de color girando: despacio en reposo, rápido mientras busca o conecta.
            long ahora = SystemClock.uptimeMillis();
            float dt = ultimoCuadro == 0 ? 0 : Math.min(64, ahora - ultimoCuadro);
            ultimoCuadro = ahora;
            angulo = (angulo + dt * (latiendo ? 0.42f : 0.06f)) % 360f;
            if (!verde || SystemClock.uptimeMillis() - verdeDesde < 500) {
                giro.setRotate(angulo, cx, cy);
                aro.getShader().setLocalMatrix(giro);
                aro.setAlpha(verde ? Math.round(255 * Math.max(0, 1 - (ahora - verdeDesde) / 500f)) : 255);
                canvas.drawCircle(cx, cy, ra, aro);
            }
            if (verde) {
                float k = easeOut(Math.min(1f, (ahora - verdeDesde) / 600f));
                canvas.drawArc(caja, -90, 360 * k, false, listo);
            }
            if (errorDesde >= 0) {
                long te = ahora - errorDesde;
                if (te < 900) {
                    float k = te / 900f;
                    alerta.setAlpha(Math.round(255 * (1 - k) * (0.6f + 0.4f * (float) Math.abs(Math.cos(k * 3 * Math.PI)))));
                    canvas.drawCircle(cx, cy, ra, alerta);
                } else errorDesde = -1;
            }
        } else if (verde) canvas.drawCircle(cx, cy, r + 3 * den, listo);
        canvas.drawCircle(cx, cy, r, foto);
        if (capa >= 0) canvas.restoreToCount(capa);
        canvas.restore();
        if (!descansa && isShown()) postInvalidateOnAnimation();
    }

    private float flotacion(long t) {
        double f = (t % 3200) / 3200.0;
        return (float) (-flota * (0.5 - 0.5 * Math.cos(f * 2 * Math.PI)));
    }

    private static float easeOut(float x) { return 1 - (1 - x) * (1 - x) * (1 - x); }

    /** easeOutBack: pasa un poco de 1 y vuelve, como un rebote suave. */
    private static float rebote(float x) {
        float c1 = 1.70158f, c3 = c1 + 1, y = x - 1;
        return 1 + c3 * y * y * y + c1 * y * y;
    }

    /** La app vuelve a verse: otro paseo corto. */
    @Override protected void onWindowVisibilityChanged(int vis) {
        super.onWindowVisibilityChanged(vis);
        if (vis == VISIBLE && modo == ONDA) { inicio = SystemClock.uptimeMillis(); invalidate(); }
    }

    @Override protected void onVisibilityChanged(View v, int vis) {
        super.onVisibilityChanged(v, vis);
        if (vis == VISIBLE) invalidate();
    }
}
