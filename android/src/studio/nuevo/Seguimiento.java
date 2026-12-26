package studio.nuevo;

import android.app.Notification;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.os.IBinder;

import org.json.JSONObject;

/** Servicio en primer plano que sigue la generación en la PC y avisa del resultado o de la pérdida de conexión. */
public final class Seguimiento extends Service {
    static final String TRABAJO = "studio.nuevo.TRABAJO";
    static final String PERSISTENTE = "studio.nuevo.PERSISTENTE";
    static final String DETENER = "studio.nuevo.DETENER";

    private volatile boolean activo;
    private volatile boolean esperandoTrabajo;
    private volatile long esperaHasta;
    private Thread hilo;

    static void trabajo(Context context) {
        iniciar(context, TRABAJO);
    }

    /** La app vio un entrenamiento o una preparación: el servicio la sigue aunque se cierre la app. */
    static void entreno(Context context) {
        if (!corriendo && new Conexion(context).vinculada()) iniciar(context, TRABAJO);
    }

    /** Se identifica un personaje desde fotos: el servicio mantiene viva la app hasta que termine. */
    static void identificacion(Context context) {
        if (!corriendo) iniciar(context, TRABAJO);
    }

    static void ajustar(Context context) {
        if (Avisos.activo(context, "segundo_plano") && new Conexion(context).vinculada()) iniciar(context, PERSISTENTE);
        else if (corriendo) context.startService(new Intent(context, Seguimiento.class).setAction(DETENER));
    }

    private static volatile boolean corriendo;

    private static void iniciar(Context context, String accion) {
        try {
            context.startForegroundService(new Intent(context, Seguimiento.class).setAction(accion));
        } catch (RuntimeException negado) {
            // Android puede negar el inicio desde segundo plano; la app lo vuelve a intentar al abrirse.
        }
    }

