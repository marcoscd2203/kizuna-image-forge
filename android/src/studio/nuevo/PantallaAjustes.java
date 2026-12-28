package studio.nuevo;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.text.InputType;
import android.view.View;
import android.widget.CheckBox;
import android.widget.CompoundButton;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.Date;
import java.util.Locale;

/** Pestaña Ajustes: conexión, animaciones, motores y modelos, motor de la PC, notificaciones, actualizaciones y versión. */
final class PantallaAjustes {
    private static final String[][] ANIMACIONES = {
            {"aurora", "Aurora", "Color difuminado que deriva; la imagen pasa de borrosa a nítida."},
            {"orbita", "Órbita neón", "Anillos de neón que giran; la imagen crece con un halo."},
            {"particulas", "Partículas", "Polvo de estrellas que converge; la imagen se revela en diagonal."},
            {"minimal", "Minimalista", "Brillo gris suave; la imagen aparece con un fundido."},
            {"ninguna", "Sin animación", "Sin movimiento: cambios inmediatos."}};
    private static final String[][] AVISOS = {{"resultados", "Imagen lista o creación fallida"},
            {"entrenos", "LoRA terminada (cada personaje)"}, {"progreso", "Barra de progreso (entrenar y generar)"},
            {"conexion", "Desconexión de la PC"}, {"actualizaciones", "Actualizaciones"}, {"segundo_plano", "Seguir la PC en segundo plano"}};

    private final EstudioNativo e;
    private final Context c;
    private final ScrollView pagina;
    private final TextView conexionPc, conexionRuta, conexionBase, motorEstado, versionPc;
    private final EditText remota;
    private final Selector animacion;
    private final TextView animacionNota;
    private final Lienzo muestra;
    private final LinearLayout tarjetaModelos, motorBotones;
    private final TextView soloPrograma;   // solo con el programa de PC cerrado
    private final Selector amModelo, amSampler, amScheduler, amTamano, avisosPausar, borradoSinGuardar;
    /** Horas tras las que «Sin guardar» se borra solo en la PC; 0 (predeterminado) = nunca. */
    static int horasBorrado = 0;
    private final TextView amPerfil, amEstado;
    private final EditText amPasos, amCfg, amNegativo;
    private final CheckBox amCalidad, amClasificacion;
    private final LinearLayout avisosPermiso;
    private final ArrayList<CheckBox> avisos = new ArrayList<>();
    private final TextView avisosPausa;
    private final TextView actActual, actPublicada, actMensaje, actPermiso, actSilenciosa, actMotivo;
    private final FrameLayout actProgreso;
    private final View actBarra;
    private final TextView actInstalar, actPermisoBoton, actLimites;
    private final CheckBox actAutomatica;
    private boolean pintandoAvisos;
    private final TextView limpiezaEstado, limpiezaLibre, limpiezaAlerta, limpiezaLimpiar, limpiezaAnalizar;
    private final CheckBox limpiezaAvisar, limpiezaAuto;
    private String limpiezaHuella = "";
    private final LinearLayout limpiezaLista;
    private final ArrayList<CheckBox> limpiezaCasillas = new ArrayList<>();
    private final HashSet<String> limpiezaPapelera = new HashSet<>();
    private boolean limpiezaSiguiendo, respaldoSiguiendo;
    private final TextView respaldoEstado, respaldoDetener;
    private final ArrayList<TextView> respaldoBotones = new ArrayList<>();

