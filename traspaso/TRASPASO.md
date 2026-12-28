# Traspaso del proyecto Kizuna Image Forge (generador de imágenes anime con IA local)

## Prioridad del usuario para Claude y protección del trabajo de Codex

**Claude debe trabajar en modo de solo lectura por defecto.** Rige en esta sesión y en todos los chats, ramas y carpetas de trabajo actuales y futuros de Kizuna Image Forge. Solo el usuario puede autorizar un cambio mediante un pedido explícito dirigido a Claude. Una consulta, revisión, tarea pendiente, autorización de otro chat o instrucción de actualizar automáticamente no autoriza a escribir.

- Si el usuario pide una modificación, limitarse a ese cambio. No editar, revertir, ocultar, renombrar ni sustituir trabajo de Codex de esta sesión o de cualquier otra, incluidos los cambios locales sin confirmar, salvo que el usuario pida expresamente modificar esa parte. Si hay un conflicto, conservar lo existente y consultarle antes de intervenir.
- **Prioridad funcional del programa**. Conservar las opciones nuevas de Escena y su funcionamiento conjunto, vestimenta, trajes originales y alternativos, diseños, lencería, bikinis, vestidos, poses, gestos, fondos, sorteos, prompts de Anima Turbo, fichas y medidas. Proteger también las incorporaciones futuras. Mantener los nombres, detalles y selecciones guardadas del usuario.
- Antes de un cambio autorizado, comparar la versión instalada, el registro de versiones, las ramas y los cambios locales. Partir de la integración más reciente que conserve ambos trabajos. No usar una rama atrasada para reemplazarla. Verificar después que las opciones y los cambios protegidos sigan funcionando. Si falta algo, detener la entrega y avisar.
- Sin pedido expreso, Claude no debe modificar código, datos, documentación, memoria ni configuración, ejecutar tareas que escriban archivos, fusionar ramas, compilar, instalar, publicar ni programar cambios. Esta regla reemplaza las instrucciones anteriores de actuación automática de Claude.

Referencia verificada al establecer esta regla el 27/12/2026. PC 1.6.282 instalada, APK 2.96, rama `integracion/escena-turbo-282` en `build/kif282`, integración `ca1d297`. Incluye las líneas 1.6.280 y 1.6.281. Se verificaron 2.581 opciones de Escena, 586 de vestimenta, 19 diseños de lencería, 161 fichas y 844 trajes alternativos. Es una referencia histórica. Las mejoras posteriores del usuario y de Codex también están protegidas.

## Prioridad del entrenador para personajes nuevos y reentrenados

La prioridad del entrenador es lograr la mayor fidelidad posible a la versión elegida del personaje. Debe reproducir su apariencia, sus proporciones físicas, su traje original y sus trajes alternativos con el mismo estilo artístico del anime.

En cada entrenamiento y reentrenamiento debe buscar en la web el traje original, los trajes alternativos, la personalidad y la rutina del personaje. Debe priorizar las fichas, láminas y escenas oficiales de la versión elegida y contrastar los datos faltantes con fuentes secundarias fiables.

- Comparar rostro, ojos, pelo, silueta, altura y proporciones con las referencias. Registrar en Medidas el busto, la cintura y la cadera en centímetros cuando haya datos. Priorizar las medidas oficiales y marcar las aproximaciones como estimaciones. Verificar también el trazo, la paleta y el sombreado del anime.
- Documentar cada traje por separado con sus prendas, colores, accesorios y peinado. Conservar la identidad y las proporciones al cambiar de vestimenta en Escena. Comprobar con muestras que el atuendo original y cada alternativo se reconozcan sin mezclarse.
- Registrar en la ficha las fuentes consultadas, los rasgos de personalidad, las expresiones habituales y ejemplos de actividades y lugares de su rutina. Si falta información, indicarlo y conservar los datos verificados al reentrenar.

## Público adulto y alcance artístico

Kizuna Image Forge está dirigida a personas adultas (18+). No está destinada a niños. Permite crear tanto arte erótico y contenido NSFW con personajes adultos como ilustraciones casuales y obras aptas para todo público.

El público de la aplicación y el de cada obra son distintos. El usuario elige el tipo de imagen que quiere crear. Conservar ambas posibilidades, incluida la elección de vestimenta, diseño, pose y escena. Una solicitud de arte casual debe respetar ese carácter.


Estado al **28/12/2026**. Documento para seguir el trabajo desde otra cuenta u otra sesión de Claude sin
perder nada. Leelo entero antes de tocar algo; después, [PENDIENTES.md](../PENDIENTES.md) (estado y lo que falta) y
[HISTORIAL.md](HISTORIAL.md) (historia por versión, la más nueva arriba).

## PC 1.6.293 instalada y publicada (28/12/2026), APK 2.99: respaldo en GitHub

`puente/respaldo.py` sube y restaura LoRA, opciones de Escena y claves cifradas en el repositorio privado, desde Ajustes de la PC y del celular. Entra con la sesión de GitHub CLI o con un token cifrado en `datos/github.llave`. Detalle en PENDIENTES.

## PC 1.6.292 instalada y publicada (28/12/2026), APK 2.98: generación más rápida y 130 rockeras

El autocontrol queda abierto entre imágenes (`puente/ayudante.py`) y el retoque de caras usa 6 pasos: 12 personajes, 211 a 164 s. Hay 100 rockeras nuevas en la opción que ya existía. Gemini como revisor de anatomía se midió y se descartó. Detalle en PENDIENTES.

## PC 1.6.291 instalada (28/12/2026) y APK 2.98: autocorrección y bóveda de claves

- `entrenador/autocontrol.py` · `fallas_de_lo_pedido` compara el lugar y la ropa pedidos con lo que se ve. Lo pedido lo arma `puente/autocontrol.py` · `pedido`, que devuelve {} para imágenes sexuales. Los umbrales salen de imágenes propias: antes de bajarlos, volver a medir.
- El etiquetador WD no detecta deformidades: no sirve para manos ni extremidades. Los detectores de manos y cuerpos de DeepGHS tampoco (medidos el 28/12, números en PENDIENTES): no volver a sumarlos sin otra idea.
- `puente/boveda.py`: AES-256-GCM de Windows. La clave de recuperación está en `D:/Respaldo Kizuna Image Forge/clave-de-recuperacion` y nunca va a GitHub. `reparar.revisar_datos` la usa solo si falta una clave; una borrada a propósito no vuelve.
- El repositorio del código es público: firma, datos y LoRA van solo en `kizuna-image-forge-privado` (copia local en `build/respaldo-privado`).

## PC 1.6.290 instalada (28/12/2026), APK 2.97 sin cambios

Rama `integracion/escena-turbo-282` (`build/kif282`), código `b430bfa`. **Es la base vigente y la única copia de trabajo**: las demás carpetas (`kif221`, `kif268`, `kif281`, `kif-pose-v`…) y 30 ramas locales se borraron por pedido del usuario. Lo que se cuente de ellas más abajo es historia. La release de GitHub acompaña a esta versión.

- Rockeras: nombres «Casual · Rockera: …» en `puente/escena_catalogo.py`; el sorteo es `ROCKER_RANDOM` en `puente/escena.py` y toma todo lo que empiece así.
- Poses de foto: el sorteo toma todo lo que empiece con «Posando para la foto · ». Cada pose nueva necesita su traducción a etiquetas en `puente/escena_danbooru.py`. Conviene que describa solo cuerpo y manos: una pose acostada anulaba las cámaras desde abajo.
- Vestidos cortos: 84; los escotados están en `LOW_CUT_DRESSES`. La ropa nombra solo la prenda, nunca la espalda ni una acción.
- Pruebas: `test_poses_foto.py` y `test_vestimenta_al_azar.py`.
- Antes de borrar una copia de trabajo, mirar si adentro hay un enlace a `motor`: dos lo tenían.

## 28-12-2026 · Trajes agregados y Escena

PC 1.6.286 instalada (f5ba3c9). Escena aplica las mismas reglas de chaqueta y peinado a los trajes agregados a Vestimenta y a la ficha. Pasaron 38 pruebas, incluida la comparación de etiquetas en las nueve categorías restantes. Pendiente la comprobación visual con Anima Turbo.

## PC 1.6.285 instalada (28/12/2026), APK 2.97 sin cambios

Rama `integracion/escena-turbo-282` (`build/kif282`), código `3e45a86`. Fue la base anterior.

