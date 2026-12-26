package org.json;

/** Lo justo para correr Reparador.java en la PC. */
public class JSONArray {
    public JSONArray(String texto) throws JSONException {
        if (!texto.startsWith("[") || !texto.endsWith("]")) throw new JSONException("roto");
    }
    public int length() { return 0; }
    public String optString(int i) { return ""; }
}
