package studio.nuevo;

import android.content.Context;
import android.graphics.Color;
import android.graphics.LinearGradient;
import android.graphics.Shader;
import android.graphics.drawable.ShapeDrawable;
import android.graphics.drawable.shapes.RoundRectShape;
import android.view.Gravity;
import android.view.View;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.HorizontalScrollView;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.function.Consumer;

/** Pestaña Galería: búsqueda, carpetas, favoritos, selección múltiple, papelera y elegir una imagen para otra función. */
final class PantallaGaleria {
    private final EstudioNativo e;
    private final Context c;
    private final ScrollView pagina;
    private final EditText buscar;
    private final TextView favoritosBoton, seleccionarBoton, papeleraBoton, mas, cuenta;
    private final EstadoVacio vacio;
    private final Selector carpeta;
    private final LinearLayout seleccion, cabeceraPapelera;
    /** Botones de la barra de selección: los de la galería y los de la papelera se muestran por separado. */
    private final ArrayList<View> botonesGaleria = new ArrayList<>(), botonesPapelera = new ArrayList<>();
    private final TextView cuentaPapelera;
    private final Rejilla rejilla;

    final ArrayList<JSONObject> items = new ArrayList<>();
    final ArrayList<String> carpetas = new ArrayList<>();
    int total;
    private String carpetaElegida;   // null = todas
    /** Abrir una imagen desde Crear cambia de carpeta solo para el visor; al volver a la pestaña se restaura. */
    private boolean carpetaPrestada;
    private String carpetaAnterior;
    /** Lo generado desde el celular queda en esta carpeta de la PC hasta que se toca Guardar. */
    static final String SIN_GUARDAR = ".sin_guardar";
    private int sinGuardar;
    private String q = "";
    private boolean favoritos, papelera, cargada, sucia, seleccionando;
    private final LinkedHashSet<String> marcadas = new LinkedHashSet<>();
    private Consumer<JSONObject> elegir;
    private int pedido;
    private boolean cargandoMas;
    private TextView resumen, borrarTodas;
    private LinearLayout filaResumen;
    private final Runnable buscarTarde;
    /** Ancho mínimo de miniatura (dp) de cada tamaño: más columnas con las chicas, menos con las grandes. */
    private static final float[] TAMANOS = {80, 108, 160};
    private static final String[] NOMBRES_TAMANO = {"chicas", "medianas", "grandes"};
    private int tamano;
    private TextView tamanoBoton;

    private void siguienteTamano() {
        tamano = (tamano + 1) % TAMANOS.length;
        e.prefs.edit().putInt("galeria_tamano", tamano).apply();
        rejilla.minimo(TAMANOS[tamano]);
        e.tostada("Miniaturas " + NOMBRES_TAMANO[tamano] + ".");
    }

