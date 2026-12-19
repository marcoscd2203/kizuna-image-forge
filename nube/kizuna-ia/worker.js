/**
 * kizuna-ia: Gemini para todas las versiones de Kizuna Image Forge.
 *
 * La clave de Google vive solo acá, como secreto de Cloudflare: el repositorio y los instaladores son públicos y una
 * clave adentro del programa la saca cualquiera. El programa manda su pedido y el Worker lo pasa a Gemini.
 *
 * Como la dirección también es pública, solo acepta los tres pedidos del entrenador (buscar al personaje, etiquetar
 * el diseño, comparar la muestra) y tiene topes por conexión y por día. No guarda nombres, imágenes ni respuestas:
 * en KV quedan solo contadores, con la IP pasada por un hash que cambia cada día.
 *
 * Configuración (panel del Worker, Settings):
 *   GEMINI_API_KEY  secreto, obligatorio
 *   LIMITES         espacio KV, obligatorio: sin contadores no atiende
 *   POR_DIA         opcional, pedidos por día entre todos (400)
 *   POR_PERSONA     opcional, pedidos por día y conexión (40)
 *   MODELO          opcional (gemini-2.5-flash)
 *   APAGADO         opcional, "1" lo apaga sin borrarlo
 */
const GOOGLE = "https://generativelanguage.googleapis.com/v1beta/models/";
const MODELO = "gemini-2.5-flash";
const MAX_BYTES = 8_000_000;       // 8 imágenes de 1024 px en JPEG entran de sobra
const MAX_TEXTO = 12_000;
const MAX_IMAGENES = 9;
const MAX_RESPUESTA = 8192;        // tokens
// Cómo empieza cada pedido del programa (puente/gemini.py y puente/gemini_vision.py). Si cambian allá, cambian acá.
const PEDIDOS = [
  "Busca en internet cómo se llama este personaje",
  "Estas imágenes son del diseño oficial de «",
  "Las primeras ",
];

const json = (datos, estado = 200) => new Response(JSON.stringify(datos), {
  status: estado,
  headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" },
});
const error = (estado, message) => json({ error: { code: estado, message } }, estado);

/** El pedido rearmado con lo permitido y nada más, o null si no es uno del entrenador. */
export function limpiar(cuerpo) {
  const partes = cuerpo?.contents?.[0]?.parts;
  if (!Array.isArray(partes) || cuerpo.contents.length !== 1 || partes.length > MAX_IMAGENES * 2 + 1) return null;
  const salida = [];
  let texto = 0, imagenes = 0;
  for (const p of partes) {
    if (typeof p?.text === "string") {
      texto += p.text.length;
      salida.push({ text: p.text });
    } else if (p?.inline_data?.mime_type === "image/jpeg" && typeof p.inline_data.data === "string"
        && /^[A-Za-z0-9+/=]+$/.test(p.inline_data.data)) {
      imagenes += 1;
      salida.push({ inline_data: { mime_type: "image/jpeg", data: p.inline_data.data } });
    } else return null;
  }
  const pedido = salida.at(-1)?.text ?? "";
  const cual = PEDIDOS.findIndex((inicio) => pedido.startsWith(inicio));
  if (cual < 0 || texto > MAX_TEXTO || imagenes > MAX_IMAGENES || (cual === 0) !== (imagenes === 0)) return null;
  const limpio = {
    contents: [{ role: "user", parts: salida }],
    generationConfig: { temperature: cual === 0 ? 0.2 : 0.1, maxOutputTokens: MAX_RESPUESTA },
  };
  if (cual === 0) limpio.tools = [{ google_search: {} }];
  else limpio.generationConfig.responseMimeType = "application/json";
  return limpio;
}

async function persona(request, dia) {
  const ip = request.headers.get("CF-Connecting-IP") || "sin-ip";
  const huella = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(`${dia} ${ip}`));
  return [...new Uint8Array(huella)].slice(0, 10).map((b) => b.toString(16).padStart(2, "0")).join("");
}

const tope = (valor, deFabrica) => (Number.parseInt(valor, 10) > 0 ? Number.parseInt(valor, 10) : deFabrica);

export default {
  async fetch(request, env) {
    const ruta = new URL(request.url).pathname;
    const listo = Boolean(env.GEMINI_API_KEY && env.LIMITES && env.APAGADO !== "1");
    if (request.method === "GET" && ruta === "/estado") return json({ servicio: "kizuna-ia", listo });
    if (request.method !== "POST" || ruta !== "/v1/generar") return error(404, "No existe.");
    if (!listo) return error(503, "El servicio de Kizuna está apagado o sin configurar.");
    if (!(request.headers.get("User-Agent") || "").startsWith("KizunaImageForge/")) return error(403, "Solo para Kizuna Image Forge.");
    if (Number(request.headers.get("Content-Length") || 0) > MAX_BYTES) return error(413, "El pedido es demasiado grande.");

    let cuerpo;
    try {
      const datos = await request.arrayBuffer();
      if (datos.byteLength > MAX_BYTES) return error(413, "El pedido es demasiado grande.");
      cuerpo = limpiar(JSON.parse(new TextDecoder().decode(datos)));
    } catch { cuerpo = null; }
    if (!cuerpo) return error(400, "El pedido no es de los que atiende este servicio.");

    const dia = new Date().toISOString().slice(0, 10);
    const total = `total:${dia}`, propia = `p:${await persona(request, dia)}`;
    const [usados, mios] = (await Promise.all([env.LIMITES.get(total), env.LIMITES.get(propia)])).map((n) => Number(n) || 0);
    if (mios >= tope(env.POR_PERSONA, 40)) return error(429, "Llegaste al tope de hoy.");
    if (usados >= tope(env.POR_DIA, 400)) return error(429, "El servicio llegó al tope de hoy.");
    const vence = { expirationTtl: 2 * 86400 };
    // se cuenta antes de llamar a Google: un pedido que falla también gasta
    await Promise.all([env.LIMITES.put(total, String(usados + 1), vence), env.LIMITES.put(propia, String(mios + 1), vence)]);

    let respuesta;
    try {
      respuesta = await fetch(`${GOOGLE}${env.MODELO || MODELO}:generateContent`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "x-goog-api-key": env.GEMINI_API_KEY },
        body: JSON.stringify(cuerpo),
      });
    } catch { return error(502, "Google no responde."); }
    if (respuesta.status === 429) return error(429, "Se acabó el cupo de Google por hoy.");
    if (!respuesta.ok) return error(502, `Google respondió ${respuesta.status}.`);   // sin el detalle: puede nombrar la cuenta
    return new Response(respuesta.body, { status: 200, headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" } });
  },
};
