package studio.nuevo;

import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInstaller;
import android.content.pm.PackageManager;
import android.os.Build;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.Locale;

import org.json.JSONException;
import org.json.JSONObject;

/** Consulta la APK que publica la PC, la descarga, verifica su SHA-256 y la instala sola (ver Silenciosa) o con el instalador de Android. */
final class Actualizador {
    private static final long LIMITE = 200L * 1024 * 1024;
    private static volatile boolean instalando;
    /** Versión ya entregada al instalador de Android (esperando el toque en «Actualizar»): no se vuelve a bajar. */
    private static volatile long codigoEnviado;
    private static volatile long enviadoEn;

    static final String FALTA_PERMISO = "Falta permitir «Instalar apps desconocidas» para Kizuna Image Forge.";

    static boolean enviada(long codigo) {
        return codigo > 0 && codigo == codigoEnviado && System.currentTimeMillis() - enviadoEn < 5 * 60_000;
    }

    interface Progreso {
        void avisar(String fase, int avance);
    }

    private Actualizador() { }

    static long codigoActual(Context context) {
        try {
            return context.getPackageManager().getPackageInfo(context.getPackageName(), 0).getLongVersionCode();
        } catch (PackageManager.NameNotFoundException error) {
            return 0;
        }
    }

    static String versionActual(Context context) {
        try {
            return context.getPackageManager().getPackageInfo(context.getPackageName(), 0).versionName;
        } catch (PackageManager.NameNotFoundException error) {
            return "";
        }
    }

    /** Android deja instalar actualizaciones solo si el usuario concedió «Instalar apps desconocidas» a esta app. */
    static boolean permiso(Context context) {
        return context.getPackageManager().canRequestPackageInstalls();
    }

    static Intent ajustesPermiso(Context context) {
        return new Intent(android.provider.Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                android.net.Uri.parse("package:" + context.getPackageName())).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
    }

    /** Revisión desde el hilo principal (app abierta): la red va en otro hilo. */
    static void revisarAparte(Context context) {
        Context app = context.getApplicationContext();
        new Thread(() -> revisar(app, false), "revision-actualizacion").start();
    }

    static void anotarMotivo(Context context, String motivo) {
        Avisos.ajustes(context).edit().putString("actualizacion_motivo", motivo).apply();
    }

    static final String APK = "actualizacion.apk";