    PantallaAjustes(EstudioNativo estudio) {
        e = estudio;
        c = estudio.getContext();
        LinearLayout col = Estilo.columna(c);
        col.addView(e.tituloPagina("Ajustes", null));

        // Conexión -----------------------------------------------------------------------------------------
        LinearLayout t = tarjeta(col, "Conexión");
        conexionPc = valor();
        conexionRuta = valor();
        conexionBase = valor();
        t.addView(Estilo.dato(c, "PC", conexionPc));
        t.addView(Estilo.dato(c, "Ruta activa", conexionRuta));
        t.addView(Estilo.dato(c, "Dirección", conexionBase));
        TextView recargar = Estilo.secundarioChico(c, "⟳ Recargar interfaz");
        recargar.setOnClickListener(v -> e.recargarTodo());
        t.addView(recargar, Estilo.margen(c, -2, -2, 10, 0));
        t.addView(etiqueta("Dirección por internet (HTTPS)"));
        remota = Estilo.campo(c, "https://mi-pc.tailnet.ts.net:10000", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        t.addView(remota, Estilo.arriba(c, 4));
        Capas.Flujo bc = new Capas.Flujo(c, dp(8));
        TextView guardar = Estilo.secundarioChico(c, "Guardar dirección"), reconectar = Estilo.secundarioChico(c, "Reconectar"),
                cambiar = Estilo.secundarioChico(c, "Cambiar conexión");
        cambiar.setTextColor(Estilo.PELIGRO_TEXTO);
        guardar.setOnClickListener(v -> {
            JSONObject r = e.inicio.accionNativa("guardar_remota", EstudioNativo.obj("remota", remota.getText().toString()));
            if (r.has("error")) e.tostada(r.optString("error"));
            else { remota.setText(r.optString("remota")); e.tostada("Dirección guardada."); }
        });
        reconectar.setOnClickListener(v -> e.inicio.accionNativa("reintentar", null));
        cambiar.setOnClickListener(v -> e.capas.confirmar("Cambiar conexión", "Vuelve a la vinculación. El código queda guardado hasta que lo cambies en la PC.",
                "Cambiar", true, () -> e.inicio.accionNativa("cambiar_conexion", null)));
        bc.addView(guardar);
        bc.addView(reconectar);
        bc.addView(cambiar);
        t.addView(bc, Estilo.arriba(c, 10));

        // Reparación ---------------------------------------------------------------------------------------
        t = tarjeta(col, "Reparación automática");
        t.addView(Estilo.nota(c, "La app y la PC se revisan solas y arreglan lo que falla: datos dañados, motor caído, LoRA cortadas, "
                + "firewall y conexión. Acá podés pedir una revisión completa ahora."));
        TextView reparar = Estilo.botonChico(c, "🛠 Reparar todo"), informe = Estilo.nota(c, "");
        informe.setTextIsSelectable(true);
        reparar.setOnClickListener(v -> {
            reparar.setEnabled(false);
            informe.setText("Revisando la app y la PC…");
            int locales = Reparador.guardado(e.prefs);
            e.img.vaciar();
            e.api.postLargo(Reparador.RUTA, EstudioNativo.obj("a_fondo", true), 120_000, (r, b, x) -> {
                reparar.setEnabled(true);
                boolean vieja = x instanceof Conexion.RespuestaError && ((Conexion.RespuestaError) x).estado == 404;
                informe.setText(x == null ? Reparador.enPalabras(r, locales) : vieja ? "Actualizá el programa de PC para que también se revise solo."
                        : "La app quedó revisada. La PC no respondió: " + x.getMessage());
                if (x == null) e.recargarTodo();
                else if (!vieja) e.inicio.accionNativa("reintentar", null);
            });
        });
        t.addView(reparar, Estilo.margen(c, -2, -2, 10, 0));
        t.addView(informe, Estilo.arriba(c, 8));

        // Animaciones --------------------------------------------------------------------------------------
        t = tarjeta(col, "Animaciones");
        t.addView(Estilo.nota(c, "Cómo se ve la espera mientras se genera, cómo aparece cada imagen y el paso entre pestañas. Se guarda en este teléfono."), Estilo.arriba(c, 4));
        animacion = new Selector(c, e.capas).titulo("Animaciones");
        ArrayList<String[]> ops = new ArrayList<>();
        for (String[] a : ANIMACIONES) ops.add(new String[]{a[0], a[1]});
        animacion.opciones(ops);
        animacion.poner(e.animacion);
        t.addView(animacion, Estilo.arriba(c, 8));
        animacionNota = Estilo.nota(c, "");
        t.addView(animacionNota, Estilo.arriba(c, 6));
        muestra = new Lienzo(c);
        muestra.proporcion(.75f);
        muestra.setClickable(false);
        LinearLayout.LayoutParams pm = new LinearLayout.LayoutParams(-2, -2);
        pm.gravity = android.view.Gravity.CENTER_HORIZONTAL;
        pm.topMargin = dp(10);
        FrameLayout marcoMuestra = new FrameLayout(c) {
            @Override protected void onMeasure(int w, int h) {
                int ancho = Math.min(MeasureSpec.getSize(w), dp(220));
                super.onMeasure(MeasureSpec.makeMeasureSpec(ancho, MeasureSpec.EXACTLY), h);
            }
        };
        marcoMuestra.addView(muestra, new FrameLayout.LayoutParams(-2, -2, android.view.Gravity.CENTER_HORIZONTAL));
        t.addView(marcoMuestra, pm);
        Capas.Flujo ba = new Capas.Flujo(c, dp(8));
        TextView verGen = Estilo.secundarioChico(c, "Ver generación"), verApa = Estilo.secundarioChico(c, "Ver aparición");
        verGen.setOnClickListener(v -> muestraGeneracion());
        verApa.setOnClickListener(v -> muestraAparicion());
        ba.addView(verGen);
        ba.addView(verApa);
        t.addView(ba, Estilo.arriba(c, 10));
        animacion.alCambiar(v -> { e.aplicarAnimacion(v); pintarAnimacion(); muestraGeneracion(); });

        // Motores y modelos --------------------------------------------------------------------------------
        tarjetaModelos = t = tarjeta(col, "Motores y modelos");
        t.addView(Estilo.nota(c, "Cada modelo arranca con el perfil óptimo de su motor. Lo que guardes acá se usa en Crear, en la PC y en el celular."), Estilo.arriba(c, 4));
        t.addView(Estilo.campoTitulo(c, "Modelo"), Estilo.arriba(c, 12));
        amModelo = new Selector(c, e.capas).titulo("Modelo").vacio("Sin modelos");
        amModelo.alCambiar(v -> cargarModelo());
        t.addView(amModelo, Estilo.arriba(c, 6));
        amPerfil = Estilo.texto(c, "", 12, Estilo.SUAVE, Estilo.NORMAL);
        t.addView(amPerfil, Estilo.arriba(c, 6));
        amPasos = Estilo.numero(c, "", false);
        amCfg = Estilo.numero(c, "", true);
        amSampler = new Selector(c, e.capas).titulo("Sampler");
        amScheduler = new Selector(c, e.capas).titulo("Scheduler");
        LinearLayout f1 = Estilo.fila(c), f2 = Estilo.fila(c);
        f1.addView(celda("Pasos", amPasos), new LinearLayout.LayoutParams(0, -2, 1));
        f1.addView(celda("CFG", amCfg), Estilo.peso(c, 8));
        f2.addView(celda("Sampler", amSampler), new LinearLayout.LayoutParams(0, -2, 1));
        f2.addView(celda("Scheduler", amScheduler), Estilo.peso(c, 8));
        t.addView(f1, Estilo.arriba(c, 8));
        t.addView(f2, Estilo.arriba(c, 8));
        amTamano = new Selector(c, e.capas).titulo("Proporción inicial");
        t.addView(celda("Proporción inicial", amTamano), Estilo.arriba(c, 8));
        amCalidad = Estilo.interruptor(c, "Etiquetas de calidad", true);
        amClasificacion = Estilo.interruptor(c, "Agregar «general» si el prompt no trae clasificación", true);
        t.addView(amCalidad, Estilo.arriba(c, 6));
        t.addView(amClasificacion);
        t.addView(Estilo.campoTitulo(c, "Prompt negativo"), Estilo.arriba(c, 10));
        amNegativo = Estilo.area(c, "", 3);
        t.addView(amNegativo, Estilo.arriba(c, 6));
        amEstado = Estilo.nota(c, "");
        t.addView(amEstado, Estilo.arriba(c, 6));
        Capas.Flujo bm = new Capas.Flujo(c, dp(8));
        TextView recomendados = Estilo.secundarioChico(c, "Recomendados"), amGuardar = Estilo.botonChico(c, "Guardar");
        recomendados.setOnClickListener(v -> recomendados());
        amGuardar.setOnClickListener(v -> guardarModelo());
        bm.addView(recomendados);
        bm.addView(amGuardar);
        t.addView(bm, Estilo.arriba(c, 10));

        // Motor de la PC -----------------------------------------------------------------------------------
        t = tarjeta(col, "Motor de la PC");
        motorEstado = valor();
        t.addView(Estilo.dato(c, "Estado", motorEstado));
        motorBotones = Estilo.fila(c);
        TextView iniciar = Estilo.secundarioChico(c, "Iniciar motor"), apagar = Estilo.secundarioChico(c, "Apagar motor");
        apagar.setTextColor(Estilo.PELIGRO_TEXTO);
        iniciar.setOnClickListener(v -> e.motor("iniciar"));
        soloPrograma = Estilo.secundarioChico(c, "Abrir solo el programa (motor apagado)");
        soloPrograma.setOnClickListener(v -> e.abrirPc());
        soloPrograma.setVisibility(View.GONE);
        apagar.setOnClickListener(v -> e.apagarMotor());
        motorBotones.addView(iniciar);
        motorBotones.addView(apagar, Estilo.margen(c, -2, -2, 0, 8));
        motorBotones.setVisibility(View.GONE);
        t.addView(motorBotones, Estilo.arriba(c, 10));
        t.addView(soloPrograma, Estilo.arriba(c, 8));

        // Gemini -------------------------------------------------------------------------------------------
        t = tarjeta(col, "Gemini, asistente del entrenador");
        t.addView(Estilo.nota(c, "Busca en Google al personaje exacto, completa sus etiquetas mirando el diseño oficial y compara la muestra de cada LoRA con él para corregir la ficha. A Google van el nombre, las imágenes de referencia del dataset y esa muestra; nunca lo que generás ni tu galería. La clave queda en la PC."), Estilo.arriba(c, 4));
        TextView geminiEstado = valor();
        t.addView(Estilo.dato(c, "Estado", geminiEstado));
        CheckBox geminiUsar = Estilo.interruptor(c, "Usar Gemini al crear personajes", false);
        CheckBox geminiImagenes = Estilo.interruptor(c, "Mandarle las imágenes de referencia y la muestra", false);
        java.util.function.Consumer<JSONObject> pintarGemini = r -> {
            geminiEstado.setText(!r.optBoolean("disponible", r.optBoolean("clave")) ? "Sin clave" : !r.optBoolean("activo") ? "Apagado"
                    : r.optBoolean("clave") ? "Activo, con tu clave" : "Activo");
            geminiUsar.setChecked(r.optBoolean("activo"));
            Estilo.habilitar(geminiUsar, r.optBoolean("disponible", r.optBoolean("clave")));
            geminiImagenes.setChecked(r.optBoolean("imagenes"));
            Estilo.habilitar(geminiImagenes, r.optBoolean("activo"));
        };
        Runnable leerGemini = () -> e.api.get("/api/gemini", (r, b, x) -> { if (x == null) pintarGemini.accept(r); });
        geminiUsar.setOnClickListener(v -> e.api.post("/api/gemini", EstudioNativo.obj("activo", geminiUsar.isChecked()), (r, b, x) -> {
            if (x != null) { e.error(x); leerGemini.run(); } else pintarGemini.accept(r);
        }));
        geminiImagenes.setOnClickListener(v -> e.api.post("/api/gemini", EstudioNativo.obj("imagenes", geminiImagenes.isChecked()), (r, b, x) -> {
            if (x != null) { e.error(x); leerGemini.run(); } else pintarGemini.accept(r);
        }));
        EditText geminiClave = Estilo.campo(c, "Pegá tu clave de API", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        t.addView(geminiClave, Estilo.arriba(c, 8));
        Capas.Flujo bg = new Capas.Flujo(c, dp(8));
        TextView geminiGuardar = Estilo.botonChico(c, "Guardar clave"), geminiObtener = Estilo.secundarioChico(c, "Obtener clave");
        geminiGuardar.setOnClickListener(v -> {
            String clave = geminiClave.getText().toString().trim();
            if (clave.isEmpty()) { e.tostada("Pegá primero la clave."); return; }
            Estilo.habilitar(geminiGuardar, false);
            e.api.post("/api/gemini", EstudioNativo.obj("clave", clave), (r, b, x) -> {
                Estilo.habilitar(geminiGuardar, true);
                if (x != null) { e.error(x); return; }
                geminiClave.setText("");
                pintarGemini.accept(r);
                e.tostada("Clave guardada en la PC: Gemini ya asiste al entrenador.");
            });
        });
        geminiObtener.setOnClickListener(v -> {
            try {
                c.startActivity(new android.content.Intent(android.content.Intent.ACTION_VIEW,
                        android.net.Uri.parse("https://aistudio.google.com/apikey")).addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK));
            } catch (android.content.ActivityNotFoundException sinNavegador) { e.tostada("Abrí aistudio.google.com/apikey en el navegador."); }
        });
        bg.addView(geminiGuardar);
        bg.addView(geminiObtener);
        t.addView(bg, Estilo.arriba(c, 10));
        t.addView(geminiUsar, Estilo.arriba(c, 8));
        t.addView(geminiImagenes, Estilo.arriba(c, 2));
        geminiEstado.addOnAttachStateChangeListener(new View.OnAttachStateChangeListener() {
            @Override public void onViewAttachedToWindow(View v) { leerGemini.run(); }
            @Override public void onViewDetachedFromWindow(View v) { }
        });
        pintarGemini.accept(new JSONObject());

        // Imágenes sin guardar -----------------------------------------------------------------------------
        t = tarjeta(col, "Imágenes sin guardar");
        t.addView(Estilo.nota(c, "Lo que generás desde el celular queda en «Sin guardar» hasta que tocás Guardar. Apagado (predeterminado), nunca se borra solo: solo lo borrás vos."));
        borradoSinGuardar = new Selector(c, e.capas).titulo("Borrar solas");
        ArrayList<String[]> borrados = new ArrayList<>();
        borrados.add(new String[]{"0", "Nunca"});
        borrados.add(new String[]{"12", "A las 12 horas"});
        borrados.add(new String[]{"24", "A las 24 horas"});
        borrados.add(new String[]{"72", "A los 3 días"});
        borrados.add(new String[]{"168", "A los 7 días"});
        borradoSinGuardar.opciones(borrados);
        borradoSinGuardar.poner("0");
        borradoSinGuardar.alCambiar(v -> {
            if (v.isEmpty() || v.equals(String.valueOf(horasBorrado))) return;
            e.api.post("/api/galeria/sin_guardar_borrado", EstudioNativo.obj("horas", Integer.parseInt(v)), (r, b, x) -> {
                if (x != null) { e.error(x); borradoSinGuardar.poner(String.valueOf(horasBorrado)); return; }
                horasBorrado = r.optInt("horas");
                e.crear.avisoSinGuardar();
                e.tostada(horasBorrado == 0 ? "Las imágenes sin guardar ya no se borran solas." : "Borrado automático activado.");
            });
        });
        t.addView(celda("Borrar solas las imágenes sin guardar", borradoSinGuardar), Estilo.arriba(c, 6));

        // Respaldo en GitHub -------------------------------------------------------------------------------
        t = tarjeta(col, "Respaldo en GitHub");
        t.addView(Estilo.nota(c, "La PC guarda tus LoRA, tus opciones de Escena y las claves cifradas en tu repositorio privado, y las trae de vuelta si se pierden. Lo que ya está subido y es idéntico se saltea."), Estilo.arriba(c, 4));
        respaldoEstado = Estilo.texto(c, "Tocá «Comparar» para ver qué falta subir o restaurar.", 14, Estilo.TEXTO, Estilo.NORMAL);
        t.addView(respaldoEstado, Estilo.arriba(c, 10));
        CheckBox conCivitai = Estilo.interruptor(c, "Subir también las LoRA descargadas de Civitai", false);
        CheckBox reemplazar = Estilo.interruptor(c, "Al restaurar, reemplazar también lo distinto", false);
        Capas.Flujo rs = new Capas.Flujo(c, dp(8)), rr = new Capas.Flujo(c, dp(8));
        botonRespaldo(rs, Estilo.secundarioChico(c, "Comparar"), () -> pedirRespaldo("comparar", null));
        botonRespaldo(rs, Estilo.botonChico(c, "Subir todo"), () -> pedirRespaldo("subir", EstudioNativo.obj("civitai", conCivitai.isChecked())));
        botonRespaldo(rs, Estilo.secundarioChico(c, "Subir solo Escena y claves"), () -> pedirRespaldo("subir", EstudioNativo.obj("loras", false)));
        String[][] vuelven = {{"restaurar", "Restaurar LoRA", "las LoRA"}, {"restaurar_escena", "Restaurar Escena", "las opciones de Escena"}};
        for (String[] v : vuelven) botonRespaldo(rr, Estilo.secundarioChico(c, v[1]), () -> e.capas.confirmar(v[1],
                "Se traen de GitHub " + v[2] + " que faltan en la PC" + (reemplazar.isChecked() ? " y se reemplaza lo que es distinto." : ". Lo que ya está no se toca."),
                "Restaurar", reemplazar.isChecked(), () -> pedirRespaldo(v[0], EstudioNativo.obj("reemplazar", reemplazar.isChecked()))));
        botonRespaldo(rr, Estilo.secundarioChico(c, "Restaurar claves"), () -> e.capas.confirmar("Restaurar claves",
                "La clave de Gemini de la copia reemplaza a la de la PC.", "Restaurar", true, () -> pedirRespaldo("restaurar_claves", null)));
        t.addView(rs, Estilo.arriba(c, 10));
        t.addView(conCivitai, Estilo.arriba(c, 6));
        t.addView(rr, Estilo.arriba(c, 8));
        t.addView(reemplazar, Estilo.arriba(c, 6));
        respaldoDetener = Estilo.secundarioChico(c, "Detener");
        respaldoDetener.setOnClickListener(v -> pedirRespaldo("detener", null));
        respaldoDetener.setVisibility(View.GONE);
        t.addView(respaldoDetener, Estilo.margen(c, -2, -2, 10, 0));

        // Limpieza de la PC ---------------------------------------------------------------------------------
        t = tarjeta(col, "Limpieza de la PC");
        t.addView(Estilo.nota(c, "Busca cachés y archivos que sobran en la PC y modelos sin comprimir. Lo marcado es seguro (se vuelve a armar o solo se comprime); lo demás va a la Papelera de reciclaje de la PC."));
        limpiezaEstado = Estilo.texto(c, "Todavía no se analizó.", 14, Estilo.TEXTO, Estilo.NORMAL);
        t.addView(limpiezaEstado, Estilo.arriba(c, 10));
        limpiezaLibre = Estilo.texto(c, "", 12.5f, Estilo.SUAVE, Estilo.NORMAL);
        limpiezaLibre.setVisibility(View.GONE);
        t.addView(limpiezaLibre, Estilo.arriba(c, 4));
        limpiezaAlerta = Estilo.texto(c, "", 13, Estilo.ERROR, Estilo.NORMAL);
        limpiezaAlerta.setVisibility(View.GONE);
        t.addView(limpiezaAlerta, Estilo.arriba(c, 4));
        limpiezaLista = Estilo.columna(c);
        t.addView(limpiezaLista, Estilo.arriba(c, 6));
        LinearLayout lb = Estilo.fila(c);
        limpiezaAnalizar = Estilo.secundarioChico(c, "Analizar");
        limpiezaAnalizar.setOnClickListener(v -> pedirLimpieza("/api/limpieza/analizar", null));
        limpiezaLimpiar = Estilo.botonChico(c, "Limpiar lo marcado");
        limpiezaLimpiar.setVisibility(View.GONE);
        limpiezaLimpiar.setOnClickListener(v -> limpiarMarcado());
        lb.addView(limpiezaAnalizar);
        lb.addView(limpiezaLimpiar, Estilo.margen(c, -2, -2, 0, 8));
        t.addView(lb, Estilo.arriba(c, 10));
        limpiezaAvisar = Estilo.interruptor(c, "Revisar cada semana y avisar si hay más de 500 MB", true);
        limpiezaAuto = Estilo.interruptor(c, "Limpiar sola lo seguro en esa revisión", false);
        limpiezaAvisar.setOnCheckedChangeListener((v, si) -> {
            Estilo.habilitar(limpiezaAuto, si);
            guardarLimpieza("avisar", si);
        });
        limpiezaAuto.setOnCheckedChangeListener((v, si) -> guardarLimpieza("auto", si));
        t.addView(limpiezaAvisar, Estilo.arriba(c, 12));
        t.addView(limpiezaAuto, Estilo.arriba(c, 2));
        t.addView(Estilo.nota(c, "Lo que va a la Papelera de reciclaje siempre espera a que lo revises."));

        // Notificaciones -----------------------------------------------------------------------------------
        t = tarjeta(col, "Notificaciones");
        avisosPermiso = Estilo.fila(c);
        avisosPermiso.addView(Estilo.nota(c, "Android no tiene permiso para mostrar avisos."), Estilo.peso(c, 0));
        TextView pedir = Estilo.chico(c, "Permitir");
        pedir.setOnClickListener(v -> e.inicio.accionNativa("permiso_avisos", null));
        avisosPermiso.addView(pedir, Estilo.margen(c, -2, -2, 0, 8));
        avisosPermiso.setVisibility(View.GONE);
        t.addView(avisosPermiso, Estilo.arriba(c, 6));
        for (String[] a : AVISOS) {
            CheckBox b = Estilo.interruptor(c, a[1], false);
            b.setTag(a[0]);
            b.setOnCheckedChangeListener((x, si) -> guardarAviso(a[0], si));
            avisos.add(b);
            t.addView(b);
        }
        t.addView(Estilo.nota(c, "En segundo plano el seguimiento queda oculto: solo vas a recibir avisos si la PC se desconecta, si una imagen está lista o si la creación falla. También se retoma al encender el teléfono."), Estilo.arriba(c, 4));
        LinearLayout fp = Estilo.fila(c);
        avisosPausa = Estilo.texto(c, "Avisos activos", 14, Estilo.TEXTO, Estilo.NORMAL);
        fp.addView(avisosPausa, Estilo.peso(c, 0));
        avisosPausar = new Selector(c, e.capas).titulo("Pausar avisos");
        ArrayList<String[]> pausas = new ArrayList<>();
        pausas.add(new String[]{"", "Pausar…"});
        pausas.add(new String[]{"60", "1 hora"});
        pausas.add(new String[]{"480", "8 horas"});
        pausas.add(new String[]{"1440", "24 horas"});
        pausas.add(new String[]{"0", "Reanudar"});
        avisosPausar.opciones(pausas);
        avisosPausar.alCambiar(v -> {
            avisosPausar.poner("");
            if (v.isEmpty()) return;
            e.inicio.accionNativa("pausar_avisos", EstudioNativo.obj("minutos", Integer.parseInt(v)));
            cargarAvisos();
        });
        fp.addView(avisosPausar, Estilo.margen(c, dp(150), -2, 0, 8));
        t.addView(fp, Estilo.arriba(c, 10));
        TextView sistema = Estilo.chico(c, "Ajustes de Android");
        sistema.setOnClickListener(v -> e.inicio.accionNativa("ajustes_sistema", null));
        t.addView(sistema, Estilo.margen(c, -2, -2, 10, 0));

        // Actualizaciones ----------------------------------------------------------------------------------
        t = tarjeta(col, "Actualizaciones");
        actActual = valor();
        actPublicada = valor();
        t.addView(Estilo.dato(c, "Instalada", actActual));
        t.addView(Estilo.dato(c, "Publicada por la PC", actPublicada));
        actProgreso = new FrameLayout(c);
        actProgreso.setBackground(Estilo.redondo(Color.rgb(0x22, 0x22, 0x32), dp(3)));
        actProgreso.setClipToOutline(true);
        actBarra = new View(c);
        actBarra.setBackground(Estilo.grad(c, dp(3)));
        actProgreso.addView(actBarra, new FrameLayout.LayoutParams(0, -1));
        actProgreso.setVisibility(View.GONE);
        t.addView(actProgreso, Estilo.margen(c, -1, dp(6), 10, 0));
        actMensaje = Estilo.texto(c, "", 14, Estilo.TEXTO, Estilo.NORMAL);
        t.addView(actMensaje, Estilo.arriba(c, 10));
        LinearLayout bu = Estilo.fila(c);
        TextView buscar = Estilo.secundarioChico(c, "Buscar");
        buscar.setOnClickListener(v -> buscarActualizacion(true));
        actInstalar = Estilo.botonChico(c, "Instalar");
        actInstalar.setVisibility(View.GONE);
        actInstalar.setOnClickListener(v -> {
            Estilo.habilitar(actInstalar, false);
            actProgreso.setVisibility(View.VISIBLE);
            e.inicio.actualizarNativa(e::progresoActualizacion, true);
        });
        bu.addView(buscar);
        bu.addView(actInstalar, Estilo.margen(c, -2, -2, 0, 8));
        t.addView(bu, Estilo.arriba(c, 10));
        actAutomatica = Estilo.interruptor(c, "Actualizar sola en segundo plano", false);
        actAutomatica.setTag("instalacion_automatica");
        actAutomatica.setOnCheckedChangeListener((x, si) -> guardarAviso("instalacion_automatica", si));
        avisos.add(actAutomatica);
        t.addView(actAutomatica, Estilo.arriba(c, 6));
        actPermiso = valor();
        t.addView(Estilo.dato(c, "Permiso para instalar", actPermiso));
        actSilenciosa = Estilo.texto(c, "", 13, Estilo.SUAVE, Estilo.NORMAL);
        t.addView(actSilenciosa, Estilo.arriba(c, 8));
        actMotivo = Estilo.texto(c, "", 12, Estilo.ORO, Estilo.NORMAL);
        actMotivo.setVisibility(View.GONE);
        t.addView(actMotivo, Estilo.arriba(c, 4));
        actPermisoBoton = Estilo.secundarioChico(c, "Permitir instalar actualizaciones");
        actPermisoBoton.setVisibility(View.GONE);
        actPermisoBoton.setOnClickListener(v -> {
            e.inicio.accionNativa("permiso_instalar", null);
            e.main.postDelayed(() -> buscarActualizacion(false), 1500);
        });
        t.addView(actPermisoBoton, Estilo.margen(c, -2, -2, 10, 0));
        actLimites = Estilo.secundarioChico(c, "Permitir en segundo plano");
        actLimites.setOnClickListener(v -> {
            e.inicio.accionNativa("sin_limites", null);
            e.main.postDelayed(() -> buscarActualizacion(false), 4000);
        });
        t.addView(actLimites, Estilo.margen(c, -2, -2, 10, 0));
        t.addView(Estilo.nota(c, "Para que se actualice con la app cerrada: el primer toque quita el límite de batería; el segundo abre el «inicio automático» de tu marca, donde hay que activar Kizuna Image Forge."), Estilo.arriba(c, 6));
        t.addView(Estilo.nota(c, "Con el permiso, cada versión nueva que publique la PC se descarga, se verifica y se instala sola cuando no estás usando la app. Después te avisa y sigue en segundo plano. Si el teléfono no lo permite, se abre el instalador para tocar «Actualizar»."), Estilo.arriba(c, 8));

        // Acerca de ----------------------------------------------------------------------------------------
        t = tarjeta(col, "Acerca de");
        versionPc = valor();
        t.addView(Estilo.dato(c, "Kizuna Image Forge en la PC", versionPc));
        String versionApp = "—";
        try { versionApp = c.getPackageManager().getPackageInfo(c.getPackageName(), 0).versionName; } catch (Exception ignorada) { }
        TextView valorApp = valor();
        valorApp.setText(versionApp);
        t.addView(Estilo.dato(c, "App del celular", valorApp), Estilo.arriba(c, 6));
        TextView creditos = Estilo.secundario(c, "Créditos");
        creditos.setOnClickListener(v -> { Vibra.toque(v); Creditos.abrir(c, e.capas); });
        t.addView(creditos, Estilo.arriba(c, 10));

        pagina = e.pagina(col, false);
        pintarAnimacion();
        habilitarModelos(false);
        amPerfil.setText("Iniciá el motor en la PC para ver los modelos.");
        muestra.post(this::muestraGeneracion);
    }

    View vista() { return pagina; }

    private int dp(float v) { return Estilo.dp(c, v); }

    private LinearLayout tarjeta(LinearLayout col, String titulo) {
        LinearLayout t = Estilo.tarjeta(c);
        t.addView(Estilo.h3(c, titulo));
        col.addView(t, col.getChildCount() <= 1 ? new LinearLayout.LayoutParams(-1, -2) : Estilo.arriba(c, 12));
        return t;
    }

    private TextView valor() { return Estilo.texto(c, "—", 14, Estilo.TEXTO, Estilo.MEDIA); }

    private TextView etiqueta(String t) {
        TextView l = Estilo.texto(c, t, 13.5f, Estilo.SUAVE, Estilo.MEDIA);
        l.setPadding(0, dp(12), 0, 0);
        return l;
    }

    private LinearLayout celda(String titulo, View campo) {
        LinearLayout l = Estilo.columna(c);
        l.addView(Estilo.texto(c, titulo, 13, Estilo.SUAVE, Estilo.MEDIA));
        l.addView(campo, Estilo.arriba(c, 4));
        return l;
    }

    // Al mostrarse -------------------------------------------------------------------------------------

    void mostrada() {
        e.cargarInfo(null);
        JSONObject co = e.inicio.accionNativa("conexion", null);
        if (!co.has("error")) {
            conexionPc.setText(co.optString("nombre").isEmpty() ? e.info.optString("pc", "—") : co.optString("nombre"));
            conexionRuta.setText("wifi".equals(co.optString("ruta")) ? "Wi‑Fi de casa" : "Internet (HTTPS)");
            conexionBase.setText(co.optString("base"));
            if (!remota.hasFocus()) remota.setText(co.optString("remota"));
        }
        cargarAvisos();
        buscarActualizacion(false);
        muestraGeneracion();
        cargarBorrado();
        consultarLimpieza();
        consultarRespaldo();
    }

    // Respaldo en GitHub -------------------------------------------------------------------------------

    private void botonRespaldo(Capas.Flujo fila, TextView boton, Runnable accion) {
        boton.setOnClickListener(v -> accion.run());
        respaldoBotones.add(boton);
        fila.addView(boton);
    }

    private void pedirRespaldo(String accion, JSONObject datos) {
        e.api.post("/api/respaldo/" + accion, datos, (r, b, x) -> {
            if (x == null) pintarRespaldo(r);
            else if (x instanceof Conexion.RespuestaError && ((Conexion.RespuestaError) x).estado == 404)
                e.tostada("Actualizá el programa de PC para usar el respaldo.");
            else { e.error(x); consultarRespaldo(); }
        });
    }

    private void consultarRespaldo() {
        e.api.get("/api/respaldo", (r, b, x) -> { if (x == null) pintarRespaldo(r); });
    }

    private void pintarRespaldo(JSONObject r) {
        String fase = r.optString("estado", "nada");
        boolean trabajando = fase.equals("trabajando");
        for (TextView b : respaldoBotones) Estilo.habilitar(b, !trabajando);
        respaldoDetener.setVisibility(trabajando ? View.VISIBLE : View.GONE);
        if (!fase.equals("nada")) respaldoEstado.setText(r.optString("resumen"));
        if (trabajando && !respaldoSiguiendo) {   // mientras la PC trabaja y la pantalla se ve, se consulta cada 2 s
            respaldoSiguiendo = true;
            e.main.postDelayed(() -> { respaldoSiguiendo = false; if (pagina.isShown()) consultarRespaldo(); }, 2000);
        }
    }

    // Limpieza de la PC --------------------------------------------------------------------------------

    private void consultarLimpieza() {
        e.api.get("/api/limpieza", (r, b, x) -> { if (x == null) pintarLimpieza(r); });
    }

    private void pedirLimpieza(String ruta, JSONObject datos) {
        Estilo.habilitar(limpiezaAnalizar, false);
        Estilo.habilitar(limpiezaLimpiar, false);
        e.api.post(ruta, datos, (r, b, x) -> {
            if (x != null) { e.error(x); consultarLimpieza(); return; }
            pintarLimpieza(r);
        });
    }

    private void guardarLimpieza(String clave, boolean valor) {
        e.api.post("/api/limpieza/ajustes", EstudioNativo.obj(clave, valor), (r, b, x) -> {
            if (x != null) { e.error(x); consultarLimpieza(); }
        });
    }

    private void marcar(CheckBox b, boolean valor) {
        if (b.isChecked() == valor) return;
        CompoundButton.OnCheckedChangeListener oyente = b == limpiezaAvisar
                ? (v, si) -> { Estilo.habilitar(limpiezaAuto, si); guardarLimpieza("avisar", si); }
                : (v, si) -> guardarLimpieza("auto", si);
        b.setOnCheckedChangeListener(null);
        b.setChecked(valor);
        b.setOnCheckedChangeListener(oyente);
    }

    private void limpiarMarcado() {
        JSONArray claves = new JSONArray();
        boolean papelera = false;
        for (CheckBox b : limpiezaCasillas) if (b.isChecked()) {
            claves.put(String.valueOf(b.getTag()));
            papelera |= limpiezaPapelera.contains(String.valueOf(b.getTag()));
        }
        if (claves.length() == 0) return;
        JSONObject datos = EstudioNativo.obj("claves", claves);
        if (!papelera) { pedirLimpieza("/api/limpieza/limpiar", datos); return; }
        e.capas.confirmar("Limpiar", "Lo que marcaste para revisar va a la Papelera de reciclaje de la PC; de ahí se puede recuperar.",
                "Limpiar", false, () -> pedirLimpieza("/api/limpieza/limpiar", datos));
    }

    private void pintarLimpieza(JSONObject r) {
        String fase = r.optString("estado", "nada");
        boolean trabajando = fase.equals("analizando") || fase.equals("limpiando");
        String texto = r.optString("texto");
        limpiezaEstado.setText(fase.equals("nada") || texto.isEmpty() ? "Todavía no se analizó." : texto);
        String libre = r.optString("libre");
        limpiezaLibre.setText(libre);
        limpiezaLibre.setVisibility(libre.isEmpty() ? View.GONE : View.VISIBLE);
        String alerta = r.optString("alerta");
        limpiezaAlerta.setText(alerta);
        limpiezaAlerta.setVisibility(alerta.isEmpty() ? View.GONE : View.VISIBLE);
        if (r.has("avisar")) {
            marcar(limpiezaAvisar, r.optBoolean("avisar", true));
            marcar(limpiezaAuto, r.optBoolean("auto"));
            Estilo.habilitar(limpiezaAuto, limpiezaAvisar.isChecked());
        }
        Estilo.habilitar(limpiezaAnalizar, !trabajando);
        // La lista se arma de nuevo solo si cambió el análisis (no en cada consulta).
        JSONArray catsHuella = r.optJSONArray("categorias");
        String huella = r.optLong("hora") + "|" + (catsHuella == null ? "" : catsHuella.length());
        if (catsHuella != null) for (int i = 0; i < catsHuella.length(); i++) {
            JSONObject cat = catsHuella.optJSONObject(i);
            if (cat != null) huella += "|" + cat.optString("clave") + cat.optLong("bytes");
        }
        if (!trabajando && huella.equals(limpiezaHuella)) { habilitarLimpiar(); return; }
        if (!trabajando) {
            limpiezaHuella = huella;
            HashSet<String> antes = new HashSet<>();
            boolean habia = !limpiezaCasillas.isEmpty();
            for (CheckBox b : limpiezaCasillas) if (b.isChecked()) antes.add(String.valueOf(b.getTag()));
            limpiezaLista.removeAllViews();
            limpiezaCasillas.clear();
            limpiezaPapelera.clear();
            JSONArray cats = r.optJSONArray("categorias");
            for (int i = 0; cats != null && i < cats.length(); i++) {
                JSONObject cat = cats.optJSONObject(i);
                if (cat == null) continue;
                String clave = cat.optString("clave");
                CheckBox b = Estilo.interruptor(c, cat.optString("nombre") + " · " + cat.optString("tamano") + " (" + cat.optInt("cantidad") + ")",
                        habia ? antes.contains(clave) : cat.optBoolean("segura"));
                b.setTag(clave);
                if (cat.optBoolean("papelera")) limpiezaPapelera.add(clave);
                b.setOnCheckedChangeListener((v, si) -> habilitarLimpiar());
                limpiezaCasillas.add(b);
                limpiezaLista.addView(b);
                StringBuilder nota = new StringBuilder(cat.optString("detalle"));
                JSONArray muestra = cat.optJSONArray("muestra");
                String sep = "\nLo más pesado: ";
                for (int k = 0; muestra != null && k < muestra.length(); k++) {
                    JSONObject m = muestra.optJSONObject(k);
                    if (m == null || (m.optString("tamano").equals("0 MB") && m.optString("motivo").isEmpty())) continue;
                    nota.append(sep).append(m.optString("nombre")).append(" (").append(m.optString("tamano"));
                    if (!m.optString("motivo").isEmpty()) nota.append(", ").append(m.optString("motivo"));
                    nota.append(")");
                    sep = " · ";
                }
                limpiezaLista.addView(Estilo.nota(c, nota.toString()));
            }
            limpiezaLimpiar.setVisibility(limpiezaCasillas.isEmpty() ? View.GONE : View.VISIBLE);
            habilitarLimpiar();
        } else Estilo.habilitar(limpiezaLimpiar, false);
        if (trabajando && !limpiezaSiguiendo) {   // mientras la PC trabaja, se consulta cada 1,5 s
            limpiezaSiguiendo = true;
            e.main.postDelayed(() -> { limpiezaSiguiendo = false; consultarLimpieza(); }, 1500);
        }
    }

    private void habilitarLimpiar() {
        boolean alguna = false;
        for (CheckBox b : limpiezaCasillas) alguna |= b.isChecked();
        Estilo.habilitar(limpiezaLimpiar, alguna);
    }

    /** Lee de la PC el ajuste de borrado automático de «Sin guardar». */
    void cargarBorrado() {
        e.api.get("/api/galeria/sin_guardar_borrado", (r, b, x) -> {
            if (x != null) return;
            horasBorrado = r.optInt("horas");
            borradoSinGuardar.poner(String.valueOf(horasBorrado));
            e.crear.avisoSinGuardar();
        });
    }

    void infoCargada() {
        if (e.info.has("sin_guardar_horas")) {
            horasBorrado = e.info.optInt("sin_guardar_horas");
            borradoSinGuardar.poner(String.valueOf(horasBorrado));
            e.crear.avisoSinGuardar();
        }
        versionPc.setText(e.info.optString("version_pc", "—"));
        if (!e.info.optString("pc").isEmpty()) conexionPc.setText(e.info.optString("pc"));
        motorBotones.setVisibility(e.info.optBoolean("motor_remoto") ? View.VISIBLE : View.GONE);
    }

    void estadoMotor(String texto, boolean conectado, boolean motor) {
        motorEstado.setText(texto);
        soloPrograma.setVisibility(conectado && e.soloPuente() ? View.VISIBLE : View.GONE);
    }

    // Animaciones --------------------------------------------------------------------------------------

    private void pintarAnimacion() {
        for (String[] a : ANIMACIONES) if (a[0].equals(e.animacion)) animacionNota.setText(a[2]);
        muestra.estilo(e.animacion);
    }

    private void muestraGeneracion() {
        muestra.estilo(e.animacion);
        muestra.limpiar();
        muestra.generando(true, "Imagen 3 de 15", .2f);
    }

    private static Bitmap logo;

    private void muestraAparicion() {
        if (logo == null) {
            Bitmap b = Logo.imagen(c);
            if (b == null) return;
            {
                // Logo centrado en un cuadro 3:4 con el fondo de la muestra.
                Bitmap marco = Bitmap.createBitmap(600, 800, Bitmap.Config.ARGB_8888);
                Canvas cv = new Canvas(marco);
                cv.drawColor(Color.rgb(0x15, 0x15, 0x1f));
                float lado = 600;
                cv.drawBitmap(b, null, new android.graphics.RectF(0, (800 - lado) / 2, lado, (800 + lado) / 2), new Paint(Paint.FILTER_BITMAP_FLAG));
                logo = marco;
            }
        }
        muestra.generando(false, "", -1);
        muestra.limpiar();
        muestra.mostrar(logo, true, 0);
    }

    // Motores y modelos ----------------------------------------------------------------------------------

    void datosBase() {
        amSampler.opcionesSimples(e.samplers);
        amScheduler.opcionesSimples(e.schedulers);
        ArrayList<String[]> t = new ArrayList<>();
        for (JSONObject x : e.tamanos) t.add(new String[]{x.optString("id"), x.optString("nombre")});
        amTamano.opciones(t);
    }

    void modelosCargados() {
        String antes = amModelo.valor();
        ArrayList<String[]> ops = new ArrayList<>();
        for (JSONObject m : e.modelos) ops.add(new String[]{m.optString("nombre"), PantallaCrear.nombreModelo(m)});
        amModelo.opciones(ops);
        if (!antes.isEmpty()) amModelo.poner(antes);
        cargarModelo();
    }

    /** Crear → ⚙ Configurar: elige ese modelo y baja hasta la tarjeta. */
    void irAModelo(String nombre) {
        amModelo.poner(nombre);
        cargarModelo();
        pagina.postDelayed(() -> pagina.smoothScrollTo(0, tarjetaModelos.getTop() - dp(8)), 60);
    }

    private JSONObject modelo() {
        for (JSONObject m : e.modelos) if (m.optString("nombre").equals(amModelo.valor())) return m;
        return null;
    }

    private void habilitarModelos(boolean si) {
        // Solo el selector depende de que haya modelos; los campos quedan siempre editables.
        Estilo.habilitar(amModelo, si);
    }

    private void cargarModelo() {
        JSONObject m = modelo();
        habilitarModelos(m != null);
        if (m == null) { amPerfil.setText("Iniciá el motor en la PC para ver los modelos."); amEstado.setText(""); return; }
        JSONObject a = e.crear.ajustesModelo(m);
        amPerfil.setText(PantallaCrear.textoPerfil(e.perfiles.optJSONObject(a.optString("perfil"))));
        mostrarValores(a);
        amEstado.setText("");
    }

    private void mostrarValores(JSONObject a) {
        amPasos.setText(PantallaCrear.numero(a.opt("pasos")));
        amCfg.setText(PantallaCrear.numero(a.opt("cfg")));
        amSampler.poner(a.optString("sampler"));
        amScheduler.poner(a.optString("scheduler"));
        amTamano.poner(a.optString("tamano"));
        amCalidad.setChecked(a.optBoolean("calidad", true));
        amClasificacion.setChecked(a.optBoolean("clasificacion", true));
        amNegativo.setText(a.optString("negativo"));
    }

    private void recomendados() {
        JSONObject m = modelo();
        if (m == null) return;
        JSONObject p = e.perfiles.optJSONObject(m.optString("perfil"));
        if (p == null) p = new JSONObject();
        mostrarValores(EstudioNativo.obj("pasos", p.opt("pasos"), "cfg", p.opt("cfg"), "sampler", p.optString("sampler"), "scheduler", p.optString("scheduler"),
                "tamano", "retrato", "calidad", true, "clasificacion", true, "negativo", p.optString("negativo")));
        amEstado.setText("Valores óptimos del perfil sin guardar.");
    }

    private void guardarModelo() {
        JSONObject m = modelo();
        if (m == null) { e.tostada("Iniciá el motor en la PC para guardar la configuración del modelo."); return; }
        int pasos;
        double cfg;
        try { pasos = Integer.parseInt(amPasos.getText().toString().trim()); } catch (Exception x) { e.tostada("Pasos inválidos."); return; }
        try { cfg = Double.parseDouble(amCfg.getText().toString().trim().replace(',', '.')); } catch (Exception x) { e.tostada("CFG inválido."); return; }
        JSONObject ajustes = EstudioNativo.obj("pasos", pasos, "cfg", cfg, "sampler", amSampler.valor(), "scheduler", amScheduler.valor(),
                "tamano", amTamano.valor(), "calidad", amCalidad.isChecked(), "clasificacion", amClasificacion.isChecked(),
                "negativo", amNegativo.getText().toString().trim());
        e.api.post("/api/modelos/ajustes", EstudioNativo.obj("nombre", m.optString("nombre"), "ajustes", ajustes), (r, b, x) -> {
            if (x != null) { e.error(x); return; }
            EstudioNativo.poner(m, "ajustes", r.optJSONObject("ajustes"));
            amEstado.setText("Guardado en la PC.");
            if (m.optString("nombre").equals(e.crear.nombreModeloActual())) e.crear.pintarMuestreo();
            e.tostada("Configuración del modelo guardada.");
        });
    }

    // Notificaciones -----------------------------------------------------------------------------------

    private void cargarAvisos() {
        JSONObject a = e.inicio.accionNativa("avisos", null);
        if (a.has("error")) return;
        pintandoAvisos = true;
        for (CheckBox b : avisos) b.setChecked(a.optBoolean(String.valueOf(b.getTag())));
        pintandoAvisos = false;
        avisosPermiso.setVisibility(a.has("permitidos") && !a.optBoolean("permitidos") ? View.VISIBLE : View.GONE);
        long hasta = a.optLong("pausa_hasta");
        avisosPausa.setText(hasta > System.currentTimeMillis()
                ? "Pausados hasta las " + new SimpleDateFormat("HH:mm", new Locale("es")).format(new Date(hasta)) : "Avisos activos");
    }

    private void guardarAviso(String clave, boolean valor) {
        if (pintandoAvisos) return;
        JSONObject r = e.inicio.accionNativa("guardar_avisos", EstudioNativo.obj("clave", clave, "valor", valor));
        if (r.has("error")) e.tostada(r.optString("error"));
        cargarAvisos();
    }

    // Actualizaciones ----------------------------------------------------------------------------------

    private void buscarActualizacion(boolean avisar) {
        e.inicio.consultarActualizacionNativa(a -> {
            if (a.has("error") && !a.has("actual")) { if (avisar) e.tostada(a.optString("error")); return; }
            actActual.setText(a.optString("actual") + " (" + a.optLong("actual_codigo") + ")");
            actPublicada.setText(a.optBoolean("publicada") ? a.optString("version", "?") + " (" + a.optLong("codigo") + ")" : "La PC no publica una APK");
            actInstalar.setVisibility(a.optBoolean("disponible") ? View.VISIBLE : View.GONE);
            boolean permiso = a.optBoolean("permiso");
            actPermiso.setText(permiso ? "Concedido" : "Falta");
            actPermiso.setTextColor(permiso ? Estilo.OK : Estilo.ORO);
            actPermisoBoton.setVisibility(permiso ? View.GONE : View.VISIBLE);
            boolean sola = a.optBoolean("silenciosa");
            String textoSil = sola ? "Se instala sola, sin tocar nada" : android.os.Build.VERSION.SDK_INT < 31
                    ? "Este Android (anterior al 12) pide un toque en «Actualizar»" : "Este teléfono no deja instalar sin preguntar: pide un toque en «Actualizar»";
            if (!permiso) textoSil += ". Falta el permiso «Instalar apps desconocidas».";
            actSilenciosa.setText(textoSil);
            actSilenciosa.setTextColor(Estilo.SUAVE);
            actLimites.setText(a.optBoolean("sin_limites") ? "Abrir el inicio automático" : "Permitir en segundo plano");
            String motivo = a.optString("motivo");
            actMotivo.setText(motivo);
            actMotivo.setVisibility(motivo.isEmpty() ? View.GONE : View.VISIBLE);
            actMensaje.setTextColor(Estilo.TEXTO);
            actMensaje.setText(a.optBoolean("disponible") ? "Hay una versión nueva." : a.optBoolean("publicada") ? "Tenés la última versión." : "");
            if (avisar && !a.optBoolean("disponible")) e.tostada("Tenés la última versión.");
        });
    }

    void progresoActualizacion(String etapa, int avance) {
        if ("descargando".equals(etapa)) {
            actProgreso.setVisibility(View.VISIBLE);
            anchoBarra(avance);
            actMensaje.setText("Descargando… " + avance + "%");
        } else if ("instalando".equals(etapa)) {
            anchoBarra(100);
            actMensaje.setText("Verificada. Tocá «Actualizar» en el instalador de Android.");
        } else if ("silenciosa".equals(etapa)) {
            anchoBarra(100);
            actMensaje.setText("Instalando… La app se cierra y te avisa cuando termina.");
        } else if ("segundo_plano".equals(etapa)) {
            anchoBarra(100);
            actMensaje.setText("Lista. Se instala sola cuando salgas de la app, o tocá «Instalar» para hacerlo ahora.");
            Estilo.habilitar(actInstalar, true);
        } else if ("listo".equals(etapa)) {
            anchoBarra(100);
            actMensaje.setText("Descargada. Tocá el botón para abrir el instalador de Android.");
            Estilo.habilitar(actInstalar, true);
        } else if ("esperando".equals(etapa)) {
            anchoBarra(100);
            actMensaje.setText("Verificada. Se instala cuando termine lo que se está generando.");
        } else if (etapa.startsWith("error:")) {
            actProgreso.setVisibility(View.GONE);
            actMensaje.setTextColor(Estilo.ERROR);
            actMensaje.setText(etapa.substring(6));
            Estilo.habilitar(actInstalar, true);
        }
    }

    private void anchoBarra(int pct) {
        FrameLayout.LayoutParams p = (FrameLayout.LayoutParams) actBarra.getLayoutParams();
        p.width = Math.round(actProgreso.getWidth() * Math.max(0, Math.min(100, pct)) / 100f);
        actBarra.setLayoutParams(p);
    }
}
