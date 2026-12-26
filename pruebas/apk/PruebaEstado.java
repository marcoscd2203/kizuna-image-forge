package studio.nuevo;

/** El estado al lado del ícono no se corta nunca. La lanza test_apk_red.py. */
public final class PruebaEstado {
    public static void main(String[] args) {
        LineaEstado.Medida m = t -> t.length() * 10f;
        String[] estados = {"PC lista", "Programa de PC cerrado", "Programa abierto · motor apagado", "Sin conexión con la PC",
                "El motor falló al iniciar", "Entrenando 45 % · 405/900 · Alisa Mikhailovna Kujou"};
        for (String e : estados) for (int ancho = 0; ancho <= 700; ancho += 10) {
            String t = LineaEstado.armar("MARCOSPC", e, ancho, m);
            if (!t.endsWith(e) || t.contains("…")) throw new AssertionError(t);
            if (!t.equals(e) && m.ancho(t) > ancho) throw new AssertionError("no entra: " + t + " en " + ancho);
        }
        if (!LineaEstado.armar("MARCOSPC", "PC lista", 190, m).equals("MARCOSPC · PC lista")) throw new AssertionError("si entra, va el nombre");
        if (!LineaEstado.armar("", "PC lista", 500, m).equals("PC lista")) throw new AssertionError("sin nombre");
        System.out.println("BIEN");
    }
}