Trajes fijos en Vestimenta, por dentro (`puente/escena.py`):
- Van en `datos/vestimenta_agregada.json` (`{nombre: texto en inglés}`), al lado de `escena_personal.json`. `BASE_OPTIONS["ropa"]` es el catálogo (`CATALOG_OUTFITS`) más esos trajes (`ADDED_OUTFITS`): por eso no llevan ✎ y «Restaurar» los devuelve.
- `save_outfit` guarda o mejora uno. `save_option` sobre un traje fijo lo cambia a él. Los del catálogo no se tocan.
- `use_custom_file` hace el pase una sola vez, cuando el archivo falta: toma toda vestimenta propia que no sea del catálogo.
- Si el archivo no se puede leer, quedan los trajes ya cargados; `puente/reparar.py` lo copia y restaura como a los demás.
- Los trajes sumados a una ficha siguen en la ficha. Pruebas en `pruebas/test_trajes_fijos.py`.

## 0. Anterior · PC 1.6.284 instalada y APK 2.97 compilada (27/12/2026)

Rama `integracion/escena-turbo-282` (`build/kif282`), código `763a66d`. Incluye las líneas 1.6.280 a 1.6.283. La APK está en `datos/movil`; el celular la instala desde la app.

«Agregar un traje», por dentro:
- `entrenador/identificar_imagen.py --prendas`: separa al personaje del fondo y devuelve lo que vio cada etiquetador (WD y Camie) en cada vista. No decide nada.
- `windows/traje_imagen.py`: `decidir` pesa las vistas, `leer` suma a Gemini y arma el informe, `parecido` busca si el traje ya existe y `_comprobar` lee de vuelta lo guardado.
- Un recorte solo puede sumar prendas de su zona, y nunca una enteriza: en el de la cintura, una camisa con falda parecía un vestido. Los gorros salen solo de la vista completa.
- Solo se completan trajes del usuario; los del catálogo no se tocan. Nunca se quita una etiqueta que ya estaba.
- Un traje de una ficha figura en Escena como «Traje alternativo N», no con su nombre.
- Avance: `POST /api/entrenar/traje?seguimiento=` y `GET /api/entrenar/trajeavance?seguimiento=`. Ventana de PC en `windows/traje_dialogo.py`, celular en `PantallaEntrenar.java`. Pruebas en `pruebas/test_traje_imagen.py`.

## 1.6.282 · Integración de Escena para Anima Turbo

La rama `integracion/escena-turbo-282` (build/kif282) reúne los historiales de 1.6.280 y 1.6.281. Mantiene los filtros de sorteo, APK 2.96 y el catálogo de la PC. Usar esta integración como base para conservar ambas líneas.

## Historial 27/12/2026 · 1.6.281 + APK 2.96: auditoría completa

- Rama de la 281: `claude/version-1.6.281` (`build/kif281`), hecha desde la 1.6.272. La rama `integracion/escena-1.6.273` (`build/kif268`, 1.6.273 a 1.6.280) es de Codex y no se une entera: ver PENDIENTES.

## 0. Compatibilidad de pose y vestimenta

1.6.280 instalada en segundo plano el 27/12/2026. Código `340bd36` en `build/kif268`. «Acostada...» recupera el gesto de la mano con Lencería sensual, incluidos los 19 diseños y la opción aleatoria. Se comprobó el prompt final sin reintroducir la falda del uniforme. 121 pruebas aprobadas, una omitida. Pendiente la validación visual. Setup local sin publicar.

### Nueva compilación

1.6.279 instalada el 27/12/2026 en segundo plano. Recompilación de 1.6.278 con las mismas mejoras contra duplicados y viñetas, sin cambios de lógica. Código `abbd669` en `build/kif268`. Pasaron 30 pruebas. Queda pendiente la validación visual. Setup local sin publicar.

### Composición única

1.6.278 instalada en segundo plano el 27/12/2026. APK 2.94. Sin publicar en GitHub. Código `dcf607a`, rama `integracion/escena-1.6.273` en `build/kif268`.

En la imagen de Alina Clover había una copia invertida abajo. El PNG coincidente de la galería pedía una sola persona con CFG 1 y combinaba una cámara desde abajo con un perfil añadido por la mirada. No se aisló una causa única del render. Ahora `puente/anima_orden.py` no agrega un perfil a una vista vertical. `puente/anticlon.py` y `puente/comfy.py` filtran etiquetas de composición múltiple al construir el grafo y piden una escena continua sin eliminar personajes distintos elegidos juntos.

Pasaron 27 pruebas, incluido el caso de Alina. Se verificó el conteo y el filtrado en los grafos de 161 fichas individuales. Pendiente: comparar renders con semillas fijas. El filtro de texto no detecta duplicados en los píxeles.

### Escena · 1.6.277

Versión 1.6.277 instalada en segundo plano el 27/12/2026, APK 2.94. Setup local sin publicar en GitHub. Fuentes vigentes en `build/kif268`, rama `integracion/escena-1.6.273`, código `f3f9c73`. La raíz de instalación conserva fuentes antiguas.

- 1.6.273–275 incorporaron 17 opciones personales, adaptaron «Acostada...» al vestuario y sumaron 12 vestidos cortos y 10 conjuntos de lencería. Los sorteos incluyen 12 y 19 diseños respectivamente.
- 1.6.276–277 en `puente/escena.py` adelantan la postura, filtran acciones del traje y conservan instrucciones de piernas y pies. En tomas fotográficas se separan los gestos compatibles de la postura y la expresión predeterminadas.
- Criterio del usuario: las opciones de Escena deben trabajar juntas. Al resolver conflictos conservar los detalles compatibles de cada selección. Ejemplo de regresión en `pruebas/test_pose_vestimenta.py`: Sentada + Bailarina flamenca + brazos cruzados + Seria + De perfil.
- Verificación: 107 pruebas aprobadas, 1 omitida. Se comprobaron la presencia y el orden de la pose en 586 × 448 combinaciones de selectores, y prompts con las diez categorías activas. La matriz no equivale a renders ni cubre cada resultado de cada sorteo.

Pendiente: validación visual con semilla fija.

### 1.6.272

- El reparador la prueba por la dirección pública (`puente/reparar.py`, `_abre`). Rama `claude/version-1.6.270` (`build/kif268`), instalada el 27/12 a las 18:25, sin publicar. APK 2.94 sin cambios.

### Antes: 1.6.271 + APK 2.94: sin instalación por depuración inalámbrica

- El actualizador de la APK volvió a ser el de la 2.87. La depuración inalámbrica (1.6.260) salió entera por pedido del usuario: no volver a sumarla.

### 1.6.270 + APK 2.92: solo Anima, sin WAI

- **Rama con lo último: `claude/version-1.6.270`** (`build/kif268`). WAI / Illustrious y ControlNet Canny salieron de la PC y la APK. Las LoRA se entrenan solo para Anima. No volver a sumar WAI salvo que lo pida.
- Las fichas ya no tienen `illustrious` ni `illustrious_ajuste` (estaban vacíos en las 161). `/api/controlnet` contesta vacío y `destino` es siempre `anima`, para las APK viejas.

### Antes: 1.6.269 + APK 2.90 (publicadas)

- Rama `claude/version-1.6.268`. Trae la 1.6.267 de Codex (límite de la LoRA con ropa de Escena ajena a los trajes de la ficha, alternativo 16) y sus poses para Anima Turbo.
- **Poses:** `anima_orden._detalle` describe la variante concreta y `_clave` ya no toma un objeto del fondo por una acción. Las 2566 opciones de Escena llegan al prompt de Anima; con WAI, 221 se quedan sin sus palabras (sin revisar).
- **Codex** se quedó sin cupo. En `build/kif-pose-v` queda sin commit lo que NO se integró: los cambios de lencería (`escena.py`, `escena_catalogo.py`) y la pose de piernas en V (`escena_danbooru.py`).
- Para probar poses a mano hay que pasar por `anticlon.no_clones`, como la app: sin eso Turbo repite la figura.

### Antes: 00:39 · 1.6.266

- **Prioridad: Anima Turbo.** Escena al pie de la letra (`puente/anima_orden.py`: pose y cara a 1,4 con la descripción del cuerpo) y Crear en castellano (`puente/criollo.py`, `refinador.refine` manda a Anima la frase entera traducida). Bancos en `build/criollo*.py`; imágenes con `build/probar_ideas.py casos.json salida`.
- **Codex** trabaja en `build/kif-pose-v` (`integracion/pose-piernas-arriba`): unido hasta 2c6360d. Mirar si hay commits nuevos antes de cada versión.
- **Falta:** retomar WAI en 62 de 161 y seguir con el prompteador (bancos `build/criollo*.py`).

### Antes: 21:05 · cambio de cuenta, 1.6.261

**Empezar por la primera sección de PENDIENTES («CAMBIO DE CUENTA»).** Ani y Yuki (Animates) ya están terminadas, con la ficha corregida y las imágenes enviadas. Queda el respaldo en D: y lo de abajo.