    PantallaGaleria(EstudioNativo estudio) {
        e = estudio;
        c = estudio.getContext();
        LinearLayout col = Estilo.columna(c);
        col.addView(e.tituloPagina("Galería", null));

        LinearLayout b1 = Estilo.fila(c);
        buscar = Estilo.buscador(c, "Buscar por nombre");
        b1.addView(buscar, new LinearLayout.LayoutParams(0, -2, 1));
        favoritosBoton = Estilo.chico(c, "★");
        favoritosBoton.setMinWidth(dp(44));
        favoritosBoton.setMinHeight(dp(44));
        favoritosBoton.setOnClickListener(v -> { favoritos = !favoritos; papelera = false; cargar(true, null); });
        b1.addView(favoritosBoton, Estilo.margen(c, -2, -2, 0, 8));
        seleccionarBoton = Estilo.chico(c, "Elegir");
        seleccionarBoton.setMinHeight(dp(44));
        seleccionarBoton.setOnClickListener(v -> { if (seleccionando) salirSeleccion(); else { seleccionando = true; pintarSeleccion(); } });
        b1.addView(seleccionarBoton, Estilo.margen(c, -2, -2, 0, 8));
        // Tamaño de las miniaturas (chicas, medianas, grandes): se recuerda entre aperturas.
        tamanoBoton = Estilo.chico(c, "⊞");
        tamanoBoton.setMinWidth(dp(44));
        tamanoBoton.setMinHeight(dp(44));
        tamanoBoton.setContentDescription("Tamaño de las miniaturas");
        tamanoBoton.setOnClickListener(v -> { Vibra.clic(v); siguienteTamano(); });
        b1.addView(tamanoBoton, Estilo.margen(c, -2, -2, 0, 8));
        col.addView(b1, new LinearLayout.LayoutParams(-1, -2));
        buscarTarde = () -> { q = buscar.getText().toString().trim(); cargar(true, null); };
        buscar.addTextChangedListener(new PantallaCrear.Cambio(() -> {
            if (cambiandoTexto) return;
            e.main.removeCallbacks(buscarTarde);
            e.main.postDelayed(buscarTarde, 350);
        }));

        LinearLayout b2 = Estilo.fila(c);
        carpeta = new Selector(c, e.capas).titulo("Carpeta");
        carpeta.alCambiar(v -> { carpetaElegida = "*".equals(v) ? null : v; cargar(true, null); });
        b2.addView(carpeta, new LinearLayout.LayoutParams(0, -2, 1));
        papeleraBoton = Estilo.chico(c, "🗑 Papelera");
        papeleraBoton.setMinHeight(dp(44));
        papeleraBoton.setOnClickListener(v -> { papelera = !papelera; salirSeleccion(); cargar(true, null); });
        b2.addView(papeleraBoton, Estilo.margen(c, -2, -2, 0, 8));
        col.addView(b2, Estilo.arriba(c, 10));

        seleccion = Estilo.fila(c);
        seleccion.setPadding(dp(6), dp(6), dp(6), dp(6));
        seleccion.setBackground(Estilo.borde(Color.rgb(0x1d, 0x18, 0x30), Color.rgb(0x3a, 0x2d, 0x63), dp(1), dp(12)));
        cuenta = Estilo.texto(c, "0", 14, Estilo.TEXTO, Estilo.SEMI);
        cuenta.setPadding(dp(6), 0, dp(6), 0);
        seleccion.addView(cuenta);
        String[] acciones = {"Todas", "★", "Guardar", "Compartir", "Mover", "Borrar", "↩ Restaurar", "Borrar para siempre"};
        String[] claves = {"todas", "favorito", "guardar", "compartir", "mover", "borrar", "restaurar", "vaciar"};
        for (int i = 0; i < acciones.length; i++) {
            String clave = claves[i];
            TextView b = "borrar".equals(clave) || "vaciar".equals(clave) ? Estilo.chicoPeligro(c, acciones[i]) : Estilo.chico(c, acciones[i]);
            b.setOnClickListener(v -> accionSeleccion(clave));
            seleccion.addView(b, Estilo.margen(c, -2, -2, 0, 6));
            if ("restaurar".equals(clave) || "vaciar".equals(clave)) botonesPapelera.add(b);
            else if (!"todas".equals(clave)) botonesGaleria.add(b);
        }
        HorizontalScrollView hs = new HorizontalScrollView(c);
        hs.setHorizontalScrollBarEnabled(false);
        hs.addView(seleccion);
        seleccion.setVisibility(View.GONE);
        col.addView(hs, Estilo.arriba(c, 10));

        cabeceraPapelera = Estilo.fila(c);
        cuentaPapelera = Estilo.nota(c, "");
        cabeceraPapelera.addView(cuentaPapelera, Estilo.peso(c, 0));
        TextView vaciar = Estilo.chicoPeligro(c, "Vaciar papelera");
        vaciar.setOnClickListener(v -> e.capas.confirmar("Vaciar papelera", "Las imágenes se borran de la PC para siempre.", "Vaciar", true,
                () -> e.api.post("/api/galeria/vaciar", EstudioNativo.obj("rutas", new JSONArray()), (r, b, x) -> {
                    if (x != null) { e.error(x); return; }
                    e.tostada("Papelera vacía.");
                    cargar(true, null);
                })));
        cabeceraPapelera.addView(vaciar);
        cabeceraPapelera.setVisibility(View.GONE);
        col.addView(cabeceraPapelera, Estilo.arriba(c, 10));

        filaResumen = Estilo.fila(c);
        resumen = Estilo.nota(c, "");
        filaResumen.addView(resumen, Estilo.peso(c, 0));
        borrarTodas = Estilo.chicoPeligro(c, "Borrar todas");
        borrarTodas.setOnClickListener(v -> confirmarBorrarTodas());
        filaResumen.addView(borrarTodas);
        filaResumen.setVisibility(View.GONE);
        col.addView(filaResumen, Estilo.arriba(c, 10));

        tamano = Math.max(0, Math.min(TAMANOS.length - 1, e.prefs.getInt("galeria_tamano", 1)));
        rejilla = new Rejilla(c, TAMANOS[tamano], 4, 1f);
        // Reciclado: con miles de imágenes solo existen las miniaturas cercanas a la pantalla.
        rejilla.reciclar(new Rejilla.Adaptador() {
            @Override public View crear() { return new Miniatura(); }
            @Override public void enlazar(View celda, int indice) { ((Miniatura) celda).enlazar(indice); }
        });
        col.addView(rejilla, Estilo.arriba(c, 8));
        mas = Estilo.secundario(c, "Cargar más");
        mas.setOnClickListener(v -> cargarMas());
        mas.setVisibility(View.GONE);
        col.addView(mas, Estilo.arriba(c, 12));
        vacio = new EstadoVacio(c);
        col.addView(vacio, new LinearLayout.LayoutParams(-1, -2));
        pagina = e.pagina(col, false);
        // Desplazamiento infinito: a dos pantallas del final ya se pide la próxima tanda.
        pagina.setOnScrollChangeListener((v, x, y, ox, oy) -> { rejilla.revisar(); revisarFinal(); });
        pintarCarpetas();
        pintarBotones();
    }

