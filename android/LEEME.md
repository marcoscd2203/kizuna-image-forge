# Kizuna Image Forge · Android

App nativa en Java para Android 10 o posterior, sin WebView ni librerías. El paquete es `studio.nuevo` y se conserva para que los teléfonos vinculados se actualicen sin reinstalar.

## Funciones

- **Crear**, con lotes, variaciones, escena, personajes y LoRA.
- **Personajes**, **Personaje Express** y **Escena**.
- **Galería** y visor a pantalla completa.
- **Ajustes** de conexión, modelo, motor, avisos y actualizaciones.

La generación corre en la PC: el programa tiene que estar abierto, o en la bandeja, con ComfyUI configurado.

## Conexión

1. En la PC, **Ajustes → Celular** muestra la dirección y el código de 6 dígitos.
2. En el teléfono, conectado a la misma red, abrí la app y buscá la PC, o escribí la IP, y después el código.

La app recuerda el vínculo. Fuera de casa usa la dirección HTTPS de Tailscale. Las imágenes guardadas van a *Imágenes › Kizuna Image Forge*.

## Compilar

Requiere Python 3, Android SDK 37 (build-tools 37) y JDK 17.

```powershell
python compilar.py android --sdk "F:\Herramientas\android-sdk" --jdk "F:\Herramientas\jdk\jdk-17.0.21.1+2"
```

Genera `dist/android/KizunaImageForge.apk` y su `.json` con versión y código. El setup de PC la incluye y la ofrece al teléfono.
