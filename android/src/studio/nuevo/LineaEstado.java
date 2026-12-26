package studio.nuevo;

/** Texto del estado al lado del ícono: el estado se lee siempre entero; el nombre de la PC va delante solo si entra. */
final class LineaEstado {
    interface Medida { float ancho(String texto); }

    private LineaEstado() { }

    /** «disponible» es el ancho del renglón en píxeles; 0 si todavía no se dibujó (va el estado solo). */
    static String armar(String pc, String estado, float disponible, Medida medida) {
        if (pc == null || pc.isEmpty()) return estado;
        String completo = pc + " · " + estado;
        return disponible > 0 && medida.ancho(completo) <= disponible ? completo : estado;
    }
}