    View vista() { return pagina; }

    private int dp(float v) { return Estilo.dp(c, v); }

    boolean cargada() { return cargada; }
    boolean seleccionando() { return seleccionando; }

    /** Algo nuevo en la PC: se recarga la próxima vez que se muestre. */
    void sucia() { if (cargada) sucia = true; }

    void mostrada() {
        if (carpetaPrestada) {
            carpetaPrestada = false;
            carpetaElegida = carpetaAnterior;
            cargar(true, null);
            return;
        }
        if (!cargada || sucia) cargar(true, null);
        else rejilla.post(rejilla::revisar);
    }

    void soloFavoritos() {
        favoritos = true;
        papelera = false;
        cargar(true, null);
    }

    private void pintarBotones() {
        papeleraBoton.setText(papelera ? "← Volver" : "🗑 Papelera");
        favoritosBoton.setBackground(Estilo.tocable(favoritos ? Estilo.borde(Estilo.alfa(Estilo.ORO, .15f), Estilo.ORO, dp(1), dp(10))
                : Estilo.borde(Estilo.CHICO_FONDO, Estilo.BORDE, dp(1), dp(10)), dp(10)));
        favoritosBoton.setTextColor(favoritos ? Estilo.ORO : Estilo.TEXTO);
    }

    private void pintarCarpetas() {
        ArrayList<String[]> o = new ArrayList<>();
        o.add(new String[]{"*", "Todas las carpetas"});
        for (String x : carpetas) o.add(new String[]{x, x.isEmpty() ? "Principal" : x});
        if (sinGuardar > 0 || SIN_GUARDAR.equals(carpetaElegida)) o.add(new String[]{SIN_GUARDAR, "⏳ Sin guardar (" + sinGuardar + ")"});
        carpeta.opciones(o);
        carpeta.poner(carpetaElegida == null ? "*" : carpetaElegida);
    }

    void cargar(boolean desdeCero, Runnable fin) {
        int este = ++pedido;
        if (desdeCero) { items.clear(); total = 0; cargandoMas = false; }
        cargada = true;
        sucia = false;
        pintarBotones();
        String ruta;
        if (papelera) ruta = "/api/galeria/papelera";
        else {
            StringBuilder p = new StringBuilder("/api/galeria?desde=").append(items.size()).append("&cantidad=60");
            if (carpetaElegida != null) p.append("&carpeta=").append(EstudioNativo.enc(carpetaElegida));
            if (!q.isEmpty()) p.append("&q=").append(EstudioNativo.enc(q));
            if (favoritos) p.append("&favoritos=1");
            ruta = p.toString();
        }
        e.api.get(ruta, (r, b, x) -> {
            if (este != pedido) return;
            cargandoMas = false;
            mas.setText("Cargar más");
            if (x != null && !desdeCero && !items.isEmpty()) {
                // Falló «cargar más»: la grilla se queda como está.
                e.tostada(x.getMessage());
                pintarResto();
                if (fin != null) fin.run();
                return;
            }
            if (x != null) {
                rejilla.cantidad(0, true);
                vacio.mostrar("⚠", "No se pudo cargar la galería", x.getMessage(), "Reintentar", () -> cargar(true, null));
                mas.setVisibility(View.GONE);
                if (fin != null) fin.run();
                return;
            }
            if (papelera) { items.clear(); items.addAll(EstudioNativo.lista(r.optJSONArray("imagenes"))); total = items.size(); }
            else {
                items.addAll(EstudioNativo.lista(r.optJSONArray("imagenes")));
                total = r.optInt("total", items.size());
                EstudioNativo.llenar(carpetas, r.optJSONArray("carpetas"));
                sinGuardar = r.optInt("sin_guardar");
                pintarCarpetas();
            }
            pintar(desdeCero ? 0 : rejilla.cantidad());
            if (fin != null) fin.run();
        });
    }

    String miniaturaUrl(JSONObject item) {
        return (papelera ? "/api/papelera/miniatura?ruta=" : "/api/galeria/miniatura?ruta=") + EstudioNativo.enc(item.optString("ruta")) + "&v=" + item.optLong("fecha");
    }

    /** Arma la grilla; desde: celdas que ya están (al cargar más solo se agregan las nuevas). */
    void pintar(int desde) {
        if (desde <= 0 || desde > items.size()) { animadas.clear(); rejilla.cantidad(items.size(), true); }
        else { rejilla.cantidad(items.size(), false); repintarMarcas(); }
        pintarResto();
    }

