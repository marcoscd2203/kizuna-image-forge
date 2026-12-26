package studio.nuevo;

/** Cuándo la app se actualiza sola, cuándo espera y cuándo abre el instalador de un toque. */
public final class PruebaSilenciosa {
    private static void es(String esperado, int sdk, boolean rechazada, boolean aMano, boolean visible, boolean generando) {
        String dio = Silenciosa.camino(sdk, rechazada, aMano, visible, generando);
        if (!esperado.equals(dio)) throw new AssertionError(esperado + " y dio " + dio);
    }

    public static void main(String[] args) {
        es("sola", 36, false, false, false, false);      // en segundo plano
        es("espera", 36, false, false, true, false);     // la están usando
        es("sola", 36, false, true, true, false);        // la pidió con el botón
        es("espera", 36, false, true, true, true);       // la PC genera
        es("clasico", 36, true, false, false, false);    // el teléfono ya la rechazó
        es("clasico", 30, false, true, true, false);     // Android 11
        System.out.println("BIEN");
    }
}