- **Programado y sin instalar (commits `da92338` a `bf7bdb2`):** al reentrenar manda la ficha corregida a mano; antes del segundo intento se refuerzan las prendas que faltan (24 s en lugar de unos 6 minutos); no se repite por una muestra a contraluz; los accesorios inventados van al negativo; el vendaje de color es parte del traje.
- **En medición:** menos pasos por personaje (`build/menos_pasos.py`, con Osaka Shizuku). Se activa solo si no pierde fidelidad.

- 1.6.261: el entrenador no toma datos de otro personaje de AniList, no pone adornos sin respaldo, suma la ropa que la gente etiqueta y separa el traje de playa; prepara más rápido. APK 2.90: gasta mucho menos quieta en pantalla.
- 1.6.260: los reentrenos apartan imágenes de otro personaje, busca en varias wikis e instala la APK por depuración inalámbrica (opcional, sin más trabajo por decisión del usuario).
- Fuentes oficiales de Ani y Yuki: x.com/AniAnimates, x.com/YukiAnimates y las fichas de Animates (Animation Inc) en App Store y Google Play. En el X de Yuki, la pelirroja es Asami: no es ella.
- Scripts de trabajo (carpeta `build/`, fuera de git): `cola.py`, `reentrenar.py`, `reponer_ficha.py`, `curar_ani.py`, `curar_yuki.py`, `cmp_ropa2.py`, `respaldar.py`.
- El usuario quiere que cada personaje se compare a ojo con su lámina antes de decirle que está listo.

## 0. Anterior (26/12/2026): 1.6.259 + APK 2.85 (instalada 17:55, sin publicar)

1.6.259: el entrenador saca los dibujos cabezones, elige el traje de siempre, codifica las descripciones en la placa y frena menos al preparar al siguiente. APK 2.85: se actualiza sola (`Silenciosa.java`), con el instalador de un toque de respaldo. Sajuna Inui y Nowa Sugaya en cola. Detalle en PENDIENTES.

1.6.258: cada paso del entrenamiento cuesta un 27 % menos (`entrenador/capa_directa.py`), sin segundo intento cuando solo falla apenas el color, y «Agregar un traje» lee los adornos y guarda también en Vestimenta. GitHub sigue en la 1.6.257. Ya programado para la próxima: codificar una sola vez las imágenes repetidas y no tomar como traje original el de una única lámina oficial (`traje_de_siempre`). Detalle en PENDIENTES.

La 1.6.256 trae la reparación automática (`puente/reparar.py`, `Reparador.java`, pruebas en `test_reparar.py`): una falla nueva que se arregle a mano se suma ahí como una revisión más, con su falla provocada en las pruebas.

Instalada a las 11:49 y publicada en GitHub a las 12:07. Rama `claude/version-1.6.223`, carpeta `build/kif221`; incluye lo de Codex. El detalle y lo que falta, en PENDIENTES («1.6.256» y «1.6.255»). Para entrenar desde una sesión: `windows.entrenamiento.pedir(datos, "Nombre [etiqueta]", "anima")` y abrir el programa con `POST /api/movil/pc {"accion":"abrir"}` (queda en la bandeja); la tarea «Kizuna Image Forge» a secas no existe.

1.6.257 instalada a las 15:05 y publicada en GitHub a las 16:06: los trajes oficiales ya no se mezclan con el de siempre y se borra el «© COVER» (detalle en PENDIENTES, «1.6.257»). Ayame, Shion, Chloe, Kanata y Gabriel Tenma White terminadas; Nao Tomori entrenando y en cola Vignette Tsukinose April y Raphiel Shiraha Ainsworth.

## 0. Anterior · 1.6.254

1.6.254 instalada y verificada el 26/12, sin publicar. Cafetería ahora describe el interior y evita fondos planos y estampados. Suou Yuki con la misma semilla 789099840 y el mismo conjunto pasó del fondo verde a la cafetería (00025 → 00026). Pasaron 54 pruebas y se conservaron las medidas de las 149 fichas. Código `2a96502` en `build/kif-minis`. Se modificó el fondo de fábrica en `puente/escena_catalogo.py` y su negativo en `puente/escena.py`. Prueba en `pruebas/test_cafeteria.py`.

## 0. Anterior · 1.6.253

Instalada a las 04:48 sin publicar. Rama `integracion/minifaldas-252`, carpeta `build/kif-minis`, código `e223c30` sobre la 1.6.251 de Claude (`2856316`). La 1.6.252 fue una compilación intermedia sin instalar. APK 2.81 sin cambios.

- En Escena → Vestimenta, 41 casuales con minifalda (12 nuevos), 12 informales sensuales y un sorteo combinado de 53. Los 16 bikinis nuevos aparecen por nombre, en el sorteo de colección y en el de bikini según ficha.
- Catálogo en `puente/escena_catalogo.py`, sorteos en `puente/escena.py` y pruebas en `pruebas/test_vestimenta_al_azar.py`. Pasaron 52 pruebas y 138 comprobaciones de prompts.
- Pruebas en PC con Anima Aesthetic (768 × 1024, semilla aleatoria). Miku con impermeable amarillo y minifalda de jean, Suou Yuki con suéter bordó y minifalda a cuadros. Ambas prendas se aplicaron. Yuki tuvo un fondo estampado en lugar de la cafetería. Las medidas guardadas de las 149 fichas quedaron intactas.
- Tras instalar se comprobaron las opciones en /api/escena y las medidas de las 149 fichas en /api/personajes. Para continuar en otra rama incorporar primero estos cambios y revisar el registro de versiones.

## 0. Anterior (26/12/2026): 1.6.251 + APK 2.81 instaladas y publicadas

- 1.6.251: trajes alternativos completos (falda o pantalón si la ficha no nombra nada abajo) y LoRA a la mitad cuando el traje lleva otra chaqueta y el propio es un blazer.
- 1.6.250 + APK 2.81: lector de registros (`puente/registro.py`, `Registro.java`). Leer: `python -m puente.registro app -n 100` (o `puente`, `errores`, `graves`, `motor`, `entrenamiento`; `--buscar`, `--desde`, `--internet`). Desde otra máquina: `KIF_URL` y `KIF_CODIGO`; nunca escribirlos en el repo.
- 1.6.249: `magical mirai (vocaloid)` sale del prompt con otra ropa, porque le ponía una capa amarilla a la falda (`EVENT_OUTFIT` en `puente/escena.py`).
- 1.6.248: corbata negra en los uniformes militares de gala, para que no se cuele el moño del traje de siempre (Alisa); `GALA_NECK` en `puente/escena.py`. Solapa del blazer: `GALA_BLAZER` en `puente/comfy.py`. Quince casuales con minifalda nuevas (29). Tres LoRA de Miku con traje adentro a 0,16 con otra ropa (`ROPA_MEDIDA` en `puente/loras.py`).

## 0. Anterior (26/12/2026): 1.6.247 + APK 2.80 instaladas y publicadas

- El estado del encabezado de la APK ya no se corta (`LineaEstado.java`). El usuario lo confirmó en el celular con la 2.80.

## 0. Anterior (26/12/2026): 1.6.246 + APK 2.79 instaladas y publicadas

- La APK cambia de red sin rearmar la pantalla ni cerrarse (`Inicio.revisarRuta`, `Conexion.pedirFirme`, `pruebas/test_apk_red.py`). El usuario lo probó en el celular: sin error.

## 0. Anterior (26/12/2026, 00:15): 1.6.245 + APK 2.78 instaladas y publicadas

- Colores del encendido en PC y APK: verde motor encendido, azul programa abierto con el motor apagado. El usuario los vio en el celular con la 2.78: bien.

## 0. Anterior (25/12/2026, 23:55): 1.6.244 instalada y publicada

- El puente trae su propio Funnel (`conector/`, `puente/conector.py`, `Connection.usar_propio`). Compilar necesita Go. Activado en esta PC y probado por internet, con y sin sesión de Windows. El equipo «kizuna» ya no vence. El usuario ya probó la app con datos móviles: funciona.
- La PC tiene otro servicio en el programa de Tailscale (puerto 8443, otro proyecto): no desinstalarlo ni apagarlo.

## 0. Anterior (25/12/2026, 20:57): 1.6.242 instalada y publicada

- El puente arranca al encender la PC, sin iniciar sesión: `ajustes.BOOT_TASK_XML`, `BridgeOnly.sin_sesion`, `take_over_boot_bridge`. Se prueba con `build/probar_encendido.ps1`.
- La clave de Tailscale de la PC no vence y el Funnel tampoco. Falta probar un reinicio real con datos móviles.

## 0. Anterior (25/12/2026, 07:08): 1.6.241 instalada y publicada (main, rama y tag en 9fdb370; APK 2.77)