    /** Rearma sin la entrada escalonada (al quitar o devolver una imagen la grilla no "parpadea"). */
    private void pintarQuieto() {
        animadas.set(0, Math.max(1, items.size() + 1));
        rejilla.cantidad(items.size(), true);
        pintarResto();
    }

    /** Manda a la papelera todas las imágenes (o las de la carpeta elegida), después de confirmar. */
    private void confirmarBorrarTodas() {
        int n = Math.max(total, items.size());
        if (n == 0) return;
        String cuantas = n == 1 ? "La imagen" : String.format(java.util.Locale.ROOT, "Las %,d imágenes", n).replace(',', '.');
        String donde = carpetaElegida == null ? " de la galería" : carpetaElegida.isEmpty() ? " de la carpeta principal" : " de la carpeta «" + (SIN_GUARDAR.equals(carpetaElegida) ? "Sin guardar" : carpetaElegida) + "» (las demás carpetas no se tocan)";
        String nombreCarpeta = SIN_GUARDAR.equals(carpetaElegida) ? "Sin guardar" : carpetaElegida;
        e.capas.confirmar(carpetaElegida == null ? "Borrar todas las imágenes" : carpetaElegida.isEmpty() ? "Borrar la carpeta principal" : "Borrar la carpeta «" + nombreCarpeta + "»",
                cuantas + donde + (n == 1 ? " va" : " van") + " a la papelera. Desde ahí las podés restaurar o borrar para siempre.",
                "Borrar " + (n == 1 ? "1" : String.valueOf(n)), true, () -> {
                    borrarTodas.setEnabled(false);
                    e.api.post("/api/galeria/borrar_todo", EstudioNativo.obj("carpeta", carpetaElegida == null ? JSONObject.NULL : carpetaElegida), (r, b, x) -> {
                        borrarTodas.setEnabled(true);
                        if (x != null) { e.error(x); return; }
                        int m = r.optInt("movidas");
                        e.tostada(m == 1 ? "1 imagen en la papelera." : m + " imágenes en la papelera.");
                        salirSeleccion();
                        cargar(true, null);
                    });
                });
    }

    private void pintarResto() {
        cabeceraPapelera.setVisibility(papelera && !items.isEmpty() ? View.VISIBLE : View.GONE);
        cuentaPapelera.setText(items.size() + " en la papelera");
        if (!items.isEmpty()) vacio.ocultar();
        else if (papelera) vacio.mostrar("🗑", "La papelera está vacía", "Las imágenes que borres quedan acá un tiempo por si te arrepentís.", null, null);
        else if (favoritos) vacio.mostrar("♥", "Todavía no hay favoritos", "Tocá la ★ en una imagen para guardarla acá.", null, null);
        else if (SIN_GUARDAR.equals(carpetaElegida) && q.isEmpty()) vacio.mostrar("⏳", "No hay imágenes sin guardar", "Lo que generes desde el celular espera acá hasta que toques Guardar; no se borra sola salvo que actives el borrado automático en Ajustes.", null, null);
        else if (!q.isEmpty() || carpetaElegida != null) vacio.mostrar("🔍", "No se encontró nada", "Probá con otra búsqueda u otra carpeta.", null, null);
        else vacio.mostrar("🖼", "Tu galería está vacía", "Las imágenes que crees van a aparecer acá.", "Crear una imagen", () -> e.mostrarVista("crear"));
        mas.setVisibility(papelera || items.size() >= total ? View.GONE : View.VISIBLE);
        filaResumen.setVisibility(papelera || items.isEmpty() ? View.GONE : View.VISIBLE);
        // Solo sin búsqueda ni favoritos: el puente borra "todas" o "todas las de la carpeta", nada más fino.
        borrarTodas.setVisibility(!favoritos && q.isEmpty() && elegir == null ? View.VISIBLE : View.GONE);
        borrarTodas.setText(carpetaElegida == null ? "Borrar todas" : "Borrar esta carpeta");
        int n = Math.max(total, items.size());
        resumen.setText((n == 1 ? "1 imagen" : String.format(java.util.Locale.ROOT, "%,d imágenes", n).replace(',', '.'))
                + (favoritos ? (n == 1 ? " favorita" : " favoritas") : ""));
        pintarSeleccion();
        rejilla.post(() -> { rejilla.revisar(); revisarFinal(); });
    }

    /** Pide la próxima tanda si quedan imágenes y no hay un pedido en curso. */
    void cargarMas() {
        if (cargandoMas || papelera || items.size() >= total) return;
        cargandoMas = true;
        mas.setText("Cargando…");
        cargar(false, null);
    }

    private void revisarFinal() {
        if (cargandoMas || papelera || items.size() >= total || !"galeria".equals(e.vista)) return;
        View hijo = pagina.getChildAt(0);
        if (hijo != null && pagina.getScrollY() + pagina.getHeight() * 3 >= hijo.getHeight()) cargarMas();
    }