    @Override public IBinder onBind(Intent intent) { return null; }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        String accion = intent == null ? PERSISTENTE : intent.getAction();
        Avisos.crearCanales(this);
        mostrarIndicador("Conectado con la PC");
        if (DETENER.equals(accion)) {
            terminar();
            return START_NOT_STICKY;
        }
        if (TRABAJO.equals(accion)) {
            esperandoTrabajo = true;
            esperaHasta = System.currentTimeMillis() + 20_000;
            if (hilo != null) hilo.interrupt();   // despierta la espera larga de reposo
        }
        corriendo = true;
        if (!activo) {
            activo = true;
            hilo = new Thread(this::seguir, "seguimiento");
            hilo.start();
        }
        return Avisos.activo(this, "segundo_plano") ? START_STICKY : START_NOT_STICKY;
    }

    private void mostrarIndicador(String texto) {
        // Indicador oculto: siempre el mismo texto, sin progreso ni cambios que lo vuelvan a mostrar.
        Notification.Builder aviso = Avisos.base(this, Avisos.CANAL_SEGUIMIENTO, "Kizuna Image Forge", "Seguimiento en segundo plano")
                .setOngoing(true).setOnlyAlertOnce(true).setShowWhen(false)
                .setVisibility(Notification.VISIBILITY_SECRET).setCategory(Notification.CATEGORY_SERVICE);
        startForeground(Avisos.ID_SERVICIO, aviso.build(), ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC);
    }

    private void seguir() {
        Conexion conexion = new Conexion(this);
        String avisado = getSharedPreferences("seguimiento", MODE_PRIVATE).getString("avisado", "");
        String ultimoTexto = "";
        long apkRevisada = 0;
        int fallos = 0;
        boolean perdidaAvisada = false;
        boolean estuvoConectada = false;   // solo se avisa de un corte si antes hubo conexión
        boolean lora = false;              // la PC prepara o entrena una LoRA (se mantiene si se corta un rato)
        long loraHasta = 0;                // al terminar sigue unos minutos: la muestra y el resultado llegan después
        while (activo) {
            boolean persistente = Avisos.activo(this, "segundo_plano");
            boolean ocupado = false;
            try {
                JSONObject estado = conexion.pedirJson("/api/estado");
                fallos = 0;
                estuvoConectada = true;
                if (perdidaAvisada) {
                    Avisos.quitar(this, Avisos.ID_CONEXION);
                    perdidaAvisada = false;
                }
                // La PC publicó otra APK: avisa (una vez por versión) o la instala si está habilitado.
                long apk = estado.optLong("apk_codigo");
                if (apk > Actualizador.codigoActual(this) && (apk != apkRevisada || Actualizador.reintentar())) {
                    apkRevisada = apk;
                    Actualizador.revisar(this, false);
                }
                avisarEntrenos(conexion, estado.optJSONArray("entrenos_terminados"), estado.optJSONArray("preparaciones_fallidas"));
                JSONObject trabajo = estado.optJSONObject("trabajo");
                String fase = trabajo == null ? "libre" : trabajo.optString("estado", "libre");
                ocupado = "en_cola".equals(fase) || "generando".equals(fase) || "cancelando".equals(fase);
                Actualizador.estadoPC(this, ocupado);
                String texto = !estado.optBoolean("motor") ? (estado.optBoolean("solo_puente")
                        ? "PC conectada · programa cerrado" : "PC conectada · programa abierto, motor apagado")
                        : "generando".equals(fase) ? "Generando en la PC…"
                        : "en_cola".equals(fase) ? "En cola en la PC…"
                        : "cancelando".equals(fase) ? "Cancelando…" : "Conectado con la PC";
                ultimoTexto = texto;
                if (ocupado) esperandoTrabajo = false;
                boolean loraAhora = mostrarProgreso(estado, trabajo, ocupado);
                if (loraAhora) loraHasta = System.currentTimeMillis() + 4 * 60_000;
                lora = loraAhora || System.currentTimeMillis() < loraHasta;
                String id = trabajo == null ? "" : trabajo.optString("id", "");
                if ("completada".equals(fase) && !id.isEmpty() && !id.equals(avisado)) {
                    avisado = id;
                    getSharedPreferences("seguimiento", MODE_PRIVATE).edit().putString("avisado", id).apply();
                    esperandoTrabajo = false;
                    if (!Inicio.visible) avisarResultado(conexion, trabajo);
                } else if ("error".equals(fase) && !id.isEmpty() && !id.equals(avisado)) {
                    avisado = id;
                    getSharedPreferences("seguimiento", MODE_PRIVATE).edit().putString("avisado", id).apply();
                    esperandoTrabajo = false;
                    if (!Inicio.visible) Avisos.fallo(this, "La PC no pudo terminar la generación. Abrí la app para reintentar.");
                }
            } catch (Exception error) {
                fallos++;
                if (error instanceof Conexion.RespuestaError && ((Conexion.RespuestaError) error).estado == 401) {
                    break;
                }
                if (fallos == 2) {
                    String ruta = conexion.elegirRuta();
                    if (ruta != null && ruta.startsWith("http")) fallos = 0;
                }
                // Se avisa una sola vez por corte; al volver la conexión el aviso se quita solo.
                if (fallos >= 3 && estuvoConectada && !perdidaAvisada && !Inicio.visible && Avisos.activo(this, "conexion")
                        && !Avisos.pausados(this)) {
                    Avisos.mostrar(this, Avisos.ID_CONEXION, Avisos.base(this, Avisos.CANAL_CONEXION,
                            "Sin conexión con la PC", "Revisá que Kizuna Image Forge siga abierto en la PC y el Wi‑Fi.")
                            .setAutoCancel(true).build());
                    perdidaAvisada = true;
                }
                if (fallos >= 3) ultimoTexto = "Buscando la PC…";
            }
            boolean esperando = esperandoTrabajo && System.currentTimeMillis() < esperaHasta;
            boolean identificando = Identificacion.enCurso();
            if (!persistente && !ocupado && !esperando && !lora && !identificando) break;
            if (!persistente && fallos >= 20) break;
            dormir(ocupado || esperando ? intervalo(true, fallos) : lora && fallos < 3 ? intervaloLora() : intervalo(false, fallos));
        }
        terminar();
    }

    /** Cada entrenamiento que terminó y cada preparación que no llegó a entrenar (p. ej. sin imágenes), una vez cada uno. */
    private void avisarEntrenos(Conexion conexion, org.json.JSONArray lista, org.json.JSONArray fallidas) {
        if (lista == null) return;   // PC vieja
        android.content.SharedPreferences prefs = getSharedPreferences("seguimiento", MODE_PRIVATE);
        String guardados = prefs.getString("entrenos_avisados", null);
        java.util.LinkedHashSet<String> avisados = new java.util.LinkedHashSet<>();
        if (guardados != null && !guardados.isEmpty()) avisados.addAll(java.util.Arrays.asList(guardados.split("\n")));
        boolean primeraVez = guardados == null;   // al estrenar la función no se avisan los de antes
        boolean cambio = primeraVez;
        long ahora = System.currentTimeMillis() / 1000;
        for (int i = lista.length() - 1; i >= 0; i--) {   // del más viejo al más nuevo
            JSONObject fin = lista.optJSONObject(i);
            String id = fin == null ? "" : fin.optString("id");
            if (id.isEmpty() || !avisados.add(id)) continue;
            cambio = true;
            if (primeraVez || ahora - fin.optLong("fin") > 6 * 3600) continue;
            String nombre = fin.optString("nombre");
            nombre = nombre.isEmpty() ? "La LoRA" : "«" + nombre + "»";
            if (fin.optBoolean("ok")) {
                Bitmap muestra = fin.optBoolean("muestra")
                        ? bajar(conexion, "/api/entrenar/muestra?id=" + android.net.Uri.encode(fin.optString("carpeta"))) : null;
                Avisos.entreno(this, id, "✅ " + nombre + " quedó lista",
                        "Terminó el entrenamiento. Ya podés usarla en Crear.", muestra);
            } else {
                String error = fin.optString("error");
                Avisos.entreno(this, id, "⚠️ No se pudo entrenar " + nombre,
                        error.isEmpty() ? "Abrí Entrenar para ver el registro." : error, null);
            }
        }
        for (int i = fallidas == null ? -1 : fallidas.length() - 1; i >= 0; i--) {
            JSONObject fallo = fallidas.optJSONObject(i);
            String id = fallo == null ? "" : fallo.optString("id");
            if (id.isEmpty() || !avisados.add(id)) continue;
            cambio = true;
            if (primeraVez || ahora - fallo.optLong("fin") > 6 * 3600) continue;
            String nombre = fallo.optString("nombre");
            String mensaje = fallo.optString("mensaje");
            boolean sinImagenes = mensaje.contains("imágenes");
            Avisos.entreno(this, id, (sinImagenes ? "🔍 Sin imágenes de " : "⚠️ No se pudo preparar ")
                            + (nombre.isEmpty() ? "el personaje" : "«" + nombre + "»"),
                    mensaje.isEmpty() ? "Abrí Entrenar para ver qué pasó." : mensaje, null);
        }
        if (!cambio) return;
        java.util.List<String> todos = new java.util.ArrayList<>(avisados);
        prefs.edit().putString("entrenos_avisados",
                String.join("\n", todos.subList(Math.max(0, todos.size() - 40), todos.size()))).apply();
    }

    /** Barra fija con lo que hace la PC. Devuelve true si hay una LoRA en preparación o entrenamiento. */
    private boolean mostrarProgreso(JSONObject estado, JSONObject trabajo, boolean generando) {
        JSONObject entreno = estado.optJSONObject("entrenando");
        JSONObject prep = estado.optJSONObject("preparando_lora");
        int cola = estado.optInt("cola_loras");
        String enCola = cola <= 0 ? "" : cola == 1 ? "1 personaje más en cola" : cola + " personajes más en cola";
        if (entreno != null) {
            String nombre = entreno.optString("nombre");
            nombre = nombre.isEmpty() ? "una LoRA" : "«" + nombre + "»";
            int paso = entreno.optInt("paso"), total = entreno.optInt("total");
            JSONObject fase = entreno.optJSONObject("fase");
            String texto;
            int valor = 0, de = 0;
            if (total > 0 && paso < total) {
                texto = paso * 100 / total + " % · paso " + paso + " de " + total;
                valor = paso;
                de = total;
            } else if (fase != null && !fase.optString("texto").isEmpty()) {
                texto = fase.optString("texto");
                if (fase.has("pct") && !fase.isNull("pct")) { valor = (int) Math.round(fase.optDouble("pct")); de = 100; }
            } else texto = total > 0 ? "Guardando y generando la muestra…" : "Preparando el entrenamiento…";
            Avisos.progreso(this, "entrenar", "🧠 Entrenando " + nombre, texto, enCola, de, valor);
            return true;
        }
        if (prep != null) {
            String nombre = prep.optString("nombre");
            nombre = nombre.isEmpty() ? "un personaje" : "«" + nombre + "»";
            int pct = prep.has("pct") ? (int) Math.round(prep.optDouble("pct")) : -1;
            Avisos.progreso(this, "entrenar", (prep.optBoolean("pausado") ? "⏸ En pausa: " : "⏳ Preparando ") + nombre,
                    prep.optString("etapa", "Buscando imágenes…"), enCola, pct >= 0 ? 100 : 0, Math.max(0, pct));
            return true;
        }
        if (generando && trabajo != null) {
            JSONObject lote = trabajo.optJSONObject("lote");
            int total = lote == null ? 0 : lote.optInt("total"), listas = lote == null ? 0 : lote.optInt("listas");
            Avisos.progreso(this, "crear", "🎨 Generando en la PC",
                    total > 1 ? listas + " de " + total + " imágenes listas" : "Creando la imagen…", null, total > 1 ? total : 0, listas);
            return false;
        }
        Avisos.quitar(this, Avisos.ID_PROGRESO);
        return false;
    }

    /** Mientras entrena: cada 15 s con la pantalla prendida, cada 30 s apagada (un aviso por personaje sin demora). */
    private long intervaloLora() {
        android.os.PowerManager energia = getSystemService(android.os.PowerManager.class);
        return energia == null || energia.isInteractive() ? 15_000 : 30_000;
    }

    private static Bitmap bajar(Conexion conexion, String ruta) {
        try {
            byte[] datos = conexion.pedir(ruta, null, null, 25_000_000);
            return Imagenes.decodificar(datos, 720);   // el aviso la muestra chica: no hace falta entera en memoria
        } catch (Exception ignorada) {
            return null;
        }
    }

    private void avisarResultado(Conexion conexion, JSONObject trabajo) {
        Bitmap imagen = null;
        try {
            byte[] datos = conexion.pedir("/api/imagen?t=vista", null, null, 25_000_000);
            BitmapFactory.Options opciones = new BitmapFactory.Options();
            opciones.inJustDecodeBounds = true;
            BitmapFactory.decodeByteArray(datos, 0, datos.length, opciones);
            int escala = 1;
            while (opciones.outWidth / (escala * 2) >= 720) escala *= 2;
            opciones = new BitmapFactory.Options();
            opciones.inSampleSize = escala;
            imagen = BitmapFactory.decodeByteArray(datos, 0, datos.length, opciones);
        } catch (Exception ignorada) { }
        String texto = "Semilla " + trabajo.optLong("semilla") + " · " + trabajo.optInt("ancho") + " × " + trabajo.optInt("alto");
        Avisos.resultado(this, texto, imagen);
    }

    /** Batería: rápido solo mientras se genera; en reposo casi no consulta, y con la pantalla apagada aún menos. */
    private long intervalo(boolean ocupado, int fallos) {
        if (ocupado) return 3_000;
        android.os.PowerManager energia = getSystemService(android.os.PowerManager.class);
        boolean pantalla = energia == null || energia.isInteractive();
        long base = pantalla ? 60_000 : 300_000;
        if (energia != null && energia.isPowerSaveMode()) base *= 2;
        // Sin respuesta de la PC: espera cada vez más (hasta 10 min) en vez de insistir.
        return fallos >= 3 ? Math.min(600_000, base * (1L << Math.min(3, fallos - 2))) : base;
    }

    private void dormir(long ms) {
        try {
            Thread.sleep(ms);
        } catch (InterruptedException despertado) {
            // Lo despierta una generación nueva: sigue el bucle enseguida (no se vuelve a marcar la interrupción).
        }
    }

    private void terminar() {
        Avisos.quitar(this, Avisos.ID_PROGRESO);
        activo = false;
        corriendo = false;
        stopForeground(STOP_FOREGROUND_REMOVE);
        stopSelf();
    }

    /** API 35+: el servicio de sincronización tiene un límite diario; al llegar, se cierra ordenado. */
    @Override public void onTimeout(int startId, int tipo) {
        terminar();
    }

    @Override public void onDestroy() {
        activo = false;
        corriendo = false;
        if (hilo != null) hilo.interrupt();
        super.onDestroy();
    }
}