- En `build\kif221`: `Entrenador.asignar` (el prompt se rehace al reentrenar), `imagenes_web.renombrar_viejos`, `GESTO`, `etiquetas.EXPLICIT` y `entrenamiento.pedir`. Prueba: `pruebas/test_reentreno_prompt.py`.
- Alisa ya terminó, está corregida y respaldada: lo que dice de ella la sección siguiente está hecho. Lo que falta, en PENDIENTES.

## 0. Anterior (24/12/2026, 05:35): cambio de cuenta. 1.6.240 instalada y publicada (APK 2.77)

**Para seguir desde otra cuenta en esta misma PC**
1. Trabajar en `F:\Kizuna Image Forge\build\kif221`, rama `claude/version-1.6.223`. `main` en GitHub está en c159bf0 (código de la 1.6.240); la rama local suma solo documentos, sin subir.
2. Leer [PENDIENTES.md](../PENDIENTES.md) y la memoria: `C:\Users\MARCOS\.claude\projects\F--Kizuna-Image-Forge\memory` (copia en `traspaso/memoria-claude/` y en `D:\Respaldo Kizuna Image Forge\traspaso-2026-12-24`). Si la cuenta nueva empieza sin memoria, copiarla de ahí.
3. Comprobar conexión: repositorio local, GitHub (`gh auth status`) y Remote Control. Lo hacen el hook `C:\Users\MARCOS\.claude\hooks\kizuna_conexion.py` y la tarea programada `kizuna-conexion`; ver que sigan activos en la cuenta nueva.

**En marcha al cambiar: Alisa Mikhailovna Kujou** (ficha `55780e42a8da`, solo Anima)
- La pidieron desde la PC a las 05:16 y el usuario dijo que siga y que le muestren cómo quedó. A las 05:30 todavía juntaba imágenes.
- El entrenamiento lo lleva el programa, no Claude: sigue aunque se cierre la sesión.
- La espera de las pruebas sí se puede cortar con la sesión. Si no existe `build\alisa\1-original.png` y Alisa terminó, correr desde `build\kif221`: `python -X utf8 -u build/alisa_al_terminar.py` (en segundo plano).
- Después: comparar con el diseño oficial, mandar las imágenes sueltas, revisar sus trajes (el de delantal y gorro de enfermera parece fan art) y rehacer el respaldo de D: con `build\respaldar_marine.py`, cambiando el nombre de la LoRA, del dataset y la carpeta de `anteriores`.
- No instalar ninguna versión mientras entrena.

**Sin hacer:** ver los trajes nuevos en un entrenamiento completo de hololive (Alisa no sirve: la página oficial es solo de hololive) y dos actualizaciones seguidas de verdad. El resto está en PENDIENTES. Cada instalación o publicación nueva necesita un OK del usuario.

### 1.6.240

- 1.6.240 (c159bf0), trajes alternativos: `trajes_hoja.prendas_propias`, `sitio_oficial.con_nombres` y `escena` (`SHORT_HAIR`, `HAIR_ADORNS`); prueba `pruebas/test_trajes_propios.py`. Probado y descartado: pesos automáticos (no cambian nada) y bajar la fuerza de la LoRA (no hizo falta).

- Rama `claude/version-1.6.223`, sale de `integracion/medidas-221` más los documentos de `main`.
- Medidas por ficha en `puente/proporciones.py` (`combinar`, `actualizar`, `cuerpo_por_medidas`), campo `medidas`.
- `escena.respetar_figuras` es el filtro final del cuerpo: lo escrito a mano hay que pasárselo en `a_mano` o lo borra.
- Para probar imágenes sin el código de acceso ni ventanas: ComfyUI propio en el puerto 8189 y `puente.comfy.Comfy(8189)`.
- Compilar o publicar mandando la salida a un archivo: con `PYTHONUTF8=1`.
- Abierto: peso del cuerpo escrito a mano y `hair down` de Miku PPPP (ver PENDIENTES). La LoRA de Roselia de Ako ya está resuelta: usa `roselia-anima-v1.safetensors`.
- 1.6.224 instalada sin publicar: el entrenador arma la ficha con un traje, un color y un largo de pelo (`pruebas/test_entrenador_ficha.py`).
- 1.6.225 + APK 2.73 instaladas y publicadas el 23-12 (v1.6.225): el entrenador sigue con el programa apagado (`windows/relevo.py`) y Apagar deja elegir si seguir o detener.
- 24-12, 04:15: **1.6.238** (6cc84bf) en `claude/version-1.6.223`, `build\kif221`: une la 1.6.234 (publicada) con las medidas de `integracion/fichas-medidas` (1.6.235, 1.6.236 y su 1.6.237 sin commit). Instalada y comprobada a las 04:15. Publicación autorizada: el registro `build/instalar-publicar-238.log` tiene que terminar en «TERMINADO».
- 1.6.239 (40e84dc, instalada; registro `build/instalar-publicar-239.log`): `actualizador.headless` ya no da por cerrado al programa que está arrancando o instalándose; antes, dos actualizaciones seguidas lo dejaban cerrado.
- Houshou Marine entrenada, sin parche en la ficha, con nueve trajes y respaldada en D:.
- Hay otro agente trabajando en `build\kif-medidas`. Antes de compilar, mirar `.git/kizuna-versiones.json` y juntar su rama. En las ramas viejas se comprobó función por función, no línea por línea, que lo importante ya esté.
- Medidas: `completar_medidas.py` (catálogo y estimación), `puente/medidas_web.py` (búsqueda al entrenar) y `biblioteca.actualizar_medidas_instaladas` (no pisa lo del usuario). En `proporciones.actualizar`, `conservar=True` mantiene el talle salvo que haya copa: no aflojarlo.
- 24-12: 1.6.231 a 1.6.233 (APK 2.77) instaladas y publicadas. 1.6.234: `entrenamiento.pedir` suma personajes con el programa abierto, la preparación cede el procesador, trajes con peinado propio y el color interior del pelo bien medido. Moona y Nene entrenadas; sigue Houshou Marine.
- Velocidad del entrenador medida: `fused`, pérdida sin esperar y bf16 no ganan en la RTX 3070 Ti; no repetirlas (números en PENDIENTES).
- 1.6.230 instalada y PUBLICADA el 24-12: el entrenador revisa al personaje con otra ropa y corrige la ficha (`entrenador/revision.py`); colores del pelo, sombreros y moños oficiales bien separados.
- 1.6.229 instalada y PUBLICADA el 23-12: retoma los entrenamientos que cortó un apagado de la PC (`Entrenador.reintentar_cortado`, `procesos.sigue`).
- 1.6.228 instalada y PUBLICADA el 23-12: `autocontrol.cuerpo_entero` (cara gigante detrás del personaje) y el traje de miko como ropa en el entrenador. Sakura Miko con LoRA propia.
- 1.6.227 instalada y PUBLICADA el 23-12 (APK 2.74; incluye la 1.6.226, que no se publicó aparte): nueve «Militar · …» y catorce «Casual · … con minifalda», sorteo de vestimenta sin repetir (`escena.draw_outfit`), trajes alternativos del entrenador (`imagenes_web.outfit_name`) y figura conservada al reentrenar (`proporciones.actualizar(conservar=True)`). Louise con LoRA propia.
- 1.6.226 + APK 2.74 instaladas el 23-12, SIN publicar: la ropa escrita a mano reemplaza el traje (`puente/a_mano.py`) y trece vestimentas «Idol · militar con minifalda» (`escena_catalogo.py`; LoRA a 0,6 como mucho, `TRAJE_ARMADO` en `comfy.py`).
- Entrenar con el programa abierto: no relee `cola.json` hasta reabrirse; `build\entrenar_louise.py` prepara y lanza, y el programa arma la ficha.
- Entrenar sin abrir el programa: dejar el pedido en `datos\entrenamientos\cola.json` y correr `build\entrenar_cola.py` (no va a git): usa `Entrenador` y `finalizar` con `KIF_DATOS`, sin ventana ni código de acceso.
- El código sin guardar de la carpeta principal es una versión anterior de esto mismo: ya está integrado.

## 0. Anterior (23/12/2026): 1.6.220 en la PC y APK 2.72 en `datos\movil`, publicadas en GitHub (v1.6.220)