    /** Refresca ★ y marcas sin rearmar. */
    void repintarMarcas() {
        rejilla.paraActivas(v -> ((Miniatura) v).marcar());
    }

    /** Índices que ya hicieron la entrada escalonada (no se repite al volver a pasar por ellos). */
    private final java.util.BitSet animadas = new java.util.BitSet();

    private final class Miniatura extends FrameLayout implements Rejilla.Diferida {
        private int indice = -1;
        private final ImageView foto;
        private final TextView estrella, marca;
        private boolean cargada;
        private final Brillo brillo = new Brillo();

        Miniatura() {
            super(c);
            setClipToOutline(true);
            setBackground(brillo);
            foto = new ImageView(c);
            foto.setScaleType(ImageView.ScaleType.CENTER_CROP);
            addView(foto, new LayoutParams(-1, -1));
            estrella = Estilo.texto(c, "★", 14, Estilo.ORO, Estilo.NORMAL);
            estrella.setShadowLayer(dp(2), 0, dp(1), Color.BLACK);
            LayoutParams pe = new LayoutParams(-2, -2, Gravity.TOP | Gravity.END);
            pe.topMargin = dp(4);
            pe.rightMargin = dp(6);
            addView(estrella, pe);
            marca = Estilo.texto(c, "✓", 13, Color.WHITE, Estilo.NORMAL);
            marca.setGravity(Gravity.CENTER);
            marca.setBackground(Estilo.redondo(Estilo.VIOLETA, dp(10)));
            LayoutParams pm = new LayoutParams(dp(20), dp(20), Gravity.TOP | Gravity.START);
            pm.topMargin = dp(4);
            pm.leftMargin = dp(6);
            addView(marca, pm);
            setClickable(true);
            setOnClickListener(v -> tocar(indice));
            setOnLongClickListener(v -> {
                if (elegir != null || indice < 0 || indice >= items.size()) return false;
                seleccionando = true;
                alternarMarca(items.get(indice));
                return true;
            });
            Estilo.presionable(this, .96f);
            marcar();
        }

        /** Reutiliza la celda para otra imagen. */
        void enlazar(int i) {
            if (cargada) liberar();
            animate().cancel();
            setAlpha(1f); setScaleX(1f); setScaleY(1f);
            indice = i;
            brillo.reanudar();
            marcar();
        }

        void marcar() {
            if (indice < 0 || indice >= items.size()) return;
            JSONObject item = items.get(indice);
            estrella.setVisibility(item.optBoolean("favorito") ? VISIBLE : GONE);
            boolean m = marcadas.contains(item.optString("ruta"));
            marca.setVisibility(m ? VISIBLE : GONE);
            setForeground(m ? Estilo.borde(Color.TRANSPARENT, Estilo.VIOLETA, dp(3), dp(6)) : null);
        }

        @Override public void cargar() {
            if (cargada || indice < 0 || indice >= items.size()) return;
            cargada = true;
            if (!animadas.get(indice)) {
                animadas.set(indice);
                setAlpha(0f);
                setScaleX(.94f); setScaleY(.94f);
                animate().alpha(1).scaleX(1).scaleY(1).setStartDelay((indice % 18) * 22L).setDuration(380)
                        .setInterpolator(ENTRADA).start();
            }
            e.img.en(foto, miniaturaUrl(items.get(indice)), 320, () -> brillo.parar());
        }

        @Override public void liberar() {
            if (!cargada) return;
            cargada = false;
            Imagenes.soltar(foto);
            brillo.reanudar();
        }

        /** Fondo .miniatura.cargando: brillo diagonal que corre hasta que llega la imagen.
         *  Un solo degradado por celda; cada cuadro solo mueve su matriz (sin asignar nada). */
        private final class Brillo extends ShapeDrawable {
            private boolean activo = true;
            private long inicio = System.currentTimeMillis();
            private LinearGradient degradado;
            private final android.graphics.Matrix matriz = new android.graphics.Matrix();
            Brillo() { super(new RoundRectShape(radios(dp(6)), null, null)); }
            void parar() {
                if (!activo) return;
                activo = false;
                getPaint().setShader(null);
                getPaint().setColor(Color.rgb(0x1a, 0x1a, 0x26));
                invalidateSelf();
            }
            void reanudar() {
                if (activo) return;
                activo = true;
                inicio = System.currentTimeMillis();
                if (degradado != null) getPaint().setShader(degradado);
                invalidateSelf();
            }
            @Override protected void onBoundsChange(android.graphics.Rect r) {
                super.onBoundsChange(r);
                float w = Math.max(1, r.width());
                degradado = new LinearGradient(0, 0, w, w * 0.36f, BRILLO, BRILLO_POS, Shader.TileMode.CLAMP);
                if (activo) getPaint().setShader(degradado);
            }
            @Override public void draw(android.graphics.Canvas canvas) {
                if (activo && degradado != null) {
                    float w = getBounds().width();
                    float f = ((System.currentTimeMillis() - inicio) % 1200) / 1200f;
                    matriz.setTranslate(-w + f * 2 * w, 0);
                    degradado.setLocalMatrix(matriz);
                    Miniatura.this.postInvalidateOnAnimation();
                }
                super.draw(canvas);
            }
        }
    }

