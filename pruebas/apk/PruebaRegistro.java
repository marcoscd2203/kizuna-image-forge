package studio.nuevo;

import java.io.File;
import java.lang.reflect.Field;
import java.util.concurrent.ScheduledThreadPoolExecutor;

/** Corre en la PC el registro de la APK: sin conexión guarda, al volver manda una sola vez. La lanza test_registro.py. */
public final class PruebaRegistro {
    static void poner(String campo, Object valor) throws Exception {
        Field f = Registro.class.getDeclaredField(campo);
        f.setAccessible(true);
        f.set(null, valor);
    }

    public static void main(String[] a) throws Exception {
        Conexion c = new Conexion(PruebaRed.prefs());
        PruebaRed.datos.put("codigo", a[1]);
        PruebaRed.datos.put("base", "http://127.0.0.1:1");   // nadie atiende
        File archivo = new File(a[2]);
        poner("archivo", archivo);
        poner("conexion", c);
        poner("equipo", "Prueba");
        poner("hilo", new ScheduledThreadPoolExecutor(1));
        Registro.anotar("pantalla", "crear");
        try { c.pedir("/api/personajes?buscar=secreto", null, null, 1000); } catch (java.io.IOException esperada) { }
        Registro.cierre(Thread.currentThread(), new IllegalStateException("prueba"));
        Thread.sleep(4500);
        if (archivo.length() == 0) throw new AssertionError("sin conexión perdió el registro");
        PruebaRed.datos.put("base", "http://127.0.0.1:" + a[0]);
        Registro.conRed();
        for (int i = 0; i < 100 && archivo.length() > 0; i++) Thread.sleep(100);
        if (archivo.length() > 0) throw new AssertionError("no lo mandó al volver");
        System.out.println("BIEN");
        System.exit(0);
    }
}