- Rama `claude/vigilant-swirles-9f87c3`, igual a `main`. Cada publicación (`python compilar.py publicar`) necesita un OK nuevo del usuario.
- **1.6.220 (23-12):** el entrenador mide por separado hasta qué fuerza la LoRA deja cambiar la ropa y el pelo (`entrenador/obediencia.py`, metadata `kif_fuerza_ropa` y `kif_fuerza_diseno`) y el generador usa cada una solo en esos pedidos (`puente/loras.fuerza_cambios`). `medir_loras.py --rehacer` mide las ya hechas sin reentrenar. La 1.6.219 mezclaba las dos: no publicarla.
- **Velocidad:** en las RTX el motor va con `--fast fp16_accumulation` (`puente/motor.py`): 4,2 s por imagen con Anima Turbo contra 5,3. Las muestras del entrenador también en fp16; los pasos de entrenamiento NO (pérdida nan). Anima Turbo, el codificador y el VAE no se comprimen nunca.
- **A mano manda** (`puente/a_mano.py`): copia de la ficha sin lo que choca, tope de fuerza de la LoRA (0,6 otro diseño, 0,8 solo escena, con CFG 1), peso 1,4 e `indoors`/`outdoors`. Mirarlo siempre en imágenes: con los prompts solos parecía bien y la LoRA lo tapaba.
- **Gemini** ayuda en «Refinar idea» por el Worker `kizuna-ia` de Cloudflare (12 s de espera; si está saturado queda el prompt propio).
- **Entrenador:** retoma y reintenta solo, el segundo intento sigue del primero, conserva la LoRA anterior si es mejor, se elige nueva o anterior en PC y APK, y «Renovar solas las LoRA viejas» está activado (hasta tres por noche).
- **Entrenadas solo para Anima:** Laila y Hoshimachi Suisei (nueva, 0,048 contra 0,150). Suou Yuki conserva la anterior: falta que el usuario elija mirando las dos.
- Lululee: esta sesión no hizo el cambio de cuerpo para imágenes de playa y bikini; solo fidelidad de cara, pelo y traje oficial.

## 0. Anterior (23/12/2026): 1.6.216 + APK 2.71 instaladas y publicadas

- `entrenador/entrenar_lora.py`: `diseno_limpio`, `sin_sombra` (`LINEA_SOMBRA`), `color_interior`.
- `puente/personaje_web.py` (nuevo): personajes sin ficha desde Danbooru; `comfy.start` los suma como fichas virtuales.
  `refinador.py`: `_proper_names`, `_loose_name`, `_tag_names`, `ficha_named`. Ruta `/api/prompt/personaje`.
- `refinador.py`: `_ready_tag` (lo ya refinado no se refina otra vez), corte propio del traductor (`_translator_until`) y
  `danbooru_failed`; `personaje_web.py`: `recordar` / `guardado` / `conocida`.
- `windows/entrenamiento.py`: `Entrenador.adornos_a_mano`. Alina Clover reentrenada y puesta. Detalle en PENDIENTES.
- El repo es público: la dirección de Funnel de la PC no se escribe en ningún documento.

## 0. Anterior (22/12/2026): 1.6.215 INSTALADA (sin publicar), adornos chicos y Funnel

- `entrenador/entrenar_lora.py`: `adornos_en` / `adornos_del_diseno` (recortes ampliados ubicados por la cara; piso 0,55 en
  uno y 0,3 en otro); `cobertura_ropa` solo cuenta lo que entra en el encuadre.
- `windows/__main__.py`: `BridgeOnly.buscar_funnel`, con `Connection.funnel_publica` (`windows/ajustes.py`). Funnel activo
  en el puerto 10000 → 8870, con el OK del usuario.
- La publicación de la 1.6.214 salió del commit 14a01e7.

## 0. Anterior (22/12/2026): 1.6.214 INSTALADA, un solo traje y medidas de la ficha (nada subido a GitHub)

- `entrenador/entrenar_lora.py`: `un_solo_traje` (Jaccard de prendas ≥ 0,3 contra las imágenes del usuario o el traje
  más repetido) antes de `ropa_del_diseno`; las prendas de las imágenes del usuario siempre cuentan.
- `puente/gemini_vision.py`: `traje_principal`; `revisar_traje` solo mira y corrige ese traje.
- `windows/entrenamiento.py`: `medidas_de_notas` + `_medidas_de_ficha` (reentreno: las medidas de las notas de la ficha
  a `medidas.json`); en `cuerpo_por_medidas`, una copa a 2 niveles o más de la diferencia busto-cintura se descarta.
- Sin el programa abierto, la cola se corre con `Entrenador` desde un script (ver PENDIENTES).

## 0. Anterior (22/12/2026): 1.6.213, más peso al traje y medidas oficiales

- `entrenador/entrenar_lora.py`: `PESO_DETALLE = 2` (recortes `detalle-*`) y `equilibrar` lleva el diseño oficial a
  `PARTE_DISENO_OFICIAL` (0,5) también sin imágenes del usuario.
- `windows/entrenamiento.py`: `cuerpo_por_medidas` usa la altura (`ALTURA_PETITE` 155, `ALTURA_ALTA` 168); con solo la
  altura, el busto sale de `cuerpo_por_escaneo` y la ficha conserva el suyo.
- Con Anima Turbo (cfg 1) el negativo no actúa: toda corrección de la ficha va en positivo (Lululee: `neck_ribbon,
  white_ribbon` en vez del broche).
- Detalle y lo que falta en PENDIENTES.

## 0. Anterior (21/12/2026): fidelidad contra el arte oficial, 1.6.212 INSTALADA (APK 2.70; nada subido a GitHub)

- `entrenador/entrenar_lora.py`: `MedidorDiseno` mide detalles (WD por partes), colores (Lab por tramos) y proporciones (alto en
  caras) contra el arte oficial de cuerpo entero, separando antes al personaje. `alcanza` y `puntaje_fiel` lo usan.
- El control viejo (CCIP + ropa de WD) daba por fiel una LoRA de 20 pasos con otro traje; el nuevo la rechaza.
- `ropa_falsa`, `colores_prendas`, `sobre_blanco` y `elector` funcionan sin Gemini. `puente/gemini.py`: `responde()`.
- ComfyUI deja abierto el archivo de la última LoRA usada: para reemplazarla, antes `POST /free`.

## 0. Anterior (21/12/2026): el entrenador y Gemini hacen fichas para Anima y para WAI (1.6.211 + APK 2.70)

- `entrenador/entrenar_lora.py --familia anima|checkpoint|ambas`. «ambas» son dos vueltas en el mismo proceso: la de Anima
  deja `resultado-anima.json` por si se corta la segunda; la de WAI va en `resultado["wai"]` y su muestra en `wai/`.
- WAI se entrena a 768 px en fp8 y sin descarga (5,6 GB), tasa 0,0005, con `peso_snr` (min-SNR) y el tamaño de cada imagen
  en la condición de SDXL. Tarda 1,65 s por paso en la RTX 3070 Ti.
- `windows/entrenamiento.py`: `destino`, `guardar_destino`, `destinos`; en `asignar`, `solo_wai` suma la LoRA sin tocar
  la ficha y `info["wai"]` agrega la segunda. Ruta nueva del celular: `POST /api/entrenar/destino`.
- `illustrious_ajuste` de la ficha (sumar, quitar, reforzar, negativo, negativo_ropa) solo actúa con WAI. Lo escriben el
  entrenador (paleta y busto medidos) y `gemini_vision.revisar_wai`. Se vacía al reentrenar la LoRA de WAI.
- La distancia CCIP no ve el traje: una LoRA de WAI de 20 pasos ya daba 0,038. Mirar siempre la muestra.

## 0. Anterior (21/12/2026): fichas para Anima y para WAI / Illustrious (1.6.210 + APK 2.69, instalada; sin subir a GitHub)

- El modelo de la familia `checkpoint` es `WAI-Nsfw-Illustrious-17.safetensors` (Civitai 2883731), en lugar de NoobAI.
- Las LoRA de Anima no sirven en SDXL. Con WAI, el personaje sale por su etiqueta de Danbooru: `puente/para_illustrious.py`
  arma personaje + serie + identidad + ropa y saca el `trigger_word` de las LoRA de Anima.
- Campo `illustrious` de la ficha: en el archivo, vacío = automático; `Library.characters()` lo devuelve ya armado. No
  escribirlo en `personajes.json` salvo para fijarlo a mano: deja de seguir los cambios.
- La lista `loras` sigue siendo una sola; los editores la muestran en dos partes según la familia.

## 0. Anterior (21/12/2026): 1.6.209 instalada y publicada (main + release): respaldo, Real-ESRGAN en la instalación y poses editoriales

**1.6.209 instalada en la PC** (21/12, 05:25, sin UAC; APK sigue en 2.68), publicada con OK del usuario (main + release v1.6.209):
- `windows/instalacion.py`: baja Real-ESRGAN anime con los demás modelos (`MODELOS`, `HASHES`). `PRESCINDIBLES` son los que
  no cortan la instalación si fallan.
