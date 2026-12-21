"""Perfiles de generación por modelo y tamaños recomendados."""

ANIMA_NEGATIVE = ("worst quality, low quality, score_1, score_2, score_3, blurry, jpeg artifacts, "
                  "text, signature, watermark, artist name, speech bubble, border")
SDXL_NEGATIVE = ("worst quality, low quality, normal quality, bad anatomy, bad hands, extra digits, "
                 "fewer digits, missing fingers, jpeg artifacts, blurry, signature, watermark, "
                 "username, artist name, old, oldest, early")
SDXL_QUALITY = "masterpiece, best quality, newest, absurdres, highres"

PROFILES = {
    "anima_turbo": dict(nombre="Anima Turbo", familia="anima", pasos=10, cfg=1.0,
                        sampler="er_sde", scheduler="simple", vpred=False,
                        calidad="masterpiece, best quality, score_7", calidad_primero=True,
                        negativo=ANIMA_NEGATIVE,
                        nota="Modelo destilado: 8 a 12 pasos con CFG 1. Con CFG 1 el negativo no influye."),
    "anima_aesthetic": dict(nombre="Anima Aesthetic", familia="anima", pasos=30, cfg=4.0,
                            sampler="er_sde", scheduler="simple", vpred=False,
                            calidad="masterpiece, best quality", calidad_primero=True,
                            negativo="worst quality, low quality, blurry, jpeg artifacts",
                            nota="30 a 50 pasos con CFG 4 a 5. No uses etiquetas score_*."),
    "anima_base": dict(nombre="Anima Base", familia="anima", pasos=30, cfg=4.0,
                       sampler="er_sde", scheduler="simple", vpred=False,
                       calidad="masterpiece, best quality, score_7", calidad_primero=True,
                       negativo=ANIMA_NEGATIVE,
                       nota="30 a 50 pasos con CFG 4 a 5. Más variedad y menos estilo propio."),
    "sdxl_eps": dict(nombre="WAI / Illustrious", familia="checkpoint", pasos=28, cfg=5.5,
                     sampler="euler_ancestral", scheduler="normal", vpred=False,
                     calidad=SDXL_QUALITY, calidad_primero=False, negativo=SDXL_NEGATIVE,
                     nota="25 a 30 pasos con CFG 5 a 6. Las etiquetas de calidad van al final."),
    "sdxl_vpred": dict(nombre="NoobAI-XL V-Pred", familia="checkpoint", pasos=28, cfg=4.5,
                       sampler="euler", scheduler="normal", vpred=True,
                       calidad=SDXL_QUALITY, calidad_primero=False, negativo=SDXL_NEGATIVE,
                       nota="V-prediction: 25 a 30 pasos con CFG 4 a 5 y sampler euler."),
}

SAMPLERS = ["er_sde", "euler", "euler_ancestral", "dpmpp_2m", "dpmpp_2m_sde", "dpmpp_sde",
            "dpmpp_3m_sde", "res_multistep", "uni_pc", "ddim", "lcm"]
SCHEDULERS = ["simple", "normal", "karras", "exponential", "sgm_uniform", "beta", "kl_optimal"]

# (id, nombre, ancho, alto): relaciones de aspecto de ~1 megapíxel en múltiplos de 32.
# Los id viejos (retrato, paisaje, cuadrado…) se mantienen para la configuración guardada.
SIZES = [
    ("cuadrado", "1:1 · Cuadrado · 1024 × 1024", 1024, 1024),
    ("v_4_5", "4:5 · Vertical · 896 × 1120", 896, 1120),
    ("retrato_ancho", "3:4 · Vertical · 864 × 1152", 864, 1152),
    ("retrato", "2:3 · Retrato · 832 × 1216", 832, 1216),
    ("v_5_8", "5:8 · Retrato · 800 × 1280", 800, 1280),
    ("retrato_alto", "9:16 · Celular · 768 × 1344", 768, 1344),
    ("v_1_2", "1:2 · Alto · 704 × 1408", 704, 1408),
    ("v_9_21", "9:21 · Muy alto · 640 × 1536", 640, 1536),
    ("h_5_4", "5:4 · Horizontal · 1120 × 896", 1120, 896),
    ("paisaje_ancho", "4:3 · Horizontal · 1152 × 864", 1152, 864),
    ("paisaje", "3:2 · Paisaje · 1216 × 832", 1216, 832),
    ("h_8_5", "8:5 · Paisaje · 1280 × 800", 1280, 800),
    ("panoramico", "16:9 · Pantalla · 1344 × 768", 1344, 768),
    ("h_2_1", "2:1 · Ancho · 1408 × 704", 1408, 704),
    ("h_21_9", "21:9 · Cine · 1536 × 640", 1536, 640),
    ("rapido", "1:1 · Prueba rápida · 768 × 768", 768, 768),
]


def profile_key(family, name):
    lowered = name.lower()
    if family == "anima":
        if "turbo" in lowered:
            return "anima_turbo"
        if "aesthetic" in lowered:
            return "anima_aesthetic"
        return "anima_base"
    if any(mark in lowered for mark in ("vpred", "v-pred", "v_pred")):
        return "sdxl_vpred"
    return "sdxl_eps"


def lora_family(name):
    """Familia sugerida por el nombre del archivo: 'anima', 'checkpoint' o ''."""
    lowered = name.lower()
    if "anima" in lowered:
        return "anima"
    if any(mark in lowered for mark in ("_il", "-il", "illustrious", "noob", "sdxl", "xl")):
        return "checkpoint"
    return ""
