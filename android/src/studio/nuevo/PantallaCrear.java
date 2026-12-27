package studio.nuevo;

import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.text.Editable;
import android.text.SpannableStringBuilder;
import android.text.Spanned;
import android.text.TextWatcher;
import android.text.style.ForegroundColorSpan;
import android.text.style.StyleSpan;
import android.view.Gravity;
import android.view.View;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.HorizontalScrollView;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.SeekBar;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.Iterator;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Random;
import java.util.Set;

/** Pestaña Crear: sesión compartida con la PC, lienzo del resultado, lote y todo lo que arma la generación. */
final class PantallaCrear {
    static final int MAX_PERSONAJES = 10;
    private static final Set<String> ETIQUETAS_CANTIDAD = new HashSet<>(Arrays.asList(
            "solo", "1girl", "1boy", "1person", "1other", "multiple girls", "multiple boys", "multiple others"));
    private static final String[] ANTI_CLON = {"clone", "twins", "duplicate", "multiple persona", "multiple views"};
    private static final String AUTOR = "movil-" + Long.toString(Math.abs(new Random().nextLong()), 36).substring(0, 8);

    private final EstudioNativo e;
    private final Context c;
    private final ScrollView pagina;

    // Sesión ---------------------------------------------------------------------------------------------
    final ArrayList<JSONObject> elegidos = new ArrayList<>();
    ArrayList<String> elegidosIds = new ArrayList<>();
    String personajeTexto;
    private TextView refinar, sumarPersonaje;
    private EditText nombrePersonaje;
    String negativoExtra = "";
    JSONObject ajustesImagen;
    JSONObject escena = new JSONObject();
    final ArrayList<JSONObject> loraFilas = new ArrayList<>();
    boolean tamanoElegido;
    long versionSesion;
    private boolean aplicandoRemota;
    private String controlImagen;
    private final Runnable envio = this::enviarSesion;

    // Vistas ---------------------------------------------------------------------------------------------
    private final TextView estadoResultado, datosResultado, perfil, elegidosNota, escenaResumen, cantidadValor, muestreoTexto,
            loraNota, controlNota, mensaje, controlTitulo, avisoGuardar, avisoSemilla;
    /** Imágenes que ya se guardaron desde acá («id:índice»), por si el sondeo todavía trae la ruta vieja. */
    private final HashSet<String> guardadas = new HashSet<>();
    private final Lienzo lienzo;
    private final HorizontalScrollView loteScroll;
    private final LinearLayout lote, acciones, elegidosCaja, lorasCaja, controlCaja;
    private final Selector modelo, tamano, controlModelo, reescalado;
    private final EditText positivo, semilla;
    private final EditText[] controlNumeros = new EditText[5];
    private final CheckBox semillaAzar, controlActivo, autocontrol, retoqueCaras, nitidez, pulirGemini;
    private final SeekBar cantidad;
    private final TextView loraAgregar;
    private final HorizontalScrollView recientesScroll;
    private final LinearLayout recientesCaja;
    private final ArrayList<TextView> chipsCantidad = new ArrayList<>();
    private final ImageView controlVista;

    // Lote mostrado --------------------------------------------------------------------------------------
    private String loteId;
    private int sel = -1;
    private final Set<Integer> vistos = new HashSet<>();
    /** Nombres de archivo mandados a la papelera: no vuelven a mostrarse aunque el puente repita el trabajo. */
    private final Set<String> borradas = new HashSet<>();
    private JSONObject trabajo;
    private String mostrado;