- `puente/escena_catalogo.py` y `escena_danbooru.py`: las poses editoriales dicen «for a fashion photoshoot». La palabra
  «portrait» en una pose dibuja una cara gigante al lado del cuerpo: no volver a usarla.
- Respaldo en `D:\Respaldo Kizuna Image Forge\2026-12-21` (fichas, retratos, LoRA en uso y llave de la APK).
- `PENDIENTES.md` rehecho con lo que sigue abierto; lo anterior, entero, en `HISTORIAL.md`. Este archivo pasó de la raíz a
  `traspaso/`.

Lo que falta está en PENDIENTES.

## 0. Anterior (21/12/2026): 1.6.208 + APK 2.68, instalada y publicada (main + release)

«En 4 sobre la cama» con la toma de referencia del usuario (baja desde los pies, plantas al frente, cuerpo entero, mirando sobre el hombro) y adaptada a Escena y Crear (calzado, medias, fondo sin cama, postura y mirada escritas). Detalle en PENDIENTES. Probada con una imagen: sale la toma de la referencia.

## 0. Anterior (21/12/2026): 1.6.206 + APK 2.68, publicada

Integra en `claude/vigilant-swirles-9f87c3` lo que se había compilado sin commit en `build/codex-poses-194` (PC 1.6.195 a 1.6.205): poses «Posando para la foto» editoriales y casuales al azar, «En 4 sobre la cama» corregida y la vista «Toma desde atrás». Compilar siempre desde esta rama (worktree `wizardly-satoshi-635f22`), no desde `build/codex-poses-194`. Falta: verlas en imágenes, push de la rama y main con el OK del usuario.

## 0. Anterior (21/12/2026): 1.6.194 + APK 2.67

**1.6.194 + APK 2.67 (21-12-2026), instalada en la PC, rama subida a GitHub (falta main y la release)**: Yachiho salía elfa y con poco parecido.
- Causa: WD leyó `pointy_ears` y `sharp_teeth` en sus pocas referencias (0 de 32 en Danbooru); Gemini lo avisó y `revisar_muestra` lo vetaba. Ahora `puente/anatomia.py` comprueba los rasgos no humanos antes de cada entrenamiento, nuevo o repetido (12 de 12 personajes bien; sin respuesta de Danbooru no saca nada).
- Calibración: el trazo plano del anime pasaba por quemado y la dejaba en 0,40; ahora también decide CCIP contra lo oficial (`medidor_parecido`).
- «Desde una ficha de diseño» (`desde_hoja`, `_version` sin versión): `detalles.paneles` separa láminas con paneles, sin las vistas en ropa interior; `leer_hoja` lee la letra chica y contrasta con lo oficial.
- Estilo del anime en la muestra, el retrato y la calibración (`--estilo`).
- Ficha viva de Yachiho corregida contra mabotai.jp (temporadas 1 y 2), fuerza 0,80 y retrato nuevo; respaldo `personajes.json.antes-orejas-yachiho`. Sin reentrenar.
- Falta: Falta un entrenamiento real completo con la 1.6.194: la calibración nueva, la opción desde la ficha y Gemini se probaron por partes.
- Falta: De la ficha de Yachiho salen 3 vistas (frente, perfil y busto): la espalda y las expresiones todavía no.
- El usuario probó las dos apps (21-12-2026).

## 0. Anterior (19/12/2026): 1.6.193 instalada + APK 2.66, la versión pedida y «Entrenar con Gemini»

Detalle en PENDIENTES.md. Código: `windows/entrenamiento.py` (`_version`, `_filtrar_gemini`, `_fotos_de`), `puente/nombres.py` (`faltan`, `general`),
`puente/gemini.py` (`para_entrenar`), `puente/gemini_vision.py` (`leer_hoja`, `filtrar`) y `puente/hoja_personaje.py`.

### 1.6.190 (instalada): Escena al pie de la letra

Cambios en `puente/escena.py`, `comfy.py`, `personalidad.py` y `autocontrol.py` sobre la 1.6.189. Detalle y lo que falta en
PENDIENTES.md («Escena al pie de la letra»).

## 0. Anterior (18/12/2026, noche): 1.6.185 a 1.6.187 + APK 2.61, sin subir a GitHub

- **Causa raíz de las LoRA quemadas:** `TrainLoraNode` de ComfyUI 0.47, en multirresolución, entrena con los latentes
  crudos del VAE, sin `process_latent_in`. Corregido en `normalizar_dataset` (`entrenador/entrenar_lora.py`). Las LoRA
  propias anteriores (unas 32) salieron con ese error; reentrenarlas es decisión del usuario.
- Se entrena sobre `anima-base-v1.0` y se prueba con Turbo v1.1. El usuario eligió las imágenes de Base como las más
  fieles. Con imágenes del diseño pasadas por él: 700 pasos, y la ficha se rehace según ellas.
- **Imágenes del diseño** en Entrenar → Automático (PC y APK), hasta 12. Entran como `referencia-usuario-…`.
- La calibración mide solo la figura (`figura_de`): un fondo negro contaba como personaje y bajaba la fuerza.
- Una hoja leída por OCR completa la ficha, no la reemplaza (`completar_hoja`).
- **Gemini para todos:** Worker de Cloudflare `kizuna-ia` (código en `nube/kizuna-ia/`, dirección en
  `puente/gemini.py`). La clave es el secreto `GEMINI_API_KEY`, cargado por el usuario; los topes diarios van en el KV
  `kizuna-limites`. Se despliega pegando `worker.js` en el editor de Cloudflare. No tocar `alerta-redsos-ia`.
- Las claves gratuitas no tienen cupo del buscador de Google: el programa busca en DuckDuckGo y le pasa los resultados.
  El modelo Flash a veces queda colgado; a los 35 s contesta Flash-Lite.
- **Snow Miku 2027 (ficha `59bc677069ac`)**: LoRA de la prueba t3 (700 pasos, 74 imágenes), fuerza 1,0, elegida contra
  otras tres. La ficha se ajustó a mano: `(two_side_up:1.3), (short_twintails:1.2)` para las coletas cortas y sin
  `animal_ears`. Los pasos nuevos (9,5 vistas por imagen, tope 1000) no se probaron en un entrenamiento completo.
  Más pasos con pocas imágenes (800 con 50) salió peor. Sobre fondo blanco puede aparecer un copyright falso.
- **18-12-2026 (noche), sin publicar**: PC 1.6.189 instalada y APK 2.64 en `datos/movil`. «Reentrenar» en Entrenar
  (`windows/reentrenar.py`, `Entrenador.reentrenar`, rutas `/api/entrenar/reentrenables` y `reentrenar`), «Pulir con
  Gemini» en Crear (`puente/gemini_pulido.py`: compara después de mostrar la imagen y refuerza en las siguientes; no
  depende del autocontrol) y tono nuevo de avisos (`raw/aviso_kizuna.wav`, +4 dB, canales `_tono4`).
- **GitHub**: la release v1.6.187 quedó en BORRADOR (Latest sigue siendo la 1.6.184) y `main` llega a `7eb34e2`. Marcos
  pidió no subir nada más hasta probar las dos apps.
- Reentreno automático completo probado con Shirai Kuroko (900 pasos, fuerza 1,0, 35 min, 16 de ellos buscando imágenes):
  pelo y pose con más carácter, pero piel más oscura y brazalete sin emblema. La anterior está en
  `datos/entrenamientos/respaldos`; las fichas de antes en `datos/personajes.json.antes-reentreno`.
- La dirección del Worker muestra «davidconde36»: avisarle al usuario antes de subir al repo público.

## 0. Anterior (18/12/2026, 19:33): 1.6.184 + APK 2.60, en `main` y con release publicada

- Gemini asiste a todo el entrenador: búsquedas por ronda, etiquetas mirando el diseño oficial y comparación de la
  muestra con ese diseño para corregir la ficha (`puente/gemini.py`, `puente/gemini_vision.py`).
- Clave en Ajustes (PC y celular). Recibe el nombre, las imágenes de referencia y la muestra; nunca lo generado.
- Falta la clave del usuario para probarlo de verdad.

## 0. Anterior (18/12/2026, noche): 1.6.183 + APK 2.59, instaladas, sin subir a GitHub

- Unida la rama `claude/tender-albattani-h29qay` (sesión en la nube, su «1.6.181») con la 1.6.182 de esta PC.
- «Hatsune Miku Snow 2027» encuentra `yuki_miku_(2027)` en vez de toda Miku. Ventana «¿Cuál es el personaje?» con las
  opciones de Danbooru y, si hay clave, de Gemini (`datos\gemini.json`, se carga en la PC). La web y Pinterest buscan
  también por sinónimos.
