# Kizuna Image Forge · referencia técnica

**Aplicación para adultos (18+)**

Kizuna Image Forge está dirigida a personas adultas (18+). No está destinada a niños. Permite crear tanto arte erótico y contenido NSFW con personajes adultos como ilustraciones casuales y obras aptas para todo público.

La presentación, los requisitos y la instalación están en el [README](README.md). Esta página es para quien compila o modifica el programa.

## Prioridad del entrenador para personajes nuevos y reentrenados

La prioridad del entrenador es lograr la mayor fidelidad posible a la versión elegida del personaje. Debe reproducir su apariencia, sus proporciones físicas, su traje original y sus trajes alternativos con el mismo estilo artístico del anime.

En cada entrenamiento y reentrenamiento debe buscar en la web el traje original, los trajes alternativos, la personalidad y la rutina del personaje. Debe priorizar las fichas, láminas y escenas oficiales de la versión elegida y contrastar los datos faltantes con fuentes secundarias fiables.

- Comparar rostro, ojos, pelo, silueta, altura y proporciones con las referencias. Registrar en Medidas el busto, la cintura y la cadera en centímetros cuando haya datos. Priorizar las medidas oficiales y marcar las aproximaciones como estimaciones. Verificar también el trazo, la paleta y el sombreado del anime.
- Documentar cada traje por separado con sus prendas, colores, accesorios y peinado. Conservar la identidad y las proporciones al cambiar de vestimenta en Escena. Comprobar con muestras que el atuendo original y cada alternativo se reconozcan sin mezclarse.
- Registrar en la ficha las fuentes consultadas, los rasgos de personalidad, las expresiones habituales y ejemplos de actividades y lugares de su rutina. Si falta información, indicarlo y conservar los datos verificados al reentrenar.

## Componentes

| Parte | Tecnología | Carpeta |
| --- | --- | --- |
| Programa de PC | Python 3.12 + PySide6 (Qt 6), empaquetado con PyInstaller | `windows/` |
| Puente para el celular | HTTP en TCP 8870, búsqueda en UDP 8871 | `puente/` |
| Motor | ComfyUI (externo o portable instalado por el asistente) | — |
| App de Android | Java nativo, sin Gradle ni librerías | `android/` |
| Instalador | Inno Setup 6, como administrador | `instalador/` |

## Datos del usuario

Las actualizaciones reemplazan solo los archivos del programa. Los datos del usuario quedan intactos:

- `%LOCALAPPDATA%\Anime Studio Nuevo`: ajustes, perfiles por modelo, personajes, código del celular, registros y motor. La carpeta conserva el nombre anterior para no mover un motor ya instalado.
- `output/AnimeStudioNuevo` de ComfyUI: la galería.
- `~/.anime-studio-nuevo`: biblioteca del puente.

## Actualizaciones

- **PC:** `windows/actualizador.py` consulta `releases/latest` de este repo cada 4 h, y también lo hace la tarea programada «Kizuna Image Forge (actualizador)». Baja el setup y verifica su tamaño y su SHA-256. Espera a que termine la generación en curso y corre el setup en silencio con `/ACTUALIZACION /ABRIR=…`, que vuelve a abrir el programa como estaba.
- **Celular:** la PC sirve la APK incluida en el setup y la app se actualiza desde ahí.
- **Desde Anime Studio Nuevo (≤ 1.6.40):** el setup se publica también con el nombre viejo. Al instalar, borra `AnimeStudioNuevo.exe` y los accesos viejos, y pasa las tareas de inicio y del actualizador y las reglas del Firewall al nombre nuevo.

## Compilar y publicar

```powershell
python compilar.py setup
```

- Un solo compilador para PC y celular: `setup` compila primero la APK con el código actual y después el programa de PC, que la lleva adentro. Busca el SDK y el JDK en `ANDROID_HOME`/`JAVA_HOME` o en `F:\Herramientas` (o `--sdk`/`--jdk`). Si la APK cambió y no subiste `versionCode`, avisa: los celulares solo se actualizan a un código mayor.
- `android` compila solo la APK y la deja en la carpeta `movil` de la PC instalada.
- `setup` arma `dist/windows/KizunaImageForge-Setup-<versión>.exe`, el ZIP portable y el instructivo, y publica la release Latest en GitHub con `gh`.
- `--sin-publicar` compila sin subir. `publicar` sube lo ya compilado.
- Las notas de la release salen de `instalador/notas/<versión>.md`; si no existe, se usan los commits.
- La versión de PC está en `windows/version.py` y la de la APK en `android/AndroidManifest.xml`.

App de Android: [android/LEEME.md](android/LEEME.md). Arte y capturas: [diseno/artwork](diseno/artwork/README.md).