    private static final int[] BRILLO = {Color.rgb(0x15, 0x15, 0x1f), Color.rgb(0x22, 0x22, 0x3a), Color.rgb(0x15, 0x15, 0x1f)};
    private static final float[] BRILLO_POS = {.3f, .5f, .7f};
    private static final android.view.animation.PathInterpolator ENTRADA = new android.view.animation.PathInterpolator(.22f, .8f, .24f, 1f);

    private static float[] radios(float r) { return new float[]{r, r, r, r, r, r, r, r}; }

    private void tocar(int indice) {
        if (indice < 0 || indice >= items.size()) return;
        JSONObject item = items.get(indice);
        if (elegir != null) { Consumer<JSONObject> fin = elegir; terminarEleccion(); fin.accept(item); }
        else if (seleccionando) alternarMarca(item);
        else if (papelera) menuPapelera(item);
        else e.visor.abrir(indice);
    }

    // Selección ------------------------------------------------------------------------------------------

    private void alternarMarca(JSONObject item) {
        String r = item.optString("ruta");
        if (!marcadas.remove(r)) marcadas.add(r);
        repintarMarcas();
        pintarSeleccion();
    }

    private void salirSeleccion() {
        seleccionando = false;
        marcadas.clear();
        repintarMarcas();
        pintarSeleccion();
    }

    private void pintarSeleccion() {
        seleccion.setVisibility(seleccionando ? View.VISIBLE : View.GONE);
        ((View) seleccion.getParent()).setVisibility(seleccionando ? View.VISIBLE : View.GONE);
        cuenta.setText(String.valueOf(marcadas.size()));
        seleccionarBoton.setText(seleccionando ? "Listo" : "Elegir");
        for (View b : botonesGaleria) b.setVisibility(papelera ? View.GONE : View.VISIBLE);
        for (View b : botonesPapelera) b.setVisibility(papelera ? View.VISIBLE : View.GONE);
    }

    private JSONObject item(String ruta) {
        for (JSONObject i : items) if (i.optString("ruta").equals(ruta)) return i;
        return null;
    }

