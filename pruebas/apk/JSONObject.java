package org.json;

/** Lo justo de org.json para correr Registro.java en la PC (el de android.jar es solo la firma). */
public class JSONObject {
    private final StringBuilder b = new StringBuilder();
    public JSONObject() { }
    public JSONObject(String texto) throws JSONException {
        if (!texto.startsWith("{") || !texto.endsWith("}")) throw new JSONException("roto");
    }
    public JSONArray optJSONArray(String clave) { return null; }
    public JSONObject put(String clave, Object valor) throws JSONException {
        b.append(b.length() == 0 ? "" : ",").append('"').append(clave).append("\":\"")
                .append(String.valueOf(valor).replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n")).append('"');
        return this;
    }
    public String optString(String clave) { return ""; }
    public String optString(String clave, String otro) { return otro; }
    @Override public String toString() { return "{" + b + "}"; }
}
