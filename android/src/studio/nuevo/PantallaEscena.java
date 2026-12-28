package studio.nuevo;

import android.content.Context;
import android.graphics.Color;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.text.Normalizer;
import java.util.ArrayList;
import java.util.Iterator;
import java.util.Locale;

/** Pestaña Escena: una fila por categoría, selector con búsqueda y combinaciones guardadas. */
final class PantallaEscena {
    private final EstudioNativo e;
    private final Context c;
    private final ScrollView pagina;
    private final LinearLayout opciones, guardadas;

    PantallaEscena(EstudioNativo estudio) {
        e = estudio;
        c = estudio.getContext();
        LinearLayout col = Estilo.columna(c);
        col.addView(e.tituloPagina("Escena", null));
        LinearLayout t1 = Estilo.tarjeta(c);
        Capas.Flujo botones = new Capas.Flujo(c, dp(8));
        TextView aleatorio = Estilo.botonChico(c, "🎲 Todo aleatorio"), sortear = Estilo.secundarioChico(c, "Sortear una vez"),
                limpiar = Estilo.secundarioChico(c, "Limpiar"), guardar = Estilo.secundarioChico(c, "Guardar combinación");
        aleatorio.setOnClickListener(v -> {
            e.crear.escena = new JSONObject();
            for (JSONObject g : e.escenaDef) EstudioNativo.poner(e.crear.escena, g.optString("id"), e.aleatorio);
            e.crear.escenaCambiada();
            e.tostada("Cada imagen sortea vestimenta, pose, fondo y el resto de la escena.");
        });
        sortear.setOnClickListener(v -> {
            JSONObject anterior = e.crear.escena;
            String estado = anterior.toString();
            sortear.setEnabled(false);
            e.api.get("/api/escena/sortear", (r, b, error) -> {
                sortear.setEnabled(true);
                // Una respuesta tardía no debe reemplazar una edición, una limpieza ni una escena guardada.
                if (anterior != e.crear.escena || !estado.equals(anterior.toString())) return;
                if (error != null) { e.error(error); return; }
                JSONObject opciones = r == null ? null : r.optJSONObject("opciones");
                if (opciones == null || opciones.length() == 0) {
                    e.tostada("No hay opciones disponibles para sortear.");
                    return;
                }
                e.crear.escena = opciones;
                e.crear.escenaCambiada();
            });
        });
        limpiar.setOnClickListener(v -> { e.crear.escena = new JSONObject(); e.crear.escenaCambiada(); });
        guardar.setOnClickListener(v -> guardarCombinacion());
        for (TextView b : new TextView[]{aleatorio, sortear, limpiar, guardar}) botones.addView(b);
        t1.addView(botones);
        opciones = Estilo.columna(c);
        t1.addView(opciones, Estilo.arriba(c, 12));
        col.addView(t1, new LinearLayout.LayoutParams(-1, -2));
        LinearLayout t2 = Estilo.tarjeta(c);
        t2.addView(Estilo.h3(c, "Combinaciones guardadas"));
        guardadas = Estilo.columna(c);
        t2.addView(guardadas, Estilo.arriba(c, 6));
        col.addView(t2, Estilo.arriba(c, 12));
        pagina = e.pagina(col, true);
        pintarGuardadas();
    }

    View vista() { return pagina; }

    private int dp(float v) { return Estilo.dp(c, v); }

    static String normalizar(String t) {
        return Normalizer.normalize(t, Normalizer.Form.NFD).replaceAll("\\p{M}", "").toLowerCase(Locale.ROOT);
    }

    private static ArrayList<String> valores(JSONObject g, String clave) {
        ArrayList<String> l = new ArrayList<>();
        JSONArray a = g.optJSONArray(clave);
        if (a != null) for (int i = 0; i < a.length(); i++) l.add(a.optString(i));
        return l;
    }