- APK 2.59: la misma elección en Entrenar (por nombre y por video), con `POST /api/entrenar/nombres`.
- Gemini también aporta imágenes: baja las de las páginas que encuentra (`fuentes_extra.gemini_images`), con el filtro
  del etiquetador y CCIP. Falta que el usuario cargue su clave y probar una búsqueda real.
- Corregido al unir: las fotos de ejemplo de Danbooru no cargaban (`character_image` solo aceptaba AniList).

## 0. Anterior (18/12/2026): 1.6.182 + APK 2.58 instaladas, sin subir a GitHub

- «Servicios en segundo plano» (`segundo_plano/activo`, activada de fábrica; casilla en el setup y en Ajustes) decide el
  puente: activada, queda siempre activo, también al iniciar Windows (tarea «Kizuna Image Forge (puente)»);
  desactivada, se cierra con el programa y nada arranca con Windows.
- Con la opción activada, el puente solo se apaga con el botón de encendido (PC o celular) y «Apagar también el puente
  móvil» marcado.
- El inicio del programa con Windows va aparte y viene desmarcado.
- Revisados todos los Ajustes y el asistente de configuración; lo corregido está en PENDIENTES.md.
- Probada en esta PC de punta a punta. Falta publicar la release (notas en `instalador/notas/1.6.182.md`), con el OK del
  usuario; instalar la APK 2.58 en el celular; y ver el arranque tras un reinicio real.

## 0. Anterior (18/12/2026): 1.6.180 instalada y en GitHub

- **PC 1.6.180**, instalada a las 11:49 por el actualizador. **APK 2.57** en `datos\movil`.
- **GitHub:** `main` y `claude/vigilant-swirles-9f87c3` iguales, con la 1.6.180 y este archivo.
- **Qué trajo la 1.6.180 (entrenador):**
  - `entrenador/segmentar.py` (anime-seg, en CPU): si en una imagen hay otra persona, recorta cada figura y CCIP elige
    la del personaje.
  - El entrenamiento por video suma lo oficial (Danbooru, otras fuentes, web oficial, trajes, medidas), hasta la mitad
    de los fotogramas.
  - Mide el busto de la muestra contra el del diseño y corrige la ficha si no coincide.
  - La galería CCIP aprende primero lo más fiel, recortado a su figura.
- **Entrenada hoy:** Hatsune Miku Snow 2027, desde un video y con el código de la 1.6.179. Fidelidad 0,078 (fiel hasta
  0,12), ropa del diseño 71 %, fuerza 0,45. Con ella hay 137 fichas vivas.
- **Falta:** un entrenamiento completo con el código de la 1.6.180 y ver que la ficha reciba `cuerpo`.

## 0. Anterior (18/12/2026): 1.6.179 y 1.6.178

- **1.6.179:** el entrenador por video fallaba con el error 403 de YouTube, que es intermitente. Ahora actualiza yt-dlp
  si tiene más de 7 días y reintenta hasta 4 veces.
- **1.6.178:** el puente móvil queda encendido al cerrar, salvo con «Apagar también el puente móvil» marcado. La tarea
  de inicio con Windows se vuelve a crear si falta: había desaparecido y, tras reiniciar, el puente quedaba apagado.

## 0. Anterior (12/12/2026): cierres del programa (1.6.175 a 1.6.177)

- **Causa:** access violation al terminar uno de los hilos que el puente abría por cada pedido, con `RTSSHooks64.dll`
  (RivaTuner) inyectada en el proceso.
- **1.6.175:** el puente atiende con hilos fijos.
- **1.6.176:** `windows/guardian.py` relanza el programa si se cae (registro en `datos\guardian.log`, freno de 3
  relanzamientos en 15 min).
- **1.6.177:** el setup excluye el programa y el motor del hooking de RivaTuner (`instalador/rivatuner.ps1`).
- **Falta:** comprobar el guardián en una caída real y que RivaTuner ya no se inyecte.

## 1. Qué es

Programa para Windows que genera imágenes anime en la propia PC, con app para Android. Usa ComfyUI con Anima,
Illustrious y NoobAI-XL. Incluye:

- fichas de personaje con retrato, prompt y LoRA;
- Escena (pose, cámara, vestimenta, fondo), ControlNet y lotes;
- galería con editor;
- entrenador de LoRA propio.

| Parte | Tecnología | Carpeta |
|---|---|---|
| Programa de PC | Python 3.12 + PySide6, empaquetado con PyInstaller | `windows/` |
| Puente para el celular y lógica compartida | HTTP en TCP 8870, búsqueda en UDP 8871 | `puente/` |
| Entrenador, identificador y autocontrol | Corre con el Python del motor | `entrenador/` |
| Motor | ComfyUI portable, puerto 8188 | `motor/` (fuera de git) |
| App de Android | Java nativo, sin Gradle ni librerías | `android/` |
| Instalador | Inno Setup 6, como administrador | `instalador/` |

## 2. Dónde está cada cosa

