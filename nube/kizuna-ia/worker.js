/**
 * kizuna-ia: Gemini para todas las versiones de Kizuna Image Forge.
 *
 * La clave de Google vive solo acá, como secreto de Cloudflare: el repositorio y los instaladores son públicos y una
 * clave adentro del programa la saca cualquiera. El programa manda su pedido y el Worker lo pasa a Gemini.
 *
 * Como la dirección también es pública, solo acepta los pedidos del entrenador (buscar al personaje y sus datos, etiquetar
 * el diseño, comparar la muestra) y tiene topes por conexión y por día. El Worker no guarda nombres, imágenes ni
 * respuestas: en KV quedan solo contadores, con la IP pasada por un hash que cambia cada día. Aparte, Cloudflare lleva
 * su registro de visitas (Observability), sin el contenido de los pedidos.
 *
 * Configuración (panel del Worker, Settings):
 *   GEMINI_API_KEY  secreto, obligatorio
 *   LIMITES         espacio KV, obligatorio: sin contadores no atiende
 *   POR_DIA         opcional, pedidos por día entre todos (400)
 *   POR_PERSONA     opcional, pedidos por día y conexión (40)
 *   MODELO          opcional, el primero que se prueba (si falla, sigue con MODELOS)
 *   APAGADO         opcional, "1" lo apaga sin borrarlo
 */
const GOOGLE = "https://generativelanguage.googleapis.com/v1beta/models/";
// En orden: si uno no tiene cupo (429), fue retirado (404), está caído o tarda, sigue el próximo.
const MODELOS = ["gemini-flash-latest", "gemini-flash-lite-latest", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"];
const ESPERA = 35_000;             // ms por intento; el programa espera 150 s en total
const MAX_BYTES = 8_000_000;       // 8 imágenes de 1024 px en JPEG entran de sobra
const MAX_TEXTO = 12_000;
const MAX_IMAGENES = 9;
const MAX_RESPUESTA = 8192;        // tokens
// Cómo empieza cada pedido del programa (puente/gemini.py y puente/gemini_vision.py). Si cambian allá, cambian acá.
const PEDIDOS = [
  "Busca en internet cómo se llama este personaje",
  "Estas imágenes son del diseño oficial de «",
  "Las primeras ", "Pasá a etiquetas de Danbooru esta idea",
  "Sos el documentalista de un estudio", "Estas imágenes muestran a «",
];
const BUSCAN = [0, 4];             // los que van con la búsqueda de Google
const SIN_IMAGENES = [0, 3, 4];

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
  if (cual < 0 || texto > MAX_TEXTO || imagenes > MAX_IMAGENES || SIN_IMAGENES.includes(cual) !== (imagenes === 0)) return null;
  const limpio = {
    contents: [{ role: "user", parts: salida }],
    generationConfig: { temperature: cual === 0 ? 0.2 : 0.1, maxOutputTokens: MAX_RESPUESTA },
  };
  if (BUSCAN.includes(cual)) limpio.tools = [{ google_search: {} }];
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

    let respuesta = null;
    const estados = [];
    const modelos = [...new Set([env.MODELO, ...MODELOS].filter(Boolean))].slice(0, 4);
    const intentos = modelos.map((modelo) => ({ modelo, pedido: cuerpo }));
    // el buscador de Google tiene cupo aparte, que las claves gratuitas no traen: sin él, Gemini contesta con lo que
    // sabe y la búsqueda en la web la hace el programa
    if (cuerpo.tools) {
      const { tools, ...sinBuscador } = cuerpo;
      intentos.push(...modelos.map((modelo) => ({ modelo, pedido: sinBuscador })));
    }
    const limite = Date.now() + 110_000;
    for (const { modelo, pedido } of intentos) {
      if (Date.now() > limite) break;
      try {
        const r = await fetch(`${GOOGLE}${modelo}:generateContent`, {
          method: "POST",
          headers: { "Content-Type": "application/json", "x-goog-api-key": env.GEMINI_API_KEY },
          body: JSON.stringify(pedido),
          signal: AbortSignal.timeout(ESPERA),
        });
        if (r.ok) { respuesta = r; break; }
        estados.push(r.status);
        if ([400, 401, 403].includes(r.status)) break;   // la clave o el pedido: otro modelo no lo arregla
      } catch { estados.push("sin respuesta"); }
    }
    // sin el detalle de Google: puede nombrar la cuenta
    if (!respuesta && estados.includes(429)) return error(429, "Se acabó el cupo de Google por ahora.");
    if (!respuesta) return error(502, `Google no pudo responder (${estados.join(", ")}).`);
    return new Response(respuesta.body, { status: 200, headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" } });
  },
};