    void pintar() {
        opciones.removeAllViews();
        JSONObject escena = e.crear.escena;
        for (JSONObject g : e.escenaDef) {
            String id = g.optString("id");
            String actual = escena.optString(id, "");
            boolean azar = actual.equals(e.aleatorio);
            LinearLayout grupo = Estilo.columna(c);
            LinearLayout fila = Estilo.fila(c);
            fila.setPadding(dp(12), dp(8), dp(10), dp(8));
            fila.setMinimumHeight(dp(58));
            fila.setClickable(true);
            fila.setBackground(Estilo.tocable(!actual.isEmpty()
                    ? elegida(dp(14)) : Estilo.borde(Estilo.TARJETA, Estilo.BORDE, dp(1), dp(14)), dp(14)));
            Estilo.presionable(fila, .985f);
            TextView icono = Estilo.texto(c, g.optString("icono", "•"), 19, Estilo.TEXTO, Estilo.NORMAL);
            icono.setGravity(Gravity.CENTER);
            icono.setBackground(azar ? Estilo.grad(c, dp(12)) : Estilo.borde(Estilo.SUPERFICIE2, Estilo.BORDE, dp(1), dp(12)));
            fila.addView(icono, new LinearLayout.LayoutParams(dp(38), dp(38)));
            LinearLayout textos = Estilo.columna(c);
            textos.addView(Estilo.texto(c, g.optString("nombre"), 15, Estilo.TEXTO, Estilo.SEMI));
            TextView sub = Estilo.texto(c, azar ? "🎲 Aleatorio en cada imagen" : actual.isEmpty() ? "Sin selección" : actual,
                    12.5f, actual.isEmpty() ? Estilo.SUAVE : Estilo.VIOLETA_CLARO, Estilo.NORMAL);
            sub.setSingleLine(false);
            textos.addView(sub, Estilo.arriba(c, 3));
            fila.addView(textos, Estilo.peso(c, 12));
            if (!actual.isEmpty()) {
                TextView quitar = Estilo.texto(c, "✕", 12, Estilo.SUAVE, Estilo.NORMAL);
                quitar.setGravity(Gravity.CENTER);
                quitar.setClickable(true);
                quitar.setContentDescription("Quitar " + g.optString("nombre"));
                quitar.setBackground(Estilo.tocable(Estilo.redondo(Estilo.SUPERFICIE2, dp(15)), dp(15)));
                quitar.setOnClickListener(v -> fijar(g, ""));
                fila.addView(quitar, Estilo.margen(c, dp(30), dp(30), 0, 8));
            } else fila.addView(Estilo.texto(c, "›", 22, Estilo.SUAVE, Estilo.NORMAL), Estilo.margen(c, -2, -2, 0, 8));
            fila.setOnClickListener(v -> elegir(g));
            grupo.addView(fila, new LinearLayout.LayoutParams(-1, -2));
            if ("ropa".equals(id) && "Vestimenta personalizada".equals(actual)) {
                EditText p = Estilo.campo(c, "Indumentaria en inglés, separada por comas", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
                p.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(600)});
                p.setText(escena.optString("ropa_personalizada"));
                p.addTextChangedListener(new PantallaCrear.Cambio(() -> {
                    EstudioNativo.poner(e.crear.escena, "ropa_personalizada", p.getText().toString().trim());
                    e.crear.guardarSesion();
                }));
                grupo.addView(p, Estilo.arriba(c, 6));
            }
            LinearLayout.LayoutParams pg = new LinearLayout.LayoutParams(-1, -2);
            pg.bottomMargin = dp(8);
            opciones.addView(grupo, pg);
        }
    }

    /** Fondo de .escena-fila.elegida: degradado tenue sobre la tarjeta con borde violeta. */
    private android.graphics.drawable.Drawable elegida(float radio) {
        return new android.graphics.drawable.LayerDrawable(new android.graphics.drawable.Drawable[]{
                new Estilo.Degradado(120, radio, mezcla(Estilo.TARJETA, Estilo.VIOLETA, .12f), mezcla(Estilo.TARJETA, Estilo.ROSA, .05f)),
                Estilo.borde(Color.TRANSPARENT, Estilo.alfa(Estilo.VIOLETA, .45f), dp(1), radio)});
    }

    static int mezcla(int a, int b, float f) {
        return Color.rgb(Math.round(Color.red(a) + (Color.red(b) - Color.red(a)) * f), Math.round(Color.green(a) + (Color.green(b) - Color.green(a)) * f),
                Math.round(Color.blue(a) + (Color.blue(b) - Color.blue(a)) * f));
    }

    private void fijar(JSONObject g, String valor) {
        String id = g.optString("id");
        if (valor.isEmpty()) e.crear.escena.remove(id); else EstudioNativo.poner(e.crear.escena, id, valor);
        if ("ropa".equals(id) && !"Vestimenta personalizada".equals(valor)) e.crear.escena.remove("ropa_personalizada");
        e.crear.escenaCambiada();
    }

    private void elegir(JSONObject g) {
        String actual = e.crear.escena.optString(g.optString("id"), "");
        ArrayList<String> vals = valores(g, "valores");
        LinearLayout cab = Estilo.fila(c);
        cab.addView(Estilo.h3(c, g.optString("icono", "•") + "  " + g.optString("nombre")), Estilo.peso(c, 0));
        TextView cont = Estilo.unaLinea(Estilo.texto(c, !actual.isEmpty() && !actual.equals(e.aleatorio) ? actual : "", 12, Estilo.SUAVE, Estilo.NORMAL));
        cont.setMaxWidth(dp(160));
        cab.addView(cont, Estilo.margen(c, -2, -2, 0, 10));
        EditText buscar = Estilo.buscador(c, "Buscar en " + vals.size() + " opciones…");
        Capas.Flujo fijas = new Capas.Flujo(c, dp(8));
        TextView sin = chip("", "Sin selección", actual, g);
        if (!actual.isEmpty()) sin.setTextColor(Estilo.SUAVE);
        fijas.addView(sin);
        TextView azar = chip(e.aleatorio, "🎲 Aleatorio", actual, g);
        if (!actual.equals(e.aleatorio)) azar.setBackground(Estilo.tocable(Estilo.borde(Estilo.SUPERFICIE2, Estilo.alfa(Estilo.VIOLETA, .5f), dp(1), dp(999)), dp(999)));
        fijas.addView(azar);
        fijas.setPadding(0, 0, 0, dp(10));
        fijas.setBackground(new Estilo.Linea(Estilo.BORDE, dp(1)));
        TextView agregar = Estilo.chip(c, "➕ Agregar opción", false);
        agregar.setOnClickListener(v -> editarOpcion(g, ""));
        fijas.addView(agregar);
        Capas.Flujo lista = new Capas.Flujo(c, dp(8));
        ArrayList<TextView> chips = new ArrayList<>();
        ArrayList<String> claves = new ArrayList<>();
        ArrayList<String> propias = valores(g, "propias"), bloqueadas = valores(g, "fijas");
        for (String v : vals) {
            TextView ch = chip(v, propias.contains(v) ? v + "  ✎" : v, actual, g);
            ch.setOnLongClickListener(x -> {
                if (bloqueadas.contains(v)) { e.tostada("Esa opción la arma el programa con la ficha: no se edita."); return true; }
                e.capas.menu(v, new String[]{"Editar", "Eliminar"}, new boolean[]{false, true}, n -> {
                    if (n == 0) editarOpcion(g, v); else eliminarOpcion(g, v);
                });
                return true;
            });
            chips.add(ch);
            claves.add(normalizar(v));
            lista.addView(ch);
        }
        TextView vacio = Estilo.nota(c, "Nada coincide.");
        vacio.setVisibility(View.GONE);
        buscar.addTextChangedListener(new PantallaCrear.Cambio(() -> {
            String q = normalizar(buscar.getText().toString().trim());
            int hay = 0;
            for (int i = 0; i < chips.size(); i++) {
                boolean ver = q.isEmpty() || claves.get(i).contains(q);
                chips.get(i).setVisibility(ver ? View.VISIBLE : View.GONE);
                if (ver) hay++;
            }
            vacio.setVisibility(hay > 0 ? View.GONE : View.VISIBLE);
        }));
        TextView ayuda = Estilo.nota(c, "Mantené apretada una opción para editarla o eliminarla.");
        TextView restaurar = null;
        if (g.optInt("cambiadas") > 0) {
            restaurar = Estilo.secundarioChico(c, "Restaurar las opciones originales");
            restaurar.setOnClickListener(v -> e.capas.confirmar("Restaurar " + g.optString("nombre"),
                    "Vuelven las opciones eliminadas y las editadas quedan como venían. Las que agregaste se quedan.",
                    "Restaurar", false, () -> enviar("/api/escena/restaurar", EstudioNativo.obj("categoria", g.optString("id")),
                            g, null, "Opciones originales restauradas.")));
        }
        e.capas.hoja(cab, e.capas.espacio(10), buscar, e.capas.espacio(10), fijas, e.capas.espacio(10), lista, vacio,
                e.capas.espacio(12), ayuda, restaurar == null ? null : e.capas.espacio(8), restaurar);
        int i = vals.indexOf(actual);
        if (i >= 0) {
            TextView activa = chips.get(i);
            activa.post(() -> {
                View hoja = (View) activa.getParent();
                while (hoja != null && !(hoja instanceof ScrollView)) hoja = hoja.getParent() instanceof View ? (View) hoja.getParent() : null;
                if (hoja != null) {
                    int[] a = new int[2], h = new int[2];
                    activa.getLocationInWindow(a);
                    hoja.getLocationInWindow(h);
                    ((ScrollView) hoja).scrollBy(0, a[1] - h[1] - hoja.getHeight() / 2);
                }
            });
        }
    }

    /** Hoja para agregar (anterior vacío) o editar una opción: nombre visible y prompt en inglés. */
    private void editarOpcion(JSONObject g, String anterior) {
        ArrayList<String> vals = valores(g, "valores"), textos = valores(g, "etiquetas");
        int i = vals.indexOf(anterior);
        TextView t = Estilo.texto(c, (anterior.isEmpty() ? "Agregar a " : "Editar en ") + g.optString("nombre"), 18, Estilo.TEXTO, Estilo.NEGRITA);
        EditText nombre = Estilo.campo(c, "Nombre que se ve en la lista", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        nombre.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(80)});
        nombre.setText(anterior);
        EditText prompt = Estilo.campo(c, "Prompt en inglés, separado por comas",
                InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        prompt.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(600)});
        prompt.setSingleLine(false);
        prompt.setMinLines(3);
        prompt.setGravity(Gravity.TOP | Gravity.START);
        prompt.setText(i >= 0 && i < textos.size() ? textos.get(i) : "");
        TextView nota = Estilo.nota(c, "Se guarda en la PC, en tu carpeta de datos: las actualizaciones no lo pisan.");
        LinearLayout botones = Estilo.fila(c);
        TextView ok = Estilo.boton(c, "Guardar"), no = Estilo.secundario(c, "Cancelar");
        botones.addView(ok, new LinearLayout.LayoutParams(-2, -2));
        botones.addView(no, Estilo.margen(c, -2, -2, 0, 8));
        no.setOnClickListener(v -> e.capas.cerrarHoja());
        ok.setOnClickListener(v -> {
            String n = nombre.getText().toString().trim(), p = prompt.getText().toString().trim();
            if (n.isEmpty() || p.isEmpty()) { e.tostada("Completá el nombre y el prompt."); return; }
            enviar("/api/escena/opcion", EstudioNativo.obj("categoria", g.optString("id"), "nombre", n, "texto", p, "anterior", anterior),
                    g, anterior.isEmpty() ? null : anterior, anterior.isEmpty() ? "Opción agregada." : "Opción guardada.");
        });
        e.capas.hoja(t, e.capas.espacio(10), nombre, e.capas.espacio(8), prompt, e.capas.espacio(6), nota, e.capas.espacio(12), botones);
    }

    private void eliminarOpcion(JSONObject g, String nombre) {
        e.capas.confirmar("Eliminar «" + nombre + "»", "Si es del catálogo, la recuperás con «Restaurar las opciones originales».",
                "Eliminar", true, () -> enviar("/api/escena/opcion/borrar", EstudioNativo.obj("categoria", g.optString("id"), "nombre", nombre),
                        g, nombre, "Opción eliminada."));
    }

    /** Manda el cambio a la PC, recarga las categorías y vuelve a abrir la lista. {@code anterior}: opción que cambió de
     * nombre o desapareció (si estaba elegida, la elección sigue al nombre nuevo o queda libre). */
    private void enviar(String ruta, JSONObject datos, JSONObject g, String anterior, String aviso) {
        String id = g.optString("id");
        e.api.post(ruta, datos, (r, b, x) -> {
            if (x != null) { e.error(x); return; }
            e.cargarEscena(() -> {
                e.capas.cerrarHojas();
                JSONObject nuevo = null;
                for (JSONObject d : e.escenaDef) if (id.equals(d.optString("id"))) nuevo = d;
                String elegida = e.crear.escena.optString(id, "");
                if (nuevo != null && !elegida.isEmpty() && !elegida.equals(e.aleatorio)) {
                    if (anterior != null && anterior.equals(elegida)) fijar(nuevo, r == null ? "" : r.optString("nombre", ""));
                    else if (!valores(nuevo, "valores").contains(elegida)) fijar(nuevo, "");
                    else e.crear.escenaCambiada();
                } else e.crear.escenaCambiada();
                e.tostada(aviso);
                if (nuevo != null) elegir(nuevo);
            });
        });
    }

    private TextView chip(String valor, String texto, String actual, JSONObject g) {
        TextView ch = Estilo.chip(c, texto, valor.equals(actual));
        ch.setSingleLine(false);
        ch.setMaxLines(3);
        ch.setOnClickListener(v -> { fijar(g, valor); e.capas.cerrarHojas(); });
        return ch;
    }

    private void guardarCombinacion() {
        JSONObject escena = e.crear.escena;
        if (escena.length() == 0) { e.tostada("Elegí al menos una opción."); return; }
        ArrayList<String> valores = new ArrayList<>();
        for (Iterator<String> k = escena.keys(); k.hasNext(); ) valores.add(escena.optString(k.next()));
        e.capas.pedirTexto("Nombre de la combinación", PantallaCrear.join(" · ", valores), "Guardar", null, nombre -> {
            e.api.post("/api/movil/escena", EstudioNativo.obj("nombre", nombre, "opciones", EstudioNativo.copia(escena)), (r, b, x) -> {
                if (x != null) { e.error(x); return; }
                e.cargarMovil(() -> e.tostada("Combinación guardada."));
            });
        });
    }

    void pintarGuardadas() {
        guardadas.removeAllViews();
        for (JSONObject s : e.escenas) {
            JSONObject o = s.optJSONObject("opciones") == null ? new JSONObject() : s.optJSONObject("opciones");
            ArrayList<String> v = new ArrayList<>();
            for (Iterator<String> k = o.keys(); k.hasNext(); ) v.add(o.optString(k.next()));
            guardadas.addView(e.crear.item(s.optString("nombre"), PantallaCrear.join(" · ", v), null, "Usar", () -> {
                e.crear.escena = EstudioNativo.copia(o);
                e.crear.escenaCambiada();
                e.tostada("Escena aplicada.");
            }, () -> e.api.post("/api/movil/escena/borrar", EstudioNativo.obj("id", s.opt("id")), (r, b, x) -> {
                if (x != null) e.error(x);
                e.cargarMovil(null);
            })));
        }
        if (e.escenas.isEmpty()) guardadas.addView(Estilo.nota(c, "Sin combinaciones guardadas."), Estilo.arriba(c, 4));
    }
}
