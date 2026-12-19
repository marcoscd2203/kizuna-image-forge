# kizuna-ia

Worker de Cloudflare que le da Gemini a todas las instalaciones de Kizuna Image Forge sin repartir la clave.

1. Cloudflare → **Workers & Pages** → **Create** → **Worker**. Nombre: `kizuna-ia` → **Deploy**.
2. **Edit code**: borrar lo que trae, pegar `worker.js` completo → **Deploy**.
3. **Storage & Databases → KV → Create**: nombre `kizuna-limites`.
4. En el Worker, **Settings → Bindings → Add → KV namespace**: variable `LIMITES`, espacio `kizuna-limites`.
5. **Settings → Variables and Secrets → Add**: tipo **Secret**, nombre `GEMINI_API_KEY`, valor la clave de
   [Google AI Studio](https://aistudio.google.com/apikey) → **Deploy**.
6. Abrir `https://kizuna-ia.<tu-subdominio>.workers.dev/estado`: tiene que decir `"listo":true`.
7. Poner esa dirección (sin `/estado`) en `SERVIDOR`, en `puente/gemini.py`, y compilar.

Conviene una clave de un proyecto de Google **sin facturación**: si alguien abusa del servicio se corta el cupo gratis
y no hay gasto. Los topes (`POR_DIA`, `POR_PERSONA`) y el apagado (`APAGADO` = `1`) se cambian en Variables, sin compilar.
