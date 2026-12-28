# Kizuna Image Forge

**Aplicación para adultos (18+)**

Kizuna Image Forge está dirigida a personas adultas (18+). No está destinada a niños. Permite crear tanto arte erótico y contenido NSFW con personajes adultos como ilustraciones casuales y obras aptas para todo público.

**Generador de imágenes anime con IA local para Windows, con app para Android.** Usa ComfyUI (Anima) y todo corre en tu PC, sin nube ni cuentas.

**[Descargar la última versión](https://github.com/marcoscd2203/kizuna-image-forge/releases/latest)** · [Página web](https://marcoscd2203.github.io/kizuna-image-forge/) · [Instructivo](instalador/instructivo.html) · [Capturas](diseno/artwork/README.md)

> **English:** free local AI anime image generator for Windows with an Android companion app. Runs ComfyUI with Anima on your own GPU: LoRA characters, scenes, gallery and LoRA training, no cloud. [Website](https://marcoscd2203.github.io/kizuna-image-forge/en/) · [Download](https://github.com/marcoscd2203/kizuna-image-forge/releases/latest)

![Pestaña Crear de Kizuna Image Forge](diseno/artwork/capturas/pc-crear.png)

## Funciones

- Personajes con retrato, prompt y LoRA; escenas y lotes.
- Galería con editor y entrenamiento de LoRA propias.
- App de Android por Wi‑Fi o Tailscale.
- Se actualiza sola sin tocar tu configuración (antes se llamaba Anime Studio Nuevo).

## Requisitos

Windows 10/11 de 64 bits, placa de video con 6 GB de VRAM o más (recomendado NVIDIA RTX 8–12 GB), 16 GB de RAM y 25 GB libres. App: Android 10 o posterior.

## Instalación

Descargá `KizunaImageForge-Setup-<versión>.exe` y ejecutalo. El asistente prepara ComfyUI, los modelos y el celular.

## Compilar

Python 3.12, Inno Setup 6 y, para la APK, Android SDK 37 y JDK 17. Detalle en [LEEME.md](LEEME.md).

```powershell
python compilar.py setup
```
