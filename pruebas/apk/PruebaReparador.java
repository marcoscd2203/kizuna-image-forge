package studio.nuevo;

/** Corre en la PC lo que la app repara sola. La lanza test_reparar_apk.py. */
public final class PruebaReparador {
    static void igual(Object a, Object b, String que) { if (!a.equals(b)) throw new AssertionError(que + ": " + a + " y no " + b); }

    public static void main(String[] x) {
        long ahora = 1_000_000_000L;
        String horas = Reparador.sumar("", ahora - 700_000);
        igual(Reparador.enCadena(horas, ahora), false, "un cierre viejo");
        horas = Reparador.sumar(horas, ahora - 5000);
        igual(Reparador.enCadena(horas, ahora), false, "uno viejo y uno nuevo");
        horas = Reparador.sumar(horas, ahora);
        igual(Reparador.enCadena(horas, ahora), true, "dos seguidos");
        for (int i = 0; i < 9; i++) horas = Reparador.sumar(horas, ahora + i);
        igual(horas.split(",").length, 5, "guarda los \u00faltimos cinco");
        igual(Reparador.enCadena("no,es,hora", ahora), false, "basura");

        PruebaRed.datos.put("fichas", "[{\"nombre\": \"Ma");
        PruebaRed.datos.put("sesion", "{}");
        PruebaRed.datos.put("codigo", "nose-toca");
        igual(Reparador.guardado(PruebaRed.prefs()), 1, "solo lo da\u00f1ado");
        igual(PruebaRed.datos.get("fichas_apartado"), "[{\"nombre\": \"Ma", "queda apartado");
        igual(PruebaRed.datos.get("codigo"), "nose-toca", "la vinculaci\u00f3n");

        PruebaRed.datos.put("veces", "");
        Reparador.salida(PruebaRed.prefs(), 3, 400, ahora);
        igual(PruebaRed.datos.containsKey("memoria_justa"), false, "sin memoria en segundo plano");
        Reparador.salida(PruebaRed.prefs(), 3, 100, ahora);
        igual(PruebaRed.datos.get("memoria_justa"), "si", "sin memoria a la vista");
        Reparador.salida(PruebaRed.prefs(), 6, 100, ahora);
        igual(PruebaRed.datos.get("veces"), "" + ahora, "trabada");

        igual(Reparador.deLaPc(new Conexion.RespuestaError(500)), true, "500");
        igual(Reparador.deLaPc(new Conexion.RespuestaError(409)), false, "409");
        igual(Reparador.deLaPc(new Conexion.RespuestaError(401)), false, "401");
        igual(Reparador.deLaPc(new org.json.JSONException("x")), true, "respuesta cortada");
        System.out.println("BIEN");
        System.exit(0);
    }
}