    PantallaCrear(EstudioNativo estudio) {
        e = estudio;
        c = estudio.getContext();
        LinearLayout col = Estilo.columna(c);

        // Resultado --------------------------------------------------------------------------------------
        estadoResultado = Estilo.texto(c, "", 14, Estilo.SUAVE, Estilo.NORMAL);
        estadoResultado.setVisibility(View.GONE);
        col.addView(estadoResultado, margenAbajo(6));
        lienzo = new Lienzo(c);
        lienzo.alTocar(this::verResultado);
        lienzo.alPasar(this::moverLote);
        LinearLayout.LayoutParams pl = new LinearLayout.LayoutParams(-2, -2);
        pl.gravity = Gravity.CENTER_HORIZONTAL;
        col.addView(lienzo, pl);
        loteScroll = new HorizontalScrollView(c);
        loteScroll.setHorizontalScrollBarEnabled(false);
        loteScroll.setClipToPadding(false);
        lote = Estilo.fila(c);
        lote.setPadding(dp(2), dp(10), dp(2), dp(2));
        loteScroll.addView(lote);
        loteScroll.setVisibility(View.GONE);
        col.addView(loteScroll, new LinearLayout.LayoutParams(-1, -2));
        datosResultado = Estilo.texto(c, "", 12, Estilo.SUAVE, Estilo.NORMAL);
        datosResultado.setGravity(Gravity.CENTER);
        col.addView(datosResultado, Estilo.arriba(c, 6));
        // Aviso debajo de la imagen (nunca encima): la imagen sigue en «Sin guardar» hasta tocar Guardar.
        avisoGuardar = Estilo.texto(c, "", 12.5f, Estilo.ORO, Estilo.MEDIA);
        avisoGuardar.setGravity(Gravity.CENTER);
        avisoGuardar.setVisibility(View.GONE);
        col.addView(avisoGuardar, Estilo.arriba(c, 4));
        LinearLayout ver = Estilo.botonIcono(c, "ver", "Ver"), rep = Estilo.botonIcono(c, "repetir", "Repetir"),
                var = Estilo.botonIcono(c, "variacion", "Variación"), cero = Estilo.botonIcono(c, "nuevo", "Nuevo"),
                guardar = Estilo.botonIcono(c, "guardar", "Guardar"), compartir = Estilo.botonIcono(c, "compartir", "Compartir"),
                copiarB = Estilo.botonIcono(c, "copiar", "Copiar");
        ver.setOnClickListener(v -> verResultado());
        rep.setOnClickListener(v -> repetir());
        var.setOnClickListener(v -> generar((long) new Random().nextInt(2147483647), -1));
        cero.setOnClickListener(v -> desdeCero());
        guardar.setOnClickListener(v -> medioActual("guardar"));
        compartir.setOnClickListener(v -> medioActual("compartir"));
        copiarB.setOnClickListener(v -> medioActual("copiar"));
        acciones = Estilo.filaIconos(c, ver, rep, var, cero, guardar, compartir, copiarB);
        acciones.setVisibility(View.GONE);
        col.addView(acciones, Estilo.arriba(c, 8));

        // Formulario -------------------------------------------------------------------------------------
        col.addView(titulo("Modelo"), Estilo.arriba(c, 16));
        modelo = new Selector(c, e.capas).titulo("Modelo").vacio("Sin modelos");
        modelo.alCambiar(v -> aplicarModelo(true));
        col.addView(modelo, Estilo.arriba(c, 6));
        perfil = Estilo.texto(c, "", 12, Estilo.SUAVE, Estilo.NORMAL);
        col.addView(perfil, Estilo.arriba(c, 6));

        col.addView(titulo("Personajes"), Estilo.arriba(c, 14));
        HorizontalScrollView es = new HorizontalScrollView(c);
        es.setHorizontalScrollBarEnabled(false);
        elegidosCaja = Estilo.fila(c);
        elegidosCaja.setPadding(0, dp(2), 0, dp(4));
        es.addView(elegidosCaja);
        col.addView(es, Estilo.arriba(c, 6));
        elegidosNota = Estilo.nota(c, "");
        elegidosNota.setVisibility(View.GONE);
        col.addView(elegidosNota, Estilo.arriba(c, 2));

        // Cualquier personaje por su nombre: con ficha se elige; sin ficha entra armado desde internet.
        LinearLayout np = Estilo.fila(c);
        nombrePersonaje = Estilo.campo(c, "Otro personaje: Makima, Yor Forger, 2B…", android.text.InputType.TYPE_CLASS_TEXT | android.text.InputType.TYPE_TEXT_FLAG_CAP_WORDS);
        np.addView(nombrePersonaje, Estilo.peso(c, 0));
        sumarPersonaje = Estilo.chico(c, "Agregar");
        sumarPersonaje.setOnClickListener(v -> agregarPersonaje());
        np.addView(sumarPersonaje, Estilo.margen(c, -2, -2, 0, 6));
        col.addView(np, Estilo.arriba(c, 8));
        col.addView(Sugerencias.enganchar(e, nombrePersonaje, n -> agregarPersonaje()), Estilo.arriba(c, 6));

        LinearLayout tp = Estilo.fila(c);
        tp.addView(titulo("Prompt positivo"), Estilo.peso(c, 0));
        TextView limpiar = Estilo.chico(c, "✕");
        limpiar.setMinWidth(dp(38));
        limpiar.setContentDescription("Borrar el prompt");
        limpiar.setOnClickListener(v -> limpiarPrompt());
        tp.addView(limpiar);
        TextView guardados = Estilo.chico(c, "Guardados");
        guardados.setOnClickListener(v -> abrirPromptsGuardados());
        tp.addView(guardados, Estilo.margen(c, -2, -2, 0, 6));
        refinar = Estilo.chico(c, "✨ Refinar idea");
        refinar.setContentDescription("Convertir la idea escrita en un prompt válido para el motor");
        refinar.setOnClickListener(v -> refinarPrompt());
        tp.addView(refinar, Estilo.margen(c, -2, -2, 0, 6));
        col.addView(tp, Estilo.arriba(c, 14));
        positivo = Estilo.area(c, "Escribí como hablás: «Romelia comiendo un helado en la playa». Después corregilo: «, sacale el sombrero».", 5);
        positivo.addTextChangedListener(new Cambio(this::guardarSesion));
        col.addView(positivo, Estilo.arriba(c, 6));
        // Los últimos prompts generados: un toque los vuelve a poner; mantener presionado los quita.
        recientesScroll = new HorizontalScrollView(c);
        recientesScroll.setHorizontalScrollBarEnabled(false);
        recientesCaja = Estilo.fila(c);
        recientesScroll.addView(recientesCaja);
        col.addView(recientesScroll, Estilo.arriba(c, 6));
        escenaResumen = Estilo.texto(c, "", 13.5f, Estilo.LILA, Estilo.NORMAL);
        escenaResumen.setPadding(dp(12), dp(10), dp(12), dp(10));
        escenaResumen.setBackground(Estilo.tocable(Estilo.borde(Estilo.alfa(Estilo.VIOLETA, .08f), Estilo.alfa(Estilo.VIOLETA, .35f), dp(1), dp(12)), dp(12)));
        escenaResumen.setClickable(true);
        escenaResumen.setOnClickListener(v -> e.mostrarVista("escena"));
        col.addView(escenaResumen, Estilo.arriba(c, 8));

        col.addView(titulo("Relación de aspecto"), Estilo.arriba(c, 14));
        tamano = new Selector(c, e.capas).titulo("Relación de aspecto");
        tamano.alCambiar(v -> { tamanoElegido = true; proporcionResultado(); guardarSesion(); });
        col.addView(tamano, Estilo.arriba(c, 6));

        col.addView(titulo("Cantidad de imágenes"), Estilo.arriba(c, 14));
        LinearLayout cf = Estilo.fila(c);
        TextView menos = Estilo.chico(c, "−"), mas = Estilo.chico(c, "+");
        menos.setMinWidth(dp(38));
        mas.setMinWidth(dp(38));
        cantidad = new SeekBar(c);
        cantidad.setMax(14);
        cantidad.setProgressTintList(ColorStateList.valueOf(Estilo.VIOLETA));
        cantidad.setThumbTintList(ColorStateList.valueOf(Estilo.VIOLETA_CLARO));
        cantidad.setProgressBackgroundTintList(ColorStateList.valueOf(Estilo.BORDE2));
        cantidadValor = Estilo.texto(c, "1", 17, Estilo.VIOLETA_CLARO, Estilo.NEGRITA);
        cantidadValor.setGravity(Gravity.CENTER);
        cantidadValor.setMinWidth(dp(34));
        cf.addView(menos);
        cf.addView(cantidad, Estilo.peso(c, 4));
        cf.addView(mas, Estilo.margen(c, -2, -2, 0, 4));
        cf.addView(cantidadValor, Estilo.margen(c, -2, -2, 0, 8));
        col.addView(cf, Estilo.arriba(c, 6));
        LinearLayout rapidas = Estilo.fila(c);
        for (int n : new int[]{1, 2, 4, 8}) {
            TextView chip = Estilo.chip(c, n == 1 ? "1 imagen" : n + " imágenes", false);
            chip.setTag(n);
            chip.setOnClickListener(v -> { Vibra.toque(v); ponerCantidad(n); guardarSesion(); });
            chipsCantidad.add(chip);
            rapidas.addView(chip, n == 1 ? new LinearLayout.LayoutParams(-2, -2) : Estilo.margen(c, -2, -2, 0, 6));
        }
        HorizontalScrollView rs = new HorizontalScrollView(c);
        rs.setHorizontalScrollBarEnabled(false);
        rs.addView(rapidas);
        col.addView(rs, Estilo.arriba(c, 8));
        cantidad.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            @Override public void onProgressChanged(SeekBar s, int p, boolean usuario) { pintarCantidad(); if (usuario) guardarSesion(); }
            @Override public void onStartTrackingTouch(SeekBar s) { }
            @Override public void onStopTrackingTouch(SeekBar s) { }
        });
        menos.setOnClickListener(v -> { ponerCantidad(cantidad() - 1); guardarSesion(); });
        mas.setOnClickListener(v -> { ponerCantidad(cantidad() + 1); guardarSesion(); });
        col.addView(Estilo.nota(c, "Cada imagen usa otra semilla y sortea de nuevo lo aleatorio de la Escena."), Estilo.arriba(c, 6));

        // Resolución final: la imagen se genera, se controla y se retoca en 1080 y al final la PC la agranda con un
        // modelo hecho para anime (Real-ESRGAN): las líneas quedan nítidas, no estiradas.
        col.addView(titulo("Resolución final"), Estilo.arriba(c, 14));
        reescalado = new Selector(c, e.capas).titulo("Resolución final");
        ArrayList<String[]> resoluciones = new ArrayList<>();
        resoluciones.add(new String[]{"1080", "Sin reescalar · 1080"});
        resoluciones.add(new String[]{"2k", "2K · 2560 px"});
        resoluciones.add(new String[]{"4k", "4K · 3840 px"});
        reescalado.opciones(resoluciones);
        reescalado.poner("1080");
        reescalado.alCambiar(v -> guardarSesion());
        col.addView(reescalado, Estilo.arriba(c, 6));
        col.addView(Estilo.nota(c, "2K y 4K suman unos segundos por imagen."), Estilo.arriba(c, 6));

        // Después de generar: cada paso con su interruptor. Apagados, la imagen sale en lo que tarda ComfyUI.
        col.addView(titulo("Después de generar"), Estilo.arriba(c, 14));
        autocontrol = Estilo.interruptor(c, "Autocontrol", true);
        autocontrol.setOnCheckedChangeListener((b, si) -> guardarSesion());
        col.addView(autocontrol, Estilo.arriba(c, 6));
        retoqueCaras = Estilo.interruptor(c, "Retocar caras", true);
        retoqueCaras.setOnCheckedChangeListener((b, si) -> guardarSesion());
        col.addView(retoqueCaras, Estilo.arriba(c, 6));
        nitidez = Estilo.interruptor(c, "Nitidez", false);
        nitidez.setOnCheckedChangeListener((b, si) -> guardarSesion());
        col.addView(nitidez, Estilo.arriba(c, 6));
        // un solo ajuste para la PC y el celular: vive en la PC, no en la sesión de Crear
        pulirGemini = Estilo.interruptor(c, "Pulir con Gemini", false);
        Estilo.habilitar(pulirGemini, false);
        java.util.function.Consumer<JSONObject> pintarPulir = r -> {
            pulirGemini.setChecked(r.optBoolean("pulir"));
            Estilo.habilitar(pulirGemini, r.has("pulir") && r.optBoolean("activo"));
        };
        pulirGemini.setOnClickListener(v -> e.api.post("/api/gemini", EstudioNativo.obj("pulir", pulirGemini.isChecked()), (r, b, x) -> {
            if (x != null) { pulirGemini.setChecked(!pulirGemini.isChecked()); e.error(x); } else pintarPulir.accept(r);
        }));
        pulirGemini.addOnAttachStateChangeListener(new View.OnAttachStateChangeListener() {
            @Override public void onViewAttachedToWindow(View v) { e.api.get("/api/gemini", (r, b, x) -> { if (x == null) pintarPulir.accept(r); }); }
            @Override public void onViewDetachedFromWindow(View v) { }
        });
        col.addView(pulirGemini, Estilo.arriba(c, 6));
        col.addView(Estilo.nota(c, "El autocontrol compara la imagen con la ficha y la rehace si salió mal; el retoque redibuja de cerca las caras chicas (unos 10 s por cara); la nitidez hace una segunda pasada para ojos y líneas finas (unos 26 s por imagen). Gemini mira una imagen de cada tanda cuando ya está lista y corrige las próximas: no suma espera; esa imagen va a Google, salvo las que tienen desnudez o ropa interior."), Estilo.arriba(c, 6));

        LinearLayout sf = Estilo.fila(c);
        semillaAzar = Estilo.interruptor(c, "Semilla al azar", true);
        sf.addView(semillaAzar, new LinearLayout.LayoutParams(-2, -2));
        semilla = Estilo.numero(c, "Semilla", false);
        Estilo.habilitar(semilla, false);
        semilla.addTextChangedListener(new Cambio(() -> { pintarCantidad(); guardarSesion(); }));
        sf.addView(semilla, Estilo.peso(c, 10));
        semillaAzar.setOnCheckedChangeListener((b, si) -> { Estilo.habilitar(semilla, !si); semilla.setAlpha(si ? .5f : 1f); pintarCantidad(); guardarSesion(); });
        semilla.setAlpha(.5f);
        col.addView(sf, Estilo.arriba(c, 12));
        // Con la semilla fija cada tanda repite las mismas imágenes (semilla, semilla+1…): se avisa siempre,
        // también cuando la fijó «Usar ajustes» o la PC por la sesión compartida. Tocarlo vuelve al azar.
        avisoSemilla = Estilo.texto(c, "", 12.5f, Estilo.ORO, Estilo.NORMAL);
        avisoSemilla.setLineSpacing(0, 1.25f);
        avisoSemilla.setPadding(dp(12), dp(9), dp(12), dp(9));
        avisoSemilla.setBackground(Estilo.borde(Color.argb(30, 0xe3, 0xb3, 0x41), Color.argb(115, 0xe3, 0xb3, 0x41), dp(1), dp(12)));
        avisoSemilla.setVisibility(View.GONE);
        avisoSemilla.setOnClickListener(v -> semillaAzar.setChecked(true));
        col.addView(avisoSemilla, Estilo.arriba(c, 8));

        LinearLayout mf = Estilo.fila(c);
        mf.setPadding(dp(10), dp(8), dp(8), dp(8));
        mf.setBackground(Estilo.borde(Estilo.ITEM, Estilo.BORDE, dp(1), dp(12)));
        muestreoTexto = Estilo.texto(c, "", 12.5f, Estilo.SUAVE, Estilo.NORMAL);
        mf.addView(muestreoTexto, Estilo.peso(c, 0));
        TextView config = Estilo.chico(c, "⚙ Configurar");
        config.setOnClickListener(v -> { e.mostrarVista("ajustes"); e.ajustes.irAModelo(modelo.valor()); });
        mf.addView(config, Estilo.margen(c, -2, -2, 0, 8));
        col.addView(mf, Estilo.arriba(c, 10));

        col.addView(titulo("LoRA"), Estilo.arriba(c, 14));
        lorasCaja = Estilo.columna(c);
        col.addView(lorasCaja, Estilo.arriba(c, 6));
        loraAgregar = Estilo.chico(c, "+ Agregar LoRA");
        loraAgregar.setOnClickListener(v -> {
            if (loraFilas.size() < 4) loraFilas.add(EstudioNativo.obj("nombre", "", "fuerza", 0.8));
            pintarLoras();
        });
        col.addView(loraAgregar, Estilo.margen(c, -2, -2, 2, 0));
        loraNota = Estilo.nota(c, "");
        col.addView(loraNota, Estilo.arriba(c, 4));

        // ControlNet (details) ---------------------------------------------------------------------------
        controlTitulo = Estilo.texto(c, "▸  ControlNet Canny", 15, Estilo.TEXTO, Estilo.SEMI);
        controlTitulo.setPadding(0, dp(10), 0, dp(10));
        controlTitulo.setClickable(true);
        col.addView(controlTitulo, Estilo.arriba(c, 10));
        controlCaja = Estilo.columna(c);
        controlCaja.setVisibility(View.GONE);
        controlTitulo.setOnClickListener(v -> abrirControl(controlCaja.getVisibility() != View.VISIBLE));
        controlNota = Estilo.nota(c, "Copia los contornos de una imagen de referencia. Solo con modelos Illustrious o NoobAI.");
        controlCaja.addView(controlNota);
        controlActivo = Estilo.interruptor(c, "Usar referencia", false);
        controlCaja.addView(controlActivo, Estilo.arriba(c, 4));
        LinearLayout ref = Estilo.fila(c);
        controlVista = new ImageView(c);
        controlVista.setScaleType(ImageView.ScaleType.CENTER_CROP);
        controlVista.setClipToOutline(true);
        controlVista.setBackground(Estilo.redondo(Estilo.ITEM, dp(10)));
        controlVista.setVisibility(View.GONE);
        ref.addView(controlVista, new LinearLayout.LayoutParams(dp(72), dp(72)));
        TextView foto = Estilo.secundarioChico(c, "Foto del teléfono"), desdeGaleria = Estilo.secundarioChico(c, "Desde la galería");
        foto.setOnClickListener(v -> e.inicio.elegirImagenNativa(this::subirReferencia));
        desdeGaleria.setOnClickListener(v -> e.galeria.elegir("Elegí la referencia de ControlNet", this::usarReferencia));
        LinearLayout bot = Estilo.columna(c);
        bot.addView(foto, new LinearLayout.LayoutParams(-2, -2));
        bot.addView(desdeGaleria, Estilo.margen(c, -2, -2, 6, 0));
        ref.addView(bot, Estilo.margen(c, -2, -2, 0, 10));
        controlCaja.addView(ref, Estilo.arriba(c, 6));
        controlCaja.addView(Estilo.texto(c, "Modelo ControlNet", 13, Estilo.SUAVE, Estilo.MEDIA), Estilo.arriba(c, 10));
        controlModelo = new Selector(c, e.capas).titulo("Modelo ControlNet").vacio("Sin modelos de ControlNet");
        controlCaja.addView(controlModelo, Estilo.arriba(c, 4));
        String[] nombres = {"Fuerza", "Inicio", "Fin", "Umbral bajo", "Umbral alto"};
        String[] valores = {"0.7", "0", "0.8", "0.4", "0.8"};
        LinearLayout filaNum = null;
        for (int i = 0; i < 5; i++) {
            if (i % 2 == 0) { filaNum = Estilo.fila(c); controlCaja.addView(filaNum, Estilo.arriba(c, 8)); }
            LinearLayout celda = Estilo.columna(c);
            celda.addView(Estilo.texto(c, nombres[i], 13, Estilo.SUAVE, Estilo.MEDIA));
            controlNumeros[i] = Estilo.numero(c, "", true);
            controlNumeros[i].setText(valores[i]);
            celda.addView(controlNumeros[i], Estilo.arriba(c, 4));
            filaNum.addView(celda, Estilo.peso(c, i % 2 == 0 ? 0 : 8));
            if (i == 4) filaNum.addView(new View(c), Estilo.peso(c, 8));
        }
        col.addView(controlCaja, new LinearLayout.LayoutParams(-1, -2));

        mensaje = Estilo.texto(c, "", 14, Estilo.ERROR, Estilo.NORMAL);
        mensaje.setVisibility(View.GONE);
        col.addView(mensaje, Estilo.arriba(c, 10));

        pagina = e.pagina(col, true);
        pintarElegidos();
        pintarResumenEscena();
        pintarLoras();
        pintarCantidad();
        pintarRecientes();
    }

    View vista() { return pagina; }

    // Prompt: limpiar y recientes -------------------------------------------------------------------------

    private static final int MAX_RECIENTES = 8;

    private void limpiarPrompt() {
        String antes = positivo.getText().toString();
        if (antes.trim().isEmpty()) return;
        positivo.setText("");
        e.capas.tostada("Prompt borrado.", "Deshacer", () -> { positivo.setText(antes); positivo.setSelection(antes.length()); });
    }

    private List<String> recientes() {
        ArrayList<String> l = new ArrayList<>();
        try {
            JSONArray a = new JSONArray(e.prefs.getString("prompts_recientes", "[]"));
            for (int i = 0; i < a.length(); i++) if (!a.optString(i).trim().isEmpty()) l.add(a.optString(i));
        } catch (Exception ignorada) { }
        return l;
    }

    private void guardarRecientes(List<String> l) {
        e.prefs.edit().putString("prompts_recientes", new JSONArray(l).toString()).apply();
        pintarRecientes();
    }

    /** Cada pedido que la PC recibe deja su prompt primero en la lista (sin repetir y con un tope). */
    private void sumarReciente(String texto) {
        String t = texto == null ? "" : texto.trim();
        if (t.isEmpty()) return;
        List<String> l = recientes();
        l.remove(t);
        l.add(0, t);
        while (l.size() > MAX_RECIENTES) l.remove(l.size() - 1);
        guardarRecientes(l);
    }

    private void pintarRecientes() {
        recientesCaja.removeAllViews();
        List<String> l = recientes();
        recientesScroll.setVisibility(l.isEmpty() ? View.GONE : View.VISIBLE);
        if (l.isEmpty()) return;
        TextView titulo = Estilo.texto(c, "Recientes", 12, Estilo.SUAVE, Estilo.MEDIA);
        titulo.setGravity(Gravity.CENTER_VERTICAL);
        recientesCaja.addView(titulo, new LinearLayout.LayoutParams(-2, -1));
        for (String p : l) {
            String corto = p.length() > 30 ? p.substring(0, 29).trim() + "…" : p;
            TextView chip = Estilo.chip(c, corto, false);
            chip.setContentDescription("Usar el prompt reciente: " + p);
            chip.setOnClickListener(v -> { Vibra.toque(v); positivo.setText(p); positivo.setSelection(p.length()); });
            chip.setOnLongClickListener(v -> {
                v.performHapticFeedback(android.view.HapticFeedbackConstants.LONG_PRESS);
                List<String> resto = recientes();
                resto.remove(p);
                guardarRecientes(resto);
                e.tostada("Quitado de recientes.");
                return true;
            });
            recientesCaja.addView(chip, Estilo.margen(c, -2, -2, 0, 6));
        }
    }

    private int dp(float v) { return Estilo.dp(c, v); }

    private TextView titulo(String t) { return Estilo.campoTitulo(c, t); }

    private LinearLayout.LayoutParams margenAbajo(float d) {
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1, -2);
        p.bottomMargin = dp(d);
        return p;
    }

    private void abrirControl(boolean si) {
        controlCaja.setVisibility(si ? View.VISIBLE : View.GONE);
        controlTitulo.setText((si ? "▾" : "▸") + "  ControlNet Canny");
    }

    void estiloAnimacion(String estilo) { lienzo.estilo(estilo); }

    /** Avisos de cambios en un EditText. */
    static final class Cambio implements TextWatcher {
        private final Runnable r;
        Cambio(Runnable r) { this.r = r; }
        @Override public void beforeTextChanged(CharSequence s, int a, int b, int d) { }
        @Override public void onTextChanged(CharSequence s, int a, int b, int d) { }
        @Override public void afterTextChanged(Editable s) { r.run(); }
    }

    // Etiquetas ------------------------------------------------------------------------------------------

    /** Divide por comas que no estén dentro de paréntesis. */
    static List<String> etiquetas(String texto) {
        ArrayList<String> l = new ArrayList<>();
        if (texto == null) return l;
        for (String t : texto.split(",(?![^()]*\\))")) { t = t.trim(); if (!t.isEmpty()) l.add(t); }
        return l;
    }

    /** Une textos de etiquetas sin repetir (sin distinguir mayúsculas). */
    static String unir(String... partes) {
        LinkedHashSet<String> vistas = new LinkedHashSet<>();
        ArrayList<String> salida = new ArrayList<>();
        for (String p : partes) for (String t : etiquetas(p)) if (vistas.add(t.toLowerCase(Locale.ROOT))) salida.add(t);
        return join(", ", salida);
    }

    static String join(String sep, Iterable<String> partes) {
        StringBuilder b = new StringBuilder();
        for (String p : partes) { if (b.length() > 0) b.append(sep); b.append(p); }
        return b.toString();
    }

    private static List<String> partesSimples(String t) {
        ArrayList<String> l = new ArrayList<>();
        if (t == null) return l;
        for (String x : t.split(",")) { x = x.trim(); if (!x.isEmpty()) l.add(x); }
        return l;
    }

    // Datos ----------------------------------------------------------------------------------------------

    /** Perfiles, tamaños y escena listos. */
    void datosBase() {
        ArrayList<String[]> t = new ArrayList<>();
        for (JSONObject x : e.tamanos) t.add(new String[]{x.optString("id"), x.optString("nombre")});
        tamano.opciones(t);
        proporcionResultado();
        e.ajustes.datosBase();
        JSONObject s = e.sesionLocal();
        if (s.optJSONObject("escena") != null) escena = EstudioNativo.copia(s.optJSONObject("escena"));
        pintarResumenEscena();
    }

    static String nombreModelo(JSONObject m) {
        String n = m.optString("nombre");
        n = n.substring(n.lastIndexOf('/') + 1).replaceAll("(?i)\\.(safetensors|sft|ckpt)$", "");
        return n + ("anima".equals(m.optString("familia")) ? " · Anima" : "");
    }

    void modelosCargados(JSONObject sesion) {
        ArrayList<String[]> ops = new ArrayList<>();
        for (JSONObject m : e.modelos) ops.add(new String[]{m.optString("nombre"), nombreModelo(m)});
        String antes = modelo.valor();
        modelo.opciones(ops);
        if (!antes.isEmpty()) modelo.poner(antes);
        ArrayList<String[]> cn = new ArrayList<>();
        for (String n : e.controlnets) cn.add(new String[]{n, n.substring(n.lastIndexOf('/') + 1)});
        controlModelo.opciones(cn);
        if (e.modelos.isEmpty()) {
            perfil.setText("No hay modelos disponibles: iniciá el motor en la PC.");
            if (sesion != null) restaurarSesion(sesion);
            return;
        }
        if (sesion != null) modelo.poner(sesion.optString("modelo"));
        aplicarModelo(false);
        if (sesion != null) restaurarSesion(sesion);
    }

    JSONObject modeloActual() {
        String n = modelo.valor();
        for (JSONObject m : e.modelos) if (m.optString("nombre").equals(n)) return m;
        return null;
    }

    String nombreModeloActual() { return modelo.valor(); }

    JSONObject ajustesModelo(JSONObject m) {
        JSONObject perfiles = e.perfiles;
        JSONObject p = perfiles.optJSONObject(m.optString("perfil"));
        if (p == null) { Iterator<String> k = perfiles.keys(); p = k.hasNext() ? perfiles.optJSONObject(k.next()) : new JSONObject(); }
        if (p == null) p = new JSONObject();
        JSONObject a = EstudioNativo.obj("perfil", m.optString("perfil"), "pasos", p.opt("pasos"), "cfg", p.opt("cfg"),
                "sampler", p.optString("sampler"), "scheduler", p.optString("scheduler"), "tamano", "retrato",
                "calidad", true, "clasificacion", true, "negativo", p.optString("negativo"));
        JSONObject propios = m.optJSONObject("ajustes");
        if (propios != null) for (Iterator<String> k = propios.keys(); k.hasNext(); ) { String x = k.next(); EstudioNativo.poner(a, x, propios.opt(x)); }
        return a;
    }

    private void aplicarModelo(boolean guardar) {
        JSONObject m = modeloActual();
        if (m == null) return;
        JSONObject a = ajustesModelo(m);
        JSONObject p = e.perfiles.optJSONObject(a.optString("perfil"));
        perfil.setText(textoPerfil(p));
        if (guardar) ajustesImagen = null;
        if (!tamanoElegido) { tamano.poner(a.optString("tamano")); proporcionResultado(); }
        pintarMuestreo();
        boolean anima = "anima".equals(m.optString("familia"));
        controlNota.setText(anima ? "ControlNet Canny no funciona con modelos Anima. Elegí un modelo Illustrious o NoobAI."
                : "Copia los contornos de una imagen de referencia.");
        Estilo.habilitar(controlActivo, !anima);
        if (anima) controlActivo.setChecked(false);
        if (!elegidos.isEmpty()) {
            String nuevo = promptCombinado();
            cambiarTextoFichas(personajeTexto, nuevo);
            personajeTexto = nuevo;
            lorasPersonaje();
            pintarElegidos();
        } else {
            for (Iterator<JSONObject> i = loraFilas.iterator(); i.hasNext(); ) if (!compatible(i.next().optString("nombre"))) i.remove();
            pintarLoras();
        }
        if (guardar) guardarSesion();
    }

    static CharSequence textoPerfil(JSONObject p) {
        if (p == null) return "";
        SpannableStringBuilder s = new SpannableStringBuilder(p.optString("nombre"));
        s.setSpan(new ForegroundColorSpan(Estilo.LILA), 0, s.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        s.setSpan(new StyleSpan(android.graphics.Typeface.BOLD), 0, s.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        s.append(" · ").append(p.optString("nota"));
        return s;
    }

    /** Muestreo efectivo: el del modelo o el de una imagen de la galería. */
    JSONObject muestreo(JSONObject m) {
        JSONObject a = ajustesModelo(m);
        JSONObject x = EstudioNativo.obj("pasos", a.opt("pasos"), "cfg", a.opt("cfg"), "sampler", a.optString("sampler"),
                "scheduler", a.optString("scheduler"), "calidad", a.optBoolean("calidad", true), "clasificacion", a.optBoolean("clasificacion", true));
        if (ajustesImagen != null) for (Iterator<String> k = ajustesImagen.keys(); k.hasNext(); ) { String n = k.next(); EstudioNativo.poner(x, n, ajustesImagen.opt(n)); }
        return x;
    }

    void pintarMuestreo() {
        JSONObject m = modeloActual();
        if (m == null) { muestreoTexto.setText(""); return; }
        JSONObject x = muestreo(m);
        muestreoTexto.setText(x.opt("pasos") + " pasos · CFG " + numero(x.opt("cfg")) + " · " + x.optString("sampler") + " · " + x.optString("scheduler")
                + (x.optBoolean("calidad") ? " · calidad" : "") + (!x.optBoolean("clasificacion", true) ? " · sin clasificación" : "")
                + (ajustesImagen != null ? " · de la imagen" : ""));
    }

    static String numero(Object v) {
        if (v instanceof Number) {
            double d = ((Number) v).doubleValue();
            return d == Math.rint(d) ? String.valueOf((long) d) : String.valueOf(d);
        }
        return v == null ? "" : String.valueOf(v);
    }

    // Sesión ---------------------------------------------------------------------------------------------

    private JSONObject sesionActual() {
        JSONArray pj = new JSONArray();
        if (!elegidos.isEmpty()) for (JSONObject f : elegidos) pj.put(f.optString("id"));
        else for (String id : elegidosIds) pj.put(id);
        JSONArray lr = new JSONArray();
        for (JSONObject f : loraFilas) lr.put(f);
        String s = semilla.getText().toString().trim();
        Object sem = "";
        if (s.matches("\\d+")) { try { sem = Long.parseLong(s); } catch (Exception ignorada) { } }
        return EstudioNativo.obj("modelo", modelo.valor(), "positivo", positivo.getText().toString(), "negativo_ficha", negativoExtra,
                "personajes", pj, "personaje_texto", personajeTexto == null ? JSONObject.NULL : personajeTexto, "tamano", tamano.valor(),
                "loras", lr, "escena", escena, "semilla_azar", semillaAzar.isChecked(), "semilla", sem,
                "ajustes_imagen", ajustesImagen == null ? JSONObject.NULL : ajustesImagen, "cantidad", cantidad(),
                "reescalar", reescalar(), "autocontrol", autocontrol.isChecked(), "retoque_cara", retoqueCaras.isChecked(),
                "nitidez", nitidez.isChecked());
    }

    void guardarSesion() {
        if (aplicandoRemota || restaurando) return;
        JSONObject s = sesionActual();
        e.prefs.edit().putString("sesion", s.toString()).apply();
        e.main.removeCallbacks(envio);
        e.main.postDelayed(envio, 600);
    }

    private void enviarSesion() {
        e.api.post("/api/crear/sesion", EstudioNativo.obj("sesion", sesionActual(), "autor", AUTOR), (r, b, x) -> {
            if (x == null && r != null) versionSesion = Math.max(versionSesion, r.optLong("version"));
        });
    }

    /** Trae lo último que se eligió en la PC (u otro teléfono) y lo aplica en Crear y Escena. */
    void sincronizarSesion() {
        e.api.get("/api/crear/sesion", (cs, b, x) -> {
            if (x != null || cs == null || cs.optLong("version") <= versionSesion) return;
            versionSesion = cs.optLong("version");
            if (AUTOR.equals(cs.optString("autor"))) return;
            aplicandoRemota = true;
            try {
                e.prefs.edit().putString("sesion", cs.toString()).apply();
                String m = cs.optString("modelo");
                if (ficha(m) && !m.equals(modelo.valor())) { modelo.poner(m); aplicarModelo(false); }
                escena = cs.optJSONObject("escena") == null ? new JSONObject() : EstudioNativo.copia(cs.optJSONObject("escena"));
                restaurarSesion(cs);
                e.personajes.marcar();
                e.escena.pintar();
                pintarMuestreo();
            } finally { aplicandoRemota = false; }
        });
    }

    private boolean ficha(String nombreModelo) {
        for (JSONObject m : e.modelos) if (m.optString("nombre").equals(nombreModelo)) return true;
        return false;
    }

    private boolean restaurando;

    /** Aplica una sesión en formato compartido (la de la PC o la guardada en el teléfono). */
    void restaurarSesion(JSONObject s) {
        restaurando = true;
        try {
            if (s.has("positivo") && !s.isNull("positivo")) positivo.setText(s.optString("positivo"));
            negativoExtra = s.optString("negativo_ficha", "");
            ajustesImagen = s.optJSONObject("ajustes_imagen");
            String t = s.optString("tamano", "");
            if (!t.isEmpty() && tamano.poner(t)) { tamanoElegido = true; proporcionResultado(); }
            semillaAzar.setChecked(s.optBoolean("semilla_azar", true));
            Object sem = s.opt("semilla");
            semilla.setText(sem == null || sem == JSONObject.NULL ? "" : numero(sem));
            ponerCantidad(Math.max(1, s.optInt("cantidad", 1)));
            reescalado.poner(s.optString("reescalar", "1080"));
            autocontrol.setChecked(s.optBoolean("autocontrol", true));
            retoqueCaras.setChecked(s.optBoolean("retoque_cara", true));
            nitidez.setChecked(s.optBoolean("nitidez", false));
            loraFilas.clear();
            JSONArray lr = s.optJSONArray("loras");
            if (lr != null) for (int i = 0; i < lr.length() && loraFilas.size() < 4; i++) {
                JSONObject f = lr.optJSONObject(i);
                if (f != null && f.has("nombre")) loraFilas.add(EstudioNativo.obj("nombre", f.optString("nombre"), "fuerza", f.optDouble("fuerza", 0.8)));
            }
            personajeTexto = s.isNull("personaje_texto") ? null : s.optString("personaje_texto", null);
            if (personajeTexto != null && personajeTexto.isEmpty()) personajeTexto = null;
            elegidosIds = new ArrayList<>();
            JSONArray pj = s.optJSONArray("personajes");
            if (pj != null) for (int i = 0; i < pj.length() && elegidosIds.size() < MAX_PERSONAJES; i++) elegidosIds.add(pj.optString(i));
            elegidos.clear();
            if (s.optJSONObject("escena") != null && !aplicandoRemota) escena = EstudioNativo.copia(s.optJSONObject("escena"));
            resolverElegidos();
            pintarElegidos();
            pintarLoras();
            pintarResumenEscena();
            e.escena.pintar();
            pintarMuestreo();
        } finally { restaurando = false; }
    }

    // Personajes -----------------------------------------------------------------------------------------

    void fichasCargadas() {
        resolverElegidos();
        pintarElegidos();
    }

    private void resolverElegidos() {
        if (e.fichas.isEmpty()) return;
        ArrayList<String> ids = new ArrayList<>();
        if (!elegidos.isEmpty()) for (JSONObject f : elegidos) ids.add(f.optString("id")); else ids.addAll(elegidosIds);
        elegidos.clear();
        for (String id : ids) { JSONObject f = e.ficha(id); if (f != null && elegidos.size() < MAX_PERSONAJES) elegidos.add(f); }
        elegidosIds = new ArrayList<>();
        for (JSONObject f : elegidos) elegidosIds.add(f.optString("id"));
    }

    String promptPersonaje(JSONObject f) {
        JSONObject m = modeloActual();
        if (m != null && "anima".equals(m.optString("familia")) && !f.optString("danbooru").trim().isEmpty()) return f.optString("danbooru").trim();
        if (m != null && "checkpoint".equals(m.optString("familia")) && !f.optString("illustrious").trim().isEmpty()) return f.optString("illustrious").trim();
        ArrayList<String> p = new ArrayList<>();
        for (String t : new String[]{f.optString("positivo"), f.optString("ropa")}) if (!t.trim().isEmpty()) p.add(t.trim());
        return join(", ", p);
    }

    private static List<String> cuenta(int n, String palabra) {
        if (n <= 0) return new ArrayList<>();
        if (n == 1) return new ArrayList<>(Arrays.asList("1" + palabra));
        return new ArrayList<>(Arrays.asList((n < 6 ? String.valueOf(n) : "6+") + palabra + "s", "multiple " + palabra + "s"));
    }

    private List<String> etiquetasGente() {
        int chicas = 0, chicos = 0, otros = 0;
        for (JSONObject f : elegidos) {
            HashSet<String> t = new HashSet<>();
            // El género sale de la identidad: el prompt Danbooru de Anima no trae 1girl / 1boy.
            for (String x : unir(f.optString("positivo"), promptPersonaje(f)).split(",")) t.add(x.trim().toLowerCase(Locale.ROOT));
            if (t.contains("1girl")) chicas++; else if (t.contains("1boy")) chicos++; else otros++;
        }
        ArrayList<String> l = new ArrayList<>();
        l.addAll(cuenta(chicas, "girl"));
        l.addAll(cuenta(chicos, "boy"));
        l.addAll(cuenta(otros, "other"));
        return l;
    }

    String promptCombinado() {
        if (elegidos.size() == 1) return promptPersonaje(elegidos.get(0));
        ArrayList<String> etiquetas = new ArrayList<>();
        for (String t : etiquetasGente()) etiquetas.add("(" + t + ":1.2)");
        HashSet<String> vistas = new HashSet<>();
        for (JSONObject f : elegidos) for (String t : partesSimples(promptPersonaje(f))) {
            if (ETIQUETAS_CANTIDAD.contains(t.toLowerCase(Locale.ROOT)) || !vistas.add(t)) continue;
            etiquetas.add(t);
        }
        return join(", ", etiquetas);
    }

    private String negativoCombinado() {
        ArrayList<String> vistas = new ArrayList<>();
        if (!elegidos.isEmpty()) vistas.addAll(Arrays.asList(ANTI_CLON));
        if (elegidos.size() == 1) vistas.addAll(Arrays.asList("multiple girls", "multiple boys", "2girls", "2boys"));
        else if (elegidos.size() > 1) vistas.addAll(Arrays.asList("solo", "crowd"));
        for (JSONObject f : elegidos) for (String t : partesSimples(unir(f.optString("negativo"), f.optString("ropa_negativo"))))
            if (!vistas.contains(t)) vistas.add(t);
        return join(", ", vistas);
    }

    private String familiaDe(String nombre) { return e.familias.optString(nombre, ""); }

    boolean compatible(String nombre) {
        JSONObject m = modeloActual();
        if (nombre == null || nombre.isEmpty() || m == null) return true;
        String f = familiaDe(nombre);
        return f.isEmpty() || f.equals(m.optString("familia"));
    }

    private void lorasPersonaje() {
        loraFilas.clear();
        HashSet<String> nombres = new HashSet<>();
        int omitidas = 0;
        for (JSONObject f : elegidos) {
            JSONArray l = f.optJSONArray("loras");
            if (l == null) continue;
            for (int i = 0; i < l.length(); i++) {
                JSONObject x = l.optJSONObject(i);
                if (x == null) continue;
                String n = x.optString("nombre");
                if (!compatible(n)) { omitidas++; continue; }
                if (!nombres.contains(n) && loraFilas.size() < 4) { loraFilas.add(EstudioNativo.obj("nombre", n, "fuerza", x.optDouble("fuerza", 0.8))); nombres.add(n); }
            }
        }
        pintarLoras();
        loraNota.setText(omitidas > 0 ? omitidas + " LoRA de personajes de otra familia sin usar con este modelo." : "");
    }

    /** Cambia solo la parte de las fichas en el prompt y conserva lo que escribió el usuario. */
    private void cambiarTextoFichas(String antes, String texto) {
        HashSet<String> viejas = new HashSet<>(), usadas = new HashSet<>();
        for (String t : partesSimples(antes)) viejas.add(t.toLowerCase(Locale.ROOT));
        for (String t : partesSimples(texto)) usadas.add(t.toLowerCase(Locale.ROOT));
        String actual = positivo.getText().toString();
        HashSet<String> ajenas = texto == null ? new HashSet<>() : etiquetasAjenas(actual, texto);
        // Pelo, ojos, pupilas o cuerpo escritos para el personaje anterior no pasan al nuevo: son de aquel.
        boolean cambio = texto != null && !texto.isEmpty() && !texto.equals(antes == null ? "" : antes);
        ArrayList<String> extras = new ArrayList<>();
        for (String t : partesSimples(actual)) {
            String k = t.toLowerCase(Locale.ROOT);
            if (viejas.contains(k) || usadas.contains(k) || (texto != null && ETIQUETAS_CANTIDAD.contains(k)) || ajenas.contains(clave(t))) continue;
            if (cambio && esRasgo(t)) continue;
            usadas.add(k);
            extras.add(t);
        }
        ArrayList<String> partes = new ArrayList<>();
        if (texto != null && !texto.isEmpty()) partes.add(texto);
        if (!extras.isEmpty()) partes.add(join(", ", extras));
        positivo.setText(join(", ", partes));
    }

    /** «Blue_Hair», «(blue hair:1.1)» y «blue hair» son la misma etiqueta. */
    private static String clave(String t) {
        String k = t.trim().toLowerCase(Locale.ROOT).replace('_', ' ');
        if (k.startsWith("(") && k.endsWith(")") && k.contains(":")) k = k.substring(1, k.lastIndexOf(':'));
        return k.replaceAll("\\s+", " ").trim();
    }

    private static final java.util.regex.Pattern RASGO = java.util.regex.Pattern.compile("\\b(hair|hairs|eyes|eye|pupils|ahoge|bangs"
            + "|sidelocks|intakes|twintails|ponytail|braid|braids|drills|hair bun|double bun|skin|ears|tail|horns|halo|freckles|mole"
            + "|eyelashes|eyebrows|fang|fangs|heterochromia|breasts)\\b");
    private static final java.util.regex.Pattern NO_RASGO = java.util.regex.Pattern.compile("\\b(closed|open|contact|covering|rolling"
            + "|hand|hands|playing|adjusting|floating|blowing|flowing|holding|grabbing|pulling|tucking|looking|wet|wiping|rubbing"
            + "|glowing|tears|touching|own|grab|wink|shading|focus|lift|lifted|out|press|pressed|squeeze|rest|resting|between|on)\\b");
    private static final java.util.regex.Pattern COLOR_RASGO = java.util.regex.Pattern.compile("^(?:(?:light|dark|platinum|pale) )?(black"
            + "|white|blonde|brown|red|blue|green|pink|purple|orange|grey|gray|silver|aqua|yellow|lavender|violet|teal|cyan|golden|gold)"
            + " (hair|eyes)$");

    /** Pelo, ojos, pupilas o cuerpo del personaje («star-shaped pupils», «blue hair»); no gestos ni expresiones
     *  («closed eyes», «hand in own hair»). Lo mismo que is_trait del puente. */
    private static boolean esRasgo(String t) {
        String k = clave(t);
        return RASGO.matcher(k).find() && !NO_RASGO.matcher(k).find();
    }

    private static final Set<String> ANCLAS_EDAD = new HashSet<>(Arrays.asList("adult", "mature female", "mature male",
            "old", "old woman", "old man", "teenager", "child"));

    /** Etiquetas de un personaje NO elegido que quedaron pegadas (de «usar ajustes», un prompt guardado o una
     *  ficha anterior): su ficha cuenta como pegada si está su nombre o más de la mitad de su texto. Lo mismo que
     *  hace el puente al generar; nunca saca lo que también tiene la ficha elegida. */
    private HashSet<String> etiquetasAjenas(String actual, String texto) {
        HashSet<String> hay = new HashSet<>(), quedan = new HashSet<>(), ajenas = new HashSet<>();
        for (String t : partesSimples(actual)) hay.add(clave(t));
        for (String t : partesSimples(texto)) quedan.add(clave(t));
        java.util.HashMap<String, Integer> veces = new java.util.HashMap<>();
        ArrayList<HashSet<String>> conjuntos = new ArrayList<>();
        for (JSONObject f : e.fichas) {
            HashSet<String> c = new HashSet<>();
            for (String campo : new String[]{"positivo", "ropa", "danbooru"})
                for (String t : partesSimples(f.optString(campo))) { String k = clave(t); if (!k.isEmpty()) c.add(k); }
            conjuntos.add(c);
            for (String k : c) veces.put(k, veces.getOrDefault(k, 0) + 1);
        }
        for (int i = 0; i < e.fichas.size(); i++) {
            JSONObject f = e.fichas.get(i);
            HashSet<String> propias = new HashSet<>();
            for (String k : conjuntos.get(i)) if (!quedan.contains(k) && !ANCLAS_EDAD.contains(k) && !ETIQUETAS_CANTIDAD.contains(k)) propias.add(k);
            if (propias.isEmpty()) continue;
            String titulo = clave(f.optString("nombre").replaceAll("\\(.*?\\)", ""));
            String[] palabras = titulo.split(" ");
            ArrayList<String> invertido = new ArrayList<>(Arrays.asList(palabras));
            java.util.Collections.reverse(invertido);
            HashSet<String> llamado = new HashSet<>(Arrays.asList(clave(f.optString("nombre")), titulo, join(" ", invertido)));
            boolean pegada = false;
            int indice = 0;
            for (String t : partesSimples(f.optString("positivo"))) {
                String k = clave(t);
                if (ANCLAS_EDAD.contains(k) || indice++ >= 5) break;
                if (propias.contains(k) && hay.contains(k) && (veces.getOrDefault(k, 0) == 1 || llamado.contains(k))) pegada = true;
            }
            int presentes = 0;
            for (String k : propias) if (hay.contains(k)) presentes++;
            if (pegada || (propias.size() >= 4 && presentes * 2 > propias.size()))
                for (String k : propias) if (hay.contains(k)) ajenas.add(k);
        }
        // Rasgo que es sello de otra ficha (está en una o dos fichas, ninguna elegida): «star in eye» de Suisei.
        for (String k : hay) { int n = veces.getOrDefault(k, 0); if (n > 0 && n <= 2 && !quedan.contains(k) && esRasgo(k)) ajenas.add(k); }
        // Color de pelo u ojos que contradice a la ficha elegida: resto de otro personaje (la ficha manda).
        HashSet<String> colores = new HashSet<>();
        for (String k : quedan) { java.util.regex.Matcher m = COLOR_RASGO.matcher(k); if (m.matches()) colores.add(m.group(2)); }
        for (String k : hay) {
            java.util.regex.Matcher m = COLOR_RASGO.matcher(k);
            if (m.matches() && colores.contains(m.group(2)) && !quedan.contains(k)) ajenas.add(k);
        }
        return ajenas;
    }

    private void actualizarElegidos(String antes) {
        String texto = elegidos.isEmpty() ? null : promptCombinado();
        cambiarTextoFichas(antes, texto);
        personajeTexto = texto;
        negativoExtra = negativoCombinado();
        elegidosIds = new ArrayList<>();
        for (JSONObject f : elegidos) elegidosIds.add(f.optString("id"));
        ajustesImagen = null;
        pintarMuestreo();
        if (!elegidos.isEmpty()) lorasPersonaje(); else loraNota.setText("");
        pintarElegidos();
        e.personajes.marcar();
        guardarSesion();
    }

    int orden(JSONObject f) {
        for (int i = 0; i < elegidos.size(); i++) if (elegidos.get(i).optString("id").equals(f.optString("id"))) return i;
        return -1;
    }

    boolean enCrear(JSONObject f) { return orden(f) >= 0; }

    boolean alternar(JSONObject f) {
        String antes = personajeTexto;
        int i = orden(f);
        if (i >= 0) elegidos.remove(i);
        else if (elegidos.size() >= MAX_PERSONAJES) { e.tostada("Podés combinar hasta " + MAX_PERSONAJES + " personajes."); return false; }
        else elegidos.add(f);
        actualizarElegidos(antes);
        return true;
    }

    void usarSolo(JSONObject f) {
        elegidos.clear();
        elegidos.add(f);
        actualizarElegidos(null);
        e.capas.cerrarHojas();
        e.mostrarVista("crear");
    }

    void quitarTodos() {
        String antes = personajeTexto;
        elegidos.clear();
        actualizarElegidos(antes);
    }

    private void pintarElegidos() {
        elegidosCaja.removeAllViews();
        for (JSONObject f : new ArrayList<>(elegidos)) {
            LinearLayout chip = Estilo.fila(c);
            chip.setPadding(dp(3), dp(3), dp(3), dp(3));
            chip.setBackground(Estilo.borde(Estilo.ITEM, Estilo.BORDE, dp(1), dp(999)));
            ImageView foto = new ImageView(c);
            foto.setScaleType(ImageView.ScaleType.CENTER_CROP);
            foto.setBackground(Estilo.redondo(Color.rgb(0x22, 0x22, 0x22), dp(13)));
            foto.setClipToOutline(true);
            if (f.optInt("retrato_v") > 0) e.img.en(foto, e.retratoUrl(f, true), dp(52), null);
            else foto.setImageBitmap(logo());
            chip.addView(foto, new LinearLayout.LayoutParams(dp(26), dp(26)));
            TextView n = Estilo.unaLinea(Estilo.texto(c, f.optString("nombre"), 12, Estilo.TEXTO, Estilo.NORMAL));
            n.setMaxWidth(dp(90));
            chip.addView(n, Estilo.margen(c, -2, -2, 0, 5));
            TextView quitar = Estilo.texto(c, "✕", 11, Estilo.SUAVE, Estilo.NORMAL);
            quitar.setGravity(Gravity.CENTER);
            quitar.setBackground(Estilo.tocable(Estilo.redondo(Color.rgb(0x2a, 0x2a, 0x3a), dp(11)), dp(11)));
            quitar.setClickable(true);
            quitar.setContentDescription("Quitar a " + f.optString("nombre"));
            quitar.setOnClickListener(v -> alternar(f));
            chip.addView(quitar, Estilo.margen(c, dp(22) / 1, dp(22), 0, 5));
            quitar.getLayoutParams().width = dp(22);
            LinearLayout.LayoutParams pc = new LinearLayout.LayoutParams(-2, -2);
            pc.rightMargin = dp(6);
            elegidosCaja.addView(chip, pc);
        }
        LinearLayout mas = Estilo.fila(c);
        mas.setPadding(dp(8), 0, dp(12), 0);
        mas.setClickable(true);
        boolean lleno = elegidos.size() >= MAX_PERSONAJES;
        mas.setBackground(Estilo.tocable(new Estilo.Recuadro(Estilo.alfa(Estilo.VIOLETA, .10f), Color.rgb(0x6d, 0x5b, 0xd0), dp(1), dp(999), dp(4)), dp(999)));
        mas.setAlpha(lleno ? .5f : 1f);
        mas.addView(Estilo.texto(c, "+", 15, Estilo.LILA, Estilo.NEGRITA));
        mas.addView(Estilo.texto(c, elegidos.isEmpty() ? "Personaje" : elegidos.size() + "/" + MAX_PERSONAJES, 12, Estilo.LILA, Estilo.NORMAL),
                Estilo.margen(c, -2, -2, 0, 4));
        mas.setContentDescription("Agregar personaje");
        mas.setOnClickListener(v -> e.personajes.abrirSelector());
        elegidosCaja.addView(mas, new LinearLayout.LayoutParams(-2, dp(34)));
        JSONObject m = modeloActual();
        boolean danbooru = false;
        for (JSONObject f : elegidos) danbooru |= !f.optString("danbooru").isEmpty();
        String nota = elegidos.isEmpty() ? "" : (elegidos.size() > 1 ? elegidos.size() + " personajes combinados · " : "")
                + (m != null && "anima".equals(m.optString("familia")) && danbooru ? "Prompt Danbooru (Anima)"
                : m != null && "checkpoint".equals(m.optString("familia")) ? "Etiquetas WAI / Illustrious" : "Prompt de la ficha");
        elegidosNota.setText(nota);
        elegidosNota.setVisibility(nota.isEmpty() ? View.GONE : View.VISIBLE);
    }

    private static Bitmap logoChico;
    private Bitmap logo() {
        if (logoChico == null) {
            Bitmap b = Logo.imagen(c);
            logoChico = b != null ? Bitmap.createScaledBitmap(b, dp(52), dp(52), true) : Bitmap.createBitmap(1, 1, Bitmap.Config.ARGB_8888);
        }
        return logoChico;
    }

    // LoRA -----------------------------------------------------------------------------------------------

    private void pintarLoras() {
        lorasCaja.removeAllViews();
        JSONObject m = modeloActual();
        for (JSONObject fila : new ArrayList<>(loraFilas)) {
            LinearLayout f = Estilo.fila(c);
            Selector s = new Selector(c, e.capas).titulo("LoRA");
            ArrayList<String[]> ops = new ArrayList<>();
            ops.add(new String[]{"", "Elegí una LoRA"});
            String actual = fila.optString("nombre");
            for (String n : e.loras) if (compatible(n) || n.equals(actual)) ops.add(new String[]{n, nombreLora(n)});
            s.opciones(ops);
            s.poner(actual);
            s.alCambiar(v -> { EstudioNativo.poner(fila, "nombre", v); guardarSesion(); });
            f.addView(s, new LinearLayout.LayoutParams(0, -2, 1));
            EditText fuerza = Estilo.numero(c, "", true);
            fuerza.setText(numero(fila.opt("fuerza")));
            fuerza.setGravity(Gravity.CENTER);
            fuerza.addTextChangedListener(new Cambio(() -> {
                double v;
                try { v = Double.parseDouble(fuerza.getText().toString()); } catch (Exception x) { v = 0; }
                EstudioNativo.poner(fila, "fuerza", Math.max(-3, Math.min(3, v)));
                guardarSesion();
            }));
            f.addView(fuerza, Estilo.margen(c, dp(76), -2, 0, 6));
            TextView quitar = Estilo.chico(c, "✕");
            quitar.setOnClickListener(v -> { loraFilas.remove(fila); pintarLoras(); guardarSesion(); });
            f.addView(quitar, Estilo.margen(c, dp(38), dp(46), 0, 6));
            LinearLayout.LayoutParams pf = new LinearLayout.LayoutParams(-1, -2);
            pf.bottomMargin = dp(6);
            lorasCaja.addView(f, pf);
        }
        loraAgregar.setVisibility(loraFilas.size() >= 4 || e.loras.isEmpty() ? View.GONE : View.VISIBLE);
        if (e.loras.isEmpty()) loraNota.setText("No hay LoRA instaladas en la PC.");
        else if (elegidos.isEmpty()) loraNota.setText(m != null && "anima".equals(m.optString("familia")) ? "Se muestran las LoRA para Anima y las sin familia." : "");
        loraNota.setVisibility(loraNota.getText().length() == 0 ? View.GONE : View.VISIBLE);
    }

    static String nombreLora(String n) { return n.substring(n.lastIndexOf('/') + 1).replaceAll("(?i)\\.safetensors$", ""); }

    // Escena ---------------------------------------------------------------------------------------------

    void escenaCambiada() {
        e.escena.pintar();
        pintarResumenEscena();
        guardarSesion();
    }

    void pintarResumenEscena() {
        ArrayList<String> valores = new ArrayList<>();
        int azar = 0;
        for (JSONObject g : e.escenaDef) {
            String v = escena.optString(g.optString("id"), "");
            if (v.isEmpty()) continue;
            if (v.equals(e.aleatorio)) azar++; else valores.add(v);
        }
        if (azar > 0) valores.add("🎲 " + azar + " al azar");
        escenaResumen.setText(valores.isEmpty() ? "Escena libre · tocá para elegir ropa, pose y fondo" : "Escena: " + join(" · ", valores));
    }

    // Cantidad -------------------------------------------------------------------------------------------

    int cantidad() { return cantidad.getProgress() + 1; }

    String reescalar() {
        String v = reescalado.valor();
        return "2k".equals(v) || "4k".equals(v) ? v : "1080";
    }

    private void ponerCantidad(int n) {
        cantidad.setProgress(Math.max(1, Math.min(15, n)) - 1);
        pintarCantidad();
    }

    private void pintarCantidad() {
        int n = cantidad();
        cantidadValor.setText(String.valueOf(n));
        for (TextView chip : chipsCantidad) Estilo.marcarChip(chip, Integer.valueOf(n).equals(chip.getTag()));
        boolean fija = !semillaAzar.isChecked();
        if (fija) {
            String s = semilla.getText().toString().trim();
            long primera = 0;
            if (s.matches("\\d{1,15}")) primera = Long.parseLong(s);
            String rango = n == 1 ? String.valueOf(primera) : primera + " a " + (primera + n - 1);
            avisoSemilla.setText("⚠ Semilla fija (" + rango + "): cada tanda repite las mismas imágenes. Tocá aquí para volver a semilla al azar.");
        }
        avisoSemilla.setVisibility(fija ? View.VISIBLE : View.GONE);
        e.cantidadGenerar(n, fija);
    }

    void proporcionResultado() {
        if (trabajo != null && trabajo.optInt("ancho") > 0) return;
        for (JSONObject t : e.tamanos) if (t.optString("id").equals(tamano.valor()) && t.optInt("alto") > 0) {
            lienzo.proporcion(t.optInt("ancho") / (float) t.optInt("alto"));
            return;
        }
    }

    // Prompts guardados ----------------------------------------------------------------------------------

    void abrirPromptsGuardados() {
        e.cargarMovil(this::mostrarPromptsGuardados);
    }

    private void mostrarPromptsGuardados() {
        ArrayList<View> v = new ArrayList<>();
        v.add(Estilo.h3(c, "Prompts guardados"));
        LinearLayout botones = Estilo.fila(c);
        TextView guardar = Estilo.boton(c, "Guardar el prompt actual"), importar = Estilo.secundario(c, "Importar prompts…");
        guardar.setOnClickListener(x -> guardarPrompt());
        importar.setOnClickListener(x -> e.inicio.elegirArchivoPromptsNativo(this::importarPrompts));
        botones.addView(guardar, new LinearLayout.LayoutParams(0, -2, 1));
        botones.addView(importar, Estilo.peso(c, 8));
        v.add(e.capas.espacio(10));
        v.add(botones);
        v.add(e.capas.espacio(8));
        if (e.prompts.isEmpty()) v.add(Estilo.nota(c, "Todavía no guardaste prompts."));
        for (JSONObject p : e.prompts) {
            v.add(item(p.optString("nombre"), p.optString("positivo"), () -> aplicarPrompt(p), "Usar", () -> aplicarPrompt(p),
                    () -> e.api.post("/api/movil/prompt/borrar", EstudioNativo.obj("id", p.opt("id")), (r, b, x) -> {
                        if (x != null) e.error(x);
                        e.cargarMovil(() -> { e.capas.cerrarHoja(); mostrarPromptsGuardados(); });
                    })));
        }
        e.capas.hoja(v.toArray(new View[0]));
    }

    /** .item de lista: texto con subtítulo, botón y ✕. */
    LinearLayout item(String titulo, String sub, Runnable tocar, String accion, Runnable usar, Runnable borrar) {
        LinearLayout f = Estilo.fila(c);
        f.setPadding(dp(10), dp(9), dp(8), dp(9));
        f.setBackground(Estilo.redondo(Estilo.ITEM, dp(12)));
        LinearLayout t = Estilo.columna(c);
        t.addView(Estilo.unaLinea(Estilo.texto(c, titulo, 14, Estilo.TEXTO, Estilo.SEMI)));
        TextView s = Estilo.unaLinea(Estilo.texto(c, sub, 12, Estilo.SUAVE, Estilo.NORMAL));
        t.addView(s, Estilo.arriba(c, 3));
        if (tocar != null) { t.setClickable(true); t.setOnClickListener(x -> tocar.run()); }
        f.addView(t, new LinearLayout.LayoutParams(0, -2, 1));
        TextView u = Estilo.chico(c, accion);
        u.setOnClickListener(x -> usar.run());
        f.addView(u, Estilo.margen(c, -2, -2, 0, 6));
        if (borrar != null) {
            TextView b = Estilo.chicoPeligro(c, "✕");
            b.setOnClickListener(x -> borrar.run());
            f.addView(b, Estilo.margen(c, -2, -2, 0, 6));
        }
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1, -2);
        p.topMargin = dp(6);
        f.setLayoutParams(p);
        return f;
    }

    private void importarPrompts(String contenido) {
        if (contenido == null) return;
        Object datos = contenido;
        try {
            if (contenido.length() > 262144) throw new IllegalArgumentException("El archivo de prompts es demasiado grande.");
            if (contenido.trim().startsWith("{")) {
                JSONObject data;
                try { data = new JSONObject(contenido); } catch (Exception x) { throw new IllegalArgumentException("El JSON de prompts es inválido."); }
                JSONObject saved = data.optJSONObject("saved_prompts") != null ? data.optJSONObject("saved_prompts") : data;
                JSONObject salida = new JSONObject();
                for (Iterator<String> k = saved.keys(); k.hasNext(); ) {
                    String n = k.next();
                    JSONObject p = saved.optJSONObject(n);
                    if (p == null || !(p.opt("prompt") instanceof String) || p.has("negative") && !p.isNull("negative") && !(p.opt("negative") instanceof String))
                        throw new IllegalArgumentException("El JSON no contiene prompts guardados.");
                    EstudioNativo.poner(salida, n, EstudioNativo.obj("prompt", p.optString("prompt"), "negative", p.isNull("negative") ? "" : p.optString("negative")));
                }
                if (salida.length() == 0) throw new IllegalArgumentException("El JSON no contiene prompts guardados.");
                datos = salida;
            }
        } catch (IllegalArgumentException x) { e.tostada(x.getMessage()); return; }
        e.api.post("/api/movil/prompt/importar", EstudioNativo.obj("contenido", datos), (r, b, x) -> {
            if (x != null) { e.error(x); return; }
            e.cargarMovil(() -> {
                e.capas.cerrarHoja();
                mostrarPromptsGuardados();
                e.tostada("Importados " + r.optInt("importados") + " · Ya guardados " + r.optInt("repetidos"));
            });
        });
    }

    private void guardarPrompt() {
        String texto = positivo.getText().toString().trim();
        if (texto.isEmpty()) { e.tostada("Escribí el prompt positivo."); return; }
        String sugerido;
        if (!elegidos.isEmpty()) {
            ArrayList<String> n = new ArrayList<>();
            for (JSONObject f : elegidos) n.add(f.optString("nombre"));
            sugerido = join(" + ", n);
            if (sugerido.length() > 60) sugerido = sugerido.substring(0, 60);
        } else sugerido = texto.length() > 40 ? texto.substring(0, 40) : texto;
        e.capas.pedirTexto("Nombre del prompt", sugerido, "Guardar", null, nombre -> {
            if (nombre.isEmpty()) return;
            JSONArray lr = new JSONArray();
            for (JSONObject l : loraFilas) if (!l.optString("nombre").isEmpty()) lr.put(l);
            JSONArray pj = new JSONArray();
            for (JSONObject f : elegidos) pj.put(f.optString("id"));
            JSONObject d = EstudioNativo.obj("nombre", nombre, "positivo", positivo.getText().toString(), "negativo", negativoExtra,
                    "modelo", modelo.valor(), "tamano", tamano.valor(), "escena", escena, "loras", lr,
                    "personaje", elegidos.isEmpty() ? JSONObject.NULL : elegidos.get(0).optString("id"), "personajes", pj);
            e.api.post("/api/movil/prompt", d, (r, b, x) -> {
                if (x != null) { e.error(x); return; }
                e.cargarMovil(null);
                e.capas.cerrarHojas();
                e.tostada("Prompt guardado.");
            });
        });
    }

    private void aplicarPrompt(JSONObject p) {
        String m = p.optString("modelo");
        if (!m.isEmpty() && ficha(m) && !m.equals(modelo.valor())) { modelo.poner(m); aplicarModelo(false); }
        ArrayList<String> ids = new ArrayList<>();
        JSONArray pj = p.optJSONArray("personajes");
        if (pj != null) for (int i = 0; i < pj.length(); i++) ids.add(pj.optString(i));
        else if (!p.optString("personaje").isEmpty() && !p.isNull("personaje")) ids.add(p.optString("personaje"));
        elegidos.clear();
        for (String id : ids) { JSONObject f = e.ficha(id); if (f != null && elegidos.size() < MAX_PERSONAJES) elegidos.add(f); }
        elegidosIds = new ArrayList<>();
        for (JSONObject f : elegidos) elegidosIds.add(f.optString("id"));
        personajeTexto = null;
        pintarElegidos();
        e.personajes.marcar();
        positivo.setText(p.optString("positivo"));
        negativoExtra = p.optString("negativo");
        if (!p.optString("tamano").isEmpty() && tamano.poner(p.optString("tamano"))) proporcionResultado();
        if (p.optJSONObject("escena") != null) escena = EstudioNativo.copia(p.optJSONObject("escena"));
        JSONArray lr = p.optJSONArray("loras");
        if (lr != null) {
            loraFilas.clear();
            for (int i = 0; i < lr.length() && loraFilas.size() < 4; i++) {
                JSONObject l = lr.optJSONObject(i);
                if (l != null) loraFilas.add(EstudioNativo.obj("nombre", l.optString("nombre"), "fuerza", l.optDouble("fuerza", 0.8)));
            }
        }
        pintarLoras();
        escenaCambiada();
        e.capas.cerrarHojas();
        e.tostada("Prompt aplicado.");
    }

    // Datos de una imagen de la galería (Visor → Usar) ------------------------------------------------

    /** Usa prompt, modelo, tamaño, semilla y LoRA de una imagen (lo que devuelve /api/galeria/info). */
    void usarAjustes(JSONObject info) {
        if (info.optString("positivo").isEmpty()) { e.tostada("La imagen no tiene los ajustes de generación."); return; }
        String m = info.optString("modelo");
        if (!m.isEmpty() && ficha(m)) { modelo.poner(m); aplicarModelo(false); }
        elegidos.clear();
        elegidosIds = new ArrayList<>();
        personajeTexto = null;
        pintarElegidos();
        e.personajes.marcar();
        positivo.setText(info.optString("positivo"));
        negativoExtra = info.optString("negativo");
        // El prompt guardado ya incluye calidad, clasificación y escena: no se vuelven a sumar.
        ajustesImagen = EstudioNativo.obj("calidad", false, "clasificacion", false);
        if (info.optDouble("pasos", 0) > 0) EstudioNativo.poner(ajustesImagen, "pasos", info.opt("pasos"));
        if (info.has("cfg") && !info.isNull("cfg")) EstudioNativo.poner(ajustesImagen, "cfg", info.opt("cfg"));
        if (e.samplers.contains(info.optString("sampler"))) EstudioNativo.poner(ajustesImagen, "sampler", info.optString("sampler"));
        if (e.schedulers.contains(info.optString("scheduler"))) EstudioNativo.poner(ajustesImagen, "scheduler", info.optString("scheduler"));
        pintarMuestreo();
        if (info.has("semilla") && !info.isNull("semilla")) { semillaAzar.setChecked(false); semilla.setText(numero(info.opt("semilla"))); }
        for (JSONObject t : e.tamanos)
            if (t.optInt("ancho") == info.optInt("ancho") && t.optInt("alto") == info.optInt("alto")) { tamano.poner(t.optString("id")); proporcionResultado(); break; }
        loraFilas.clear();
        JSONArray lr = info.optJSONArray("lora_lista");
        if (lr != null) for (int i = 0; i < lr.length() && loraFilas.size() < 4; i++) {
            JSONObject l = lr.optJSONObject(i);
            if (l != null) loraFilas.add(EstudioNativo.obj("nombre", l.optString("nombre"), "fuerza", l.optDouble("fuerza", 0)));
        }
        escena = new JSONObject();
        pintarLoras();
        escenaCambiada();
        e.capas.cerrarHojas();
        e.visor.cerrar();
        e.mostrarVista("crear");
        e.tostada("Ajustes cargados en Crear.");
    }

    // ControlNet -----------------------------------------------------------------------------------------

    private void subirReferencia(byte[] datos) {
        if (datos == null) return;
        e.main.post(() -> {
            byte[] jpeg = reducir(datos, 2048);
            if (jpeg == null) { e.tostada("No se pudo leer la imagen."); return; }
            e.api.postBytes("/api/control/subir", jpeg, "image/jpeg", (r, b, x) -> {
                if (x != null) { e.error(x); return; }
                referenciaLista(r.optString("imagen"), Imagenes.decodificar(jpeg, dp(144)));
                e.tostada("Referencia lista.");
            });
        });
    }

    /** Achica una foto (JPEG, lado mayor ≤ máximo). */
    static byte[] reducir(byte[] datos, int maximo) {
        try {
            Bitmap b = Imagenes.decodificar(datos, maximo * 2);
            if (b == null) return null;
            float escala = Math.min(1f, maximo / (float) Math.max(b.getWidth(), b.getHeight()));
            if (escala < 1f) b = Bitmap.createScaledBitmap(b, Math.round(b.getWidth() * escala), Math.round(b.getHeight() * escala), true);
            ByteArrayOutputStream s = new ByteArrayOutputStream();
            b.compress(Bitmap.CompressFormat.JPEG, 92, s);
            return s.toByteArray();
        } catch (Throwable x) { return null; }
    }

    void usarReferencia(JSONObject item) {
        e.api.post("/api/control/galeria", EstudioNativo.obj("ruta", item.optString("ruta")), (r, b, x) -> {
            if (x != null) { e.error(x); return; }
            String ruta = "/api/galeria/miniatura?ruta=" + EstudioNativo.enc(item.optString("ruta"));
            e.img.bitmap(ruta, dp(144), bmp -> referenciaLista(r.optString("imagen"), bmp));
            e.mostrarVista("crear");
            e.tostada("Referencia lista.");
        });
    }

    private void referenciaLista(String imagen, Bitmap vista) {
        controlImagen = imagen;
        controlVista.setImageBitmap(vista);
        controlVista.setVisibility(View.VISIBLE);
        if (controlActivo.isEnabled()) controlActivo.setChecked(true);
        abrirControl(true);
    }

    private JSONObject parametrosControl() {
        if (!controlActivo.isChecked()) return null;
        if (controlImagen == null) throw new IllegalArgumentException("Elegí la imagen de referencia de ControlNet.");
        if (controlModelo.valor().isEmpty()) throw new IllegalArgumentException("No hay modelos de ControlNet instalados en la PC.");
        double[] n = new double[5];
        for (int i = 0; i < 5; i++) {
            try { n[i] = Double.parseDouble(controlNumeros[i].getText().toString().replace(',', '.')); } catch (Exception x) { n[i] = Double.NaN; }
        }
        return EstudioNativo.obj("imagen", controlImagen, "modelo", controlModelo.valor(), "fuerza", n[0], "inicio", n[1], "fin", n[2], "bajo", n[3], "alto", n[4]);
    }

    // Generación -----------------------------------------------------------------------------------------

    private JSONObject cuerpoGeneracion(Long sem, int cant) {
        JSONObject m = modeloActual();
        if (m == null) throw new IllegalArgumentException("No hay modelo elegido.");
        String pos = positivo.getText().toString().trim();
        if (pos.isEmpty()) throw new IllegalArgumentException("Escribí el prompt positivo.");
        JSONObject t = null;
        for (JSONObject x : e.tamanos) if (x.optString("id").equals(tamano.valor())) t = x;
        if (t == null && !e.tamanos.isEmpty()) t = e.tamanos.get(0);
        if (t == null) throw new IllegalArgumentException("Faltan los tamaños de la PC.");
        JSONObject x = muestreo(m);
        JSONArray lr = new JSONArray();
        for (JSONObject l : loraFilas) if (!l.optString("nombre").isEmpty())
            lr.put(EstudioNativo.obj("nombre", l.optString("nombre"), "fuerza", l.optDouble("fuerza", 0)));
        JSONObject cuerpo = EstudioNativo.obj("positivo", pos, "negativo", unir(ajustesModelo(m).optString("negativo"), negativoExtra),
                "modelo", m.optString("nombre"), "ancho", t.optInt("ancho"), "alto", t.optInt("alto"), "loras", lr,
                "pasos", x.optDouble("pasos"), "cfg", x.optDouble("cfg"), "sampler", x.optString("sampler"), "scheduler", x.optString("scheduler"),
                "calidad", x.optBoolean("calidad"), "clasificacion", x.optBoolean("clasificacion", true), "escena", escena);
        EstudioNativo.poner(cuerpo, "pasos", (int) Math.round(x.optDouble("pasos")));
        if (!elegidos.isEmpty()) {
            ArrayList<String> ropa = new ArrayList<>();
            for (JSONObject f : elegidos) if (!f.optString("ropa").isEmpty()) ropa.add(f.optString("ropa"));
            EstudioNativo.poner(cuerpo, "ropa_original", join(", ", ropa));
            ArrayList<String> ropaNeg = new ArrayList<>();
            for (JSONObject f : elegidos) if (!f.optString("ropa_negativo").isEmpty()) ropaNeg.add(f.optString("ropa_negativo"));
            EstudioNativo.poner(cuerpo, "ropa_negativo_original", join(", ", ropaNeg));
            EstudioNativo.poner(cuerpo, "personajes_prompt", promptCombinado());
        }
        EstudioNativo.poner(cuerpo, "cantidad", cant > 0 ? cant : cantidad());
        EstudioNativo.poner(cuerpo, "reescalar", reescalar());
        EstudioNativo.poner(cuerpo, "autocontrol", autocontrol.isChecked());
        EstudioNativo.poner(cuerpo, "retoque_cara", retoqueCaras.isChecked());
        EstudioNativo.poner(cuerpo, "nitidez", nitidez.isChecked());
        // Lo que se crea desde el celular queda «Sin guardar» en la PC hasta que se toca Guardar.
        EstudioNativo.poner(cuerpo, "temporal", true);
        if (sem != null) EstudioNativo.poner(cuerpo, "semilla", sem);
        else if (!semillaAzar.isChecked() && !semilla.getText().toString().trim().isEmpty()) {
            try { EstudioNativo.poner(cuerpo, "semilla", Long.parseLong(semilla.getText().toString().trim())); } catch (Exception ignorada) { }
        }
        JSONObject control = parametrosControl();
        if (control != null) EstudioNativo.poner(cuerpo, "control", control);
        return cuerpo;
    }

    void generar(Long sem, int cant) {
        mostrarMensaje(null);
        JSONObject cuerpo;
        try { cuerpo = cuerpoGeneracion(sem, cant); }
        catch (IllegalArgumentException x) {
            String m = x.getMessage() == null ? "No se pudo armar el pedido." : x.getMessage();
            mostrarMensaje(m);
            e.rechazoGenerar(m, m.startsWith("Elegí la imagen") ? "control_imagen" : m.contains("ControlNet") ? "control_modelo"
                    : m.contains("modelo") ? "modelo" : m.contains("prompt") ? "prompt" : m.contains("tamaños") ? "tamanos" : "otro");
            return;
        } catch (RuntimeException x) {
            mostrarMensaje("No se pudo armar el pedido: " + x);
            e.rechazoGenerar("No se pudo armar el pedido. Probá de nuevo.", "excepcion_" + x.getClass().getSimpleName());
            return;
        }
        e.ocupado(true);
        guardarSesion();
        pagina.smoothScrollTo(0, 0);
        String texto = positivo.getText().toString();
        e.api.post("/api/generar", cuerpo, (r, b, x) -> {
            if (x != null) {
                mostrarMensaje(x.getMessage());
                e.ocupado(false);
                e.rechazoGenerar("La PC no recibió el pedido: " + x.getMessage(), x instanceof Conexion.RespuestaError ? "http_" + ((Conexion.RespuestaError) x).estado : "red");
                return;
            }
            mostrarTrabajo(r);
            e.inicio.generandoNativo();
            e.consultarEstado();
            sumarReciente(texto);
        });
    }

    /** Nombre → su ficha si existe; si no, su aspecto y ropa sacados de internet (puente /api/prompt/personaje). */
    private void agregarPersonaje() {
        String nombre = nombrePersonaje.getText().toString().trim();
        if (nombre.isEmpty() || !sumarPersonaje.isEnabled()) return;
        String fichas = elegidos.isEmpty() ? "" : promptCombinado(), antes = positivo.getText().toString();
        HashSet<String> tomadas = new HashSet<>();
        for (String t : partesSimples(fichas)) tomadas.add(t.toLowerCase(Locale.ROOT));
        ArrayList<String> extras = new ArrayList<>();
        for (String t : partesSimples(antes)) if (!tomadas.contains(t.toLowerCase(Locale.ROOT))) extras.add(t);
        mostrarMensaje(null);
        sumarPersonaje.setEnabled(false);
        sumarPersonaje.setText("Buscando…");
        e.api.post("/api/prompt/personaje", EstudioNativo.obj("nombre", nombre, "texto", join(", ", extras),
                "personajes_prompt", fichas), (r, b, x) -> {
            sumarPersonaje.setEnabled(true);
            sumarPersonaje.setText("Agregar");
            if (x != null || r == null) { mostrarMensaje(x == null ? "No se pudo buscar el personaje." : x.getMessage()); return; }
            String id = r.optString("ficha");
            if (!id.isEmpty()) {
                JSONObject f = e.ficha(id);
                if (f != null && !enCrear(f)) {
                    if (elegidos.size() >= MAX_PERSONAJES) { mostrarMensaje("Se pueden combinar hasta " + MAX_PERSONAJES + " personajes."); return; }
                    alternar(f);
                }
            } else {
                if (!antes.equals(positivo.getText().toString())) { mostrarMensaje("El prompt cambió mientras buscaba. Tocá «Agregar» de nuevo."); return; }
                positivo.setText((fichas.isEmpty() ? "" : fichas + ", ") + r.optString("positivo"));
                guardarSesion();
            }
            nombrePersonaje.setText("");
            e.tostada(r.optString("nombre") + " agregado.");
        });
    }

    /** Idea escrita → prompt válido para el motor, con los personajes nombrados (puente /api/prompt/refinar). */
    private void refinarPrompt() {
        String fichas = elegidos.isEmpty() ? "" : promptCombinado();
        HashSet<String> tomadas = new HashSet<>();
        for (String t : partesSimples(fichas)) tomadas.add(t.toLowerCase(Locale.ROOT));
        ArrayList<String> extras = new ArrayList<>();
        for (String t : partesSimples(positivo.getText().toString())) if (!tomadas.contains(t.toLowerCase(Locale.ROOT))) extras.add(t);
        if (extras.isEmpty()) { mostrarMensaje("Escribí una idea en el prompt (por ejemplo: «Romelia comiendo un helado en la playa»)."); return; }
        mostrarMensaje(null);
        refinar.setEnabled(false);
        refinar.setText("Refinando…");
        e.api.post("/api/prompt/refinar", EstudioNativo.obj("texto", join(", ", extras), "personajes_prompt", fichas,
                "modelo", modelo.valor()), (r, b, x) -> {
            refinar.setEnabled(true);
            refinar.setText("✨ Refinar idea");
            if (x != null || r == null) { mostrarMensaje(x == null ? "No se pudo refinar el prompt." : x.getMessage()); return; }
            JSONArray ids = r.optJSONArray("personajes");
            if (ids != null) for (int i = 0; i < ids.length(); i++) {
                JSONObject f = e.ficha(ids.optString(i));
                if (f != null && !enCrear(f) && elegidos.size() < MAX_PERSONAJES) alternar(f);
            }
            String personaje = elegidos.isEmpty() ? "" : promptCombinado();
            HashSet<String> ya = new HashSet<>();
            for (String t : partesSimples(personaje)) ya.add(t.toLowerCase(Locale.ROOT));
            ArrayList<String> salida = new ArrayList<>();
            if (!personaje.isEmpty()) salida.add(personaje);
            for (String t : partesSimples(r.optString("positivo"))) {
                String k = t.toLowerCase(Locale.ROOT);
                if (ya.contains(k) || (!personaje.isEmpty() && ETIQUETAS_CANTIDAD.contains(k))) continue;
                ya.add(k);
                salida.add(t);
            }
            personajeTexto = personaje.isEmpty() ? null : personaje;
            positivo.setText(join(", ", salida));
            guardarSesion();
            JSONArray faltan = r.optJSONArray("sin_traducir");
            if (faltan != null && faltan.length() > 0) {
                ArrayList<String> l = new ArrayList<>();
                for (int i = 0; i < faltan.length(); i++) l.add(faltan.optString(i));
                mostrarMensaje("Sin traducir (revisalo a mano): " + join(", ", l));
            } else e.tostada("Prompt refinado.");
        });
    }

    private void mostrarMensaje(String t) {
        mensaje.setText(t == null ? "" : t);
        mensaje.setVisibility(t == null ? View.GONE : View.VISIBLE);
    }

    private void repetir() {
        JSONObject t = e.estado == null ? null : e.estado.optJSONObject("trabajo");
        if (t == null) t = trabajo;
        if (t == null) return;
        JSONArray s = t.optJSONArray("semillas");
        Object v = s != null && sel >= 0 ? s.opt(sel) : t.opt("semilla");
        if (v instanceof Number) generar(((Number) v).longValue(), 1);
    }

    private void desdeCero() {
        elegidos.clear();
        elegidosIds = new ArrayList<>();
        personajeTexto = null;
        escena = new JSONObject();
        loraFilas.clear();
        positivo.setText("");
        negativoExtra = "";
        ajustesImagen = null;
        controlActivo.setChecked(false);
        pintarElegidos();
        e.personajes.marcar();
        aplicarModelo(true);
        escenaCambiada();
        pintarLoras();
        mostrado = null;
        sel = -1;
        loteScroll.setVisibility(View.GONE);
        lienzo.limpiar();
        acciones.setVisibility(View.GONE);
        estadoResultado.setVisibility(View.GONE);
        datosResultado.setText("");
        avisoSinGuardar();
        positivo.requestFocus();
    }

    private void medioActual(String accion) {
        JSONObject t = trabajo;
        int indice = t != null && t.optJSONArray("imagenes") != null && sel >= 0 ? sel : -1;
        JSONArray s = t == null ? null : t.optJSONArray("semillas");
        Object sem = indice >= 0 && s != null ? s.opt(indice) : t == null ? null : t.opt("semilla");
        String nombre = sem instanceof Number ? String.valueOf(((Number) sem).longValue()) : String.valueOf(System.currentTimeMillis());
        Runnable alTelefono = () -> e.inicio.mediosNativos(accion, EstudioNativo.obj("actual", true, "nombre", nombre, "indice", indice), r -> {
            if (r.has("error")) e.tostada(r.optString("error"));
            else if ("copiar".equals(accion)) e.tostada("Imagen copiada.");
        });
        if (!"guardar".equals(accion)) { alTelefono.run(); return; }
        if (t == null) { e.guardarEnTelefono(EstudioNativo.obj("actual", true, "nombre", nombre, "indice", indice)); return; }
        // Guardar primero la pasa de «Sin guardar» a la galería de la PC; después, al teléfono.
        e.api.post("/api/galeria/guardar", EstudioNativo.obj("id", t.optString("id"), "indice", indice >= 0 ? indice : JSONObject.NULL),
                (r, b, x) -> {
                    String ruta = "";
                    if (x == null) {
                        e.galeria.sucia();
                        guardadas.add(t.optString("id") + ":" + indice);
                        avisoSinGuardar();
                        JSONArray rutas = r == null ? null : r.optJSONArray("rutas");
                        ruta = rutas == null ? "" : rutas.optString(0, "");
                    }
                    // Con la ruta de la galería de la PC el archivo del teléfono lleva el mismo nombre que desde la
                    // Galería o el visor, así se reconoce si ya estaba guardada.
                    e.guardarEnTelefono(ruta.isEmpty()
                            ? EstudioNativo.obj("actual", true, "nombre", nombre, "indice", indice)
                            : EstudioNativo.obj("ruta", ruta));
                });
    }

    /** Muestra debajo de la imagen si todavía está en «Sin guardar» (y si se borra sola, cuándo). */
    void avisoSinGuardar() {
        JSONObject t = trabajo;
        String estado = t == null ? "" : t.optString("estado");
        boolean activo = "en_cola".equals(estado) || "generando".equals(estado) || "cancelando".equals(estado);
        JSONArray im = t == null ? null : t.optJSONArray("imagenes");
        JSONObject elegida = t == null || mostrado == null ? null : im != null ? (sel >= 0 ? im.optJSONObject(sel) : null) : t.optJSONObject("imagen");
        int indice = im != null ? sel : -1;
        boolean sinGuardar = !activo && elegida != null && acciones.getVisibility() == View.VISIBLE
                && elegida.optString("subfolder").replace('\\', '/').endsWith("/" + PantallaGaleria.SIN_GUARDAR)
                && !guardadas.contains(t.optString("id") + ":" + indice);
        int h = PantallaAjustes.horasBorrado;
        String cuando = h == 0 ? "" : h < 48 ? " Si no, se borra sola a las " + h + " horas." : " Si no, se borra sola a los " + (h / 24) + " días.";
        Estilo.fijarTexto(avisoGuardar, sinGuardar ? "⏳ Sin guardar: tocá Guardar para conservarla en la galería." + cuando : "");
        avisoGuardar.setVisibility(sinGuardar ? View.VISIBLE : View.GONE);
    }

    // Trabajo y lote -------------------------------------------------------------------------------------

    private static String fase(String estado) {
        switch (estado) {
            case "en_cola": return "En cola en la PC…";
            case "generando": return "Generando…";
            case "cancelando": return "Cancelando…";
            case "completada": return "Lista";
            case "cancelada": return "Cancelada";
            case "error": return "La generación falló en ComfyUI.";
            default: return estado;
        }
    }

    /** t=vista: JPEG liviano para mirar (el PNG original solo se baja para guardar o compartir); t=mini: miniatura de la tira. */
    private static String urlLote(JSONObject t, int i) { return urlLote(t, i, "vista"); }
    private static String urlLote(JSONObject t, int i, String tam) { return "/api/imagen?id=" + EstudioNativo.enc(t.optString("id")) + "&i=" + i + "&t=" + tam + "&c=2"; }

    private JSONArray imagenes(JSONObject t) {
        JSONArray im = t.optJSONArray("imagenes");
        if (im != null) return im;
        JSONArray a = new JSONArray();
        if (t.optJSONObject("imagen") != null) a.put(t.optJSONObject("imagen"));
        return a;
    }

    /** Copia del trabajo sin las imágenes borradas (null en el lote, sin «imagen» si era única). */
    private JSONObject sinBorradas(JSONObject t) {
        if (borradas.isEmpty()) return t;
        try {
            JSONObject copia = new JSONObject(t.toString());
            JSONArray im = copia.optJSONArray("imagenes"), quitadas = new JSONArray();
            if (im != null) {
                for (int i = 0; i < im.length(); i++) {
                    JSONObject o = im.optJSONObject(i);
                    if (o != null && borradas.contains(o.optString("filename"))) { im.put(i, JSONObject.NULL); quitadas.put(i); }
                }
            }
            if (quitadas.length() > 0) copia.put("_borradas", quitadas);
            JSONObject una = copia.optJSONObject("imagen");
            if (una != null && borradas.contains(una.optString("filename"))) {
                copia.remove("imagen");
                // En un lote «imagen» es la última lista y ya cuenta en «imagenes»: no pisar los índices reales.
                if (im == null) copia.put("_borradas", new JSONArray().put(0));
            }
            return copia;
        } catch (Exception x) {
            return t;
        }
    }

    /** Galería o visor mandaron imágenes a la papelera: desaparecen del lienzo y del lote al momento. */
    void imagenesBorradas(java.util.Collection<String> nombres) {
        boolean nuevas = false;
        for (String n : nombres) if (n != null && !n.isEmpty()) nuevas |= borradas.add(n);
        if (!nuevas || trabajo == null) return;
        JSONObject t = sinBorradas(trabajo);
        trabajo = t;
        JSONArray imgs = imagenes(t);
        boolean selViva = sel >= 0 && (t.optJSONArray("imagenes") != null ? sel < imgs.length() && !imgs.isNull(sel) : imgs.length() > 0);
        if (!selViva) {
            List<Integer> l = listasLote();
            if (t.optJSONArray("imagenes") != null && !l.isEmpty()) {
                int destino = l.get(0);
                for (int i : l) if (i < sel) destino = i;
                seleccionarLote(destino, false, 0);
            } else {
                mostrado = null;
                sel = -1;
                lienzo.limpiar();
            }
        }
        mostrarTrabajo(t);
    }

    void mostrarTrabajo(JSONObject t) {
        t = sinBorradas(t);
        String estado = t.optString("estado");
        if (estado.isEmpty() || "libre".equals(estado)) { e.ocupado(false); return; }
        boolean activo = "en_cola".equals(estado) || "generando".equals(estado) || "cancelando".equals(estado);
        e.ocupado(activo);
        trabajo = t;
        JSONArray imgs = imagenes(t);
        JSONObject lt = t.optJSONObject("lote");
        boolean una = t.optJSONObject("imagen") != null;
        int total = lt != null ? Math.max(1, lt.optInt("total", 1)) : 1;
        int terminadas = lt != null ? lt.optInt("terminadas") : una ? 1 : 0;
        JSONArray quitadas = t.optJSONArray("_borradas");
        int listas = lt != null ? lt.optInt("listas") - (quitadas == null ? 0 : quitadas.length()) : una ? 1 : 0;
        // Todo el resultado fue a la papelera: Crear queda como recién abierto, sin textos ni lote.
        boolean todoBorrado = !activo && quitadas != null && listas <= 0;
        String f = todoBorrado ? "" : fase(estado);
        if (todoBorrado) { /* sin estado */ }
        else if (total > 1 && activo && !"cancelando".equals(estado)) f = "Generando " + Math.min(terminadas + 1, total) + " de " + total + "…";
        else if (total > 1 && "completada".equals(estado)) f = "Lote listo · " + listas + (listas == 1 ? " imagen" : " imágenes");
        Estilo.fijarTexto(estadoResultado, f);
        estadoResultado.setVisibility(f.isEmpty() ? View.GONE : View.VISIBLE);
        String id = t.optString("id");
        if (!id.equals(loteId)) {
            boolean nuevoLote = loteId != null || activo;
            loteId = id;
            sel = -1;
            vistos.clear();
            lote.removeAllViews();
            // La imagen del lote anterior no queda debajo: si este se cancela o falla sin imágenes, el lienzo vuelve a vacío.
            if (nuevoLote && lienzo.conImagen()) { mostrado = null; lienzo.limpiar(); }
            if (!nuevoLote) {
                int ultima = -1;
                for (int i = 0; i < imgs.length(); i++) if (!imgs.isNull(i)) { vistos.add(i); ultima = i; }
                if (ultima >= 0) seleccionarLote(ultima, false, 0);
            }
        }
        int nueva = -1;
        for (int i = 0; i < imgs.length(); i++) if (!imgs.isNull(i) && !vistos.contains(i)) { vistos.add(i); nueva = i; }
        if (t.optInt("ancho") > 0 && t.optInt("alto") > 0) lienzo.proporcion(t.optInt("ancho") / (float) t.optInt("alto"));
        if (nueva >= 0) { seleccionarLote(nueva, !activo, 0); e.galeria.sucia(); }
        pintarLote(t, imgs, total);
        String titulo = "cancelando".equals(estado) ? "Cancelando" : "en_cola".equals(estado) && terminadas == 0 ? "En cola"
                : total > 1 ? "Imagen " + Math.min(terminadas + 1, total) + " de " + total : "Generando";
        lienzo.generando(activo, titulo, total > 1 ? Math.max(.06f, terminadas / (float) total) : -1);
        boolean conImagen = sel >= 0;
        JSONArray s = t.optJSONArray("semillas");
        Object sem = conImagen && s != null ? s.opt(sel) : t.opt("semilla");
        ArrayList<String> datos = new ArrayList<>();
        if (sem instanceof Number) datos.add("Semilla " + ((Number) sem).longValue());
        if (t.optInt("ancho") > 0) datos.add(t.optInt("ancho") + " × " + t.optInt("alto"));
        if (t.optInt("pasos") > 0) datos.add(t.optInt("pasos") + " pasos · CFG " + numero(t.opt("cfg")));
        String mod = t.optString("modelo");
        if (!mod.isEmpty()) datos.add(mod.substring(mod.lastIndexOf('/') + 1));
        Estilo.fijarTexto(datosResultado, todoBorrado ? "" : join(" · ", datos));
        acciones.setVisibility(activo || !conImagen ? View.GONE : View.VISIBLE);
        avisoSinGuardar();
    }

    private void seleccionarLote(int i, boolean animar, int paso) {
        JSONObject t = trabajo;
        if (t == null) return;
        sel = i;
        mostrado = t.optString("id");
        String url = t.optJSONArray("imagenes") != null ? urlLote(t, i) : "/api/imagen?id=" + EstudioNativo.enc(t.optString("id")) + "&t=vista&c=2";
        int limite = Math.max(1024, c.getResources().getDisplayMetrics().widthPixels);
        e.img.bitmap(url, limite, b -> {
            // Por id, no por objeto: el sondeo reemplaza «trabajo» cada segundo y la imagen que tardaba más se descartaba (lienzo vacío).
            if (b == null || sel != i || trabajo == null || !t.optString("id").equals(trabajo.optString("id"))) return;
            lienzo.mostrar(b, animar, paso);
            pintarFlechasLote();
        });
        for (int k = 0; k < lote.getChildCount(); k++) marcarMiniatura(lote.getChildAt(k), k == i);
        View activa = i < lote.getChildCount() ? lote.getChildAt(i) : null;
        if (activa != null) loteScroll.smoothScrollTo(activa.getLeft() - (loteScroll.getWidth() - activa.getWidth()) / 2, 0);
        pintarFlechasLote();
        avisoSinGuardar();
    }

    private void marcarMiniatura(View v, boolean activa) {
        if (Boolean.valueOf(activa).equals(v.getTag())) return;
        v.setTag(activa);
        v.setBackground(activa ? Estilo.borde(Color.rgb(0x1b, 0x1b, 0x28), Estilo.VIOLETA_CLARO, dp(2), dp(12))
                : Estilo.borde(Color.rgb(0x1b, 0x1b, 0x28), Color.TRANSPARENT, dp(2), dp(12)));
    }

    private void pintarLote(JSONObject t, JSONArray imgs, int total) {
        // Las borradas no dejan hueco: su miniatura se oculta y la tira solo aparece si quedan dos o más.
        HashSet<Integer> quitadas = new HashSet<>();
        JSONArray q = t.optJSONArray("_borradas");
        if (q != null) for (int i = 0; i < q.length(); i++) quitadas.add(q.optInt(i));
        boolean ver = total - quitadas.size() > 1;
        loteScroll.setVisibility(ver ? View.VISIBLE : View.GONE);
        if (!ver) return;
        while (lote.getChildCount() < total) {
            FrameLayout b = new FrameLayout(c);
            b.setPadding(dp(2), dp(2), dp(2), dp(2));
            b.setClipToOutline(true);
            ImageView iv = new ImageView(c);
            iv.setScaleType(ImageView.ScaleType.CENTER_CROP);
            iv.setClipToOutline(true);
            iv.setBackground(Estilo.redondo(Color.rgb(0x1b, 0x1b, 0x28), dp(10)));
            b.addView(iv, new FrameLayout.LayoutParams(-1, -1));
            LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(dp(56), dp(56));
            p.rightMargin = dp(8);
            lote.addView(b, p);
        }
        for (int i = 0; i < total; i++) {
            FrameLayout b = (FrameLayout) lote.getChildAt(i);
            ImageView iv = (ImageView) b.getChildAt(0);
            boolean lista = i < imgs.length() && !imgs.isNull(i);
            int visible = quitadas.contains(i) ? View.GONE : View.VISIBLE;
            if (b.getVisibility() != visible) b.setVisibility(visible);
            marcarMiniatura(b, i == sel);
            b.setAlpha(lista ? 1f : .55f);
            if (lista && iv.getDrawable() == null) e.img.en(iv, urlLote(t, i, "mini"), dp(112), null);
            else if (!lista && iv.getDrawable() != null) iv.setImageDrawable(null);
            final int n = i;
            if (lista && !b.hasOnClickListeners()) b.setOnClickListener(v -> { if (n != sel && listasLote().contains(n)) seleccionarLote(n, false, Integer.signum(n - sel)); });
        }
        pintarFlechasLote();
    }

    private List<Integer> listasLote() {
        ArrayList<Integer> l = new ArrayList<>();
        JSONArray im = trabajo == null ? null : trabajo.optJSONArray("imagenes");
        if (im != null) for (int i = 0; i < im.length(); i++) if (!im.isNull(i)) l.add(i);
        return l;
    }

    private void pintarFlechasLote() {
        List<Integer> l = listasLote();
        boolean varias = l.size() > 1 && sel >= 0;
        lienzo.flechas(varias && l.get(0) < sel, varias && l.get(l.size() - 1) > sel);
    }

    private void moverLote(int paso) {
        List<Integer> l = listasLote();
        Integer destino = null;
        if (paso > 0) { for (int i : l) if (i > sel) { destino = i; break; } }
        else for (int i : l) if (i < sel) destino = i;
        if (destino != null) seleccionarLote(destino, false, paso);
    }

    /** Abre en el visor de Galería siempre la última imagen generada (la más nueva, la primera de la galería),
     *  aunque el lienzo muestre otra del lote: deslizando de derecha a izquierda se pasa a las anteriores. */
    private void verResultado() {
        if (mostrado == null || trabajo == null) return;
        JSONArray im = trabajo.optJSONArray("imagenes");
        List<Integer> listas = listasLote();
        int ultima = listas.isEmpty() ? -1 : listas.get(listas.size() - 1);
        JSONObject elegida = im != null && ultima >= 0 ? im.optJSONObject(ultima) : trabajo.optJSONObject("imagen");
        String nombre = elegida == null ? "" : elegida.optString("filename");
        String url = im != null && ultima >= 0 ? urlLote(trabajo, ultima) : "/api/imagen?id=" + EstudioNativo.enc(mostrado) + "&t=vista&c=2";
        if (nombre.isEmpty()) { e.visor.abrirUnico(url); return; }
        String sub = elegida.optString("subfolder").replace('\\', '/');
        e.galeria.verNombre(nombre, sub.endsWith("/" + PantallaGaleria.SIN_GUARDAR) ? PantallaGaleria.SIN_GUARDAR : null, () -> e.visor.abrirUnico(url));
    }

    void cerrar() { e.main.removeCallbacks(envio); }

}