    /**
     * Abre el instalador de Android con la APK ya verificada: un toque en «Actualizar». Con la app en segundo
     * plano queda guardado para cuando vuelva, y una notificación lo abre directo.
     */
    static boolean instalarClasico(Context context) {
        File archivo = new File(new File(context.getCacheDir(), Archivos.CARPETA), APK);
        if (!archivo.isFile()) return false;
        Intent ver = new Intent(Intent.ACTION_VIEW)
                .setDataAndType(Archivos.uri(APK), "application/vnd.android.package-archive")
                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
        if (pcGenerando) {
            // No se tapa una generación en curso con el instalador: queda lista y se abre al terminar.
            if (alTerminar == null) {
                alTerminar = ver;
                registrar(context, "espera");
                Avisos.mostrar(context, Avisos.ID_ACTUALIZACION, Avisos.base(context, Avisos.CANAL_ACTUALIZACIONES,
                        "Actualización lista", "Se instala cuando termine lo que se está generando.")
                        .setSmallIcon(Avisos.icono(context)).setOnlyAlertOnce(true).build());
            }
            alTerminar = ver;
            return true;
        }
        alTerminar = null;
        registrar(context, "instalador");
        if (Inicio.visible && Inicio.abrirDesdeApp(ver)) return true;
        confirmacionPendiente = ver;
        PendingIntent abrir = PendingIntent.getActivity(context, 41, ver,
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        Avisos.mostrar(context, Avisos.ID_ACTUALIZACION, Avisos.base(context, Avisos.CANAL_ACTUALIZACIONES,
                "Actualización lista", "Tocá para abrir el instalador y tocá «Actualizar».")
                .setSmallIcon(Avisos.icono(context))
                .setContentIntent(abrir).setAutoCancel(true).build());
        return true;
    }

    /** La PC está generando (lo marcan el estudio y el seguimiento con cada consulta de estado). */
    private static volatile boolean pcGenerando;
    /** Instalador que esperó a que termine la generación. */
    private static volatile Intent alTerminar;

    static boolean esperaGeneracion() { return pcGenerando; }

    /** Cada consulta de /api/estado avisa si la PC genera; al terminar, se abre el instalador que esperaba. */
    static void estadoPC(Context context, boolean generando) {
        pcGenerando = generando;
        if (!generando && esperaSola) seguirEspera(context.getApplicationContext());
        if (generando || alTerminar == null) return;
        Context app = context.getApplicationContext();
        Avisos.mostrar(app, Avisos.ID_ACTUALIZACION, Avisos.base(app, Avisos.CANAL_ACTUALIZACIONES,
                "Terminó la generación", "Se abre el instalador: tocá «Actualizar».")
                .setSmallIcon(Avisos.icono(app)).setOnlyAlertOnce(true).setAutoCancel(true).build());
        instalarClasico(app);
    }

    /** Verificada y esperando que la app quede en segundo plano, o que la PC termine, para instalarse sola. */
    private static volatile boolean esperaSola;
    private static volatile long ocultaDesde;
    private static final long FUERA = 20_000;   // elegir una imagen o dar un permiso también oculta la app un momento

    /** Con la APK verificada: la instala sola, la deja esperando o abre el instalador de un toque. */
    private static boolean entregar(Context context, Progreso progreso, boolean aMano) throws IOException {
        File archivo = new File(new File(context.getCacheDir(), Archivos.CARPETA), APK);
        if (!archivo.isFile()) return false;
        if (Silenciosa.enCurso() || PorPC.enCurso()) return true;
        boolean generando = pcGenerando && Avisos.activo(context, "segundo_plano");
        // La opción de instalar desde la PC reemplaza a la silenciosa solo donde el teléfono no la deja.
        boolean porPC = PorPC.activa(context) && !Silenciosa.disponible(context);
        String camino = Silenciosa.camino(porPC ? 31 : Build.VERSION.SDK_INT, !porPC && Silenciosa.rechazada(context), aMano, Inicio.visible, generando);
        esperaSola = Silenciosa.ESPERA.equals(camino);
        if (esperaSola) {
            registrar(context, "espera");
            avisar(progreso, generando ? "esperando" : "segundo_plano", 100);
            return true;
        }
        if (Silenciosa.SOLA.equals(camino)) {
            avisar(progreso, "silenciosa", 100);
            mirando = progreso;
            if (porPC) {
                PorPC.instalar(context);
                return true;
            }
            try {
                Silenciosa.instalar(context, archivo);
                return true;
            } catch (IOException | RuntimeException error) {
                registrar(context, "silenciosa-error-" + error.getMessage());
            }
        }
        avisar(progreso, pcGenerando ? "esperando" : "instalando", 100);
        return instalarClasico(context);
    }

    /** Quien miraba cuando se mandó la instalación silenciosa: se entera si hay que pasar al instalador de un toque. */
    private static volatile Progreso mirando;

    /** Android pidió confirmar porque hace menos de 30 s de otra instalación: se intenta sola una vez más. */
    static void reintentarSola(Context context) {
        Context app = context.getApplicationContext();
        esperaSola = true;
        new android.os.Handler(android.os.Looper.getMainLooper()).postDelayed(() -> seguirEspera(app), 40_000);
    }

    static void pasarAUnToque(Context context) {
        if (PorPC.activa(context)) PorPC.instalar(context);
        else unToque(context);
    }

    static void unToque(Context context) {
        Progreso quien = mirando;
        mirando = null;
        enviadoEn = System.currentTimeMillis();
        if (quien != null) quien.avisar("instalando", 100);
        instalarClasico(context);
    }

    /** La app dejó de verse: lo que esperaba se instala si sigue sin usarse. */
    static void oculta(Context context) {
        ocultaDesde = System.currentTimeMillis();
        if (!esperaSola) return;
        Context app = context.getApplicationContext();
        new android.os.Handler(android.os.Looper.getMainLooper()).postDelayed(() -> seguirEspera(app), FUERA + 500);
    }

    private static void seguirEspera(Context context) {
        if (!esperaSola || Inicio.visible || System.currentTimeMillis() - ocultaDesde < FUERA) return;
        if (pcGenerando && Avisos.activo(context, "segundo_plano")) return;
        esperaSola = false;
        Context app = context.getApplicationContext();
        new Thread(() -> {
            try {
                if (!entregar(app, null, false)) instalar(app, null, false);   // ya se había borrado: se baja otra vez
            } catch (IOException error) { registrar(app, "error-" + error.getMessage()); }
        }, "instalar-en-espera").start();
    }

    /** Instalador de Android pendiente de abrir: se muestra al volver a la app. */
    static volatile Intent confirmacionPendiente;

    /** Deja en el registro del puente cada paso de la actualización (ruta /api/diag/act_...). */
    static void registrar(Context context, String paso) {
        Context app = context.getApplicationContext();
        new Thread(() -> {
            String t = "act_" + paso + "_v" + codigoActual(app) + "_sdk" + Build.VERSION.SDK_INT + "_vis" + (Inicio.visible ? 1 : 0)
                    + "_perm" + (permiso(app) ? 1 : 0);
            t = t.replaceAll("[^A-Za-z0-9._-]", "-");
            if (t.length() > 400) t = t.substring(0, 400);
            try { new Conexion(app).pedir("/api/diag/" + t, null, null, 1000); } catch (Exception ignorada) { }
        }, "registro-actualizacion").start();
    }

    /** Aviso único por versión: falta el permiso para instalar en segundo plano. */
    private static void avisarPermiso(Context context, String version) {
        PendingIntent abrir = PendingIntent.getActivity(context, 42, ajustesPermiso(context),
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        Avisos.mostrar(context, Avisos.ID_ACTUALIZACION, Avisos.base(context, Avisos.CANAL_ACTUALIZACIONES,
                "Versión " + version + " lista para instalar", "Tocá y activá «Permitir de esta fuente» para que se instale sola.")
                .setSmallIcon(Avisos.icono(context))
                .setContentIntent(abrir).setAutoCancel(true).build());
    }

    /** Después de actualizarse (MY_PACKAGE_REPLACED): confirma la versión instalada. */
    static void avisarActualizada(Context context) {
        if (!Avisos.activo(context, "actualizaciones") || Avisos.pausados(context)) return;
        Avisos.mostrar(context, Avisos.ID_ACTUALIZACION, Avisos.base(context, Avisos.CANAL_ACTUALIZACIONES,
                "Kizuna Image Forge actualizada", "Ya tenés la versión " + versionActual(context) + ".")
                .setSmallIcon(Avisos.icono(context))
                .setContentIntent(Avisos.abrir(context, "crear")).setAutoCancel(true).build());
    }

    static JSONObject consultar(Context context) throws IOException, JSONException {
        JSONObject info = new Conexion(context).pedirJson("/api/info");
        JSONObject apk = info.optJSONObject("apk");
        JSONObject salida = new JSONObject().put("ok", true).put("actual", versionActual(context))
                .put("actual_codigo", codigoActual(context)).put("pc", info.optString("pc"))
                .put("version_pc", info.optString("version_pc"));
        if (apk == null) return salida.put("disponible", false).put("publicada", false);
        long codigo = apk.optLong("codigo");
        return salida.put("publicada", true).put("version", apk.optString("version")).put("codigo", codigo)
                .put("bytes", apk.optLong("bytes")).put("disponible", codigo > codigoActual(context))
                .put("instalando", instalando || enviada(codigo)).put("permiso", permiso(context))
                .put("sin_limites", SegundoPlano.sinLimites(context))
                .put("silenciosa", Silenciosa.disponible(context))
                .put("por_pc", Avisos.activo(context, "por_pc")).put("por_pc_vinculado", PorPC.vinculado(context))
                .put("automatica", Avisos.activo(context, "instalacion_automatica"))
                .put("motivo", Avisos.ajustes(context).getString("actualizacion_motivo", ""));
    }

    /** Al conectar: avisa una vez por versión nueva y, si está habilitado, la instala sola. */
    static void revisar(Context context, boolean forzar) {
        try {
            JSONObject estado = consultar(context);
            if (!estado.optBoolean("disponible")) return;
            long codigo = estado.optLong("codigo");
            android.content.SharedPreferences prefs = Avisos.ajustes(context);
            if (Avisos.activo(context, "instalacion_automatica")) {
                if (permiso(context)) {
                    instalar(context, null, false);
                    return;
                }
                if (prefs.getLong("permiso_avisado", 0) != codigo) {
                    registrar(context, "sin-permiso");
                    prefs.edit().putLong("permiso_avisado", codigo).apply();
                    avisarPermiso(context, estado.optString("version"));
                }
                return;
            }
            if (!forzar && prefs.getLong("actualizacion_avisada", 0) == codigo) return;
            prefs.edit().putLong("actualizacion_avisada", codigo).apply();
            registrar(context, "automatica-apagada");
            if (Avisos.activo(context, "actualizaciones") && !Avisos.pausados(context)) {
                Avisos.mostrar(context, Avisos.ID_ACTUALIZACION, Avisos.base(context, Avisos.CANAL_ACTUALIZACIONES,
                        "Nueva versión " + estado.optString("version"), "La PC publicó una actualización de la app. Tocá para instalarla.")
                        .setSmallIcon(Avisos.icono(context))
                        .setContentIntent(Avisos.abrir(context, "ajustes")).setAutoCancel(true).build());
            }
        } catch (Exception error) { registrar(context, "revision-error-" + error.getClass().getSimpleName()); }
    }

    /** Quien mira el progreso (la app abierta), aunque la instalación la haya empezado el segundo plano. */
    private static volatile Progreso oyente;

    private static final Object LLAVE = new Object();
    /** Lo último que se avisó: quien se engancha tarde (una descarga por Wi‑Fi dura menos de un segundo) lo recibe igual. */
    private static String ultimaFase;
    private static int ultimoAvance;
    private static volatile long falloEn;

    /** La última descarga falló hace un rato: el segundo plano puede volver a intentarla. */
    static boolean reintentar() { return falloEn > 0 && System.currentTimeMillis() - falloEn > 60_000; }

    /** Verificada y entregada al instalador de Android, pero sigue la versión vieja: falta abrirlo o tocar «Actualizar». */
    static boolean faltaElToque(Context context) {
        return !instalando && !Silenciosa.enCurso() && !PorPC.enCurso() && !pcGenerando && codigoEnviado > codigoActual(context)
                && new File(new File(context.getCacheDir(), Archivos.CARPETA), APK).isFile();
    }

    /** aMano: lo pidió el usuario con un botón, así que se instala aunque la app esté a la vista. */
    static void instalar(Context context, Progreso progreso, boolean aMano) {
        synchronized (LLAVE) {
            if (instalando) {
                if (progreso == null) return;
                oyente = progreso;
                if (ultimaFase != null) progreso.avisar(ultimaFase, ultimoAvance);
                return;
            }
            instalando = true;
            oyente = progreso;
            ultimaFase = null;
        }
        Context app = context.getApplicationContext();
        Thread hilo = new Thread(() -> {
            try {
                instalarAhora(app, progreso, aMano);
                falloEn = 0;
            } catch (Exception error) {
                String motivo = error.getMessage() == null ? "No se pudo actualizar." : error.getMessage();
                falloEn = System.currentTimeMillis();
                anotarMotivo(app, motivo);   // sin nadie mirando también: se ve en Ajustes → Actualizaciones
                registrar(app, "error-" + motivo);
                avisar(progreso, "error:" + motivo, 0);
            } finally {
                synchronized (LLAVE) {
                    instalando = false;
                    oyente = null;
                }
            }
        }, "actualizador");
        hilo.start();
    }

    private static void avisar(Progreso progreso, String fase, int avance) {
        synchronized (LLAVE) {
            ultimaFase = fase;
            ultimoAvance = avance;
            Progreso o = oyente != null ? oyente : progreso;
            if (o != null) o.avisar(fase, avance);
        }
    }

    private static void instalarAhora(Context context, Progreso progreso, boolean aMano) throws Exception {
        JSONObject estado = consultar(context);
        if (!estado.optBoolean("publicada")) throw new IOException("La PC no tiene una APK publicada.");
        if (!estado.optBoolean("disponible")) throw new IOException("Ya tenés la última versión.");
        // Sin el permiso, el instalador de Android lo pregunta en medio y, si esa pantalla se cierra,
        // no instala. Se pide antes de descargar.
        if (!permiso(context)) throw new IOException(FALTA_PERMISO);
        if (enviada(estado.optLong("codigo"))) {
            // Ya se descargó: se entrega de nuevo, sin descargar otra vez.
            if (!esperaSola && System.currentTimeMillis() - enviadoEn < 3000) return;   // se acaba de abrir: no se abre dos veces
            if (entregar(context, progreso, aMano)) return;
        }
        // Un corte, o la PC que justo estaba publicando (la huella todavía era de la anterior): se intenta de nuevo.
        for (int intento = 1; ; intento++) {
            try {
                bajarVerificada(context, progreso);
                break;
            } catch (IOException error) {
                if (intento >= 3) throw error;
                registrar(context, "reintento-" + error.getMessage());
                avisar(progreso, "descargando", 0);
                Thread.sleep(1500L * intento);
            }
        }
        // Sesiones que quedaron de otra instalación: se cierran para no trabar la cola de Android.
        PackageInstaller instalador = context.getPackageManager().getPackageInstaller();
        for (PackageInstaller.SessionInfo vieja : instalador.getMySessions()) {
            try { instalador.abandonSession(vieja.getSessionId()); } catch (RuntimeException ignorada) { }
        }
        codigoEnviado = estado.optLong("codigo");
        enviadoEn = System.currentTimeMillis();
        anotarMotivo(context, "");
        if (!entregar(context, progreso, aMano)) throw new IOException("No se pudo abrir el instalador de Android.");
    }

    /** Descarga la APK publicada y comprueba su huella. */
    private static void bajarVerificada(Context context, Progreso progreso) throws Exception {
        Conexion conexion = new Conexion(context);
        JSONObject info = conexion.pedirJson("/api/info").optJSONObject("apk");
        String esperado = info == null ? "" : info.optString("sha256").toLowerCase(Locale.ROOT);
        long tamano = info == null ? 0 : info.optLong("bytes");
        if (!esperado.matches("[0-9a-f]{64}") || tamano <= 0 || tamano > LIMITE) {
            throw new IOException("La PC publicó datos de APK inválidos.");
        }
        // Queda en la carpeta del proveedor, desde donde la abre el instalador de Android.
        // Inicio.limpiarDisco la borra a los 30 min.
        File carpeta = new File(context.getCacheDir(), Archivos.CARPETA);
        carpeta.mkdirs();
        File archivo = new File(carpeta, APK);
        String obtenido;
        try {
            obtenido = descargar(conexion, archivo, tamano, progreso);
        } catch (IOException corte) {
            // Se cortó (cambio de Wi‑Fi a datos, PC que cambió de IP): elige la ruta que responda y reintenta una vez.
            String ruta = conexion.elegirRuta();
            if (ruta == null || !ruta.startsWith("http")) throw corte;
            avisar(progreso, "descargando", 0);
            obtenido = descargar(new Conexion(context), archivo, tamano, progreso);
        }
        if (!obtenido.equals(esperado)) {
            archivo.delete();
            throw new IOException("La APK descargada no coincide con la publicada. No se instaló.");
        }
    }

    private static String descargar(Conexion conexion, File archivo, long tamano, Progreso progreso)
            throws IOException, NoSuchAlgorithmException {
        HttpURLConnection http = (HttpURLConnection) new URL(conexion.base() + "/apk").openConnection();
        http.setInstanceFollowRedirects(false);
        http.setConnectTimeout(5000);
        http.setReadTimeout(30000);
        http.setRequestProperty("X-Studio-Key", conexion.codigo());
        MessageDigest huella = MessageDigest.getInstance("SHA-256");
        try {
            if (http.getResponseCode() != 200) throw new IOException("La PC respondió HTTP " + http.getResponseCode() + ".");
            long recibidos = 0;
            int ultimo = -1;
            try (InputStream entrada = http.getInputStream(); OutputStream salida = new FileOutputStream(archivo)) {
                byte[] bloque = new byte[65536];
                int leidos;
                while ((leidos = entrada.read(bloque)) != -1) {
                    recibidos += leidos;
                    if (recibidos > tamano) throw new IOException("La APK es más grande que lo publicado.");
                    salida.write(bloque, 0, leidos);
                    huella.update(bloque, 0, leidos);
                    int avance = (int) (recibidos * 100 / tamano);
                    if (avance != ultimo) {
                        ultimo = avance;
                        avisar(progreso, "descargando", avance);
                    }
                }
            }
        } finally {
            http.disconnect();
        }
        StringBuilder texto = new StringBuilder();
        for (byte b : huella.digest()) texto.append(String.format(Locale.ROOT, "%02x", b));
        return texto.toString();
    }
}