    private void accionSeleccion(String accion) {
        if ("todas".equals(accion)) {
            boolean todas = marcadas.size() >= items.size();
            marcadas.clear();
            if (!todas) for (JSONObject i : items) marcadas.add(i.optString("ruta"));
            repintarMarcas();
            pintarSeleccion();
            return;
        }
        ArrayList<String> rutas = new ArrayList<>(marcadas);
        if (rutas.isEmpty()) { e.tostada("Tocá las imágenes para elegirlas."); return; }
        JSONArray lista = new JSONArray();
        for (String r : rutas) lista.put(r);
        switch (accion) {
            case "favorito": {
                boolean todas = true;
                for (String r : rutas) { JSONObject i = item(r); todas &= i != null && i.optBoolean("favorito"); }
                final boolean valor = !todas;
                EstudioNativo.Espera espera = new EstudioNativo.Espera(rutas.size(), () -> {
                    e.tostada(valor ? "Agregadas a favoritos." : "Quitadas de favoritos.");
                    salirSeleccion();
                    cargar(true, null);
                });
                for (String r : rutas) e.api.post("/api/galeria/favorito", EstudioNativo.obj("ruta", r, "valor", valor), (a, b, x) -> {
                    if (x != null) e.error(x);
                    espera.listo();
                });
                break;
            }
            case "guardar":
                // Primero pasa a la galería de la PC lo que estaba sin guardar; después, al teléfono.
                conservar(lista, guardadas -> {
                    JSONArray hasta30 = new JSONArray();
                    for (int i = 0; i < Math.min(30, guardadas.length()); i++) hasta30.put(guardadas.optString(i));
                    e.guardarEnTelefono(EstudioNativo.obj("rutas", hasta30));
                    if (SIN_GUARDAR.equals(carpetaElegida)) { salirSeleccion(); cargar(true, null); }
                });
                break;
            case "compartir": {
                JSONArray hasta30 = new JSONArray();
                for (int i = 0; i < Math.min(30, rutas.size()); i++) hasta30.put(rutas.get(i));
                e.inicio.mediosNativos(accion, EstudioNativo.obj("rutas", hasta30), r -> {
                    if (r.has("error")) e.tostada(r.optString("error"));
                });
                break;
            }
            case "restaurar":
                e.api.post("/api/galeria/restaurar", EstudioNativo.obj("rutas", lista), (r, b, x) -> {
                    if (x != null) e.error(x);
                    else e.tostada(rutas.size() == 1 ? "1 imagen restaurada." : rutas.size() + " imágenes restauradas.");
                    salirSeleccion();
                    sucia();
                    cargar(true, null);
                });
                break;
            case "vaciar":
                e.capas.confirmar("Borrar para siempre", (rutas.size() == 1 ? "La imagen elegida se borra" : "Las " + rutas.size() + " imágenes elegidas se borran")
                        + " de la PC y no se pueden recuperar.", "Borrar " + rutas.size(), true, () ->
                        e.api.post("/api/galeria/vaciar", EstudioNativo.obj("rutas", lista), (r, b, x) -> {
                            if (x != null) e.error(x);
                            else e.tostada(rutas.size() == 1 ? "1 imagen borrada." : rutas.size() + " imágenes borradas.");
                            salirSeleccion();
                            cargar(true, null);
                        }));
                break;
            case "mover":
                e.capas.pedirTexto("Mover a la carpeta", "", "Mover", carpetas, destino -> e.api.post("/api/galeria/mover",
                        EstudioNativo.obj("rutas", lista, "carpeta", destino), (r, b, x) -> {
                            if (x != null) { e.error(x); return; }
                            e.tostada("Imágenes movidas.");
                            salirSeleccion();
                            cargar(true, null);
                        }));
                break;
            default:
                // Sin preguntar: va a la papelera y la tostada ofrece deshacer.
                e.api.post("/api/galeria/borrar", EstudioNativo.obj("rutas", lista), (r, b, x) -> {
                    if (x != null) { e.error(x); return; }
                    JSONArray movidas = r.optJSONArray("papelera");
                    ArrayList<String> nombres = new ArrayList<>();
                    ArrayList<String> favs = new ArrayList<>();
                    for (String ruta : rutas) {
                        JSONObject i = item(ruta);
                        if (i == null) continue;
                        nombres.add(i.optString("nombre"));
                        if (i.optBoolean("favorito")) favs.add(ruta);
                        int k = items.indexOf(i);
                        if (k >= 0) { items.remove(k); total = Math.max(0, total - 1); }
                    }
                    e.crear.imagenesBorradas(nombres);
                    seleccionando = false;
                    marcadas.clear();
                    pintarQuieto();
                    int n = movidas == null ? rutas.size() : movidas.length();
                    e.capas.tostada(n == 1 ? "1 imagen en la papelera." : n + " imágenes en la papelera.", "DESHACER", () -> {
                        if (movidas == null || movidas.length() == 0) return;
                        e.api.post("/api/galeria/restaurar", EstudioNativo.obj("rutas", movidas), (a, bb, xx) -> {
                            if (xx != null) { e.error(xx); return; }
                            EstudioNativo.Espera espera = new EstudioNativo.Espera(Math.max(1, favs.size()), () -> cargar(true, null));
                            if (favs.isEmpty()) espera.listo();
                            for (String f : favs) e.api.post("/api/galeria/favorito", EstudioNativo.obj("ruta", f, "valor", true), (q1, q2, q3) -> espera.listo());
                            e.tostada(n == 1 ? "Imagen restaurada." : "Imágenes restauradas.");
                        });
                    });
                });
        }
    }

    private void menuPapelera(JSONObject item) {
        ImageView vista = new ImageView(c);
        vista.setAdjustViewBounds(true);
        vista.setClipToOutline(true);
        vista.setBackground(Estilo.redondo(Estilo.ITEM, dp(12)));
        vista.setMinimumHeight(dp(160));
        e.img.en(vista, miniaturaUrl(item), 640, () -> vista.setMinimumHeight(0));
        vista.setLayoutParams(new LinearLayout.LayoutParams(-1, -2));
        TextView restaurar = Estilo.opcion(c, "↩ Restaurar", false), borrar = Estilo.opcion(c, "Borrar para siempre", true);
        JSONArray una = new JSONArray().put(item.optString("ruta"));
        restaurar.setOnClickListener(v -> {
            e.capas.cerrarHojas();
            e.api.post("/api/galeria/restaurar", EstudioNativo.obj("rutas", una), (r, b, x) -> {
                if (x != null) e.error(x); else e.tostada("Imagen restaurada.");
                cargar(true, null);
            });
        });
        borrar.setOnClickListener(v -> e.capas.confirmar("Borrar para siempre", "La imagen se borra de la PC y no se puede recuperar.", "Borrar", true, () -> {
            e.capas.cerrarHojas();
            e.api.post("/api/galeria/vaciar", EstudioNativo.obj("rutas", una), (r, b, x) -> {
                if (x != null) e.error(x); else e.tostada("Imagen borrada.");
                cargar(true, null);
            });
        }));
        e.capas.hoja(vista, e.capas.espacio(10), Estilo.h3(c, item.optString("nombre")), e.capas.espacio(4), restaurar, borrar);
    }