| Qué | Dónde |
|---|---|
| **Código vigente** | `F:\Kizuna Image Forge\build\kif221` (worktree, rama `claude/version-1.6.223`) |
| Programa instalado | `F:\Kizuna Image Forge` (`KizunaImageForge.exe`), que también es la carpeta principal del repo |
| GitHub | `https://github.com/marcoscd2203/kizuna-image-forge` (**público**) |
| Página web | carpeta `docs/` (GitHub Pages): lo que se pone ahí queda publicado |
| Datos vivos | `F:\Kizuna Image Forge\datos` (fuera de git) |
| Fichas vivas | `datos\personajes.json` y `datos\retratos` |
| Fichas semilla del instalador | `fichas/personajes.json` y `fichas/retratos` del repo |
| Datasets y entrenamientos | `datos\datasets` y `datos\entrenamientos` (`registro.log`, `resultado.json`, `muestra.png`, `retrato.png`) |
| Modelos del entrenador | `datos\herramientas\modelos` (anime_seg, camie, caras_yolo, ccip, eva02, WD v3) |
| Modelos y LoRA de ComfyUI | `F:\Kizuna Image Forge\motor\ComfyUI_windows_portable\ComfyUI\models` |
| Galería | `…\ComfyUI\output\AnimeStudioNuevo` (conserva el nombre viejo) |
| Setups compilados | `dist\windows` del worktree |
| SDK y JDK de Android | `F:\Herramientas\android-sdk` y `F:\Herramientas\jdk` |
| **Llave de firma de la APK** | `build\android-dev.jks` del worktree vigente y copia en `F:\Kizuna Image Forge\build` (fuera de git; ver abajo) |
| Registro de versiones | `F:\Kizuna Image Forge\.git\kizuna-versiones.json`, común a todos los worktrees |
| Respaldo de personajes y llave | `D:\Respaldo Kizuna Image Forge\<fecha>` (fuera de F: y de la nube) |
| Memoria de Claude | `C:\Users\MARCOS\.claude\projects\F--Kizuna-Image-Forge\memory\` y copia en `traspaso\memoria-claude\` (esta carpeta, fuera de git) |

Tres trampas:

- **La carpeta principal no sirve para compilar.** Su `main` local quedó en la 1.6.108, con fichas y retratos sin
  commitear. Su `PENDIENTES.md` también es viejo: vale el del worktree. Su `.gitignore` no excluye `datos/`: nunca
  `git add -A` ahí.
- **La llave de firma no se puede perder.** Con otra llave los celulares no pueden actualizar la app. La copia de
  `F:\Kizuna Image Forge\build` había desaparecido y se repuso el 18/12. Desde el 21/12 hay otra en el respaldo de D:. No
  usar `--llave-nueva`.
- **El respaldo es una foto del día.** No se actualiza solo: rehacerlo después de entrenar o corregir varias fichas.

## 3. Reglas de trabajo (del usuario, obligatorias)

**Comunicación**
- Todo en **español con voseo**, también los avances cortos entre herramientas.
- Al empezar cada sesión: comprobar local, GitHub y nube (Remote Control) y mostrarlo en una tabla corta. El hook
  `~\.claude\hooks\kizuna_conexion.py` ya informa local y GitHub.

**Pruebas e instalación**
- Pruebas, compilaciones e instalaciones **en segundo plano, sin ventanas ni sonidos** (Qt en `offscreen`). Lo que solo
  se puede probar a la vista se anota en `PENDIENTES.md`.
- Antes de compilar: mirar la versión instalada, la APK publicada y las otras ramas. Nunca bajar de versión.
- **No instalar con la GPU ocupada** (entrenamiento, cola o generación).
- Instalar con `--sin-publicar --instalar`: no pide UAC. Nunca con `Start-Process -Verb RunAs`.
- El programa y el setup van como administrador, con la regla del Firewall.
- Después de instalar, revisar `Instructivo.html` de la carpeta principal: el setup lo pisa. La fuente es
  `instalador/instructivo.html`.

**GitHub**
- Primero instalar y verificar en la PC; después subir, y **solo con el OK del usuario**.
- `compilar.py setup` sin `--sin-publicar` **sube a `main` y publica la release**.
- La última release pública es la 1.6.209 (21/12/2026). La v1.6.187 quedó en borrador.

**Fichas y LoRA**
- Corregir un personaje es editar su ficha viva, con respaldo. Subir versión o reentrenar, solo si es muy necesario.
- Si la misma falla puede repetirse en otras fichas, va programada en la app (autocontrol, entrenador, lector de hojas).
- Los ajustes van en `positivo` **y** en `danbooru`: el prompt se arma con `danbooru`. También en la semilla y en el
  `ficha-usuario.json` del dataset.
- Contrastar con el arte oficial y el anime antes de rehacer una ficha.
- Cara y pelo en `positivo`; el traje completo en `ropa`, para que Escena pueda cambiarlo.
- Nonoka Miyanaga, Miyako Fuji, Yuki (Animates) y Cissia quedan sin personalidad por decisión del usuario.
- Antes de borrar texto de las notas, ver qué lo lee: «Rutina ·» y «Expresiones ·» los usa la Escena.

**Registro**
- Actualizar **siempre y sobre la marcha** este archivo, `PENDIENTES.md` y la memoria, sin que el usuario lo pida.
  `PENDIENTES.md` lleva el detalle de cada paso; este archivo, la versión, la rama, las rutas, las reglas y lo que sigue.

## 4. Comandos de uso diario

Desde el worktree vigente:

```powershell
python compilar.py setup --sin-publicar --instalar
```

Compila la APK y el programa, y lo instala sin UAC cuando la GPU queda libre. Otros destinos:

```powershell
python compilar.py instalar
```

```powershell
python compilar.py android
```

`instalar` instala lo ya compilado. `android` compila solo la APK y la deja en `datos\movil`.
`python compilar.py publicar` sube la release: solo con el OK del usuario.

Abrir el programa si está cerrado:

```powershell
schtasks /run /tn "\Kizuna Image Forge"
```

Un `Start-Process` desde las herramientas de Claude muere al terminar el comando y deja al celular sin puente.

Desde el 18/12 el usuario dejó desmarcado el inicio del programa con Windows: esa tarea no existe, el comando de arriba
falla y no hay que recrearla. Desde la 1.6.181 queda el puente (`schtasks /run /tn "\Kizuna Image Forge (puente)"`) y el
programa se abre desde el celular o a mano.

Versiones: PC en `windows/version.py`; APK en `android/AndroidManifest.xml` (`versionCode` y `versionName`). Notas de la
release en `instalador/notas/<versión>.md`. Un worktree nuevo necesita el enlace `motor` a `F:\Kizuna Image Forge\motor`.

**Entrenar a mano** (`entrenador/entrenar_lora.py`, con el `python_embeded` del motor): pasar siempre
`--marca "F:\Kizuna Image Forge\datos\entrenando.json"` y `--log` con el mismo archivo al que va la salida. Sin eso, la
PC y el celular no ven el entrenamiento.

**Si algo falla**, mirar en `datos\`:

| Registro | Para qué |
|---|---|
| `errores.log`, `errores-graves.log` | Errores del programa. Los encabezados sin texto debajo son arranques, no fallas |
| `puente.log` | Pedidos del celular |
| `comfyui.log` | Motor |
| `guardian.log` | Relanzamientos (no existe si nunca hubo) |
| `actualizaciones\traspaso.log`, `actualizaciones\setup.log` | Instalaciones |
| `%LOCALAPPDATA%\CrashDumps` | Volcados de cierres |

## 5. Mapa del código

| Tema | Archivos |
|---|---|
| Ventana principal, Crear, Catálogo, Galería | `windows/__main__.py`, `crear.py`, `catalogo.py`, `galeria.py`, `visor.py`, `editor.py` |
| Entrenador: preparación, cola y fichas | `windows/entrenamiento.py` (núcleo), `windows/entrenar.py` (página) |
| Entrenamiento de la LoRA | `entrenador/entrenar_lora.py` |
| Datasets | `entrenador/video_dataset.py`, `imagenes_dataset.py`, `capturas_oficiales.py`, `segmentar.py` |
| Identificar personajes | `entrenador/identificar_imagen.py`, `galeria_ccip.py`, `windows/identificar_web.py` |
| Autocontrol, caras y 2K/4K | `entrenador/autocontrol.py`, `puente/autocontrol.py`, `retocar_caras.py`, `reescalar.py` |
| Servidor del celular | `puente/__main__.py` |
| Generación en ComfyUI | `puente/comfy.py` (`ficha_al_dia` pasa las correcciones de la ficha a la sesión de Crear) |
| Fichas | `puente/biblioteca.py`, `hoja_personaje.py`, `medidas.py`, `personalidad.py`, `mejorar_fichas.py`, `diseno_anime.py` |
| Escena | `puente/escena.py`, `escena_catalogo.py`, `escena_danbooru.py` |
| Prompts | `puente/refinador.py`, `danbooru.py`, `etiquetas.py`, `frases.py` |
| Actualizador, instalación y limpieza | `windows/actualizador.py`, `instalacion.py`, `guardian.py`, `limpieza.py` |
| App de Android | `android/src/studio/nuevo` |
| Mediciones del identificador | `pruebas/banco_identificador.py`, `pruebas/banco_serie.py` |

## 6. Datos que costó averiguar

- **Lentitud al generar:** venía de los reintentos del autocontrol y del retoque de caras, no del reescalado. Por imagen:
  base ~10 s, retoque ~11 s por cara, autocontrol ~7 s. «Nitidez» suma ~26 s y está apagada por defecto.
- **Turbo usa CFG 1:** el negativo no actúa. Si la LoRA dibuja algo igual, hay que bajarle la fuerza.
- **Las LoRA de fan art agrandan el busto:** se corrige con las medidas oficiales y peso en la ficha (`small_breasts` o
  `medium_breasts` en el positivo y las tallas mayores en el negativo).
- **Una hoja de personaje puede no ser oficial:** la de Suou Yuki traía otro uniforme que el anime.
- **AniList** limita las consultas a 30 por minuto.

## 7. Qué sigue

**Para probar a la vista (el usuario)**
- Imágenes nuevas de Yuki, Lisa Imai, Yukina, Alina Clover y Taki Shiina con las medidas corregidas.
- Que las expresiones y las rutinas («Rutina» / «Desprevenida») salgan fieles, y que sin ellas no aparezcan los objetos
  del personaje.
- En el celular: deslizar en el visor, que abra en la última imagen, y conectarse con el programa cerrado en la PC.

**Para hacer**
- Un entrenamiento completo con el código actual (calibración con CCIP, «Desde una ficha de diseño» y Gemini).
- Decidir el reentreno de las ~32 LoRA anteriores a la 1.6.185.
- Poner al día la carpeta principal sin perder las fichas y retratos sin commitear. Ante un conflicto de fichas, manda
  la biblioteca viva.

El resto está en [PENDIENTES.md](../PENDIENTES.md). Las casillas de `HISTORIAL.md` no valen como tareas.

## 8. Memoria de Claude

El índice es `MEMORY.md`, en la carpeta de memoria de la tabla 2; `estado-del-proyecto.md` dice qué rama y versión valen. Con
otra cuenta en esta misma PC la carpeta sigue ahí. La copia de `traspaso\memoria-claude\` está fuera de git porque el repo es
público: para otra PC hay que llevarla a mano.


## Entrenador · PC 1.6.283 instalada (140c506), validación visual pendiente

Al reentrenar se vuelve a consultar el perfil web. Los reintentos conservan fuentes, rasgos, trajes y medidas por campo. Gemini, si está habilitado, también puede completar fichas sin detalles o trajes documentados. El informe distingue las comparaciones pendientes por nombre de traje. Antes de dar por validada la fidelidad visual, comparar una muestra real con las láminas de referencia. Las pruebas simuladas no evalúan la calidad de la imagen.

- Revisión instalada en PC 1.6.287 (aaff794). Se separó el sorteo del traje del de la pose y se quitó la acción de baile del traje árabe cuando se elige pose. Cruce de 591 opciones de ropa por 448 poses con semilla 77, ficha de prueba y trajes alternativos simulados. Las diferencias restantes corresponden a falda y calzado. Falta verificación visual.

- Vestimenta instalada en PC 1.6.287 (aaff794). Se sumaron 36 vestidos cortos escotados a los 12 existentes. El selector aleatorio incluye los 48. Prueba de prompts de Anima Turbo con 448 poses y 49 opciones incluido el sorteo, semilla 77. Queda validar imágenes.