    // Elegir una imagen para otra función (retrato) ----------------------------------------

    void elegir(String texto, Consumer<JSONObject> fin) {
        elegir = fin;
        papelera = false;
        if (seleccionando) salirSeleccion();
        e.bandaElegir(texto);
        e.mostrarVista("galeria");
    }

    void terminarEleccion() {
        elegir = null;
        e.bandaElegir(null);
    }

    /** Muestra la galería sin filtros y abre el visor en la imagen con ese nombre (o corre siNo). */
    static boolean sinGuardar(String ruta) { return ruta.startsWith(SIN_GUARDAR + "/"); }

    /** Guardar en la PC: lo de «Sin guardar» pasa a la galería; listo recibe las rutas nuevas. */
    void conservar(JSONArray rutas, Consumer<JSONArray> listo) {
        boolean hace = false;
        for (int i = 0; i < rutas.length(); i++) hace |= sinGuardar(rutas.optString(i));
        if (!hace) { listo.accept(rutas); return; }
        e.api.post("/api/galeria/guardar", EstudioNativo.obj("rutas", rutas), (r, b, x) -> {
            if (x != null) { e.error(x); return; }
            sucia();
            listo.accept(r.optJSONArray("rutas") == null ? new JSONArray() : r.optJSONArray("rutas"));
        });
    }

    void verNombre(String nombre, Runnable siNo) { verNombre(nombre, null, siNo); }

    void verNombre(String nombre, String enCarpeta, Runnable siNo) {
        if (!carpetaPrestada) carpetaAnterior = carpetaElegida;
        carpetaPrestada = !"galeria".equals(e.vista);
        carpetaElegida = enCarpeta;
        q = "";
        favoritos = false;
        papelera = false;
        if (seleccionando) salirSeleccion();
        cambiandoTexto = true;
        buscar.setText("");
        cambiandoTexto = false;
        cargar(true, () -> {
            for (int i = 0; i < items.size(); i++) if (items.get(i).optString("nombre").equals(nombre)) { e.visor.abrir(i); return; }
            siNo.run();
        });
    }

    private boolean cambiandoTexto;

    boolean enPapelera() { return papelera; }

    /** Atrás: elegir → selección → papelera. */
    boolean volver() {
        if (elegir != null) { terminarEleccion(); return true; }
        if (!"galeria".equals(e.vista)) return false;
        if (seleccionando) { salirSeleccion(); return true; }
        if (papelera) { papelera = false; cargar(true, null); return true; }
        return false;
    }

    /** Visor: quita la imagen borrada de la lista. */
    void quitar(int indice) {
        if (indice < 0 || indice >= items.size()) return;
        items.remove(indice);
        total = Math.max(0, total - 1);
        pintarQuieto();
    }

    /** Devuelve una imagen restaurada a su lugar; da el índice donde quedó. */
    int reinsertar(int pos, JSONObject item) {
        if (item(item.optString("ruta")) != null) return items.indexOf(item(item.optString("ruta")));
        int en = Math.max(0, Math.min(pos < 0 ? 0 : pos, items.size()));
        items.add(en, item);
        total++;
        pintarQuieto();
        return en;
    }

    /** Celda visible de ese índice (o null si está reciclada). */
    View celda(int indice) { return rejilla.activa(indice); }

    /** Miniatura ya cargada (sirve de imagen provisoria en el visor). */
    android.graphics.Bitmap miniatura(int indice) {
        return indice < 0 || indice >= items.size() ? null : e.img.enCache(miniaturaUrl(items.get(indice)), 320);
    }

    /**
     * Rectángulo en pantalla de la miniatura (para abrir y cerrar el visor desde ella). Con desplazar, si la celda
     * quedó fuera de la vista, mueve la página para que se vea.
     */
    boolean rectMiniatura(int indice, android.graphics.Rect out, boolean desplazar) {
        if (!"galeria".equals(e.vista) || !pagina.isShown() || indice < 0 || indice >= items.size()) return false;
        if (!rejilla.rectCelda(indice, out)) return false;
        int[] p = new int[2];
        pagina.getLocationOnScreen(p);
        int arriba = p[1], abajo = p[1] + pagina.getHeight();
        if (out.top >= arriba && out.bottom <= abajo) return true;
        if (!desplazar) return out.bottom > arriba && out.top < abajo;
        int mover = out.top < arriba ? out.top - arriba - dp(12) : out.bottom - abajo + dp(12);
        pagina.scrollBy(0, mover);
        rejilla.revisar();
        return rejilla.rectCelda(indice, out);
    }
}
