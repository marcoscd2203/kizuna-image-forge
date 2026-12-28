# Pendientes de desarrollo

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


## 28-12-2026 · 1.6.293 instalada y APK 2.99: respaldo en GitHub desde la PC y el celular

- [x] `puente/respaldo.py`: compara por tamaño y SHA-256, sube solo LoRA nuevas o distintas y restaura las que faltan. También las opciones de Escena y las claves cifradas. Rutas `/api/respaldo`; tarjeta «Respaldo en GitHub» en Ajustes de la PC y de la APK.
- [x] La LoRA nueva se sube y se verifica antes de sacar la anterior; una dañada no pisa la copia buena; no sube nada si el repositorio no es privado. Lo reemplazado al restaurar va a la Papelera.
- [x] Probado contra GitHub simulado (8 pruebas) y contra el real: 66 idénticas, 11 propias sin subir (1,4 GB) y 98 de Civitai (11,9 GB, solo si se marca la casilla).
- [x] 1.6.293 instalada en la PC (`7c375a1`) y APK 2.99 en `datos/movil`. Publicada en GitHub con los archivos verificados. No se probó en un teléfono.
- [x] Limpieza pedida por el usuario, 8,75 GB: instaladores 1.6.289 a 1.6.291, Anima Aesthetic (se vuelve a descargar desde el asistente) y las 33 LoRA de `datos/entrenamientos` (3 idénticas a las en uso y 30 versiones anteriores, sin otra copia).
- [x] Borradas las 17 LoRA que ninguna ficha usa. Las 11 propias quedaron verificadas en GitHub (77 en total) y vuelven con «Restaurar LoRA»; las otras 6 eran de Civitai.
- [x] Segunda limpieza: recortes `caras` y `figuras` de los entrenamientos terminados (se rehacen al reentrenar), instalador 1.6.292 y temporales de otras sesiones en C:.

## 28-12-2026 · 1.6.292 instalada: generar más rápido y 100 rockeras más

- [x] Autocontrol ya abierto (`puente/ayudante.py`, `entrenador/autocontrol.py --servir`): carga los modelos mientras se dibuja, atiende toda la tanda y se cierra a los 90 s sin trabajo o si empieza un entrenamiento. Si no arranca, abre un proceso por imagen como antes. No leer la entrada en un hilo: en Windows cuelga la carga de numpy y el cierre.
- [x] Retoque de caras con 6 pasos en vez de 10 (Turbo): 5,5 a 2,9 s por cara, igual a la vista en 5 personajes.
- [x] Medido por el camino completo, 12 personajes con poses, expresiones y lugares distintos: 211,0 a 163,7 s en total; una imagen sin correcciones, 9,7 a 6,4 s. Lo que más pesa ahora son las correcciones (unos 8 s por reintento).
- [x] Vestimenta: 100 rockeras más con escote y minifalda (heavy metal, punk y más de 30 géneros). Todas en «Casual rockera con minifalda (aleatorio)», que pasa de 30 a 130.
- [x] Gemini como revisor de anatomía: descartado. Vio 4 de 4 fallas hechas a propósito y no dio falsas alarmas en 26 imágenes, pero no vio la única falla real (un pie que faltaba) y tarda de 3 a 40 s. No se sumó.
- [x] 1.6.292 instalada en la PC (`9798622`) y publicada en GitHub (`f0d8259`), con los archivos verificados. APK 2.98 sin cambios.

## 28-12-2026 · 1.6.291 instalada + APK 2.98: la app corrige sola y recupera sus claves

- [x] Autocontrol: detecta que falta el lugar o la vestimenta pedidos y copias del personaje sin cara a la vista, y rehace la imagen reforzando eso mismo. Nunca quita ni cambia nada del prompt (`conserva_lo_pedido`). Lo de una escena no se le pega a la ficha.
- [x] Las imágenes sexuales quedan afuera del control nuevo.
- [x] La PC y el celular muestran «Corregida sola: …» en los datos de la imagen.
- [x] Probado con el motor: una imagen arruinada a propósito se detectó y se rehizo bien en 32 s. Sin falsas alarmas en las 86 imágenes de la galería que pasan por este control.
- [x] Claves de Gemini y Civitai en una copia cifrada que el programa abre solo (`puente/boveda.py`, `datos/secretos.kif`). Pruebas: `test_boveda.py`, `test_autocorreccion.py`. 565 aprobadas, 5 omitidas.
- [x] Detectores de DeepGHS probados y descartados (28-12-2026), solo con imágenes no sexuales. Cuerpos (`person_detect_v1.3_s`): marcó de más 15 de 165, casi todo reflejos, pósteres y siluetas. Manos (`hand_detect_v1.0_s`): 3 o más en 17 de 273, y en las revisadas eran reflejos o confusiones (una charretera, flores, una zanahoria). Redibujar 10 manos de cerca no las mejoró y tarda unos 5 s cada una. No quedaron en el programa.
- [ ] Manos y extremidades deformes: sin solución confiable, ni local ni con Gemini (medido).
- [x] 1.6.291 instalada en la PC (`a2b2ead`) y APK 2.98 compilada en `datos/movil`. Sin publicar en GitHub: la release sigue en la 1.6.290.
- [x] Respaldo privado en GitHub (`kizuna-image-forge-privado`): firma de la APK, biblioteca, material de entrenamiento, memoria e historial. Las 66 LoRA propias (7,4 GB) se están subiendo a su release `loras`.
- [x] WAI, ControlNet Canny y la rama `claude/en-que-quedamos-610438` borrados por pedido del usuario.

## 28-12-2026 · 1.6.290 instalada: rockeras, poses de foto y limpieza del disco

- [x] Vestimenta: 30 «Casual · Rockera» con minifalda y escote, con su sorteo «Casual rockera con minifalda (aleatorio)» (`92725a3`).
- [x] «Posando para la foto (aleatoria)»: 40 poses más, 153 en total, en Pose y en Contexto (`a79ace6`). Prueba en `pruebas/test_poses_foto.py`.
- [x] 1.6.289 (`694dd8b`): 36 vestidos cortos escotados más, 84 en total. Incluye la 1.6.288 («Acostada...» literal con cualquier vestimenta, `20dac70`).
- [x] Cruce de prompts de las rockeras y las poses con todas las opciones de Escena: ninguna anula las demás. Excepciones previas: la pose reemplaza la acción de un fondo o un traje, el calzado no se pide en primeros planos ni junto con pies descalzos, y «Bañándose» con ropa no pide desnudo total.
- [x] 553 pruebas aprobadas, 5 omitidas; `test_capa_directa` no corre en ese Python porque falta `torch`.
- [x] Limpieza pedida por el usuario: se borraron las copias de trabajo viejas (`kif221`, `kif268`, `kif281`, `kif-pose-v` y las demás), `kif-fuentes`, `dist` de la raíz y 30 ramas locales. Queda solo `build/kif282`. Lo que este documento cuente más abajo de esas carpetas es historia.
- [ ] Validación visual de vestidos, rockeras y poses: no se generaron imágenes.

## 28-12-2026 · Trajes agregados y Escena

PC 1.6.286 instalada (f5ba3c9). Escena aplica las mismas reglas de chaqueta y peinado a los trajes agregados a Vestimenta y a la ficha. Pasaron 38 pruebas, incluida la comparación de etiquetas en las nueve categorías restantes. Pendiente la comprobación visual con Anima Turbo.

## 28-12-2026 · 1.6.285 instalada: trajes agregados fijos en Vestimenta

- [x] Los trajes que «Agregar un traje» suma a Vestimenta quedan fijos, como los del catálogo: sin ✎, en los sorteos y recuperables con «Restaurar».
- [x] Los cinco que ya estaban pasaron solos, con las mismas prendas. Fichas y demás opciones sin cambios.
- [x] Respetan Escena igual que los del catálogo, comprobado en el prompt final con las diez categorías a la vez.
- [x] Código `b914a73` y `3e45a86`. 544 pruebas aprobadas, 5 omitidas; `test_capa_directa` no corre en ese Python porque falta `torch`.
- [ ] Validación visual: generar imágenes con un traje agregado y distintas escenas.
- [ ] «Conjunto con falda 2» sigue incompleto: volver a agregar su imagen lo completa.

## 27-12-2026 · 1.6.284 instalada + APK 2.97: «Agregar un traje»

- [x] Muestra cada paso y el resultado de cada prenda: agregada (comprobada en lo guardado), incluida en otra o no agregada, con el motivo.
- [x] Gemini ayuda si está disponible. Si no, decide el entrenador solo y dice por qué. Una pausa por una falla anterior ya no lo deja afuera.
- [x] El entrenador mira la imagen entera, al personaje recortado y torso, cintura y piernas de cerca.
- [x] No repite un traje que ya existe, completa uno del usuario al que le faltaban prendas y dice el nombre de la opción en Vestimenta.
- [x] Código `763a66d`. 356 pruebas aprobadas; `test_capa_directa` no corre en ese Python porque falta `torch`. Fichas y Vestimenta sin cambios tras instalar.
- [ ] Instalar la APK 2.97 en el celular y mirar la pantalla nueva (compilada, sin probar en un equipo).
- [ ] Sin Gemini puede errar detalles del calzado: a unas sandalias les sumó «high heels».
- [ ] Probar imágenes con varios personajes, de espaldas y con fondo dibujado. Solo se probaron cinco, de un personaje.

## 27-12-2026 · 1.6.282 instalada localmente

- Integración ca1d297 en build/kif282. Incluye los cambios de 1.6.280 y 1.6.281. No se publicó en GitHub.
- 514 pruebas pasaron, 6 omitidas. Se probaron los prompts de 2581 opciones y los 10 selectores generales con Anima Turbo. Pendiente la validación visual exhaustiva.
- Se verificaron 161 fichas, 844 trajes alternativos, 586 opciones de vestimenta y 19 diseños de la colección de lencería. Los archivos de fichas y opciones personalizadas conservaron sus huellas.

## 27/12/2026 · Escena

- [x] 1.6.280 instalada en segundo plano el 27/12/2026. Código `340bd36` en `build/kif268`. «Acostada...» recupera el gesto de la mano con Lencería sensual, incluidos los 19 diseños y la opción aleatoria. Se comprobó el prompt final sin reintroducir la falda del uniforme. 121 pruebas aprobadas, una omitida. Pendiente la validación visual. Setup local sin publicar.

## 27/12/2026 · Nueva compilación

- [x] 1.6.279 instalada el 27/12/2026 en segundo plano. Recompilación de 1.6.278 con las mismas mejoras contra duplicados y viñetas, sin cambios de lógica. Código `abbd669` en `build/kif268`. Pasaron 30 pruebas. Queda pendiente la validación visual. Setup local sin publicar.

## 27/12/2026 · 1.6.278 instalada

- [x] Filtro final de vistas repetidas y viñetas. Evitar un perfil automático con cámara vertical. Verificado el grafo de 161 fichas.
- [ ] Comparar renders con una sola figura y con grupos. Revisar duplicados invertidos en el borde y cuadrículas.

## 27/12/2026 · Escena 1.6.277

- [x] Versión 1.6.277 instalada en segundo plano el 27/12/2026, APK 2.94. Setup local sin publicar en GitHub. Fuentes vigentes en `build/kif268`, rama `integracion/escena-1.6.273`, código `f3f9c73`. La raíz de instalación conserva fuentes antiguas.
- [x] Verificados los selectores de vestimenta y pose, y una escena con las diez categorías.
- [ ] Validar visualmente con semilla fija, distintas LoRA y trajes largos, poses sentadas y acostadas. Comparar manos, pies, ropa, expresión y encuadre.

## 27-12-2026 · 1.6.281 + APK 2.96: auditoría completa (pedido del usuario)
- Rama `claude/version-1.6.281` (`build/kif281`), desde la 1.6.272. Terminada la auditoría que Codex dejó cortada a las 21:03 en `build/kif268` (su carpeta quedó como estaba).
- [x] «Sortear una vez» (`escena.shuffle_once`, `/api/escena/sortear`): opciones concretas, iguales en PC y APK. `pruebas/test_sortear_una_vez.py`.
- [x] Traídos de Codex: pose antes que la ropa (1.6.276), pose + gesto + expresión + luz (1.6.277), composición única (1.6.278), vestidos cortos y traje de Navidad.
- [x] `marco_blanco` usaba NumPy sin importarlo: esa revisión del entrenador fallaba siempre.
- [x] Los selectores de Escena en la PC mostraban el final de los nombres largos.
- [x] «Masturbing» y «Anime Girl Masturbating» entraban en los sorteos.
- NO se trajeron de la 1.6.273 a la 1.6.280 la pose «Acostada...», las otras poses y el fondo explícitos ni las colecciones de lencería: se aplican a cualquier ficha y hay personajes de secundaria.

## 27-12-2026 · 1.6.272: la conexión por internet ya no se reinicia sola
- [x] `Reparador._abre` probaba con el DNS de Windows, que en una PC con Tailscale da la dirección interna (el conector es `FunnelOnly` y ahí no atiende): 43 reinicios en un día, uno cada 21 minutos. Ahora pregunta afuera (1.1.1.1 y 8.8.8.8 por HTTPS) y entra por la IP pública; si no puede preguntar, no reinicia.
- [ ] Comprobar que no vuelva a reiniciarse: `python -m puente.registro errores`.

## 27-12-2026 · 1.6.271 + APK 2.94: sin depuración inalámbrica (pedido del usuario)
- [x] Fuera `PorPC.java`, `puente/instalar_adb.py`, `/api/movil/instalar` y el interruptor de Ajustes. `Actualizador.java` quedó idéntico al de la APK 2.87. No volver a sumarla.
- [ ] Confirmar en el teléfono la 2.94: que aparezca el instalador y que Crear muestre los modelos.

## 27-12-2026 · 1.6.270 + APK 2.92: se quitó WAI (pedido del usuario)
- [x] La APK 2.91 dejaba Crear sin modelos: `cargarModelos` esperaba tres respuestas y, sin ControlNet, llegan dos. Corregido en la 2.92, con prueba.
- [x] Fuera de la app WAI / Illustrious y ControlNet Canny (no funciona con Anima): Crear, fichas, Personaje express, Ajustes, Entrenar, galería, visor y APK. `pruebas/test_solo_anima.py`.
- [x] Anima no cambió: 322 pedidos (161 fichas, con y sin Escena) idénticos a los de la 1.6.269.
- [ ] Archivos sin uso en la carpeta de ComfyUI: el modelo WAI (6,46 GB), su ControlNet (2,33 GB) y ocho LoRA de Illustrious / WAI. Borrarlos solo con el OK del usuario; ocho fichas nombran esas LoRA.
- [ ] Queda código interno que ya no se alcanza: `--familia checkpoint` en `entrenador/entrenar_lora.py` y el modo «solo etiquetas» de `puente/escena.py` (lo usan pruebas).
- Todo lo de WAI anotado más abajo queda sin efecto.

## 27-12-2026, 07:55 · 1.6.268 instalada (sin publicar): lo de Codex terminado
- [x] Poses de Escena fieles a su nombre en Anima Turbo (una rodilla, laptop, dos manos, estiramientos, flotar en el agua o en el aire). Suite: 503 pasaron. Pintadas: flotando, flotando en el agua y estiramiento lateral; las demás variantes, solo por prompt o por Codex.
- [x] Ropa de Escena sin que vuelva el traje de la ficha (1.6.267, de Codex).
- [ ] Opciones con nombre distinto y prompt idéntico (por ejemplo «Cuerpo completo» y «Cuerpo entero»): `build/comparar.py`.
- [x] 1.6.269: el estiramiento lateral dibujaba a veces un tercer brazo (pedía brazo arriba, mano en la cadera e inclinarse a la vez). Con la descripción nueva, 6 de 6 semillas bien (`build/brazo.py`). Publicación en GitHub pedida por el usuario: 1.6.268 y 1.6.269 hechas.

## 26-12-2026, 21:50 · 1.6.262 instalada (sin publicar) y Ayumu en marcha
- **Instalada la 1.6.262** (21:48, 160 fichas intactas, suite completa: 406 pasaron). Trae todo lo «programado, sin instalar» de la sección de abajo y además:
  - `onnx_placa.turno`: el entrenador leía su propia marca `entrenando.json` como si la placa estuviera ocupada, y toda su preparación y sus medidas iban por el procesador (Shizuku: 211 de 943 s; Kei: 391 s). Ahora usa la placa y la suelta antes de entrenar y de pintar.
  - `comparador` / `mas_fiel`: si el segundo intento pierde, no pinta sus pruebas (30 a 109 s).
  - `obediencia.medir`: después de la fuerza más alta mira la más baja (4 a 10 imágenes menos). Verificado con siete LoRA reales: `build/verificar_atajo.py`.
- [ ] **Uehara Ayumu** pedida a las 21:48 con `build/pedir_ayumu.py` (uniforme escolar del anime como diseño). Al terminar: comparar con las láminas, revisar los cinco objetivos (memoria `objetivos-del-entrenador`), agregar el traje de escenario de la imagen `1add99cd-image.jpg` como alternativo, corregir la ficha y mandar las imágenes sueltas.
- [x] (programado, sin instalar) **Todos los objetivos revisados juntos al terminar** (`windows/objetivos.py`, `objetivos.json` en cada entrenamiento; `python -m windows.objetivos` para verlos). Primera pasada sobre 43 personajes: medidas, pelo y ojos y retrato, 43 de 43; trajes alternativos incompletos en 25 de 39; sin personalidad 17, sin rutina 10 (fichas viejas).
- [x] (programado, sin instalar) **Trajes alternativos contra su lámina** (`entrenador/trajes_fieles.py`): al buscarlos se guarda su ilustración oficial (`trajes-laminas`), se completan prendas y colores, se pinta cada uno y se refuerza lo que falta. FALTA probarlo en la placa con Ayumu (`build/ayumu-trajes`, ocho láminas).
- [x] (programado, sin instalar) No sale a la web general si falta menos del 10 % de las imágenes (`alcanzan`): con Ayumu fueron más de 50 s por una sola.
- [x] (programado, sin instalar) **Etiquetador Camie en la placa** (`onnx_placa.py`, ocho operaciones más; `Sesion(..., salida=1)`): 0,13 s contra 0,95 s por mirada, 0 etiquetas distintas de 2.420 (`build/camie_placa.py`). El «escaneo a fondo» de Ayumu tardó 100 s por el procesador. FALTA medir el escaneo completo con la placa libre (copia en `build/ayumu-copia`, borrar antes su `escaneo.json`).
- [x] Ayumu y `large_breasts`: falsa alarma. Las 58 descripciones llevan `medium_breasts` (82-58-84) y el negativo es correcto; lo viejo es solo el texto base del pedido, que se usa únicamente si una imagen no tiene descripción.
- [x] **Ayumu Uehara entrenada** (26-12-2026, 22:11): parecido 0,026, detalles 92 %, ropa 74 %, proporción +12 %, 856 s, sin segundo intento. Ficha viva corregida contra las láminas del usuario (falda verde azulada, broche dorado, traje «Escenario TOKIMEKI Runners»); copia previa `personajes.json.antes-ayumu-ficha-20261226`, ficha buena en `build/ayumu-ficha-buena.json`.
- [ ] **Trajes fieles, probado en la placa con Ayumu (70 s por seis trajes):** la comparación por etiquetas es blanda con los colores (dio 100 % a un escenario con el moño bordó y la falda en otro rosa) y `firma_traje` no separa un traje de otro (`build/firma_trajes.py`). Falta un medidor de color por prenda. Ya corregido: dos figuras, objetos tomados por prenda, dos colores para la misma prenda y trajes que la ficha descarta.
- [ ] Entrenador: llamó `blue_skirt` y `grey_vest` a la falda verde azulada y al chaleco blanco de Ayumu, y perdió el broche de flor. Enseñarle esos casos.
- [x] Escenas oficiales de a diez: 0,18 s contra 0,32 s por escena.
- [x] (programado, sin instalar) **Escenarios nuevos:** 33 bosques, 21 selvas y 35 playas, con «Bosque (aleatorio)» (69 lugares), «Selva (aleatorio)» (26) y «Playa (aleatorio)» (51), que también sortean los que ya había. Probados 17 con Anima (imágenes mandadas); los demás, sin pintar.
- [x] (programado, sin instalar) **Prompteador de Crear en castellano** (`puente/criollo.py`): órdenes («ponele», «sacale», «cambiale», «que no…»), verbos conjugados, errores de tipeo, vocabulario rioplatense; y corrige un prompt ya armado (borra lo que se reemplaza). Sin internet: 80 instrucciones, de 34 a 80 bien; 20 que no había visto, 13 de entrada. Bancos en `build/criollo*.py`, prueba `pruebas/test_criollo.py`.
- [ ] **PRIORIDAD (26-12-2026, pedido del usuario): que todo funcione con Anima Turbo.** «Yuki no sigue los prompts», «que sigan las órdenes de Escena al pie de la letra», «y los del prompteador». Instalado en la 1.6.263: `puente/anima_orden.py` (la pose y la cara pedidas van a 1,4 con la descripción del cuerpo; medido: la descripción es lo que más ayuda, bajar la LoRA casi nada), la pose al azar cabe en el lugar, la cámara escrita en Crear usa la de Escena (`a_mano.a_escena`), buzo sin las mangas cortas del uniforme. Prueba `pruebas/test_anima_orden.py`. Barrido de 42 poses y caras hecho: casi todas cumplen; acostada, escribiendo, signo de la paz y ojos llorosos corregidas (`_clave`: las poses dichas como frase valen por su primera palabra). Prompteador y refinador: diminutivos, nexos, unas 200 entradas más y la frase entera traducida para Anima (`enteras` en `refine`); frases nuevas sin ajustar: 13/25 → 15/20 con traductor. Resueltos el muro, la mirada de Miku y el marco blanco de Ayumu (fuerza 0,7 en la ficha viva; respaldo `personajes.json.antes-ayumu-fuerza-20261227`; el entrenador lo detecta con `marco_blanco`). 1.6.264 instalada; 1.6.266 con las correcciones de Crear, ortografía por sonido y abrigos encima de la ropa; el usuario pidió sumar lo de Codex (`integracion/pose-piernas-arriba`, `build/kif-pose-v`): unido hasta 2c6360d (1.6.265). No tocar su carpeta. La revisión de WAI quedó en 62 de 161 y espera.
- [ ] **WAI con las fichas de siempre** (pedido del 26-12-2026: «no siguen nada del prompt que pongo en escena», «ni se parecen al personaje»). Hecho sin instalar: `para_illustrious.ordenar` (persona, nombre, rasgos, Escena, detalle), nombres por vocabulario (`puente/nombres_danbooru.py`), color de pelo protegido. Anima no cambia. EN CURSO: las 161 fichas pintadas con WAI (`build/wai_todas.py`, sigue donde quedó) y medidas con `build/wai_medir.py`. Después: corregir las que fallen, instalar y avisar.
- [ ] WAI no conoce a 16 personajes; Alina, Lululee, Miyanaga y Fuji ya tienen LoRA de WAI. Sin ella: Yuki, Ani, Romelia, Cissia, Yachiho, Kyouka, Himari, Nia, Noriko, Ichika, Laila y Nowa.
- [x] **Stable Diffusion XL con sus ilustraciones** (26-12-2026): Kanata, Chloe, Ayame, Gabriel y Ayumu rehechas con WAI-17, sin LoRA (`build/sdxl-casos.json`, `build/sdxl-salida`). Todas se reconocen; 17 a 37 s cada una. La falda de Ayumu salió verde vivo: `green_skirt` sirve en Anima y no en WAI, va a `illustrious_ajuste`.
- [ ] **Stable Diffusion (consulta del usuario, 26-12-2026):** ya está: el motor es ComfyUI 0.47.0 y WAI-Illustrious-17 es SDXL. Un checkpoint SDXL nuevo entra en `models/checkpoints` sin tocar código. SD 1.5 y SD 3.5 no tienen perfil en la app. Falta que elija si quiere sumar alguno.
- [ ] **Menos pasos:** Shizuku con 850 pasos ya medida (CCIP 0,018; ropa 76 %; detalles 95,7 %; traje 6,4; proporción +15 %). Falta entrenar la de 550 con `--suavizar 0.5`: `build/menos_pasos.py menos …`, con la placa libre.
- [x] Detector de caras en la placa: descartado, 87 ms por imagen en el procesador (unos 5 s por personaje).

## 26-12-2026, 21:05 · CAMBIO DE CUENTA: qué está en marcha y cómo seguir
**Trabajar en `F:\Kizuna Image Forge\build\kif221`, rama `claude/version-1.6.223`.** Todo commiteado y SIN subir (GitHub: v1.6.257; publicar o subir a main necesita un OK nuevo del usuario). En la PC: **1.6.261 + APK 2.90 instaladas** a las 20:59, 160 fichas verificadas.

**Estado a las 21:39:** Ani y Yuki terminadas y con su ficha corregida (pasos 1 a 5 hechos). Falta el respaldo en D: (paso 6), la comparación de menos pasos, la suite completa y compilar e instalar la próxima versión.

**Pasos, en orden:**
1. `python -X utf8 build/cola.py` (0 = libre, 3 = ocupado). Cuando termine Ani, mirar `muestra.png`, `retrato.png` y las `prueba-*.png` **contra las láminas** `referencia-usuario-*` de `datos\datasets\Ani`. El CCIP bajo no alcanza: el usuario rechazó la anterior con 0,037. Tiene que verse: vestido negro sin hombros, corsé con ojales, cinturón de hebilla dorada, cuello alto de encaje atado, cintas cruzadas en los brazos, guantes negros, liga de encaje, media negra en una pierna y de red en la otra con moños. Sin cadena, cruces, collar con hebilla ni breteles.
2. Yuki (Animates): con la cola libre, `python -X utf8 build/reentrenar.py yuki ya`. Un comando de la sesión anterior intenta lanzarla sola al terminar Ani; mirar antes si ya hay una carpeta `*-Yuki-Animates` posterior a las 21:00, para no lanzarla dos veces. Tiene que verse: camisa blanca opaca arremangada, lazo negro, gargantilla negra, aros plateados, trenza al costado con cinta rosa, cinturón rosa, pollera negra con paño escocés rosa, vendaje negro en un antebrazo, medias negras. Nada de camisa transparente ni bikini (la foto de playa es un traje alternativo).
3. **Revisar las dos fichas después de cada entrenamiento: el reentreno las pisa.** Las buenas están en `build/fichas-buenas-ani-yuki.json`; se reponen con `python -X utf8 build/reponer_ficha.py 63ce78deebc2 build/fichas-buenas-ani-yuki.json` (Ani) y `c5f30a2efc6b` (Yuki). La fuerza nueva de la LoRA se conserva.
4. Ani: sumar su rutina con los gustos oficiales de la tienda (música, novelas, noches tranquilas, perros, cielo estrellado). Yuki: sumar el traje de playa oficial como alternativo.
5. Mandar las imágenes sueltas al usuario y avisarle cuando termine cada una. Si alguna empeora, las LoRA anteriores están en `datos\entrenamientos\respaldos` (`Ani-antes-20261226`, `Yuki-Animates-antes-20261226b`; la última es la mala de hoy, la de antes de hoy también está ahí).
6. Respaldar en D: a Kei, Shizuku, Ani y Yuki: en `build/respaldar.py` cambiar la letra (`2026-12-26-j`) y sumar sus LoRA y datasets.

**No pedir a Ani ni a Yuki por nombre:** vuelve a bajar los dibujos apartados (están en `apartadas` dentro de cada dataset, sin borrar). `reentrenar.py` usa `/api/entrenar/iniciar` con la carpeta curada.

**Falta programar (próxima versión):**
- [x] (programado y probado, sin instalar: `ficha_corregida`) Un reentreno no tiene que pisar una ficha mejor: a la de Yuki le puso `bikini` y `cleavage` y le sacó la trenza (rama `intacta` de `windows/entrenamiento.py`, cerca de la línea 3316). Pedido del usuario: manda la ficha existente.
- [x] (programado, sin instalar) El autocontrol mira las prendas que faltan (`reforzar_y_medir`) y las que sobran (`anotar_sobrantes`) contra la lámina. Con casos reales del 26-12: en la Ani rechazada encuentra «chain, cross»; en Ani nueva, Shizuku, Kei y Yuki, ninguna falsa alarma.
- [ ] Buscar solo en las cuentas y tiendas oficiales de la obra (App Store y Google Play), recortando los carteles.
- [x] (programado, sin instalar) Color del traje: no castigar la luz de la escena (Kei gastó un segundo intento por eso).
- [ ] Completar la ropa de la ficha si el diseño aprendido trae más y no contradice (Shizuku).
- [ ] **Menos pasos (pedido del usuario: más velocidad):** los pasos son el 67 % del tiempo. `build/menos_pasos.py` compara a Osaka Shizuku con 850 pasos (la actual) contra 550 con `--suavizar 0.5`, misma medida. La carpeta de Nia ya no está en la PC. Se activa solo si no pierde parecido, detalles, ropa ni proporciones, y a la vista. Correrlo con la placa libre, después de Yuki.
- [ ] «Agregar un traje» pierde los moños de los guantes.
- [ ] Personalidad y rutina de las fichas viejas: revisar `build/perf4.json` antes de guardar.
- [ ] Ver en el registro si los teléfonos instalaron la 2.90 sin fallas.

- [x] (programado, sin instalar) `reforzar_y_medir`: antes del segundo intento (unos 6 minutos) rehace la muestra con las prendas que faltan reforzadas; si alcanza, no entrena más. Probado en la placa con el primer intento de Ani: 24 s, ropa 50 % → 60 %, aparecen la hebilla dorada y la cinta del brazo, y no hizo falta el segundo intento (`build/prueba_refuerzo.py`).
- [x] Ani lista **sin reentrenar** (pedido del usuario): fuerza 0,70, hebilla dorada, cintas en los dos brazos, botines (figura oficial de Gatebox) y rutina. Ficha buena en `build/fichas-buenas-ani-yuki.json`. Probador: `build/probar_fichas.py`.
- [x] **Yuki lista** (`20261226-212409-Yuki-Animates`, 700 pasos sin segundo intento): CCIP 0,020 (antes 0,053). Fuerza 0,70, trenza fina por delante, vendaje en un antebrazo, hebilla plateada y «Playa» como traje alternativo. Imágenes ya enviadas. Ficha buena en `build/fichas-buenas-ani-yuki.json`; copia previa `personajes.json.antes-yuki-ficha-20261226b`.

**Hecho hoy en la 1.6.261:** `es_el_mismo` (medidas.py, AniList devolvía a otro personaje), `adornos_sin_respaldo`, `prendas_a_mano` y el traje de playa aparte (entrenar_lora.py, `pruebas/test_adornos_sin_respaldo.py`), modelos en la placa y descargas adelantadas.

## 26-12-2026, 19:55 · Preparación más rápida y APK 2.90 (instaladas con la 1.6.261)
- **Hecho e instalado en la 1.6.261:** `entrenador/onnx_placa.py` corre CCIP, el etiquetador y el separador en la placa si está libre; con un entrenamiento, vuelve al procesador. Buscador de escenas con descargas adelantadas: 40 escenas en 15 s (la versión vieja no llegó en 80) y las 22 elegidas idénticas byte por byte. Suite: 317 pasaron.
- **APK 2.90 entregada a los teléfonos (26-12, 20:15), probada en teléfono virtual.** Quieta en pantalla: 2.080 → 20 ms de procesador en 8 s (el logo se redibujaba siempre). Oculta: 60 → 51 MB. Bitmaps HARDWARE probados y descartados (52 contra 39 MB en Personajes). Medir: `build/emu_prep.sh`, `emu_medir.sh`, `emu_fino.sh`, con `-gpu guest` (con swiftshader se cae). El AVD `redsos` es de otro proyecto: no tocarlo.
- **Karuizawa Kei lista** (CCIP 0,023; ropa 100 %; detalles 94 %; proporción +3 %). El color del traje dio 13,1 (límite 6,2) en los dos intentos: la muestra es a contraluz; revisar que la medida no castigue la luz de la escena, porque costó un segundo intento entero.
- **Osaka Shizuku (CCIP 0,018) y Ani (0,037) listas**, fichas corregidas a mano. Ani había tomado datos de Eren Yeager (AniList): arreglado en `es_el_mismo` (medidas.py). Sus descripciones decían `small_breasts` por eso; corregidas, sin reentrenar.
- **Ani y Yuki (Animates) NO quedaron fieles (el usuario lo vio en Ani): reentrenar las dos** con la carpeta curada, por /api/entrenar/iniciar con `preparado` (pedirlas por nombre vuelve a bajar lo apartado). Fuentes oficiales: x.com/AniAnimates, x.com/YukiAnimates y las capturas de App Store y Google Play de Animates (Animation Inc). El CCIP bajo no alcanza: mirar siempre la muestra contra la lámina.
- FALTA: al reentrenar, la ficha de Shizuku conservó un uniforme incompleto (sin saco ni moño) aunque el diseño aprendido los tenía: completar la ropa si no contradice.
- Cola (vieja): Osaka Shizuku, Ani, Yuki (Animates). Instalar la 1.6.261 solo con `build/cola.py` en 0.

## Reglas de trabajo

- **Todas las pruebas en segundo plano, sin mostrar ventanas ni hacer sonidos** (pedido del 9-12-2026). Vale también para compilar e instalar.
  - Procesos ocultos, Qt en modo `offscreen`, instaladores `/VERYSILENT` y lógica probada con objetos de prueba y carpetas temporales.
  - Única excepción: el permiso de Windows (UAC) al instalar como administrador, avisado antes.
  - Lo que solo se puede probar a la vista queda anotado acá para que lo pruebe el usuario.
- Antes de compilar o instalar: revisar este archivo y el registro de versiones (`compilar.py` lo controla), y no actualizar con la GPU ocupada.
- `traspaso/TRASPASO.md`, este archivo y la memoria del proyecto se actualizan siempre, sobre la marcha y sin que el usuario lo pida (pedido del 18-12-2026).

## Fondo de cafetería
- [x] 1.6.254 instalada y verificada el 26/12, sin publicar. Cafetería ahora describe el interior y evita fondos planos y estampados. Suou Yuki con la misma semilla 789099840 y el mismo conjunto pasó del fondo verde a la cafetería (00025 → 00026). Pasaron 54 pruebas y se conservaron las medidas de las 149 fichas.

## Vestimenta del 26 de diciembre
- [x] 1.6.253 sobre 1.6.251. Se sumaron 12 casuales y 12 informales sensuales con minifalda, 16 bikinis y los sorteos informal, combinado y de colección. Los diseños también entran en los sorteos generales.
- [x] 52 pruebas, 138 comprobaciones de prompts y verificación del catálogo y las medidas de 149 fichas en la PC actualizada. Pruebas en PC con Anima Aesthetic (768 × 1024, semilla aleatoria). Miku con impermeable amarillo y minifalda de jean, Suou Yuki con suéter bordó y minifalda a cuadros. Ambas prendas se aplicaron. Yuki tuvo un fondo estampado en lugar de la cafetería. Las medidas guardadas de las 149 fichas quedaron intactas.
- [ ] Publicación externa solo cuando se solicite.

## Estado (26 de diciembre de 2026)

| Qué | Estado |
|---|---|
| PC | **1.6.260 instalada (19:05) el 26-12**, sin publicar. En GitHub, la 1.6.257. 159 fichas. |
| APK | 2.88 en `datos\movil` y dentro del setup |
| Rama | `claude/version-1.6.223` (worktree `build\kif221`) tiene todo. `integracion/fichas-medidas` (`build\kif-medidas`, otro agente) ya está incluida: seguir desde la primera |
| Fichas vivas | 149; trajes de Marine, Moona y Nene corregidos el 24-12. Copias previas: `personajes.json.antes-marine-*` y `personajes.json.antes-moona-nene-trajes` |
| Entrenamientos | 26-12: Mariya, Pekora, Ayame, Shion, Chloe, Kanata y Gabriel Tenma White terminadas y revisadas; sigue Nao Tomori [tomori_nao], solo Anima, con la imagen del usuario como diseño; detrás, Vignette Tsukinose April [vignette_tsukinose_april] y Raphiel Shiraha Ainsworth [raphiel_shiraha_ainsworth], solo Anima |
| Respaldo | `D:\Respaldo Kizuna Image Forge\2026-12-21`, al día con las siete del 26-12 (lo reemplazado, en `anteriores\2026-12-26-c`, `-d` y `-e`). El usuario borró desde el celular los datasets de Ayame, Shion, Chloe y Kanata antes de respaldarlos: quedan LoRA, fichas y retratos |

El detalle de cada versión y lo hecho antes está en [traspaso/HISTORIAL.md](traspaso/HISTORIAL.md).

## 1.6.260 + APK 2.88 (26-12-2026): la PC instala la app en los Xiaomi, opcional; instalada (19:05), sin publicar
- [x] Pedido del usuario, que cambia lo decidido antes: ADB inalámbrico, **opcional y apagado por defecto**. `puente/instalar_adb.py` (ADB del SDK, servidor propio en el puerto 5048), ruta `/api/movil/instalar`, `PorPC.java`. Probado con un puente real y ADB de verdad, sin teléfono vinculado.
- [x] Instalada el 26-12 a las 19:05, sin publicar; 159 fichas intactas. **Error mío:** Karuizawa Kei se estaba preparando (pedida desde el celular a las 18:52) y el control de la cola no lo mostraba; el programa la retomó. `build/cola.py` ya mira `automatico.actual` y `automatico.cola`.
- [x] Pedido del usuario: al reentrenar manda la ficha que ya existe (`puente/mismo_personaje.py`, `_apartar_ajenas`, `--retrato-ficha`). Yuki (Animates) se había reentrenado con un chico de pelo gris que se llama igual: LoRA y ficha anteriores repuestas; la equivocada quedó en `datos/entrenamientos/20261226-184339-Yuki-Animates/OTRO-YUKI-…`.
- [ ] En cola, en este orden: Karuizawa Kei, Osaka Shizuku (los pidió el usuario), Ani [ani_(animation_inc.)] y Yuki (Animates), las dos últimas con imágenes de sus cuentas oficiales de X (@AniAnimates, @YukiAnimates). Revisar fidelidad, ropa y ficha de cada una; Yuki tiene además un traje oficial de playa.
- [x] Pedido del usuario: cada personaje nuevo o reentrenado lleva su personalidad, su rutina y sus proporciones; lo hace el entrenador (`puente/perfil_web.py`). Lee todas las wikis de la serie, no cuenta cómo era antes (`presente`), pone primero lo que lo distingue, no toma datos de un tocayo, reintenta si no contesta nadie o si lo frenan (429, `medidas.FRENOS`) y avisa si no hay nada publicado.
- [x] Pedido del usuario: si una wiki o la web oficial no responde, busca otra (`medidas._otras_wikis`, `_de_wikipedia`): hololive.wiki, Miraheze, wiki.gg y el artículo de la serie en Wikipedia.
- [x] Sajuna y Nowa: `un_solo_traje` / `mismo_recortado` (la lámina entera completa a los retratos), `parte_de_abajo`, `sin_color_del_usuario` y `LADO_MINIMO_USUARIO`.
- [x] Pedido del usuario: no perder ni el personaje ni la vestimenta. `que_pierde`: al reentrenar, la nueva no se queda si empeora el parecido, las prendas, los colores, los detalles o las proporciones, aunque el puntaje junto sea mejor.
- [x] Calibración agrupada medida entera: muestra y retrato idénticos, 77 → 72 s. **Mirar `entrenando.json` durante toda la medición**: el 26-12 chocó con el arranque de Yuki y lo demoró unos dos minutos.
- [ ] Completar las fichas viejas sin personalidad o rutina (`build/perf3.py`, de a una: Fandom frena si se pide mucho seguido). Yuki (Animates) no: «Yuki» trae a otra.
- [x] `act_actualizada` funciona: el 24116RACCG lo mandó con la 2.87 (18:01:35).

## 1.6.259 + APK 2.85 (26-12-2026): sin dibujos cabezones, preparación más liviana y la app se actualiza sola; instalada (17:55), sin publicar
- [x] APK 2.85: actualización silenciosa (`Silenciosa.java`, `Actualizador.entregar`), pedida por el usuario. Android 12+; espera a que la app quede en segundo plano y la PC no genere; avisa y retoma el segundo plano (`Arranque`). Si el teléfono la rechaza o no contesta en 45 s, suelta la sesión, abre el instalador de un toque y lo recuerda hasta que cambie el sistema. El 4-12-2026 el POCO (HyperOS, Android 16) la rechazaba con «Permission denied» y por eso se había quitado (1.74).
- [x] Investigado en la web (26-12-2026): Xiaomi/Redmi/POCO rechaza por su cuenta las sesiones silenciosas (`PKMSImpl.assertCallerAndPackage`, el mismo error de diciembre; PKForge #25); no hay arreglo desde la app, solo el instalador de un toque o ADB. En Android puro la autoactualización cumple las condiciones oficiales (Android 12+, `targetSdk` reciente, permiso). Nadie publica una lista de marcas probadas. Google exige desarrollador verificado desde el 30-9-2026 en Brasil, Indonesia, Singapur y Tailandia, y en el resto desde 2027: hay cuentas gratis de distribución limitada (hasta 50 dispositivos).
- [x] `SegundoPlano.java`: sin límite de batería e inicio automático de cada marca. `Silenciosa`: un reintento a los 40 s si Android pide confirmar (exige 30 s entre instalaciones silenciosas).
- [x] Decidido por el usuario: en el POCO, un toque si la silenciosa no funciona. (Después pidió sumar ADB como opción: 1.6.260.)
- [x] Probada en los dos teléfonos el 26-12 (2.85 → 2.86): 24095PCADG (Android 16) y 24116RACCG (Android 17) rechazan la silenciosa al instante, `3-INSTALL_FAILED_ABORTED: Permission denied`, y pasan al instalador de un toque. Queda recordado hasta que cambie el sistema del teléfono.
- [ ] El 24116RACCG vio la 2.86 a las 17:58:54 y no la bajó solo; recién lo hizo al abrir Ajustes. La 2.87 registra el motivo (`act_automatica-apagada`, `act_sin-permiso`, `act_revision-error`).
- [ ] Probar la silenciosa en un teléfono que no sea Xiaomi (el Infinix).
- [x] `VaeUnaVez`/`ClipUnaVez` probados en la placa: funcionan, pero codificar tarda casi igual (46 s contra 48).
- [x] `sin_cabezones` (pedido del usuario): fuera los dibujos de cabeza grande y cuerpo chico, por etiqueta o midiendo el alto en caras (menos de 4,5). El de Vignette medía 3,2; ningún otro de 19 bajaba de 4,9. Lo que pasa el usuario queda.
- [x] Vignette: salía baja y cabezona. Ficha sin «petite», con cuerpo adulto alto y LoRA a 0,65; de 5,0 a 5,5 caras. Copia previa: `personajes.json.antes-vignette-altura-20261226`. Imágenes enviadas.
- [x] `traje_de_siempre` también sin láminas oficiales, y `con_color_de_pelo`: a Raphiel le quedaba «long_sleeves, white_shirt» y sin color de pelo.
- [x] Preparar al siguiente usa un tercio del procesador: con 4 hilos, 0,79 s por paso y 1,13 s por imagen; con 8, 1,11 y 1,66 (`build/carga_uno.py`).
- [x] Raphiel: 700 pasos a 1,77 por segundo (6 min 41 s), fuerza 0,85. Ficha corregida con «Uniforme de ángel» y «Forma de ángel», imágenes enviadas. Copia previa: `personajes.json.antes-raphiel-20261226`.
- [ ] **Regla (el usuario, 26-12-2026): ninguna mejora de velocidad entra si el personaje pierde fidelidad.** Comparar siempre el mismo personaje antes y después (distancia CCIP, detalles, traje y proporción) y a la vista.
- [x] Descripciones codificadas en la placa: 0,06 s cada una contra 0,49, mismo resultado. Incluido en la 1.6.259.
- [ ] Calibración: decodificar por tanda ahorra 1,2 s por imagen (23,0 → 19,5 s cada tres) con píxeles idénticos. Sin programar.
- [ ] Fidelidad y velocidad juntas (objetivo principal): `--suavizar 0.5` baja el ritmo de aprendizaje en la segunda mitad (`suavizar_final`, apagado por defecto). Probarlo con el dataset de Nia Liston contra su entrenamiento del 26-12 (ritmo constante, 750 pasos): mismas semillas, distancia CCIP, fuerza elegida, detalles y a la vista. Se activa solo si mejora.
- [x] Nia Liston, antes y después: la nueva es mucho más fiel (puntaje 0,268 contra 0,605; menos es mejor), distancia CCIP 0,030 y fuerza 1,0 en vez de 0,45. 750 pasos, 823 s en total.
- [x] **Instalada el 26-12 a las 17:55**, con la APK 2.85, sin publicar.
- [ ] Sajuna Inui y Nowa Sugaya en cola con las imágenes del usuario como diseño: revisar la ficha contra el anime, mandar imágenes sueltas y respaldar.

## 1.6.258 + APK 2.84 (26-12-2026): entrenamiento más rápido y trajes para cualquiera; instalada (17:03), sin publicar
- [x] `entrenador/capa_directa.py`: la capa y su LoRA en una sola operación con derivada propia. Medido con la placa libre: 0,773 → 0,563 s por paso (24 bloques en memoria en vez de 13; pico 6,66 GB), misma pérdida. Con los 35 bloques no entra: 1,02 s. No volver a probarlo.
- [x] `solo_falla_el_color`: sin segundo intento (8 min) si solo falla apenas el color del traje. Con las medidas de Ayame, Alina y Nao no servía; con Laila sí y se sigue haciendo.
- [x] «Agregar un traje»: lee los adornos (pompones, hebillas, moños), pone color a cada prenda, no borra lo correcto si Gemini propone una etiqueta inexistente y también guarda en Vestimenta (`?destino=vestimenta`; botón «Para cualquier personaje» en la PC y la app). `gemini_vision.clave` rompía las etiquetas con paréntesis en el nombre.
- [x] (1.6.259) La preparación del siguiente todavía frena al que entrena: Vignette a 1,02-1,15 s por paso con Raphiel preparándose (5,6 núcleos), aun con 4 hilos libres. Medir la capa directa con carga de 8 y de 4 hilos (`build/tanda.py`).
- [x] Nao Tomori: ficha corregida, con «Casual de verano» y «Disfraz de Navidad» pedidos por el usuario; el navideño también en Vestimenta. Copia previa: `personajes.json.antes-nao-20261226`.
- [x] Nao: imágenes de los tres trajes probadas y enviadas.
- [x] Nao y Vignette respaldadas en D: (LoRA, fichas y datasets).
- [x] Vignette Tsukinose April entrenada (fidelidad 0,055, 800 pasos): ficha corregida, el original es el uniforme con cárdigan beige y no la campera verde. Copia previa: `personajes.json.antes-vignette-20261226`.
- [x] Entrenador, para la próxima versión: `traje_de_siempre`, una o dos láminas oficiales con otra ropa ya no definen el traje original si la mayoría lleva otro conjunto.
- [ ] Para la próxima versión, ya programado: las imágenes y descripciones repetidas se codifican una sola vez (`VaeUnaVez`, `ClipUnaVez`; con 150 entradas la codificación tardaba 48 s). Falta probarlo en la placa.

## 1.6.257 (26-12-2026): trajes oficiales sin mezclar; instalada y publicada
- [x] Trajes oficiales: con `official_alternate_costume` en la línea del traje, el programa saca del prompt el nombre de Danbooru (traía el traje de siempre) y la etiqueta (traía el «© COVER»). `sin_nombre_en_traje_oficial` en `puente/escena.py`. Las cuatro fichas nuevas ya la llevan.
- [x] `con_nombres`: los trajes se llaman por lo que se ve y su color, sin ropa interior mal leída, y suman esa etiqueta.
- [x] Autocontrol: `letras_con_borde` encuentra el «© 2016 COVER Corp.» sobre cualquier piso (unas 3 de cada 4, sin falsas alarmas en 315 imágenes). Falta verlo borrar en una generación completa con la versión instalada.
- [ ] El kimono de fiesta de Ayame sigue mezclado con el original.
- [ ] Trajes viejos de otras fichas de hololive (Pekora, Marine, Moona, Nene…): probar si la etiqueta también los mejora.
- [x] Gabriel Tenma White entrenada (37 imágenes, fuerza 0,70), ficha corregida (alas y aureola solo en «Forma de ángel», trajes del anime), imágenes enviadas y respaldada con su dataset.
- [x] Gabriel: traje «Uniforme de ángel» (vestido marinero blanco, cuello y medias celestes, moño rojo, alas y aureola) en la ficha viva, probado en la PC instalada. Copia previa: `personajes.json.antes-gabriel-angel-20261226`.
- [ ] Vignette Tsukinose April y Raphiel Shiraha Ainsworth (amigas de Gabriel): en cola; revisar contra el anime, corregir la ficha, mandar imágenes sueltas y respaldar en D:.
- [ ] Nao Tomori: revisar contra la imagen del usuario, corregir la ficha, mandar imágenes sueltas y respaldar en D:.
- [x] Entrenador: las alas o la aureola que salen en menos del 35 % de las imágenes van a un traje «Forma de ángel»; sin página oficial, fuera las mallas, los disfraces y los trajes de una o dos prendas.

## 1.6.256 + APK 2.83 (26-12-2026): reparación automática; instalada y publicada
- [x] `puente/reparar.py`: revisa al abrir, cada 5 minutos, apenas algo falla y con «Reparar todo» (Ajustes, PC y app). Datos dañados, retratos, miniaturas, motor (lee su registro, escala, aparta el complemento culpable), generación (libera memoria y repite), LoRA, modelos, entrenamiento trabado, puente móvil, detección en la red, conexión por internet, firewall, inicio con Windows y disco. Recuerda lo que se repite en `datos/respaldo-auto/memoria.txt`.
- [x] App: `Reparador.java` (cierres en cadena, datos guardados dañados, reintento de lecturas, memoria justa).
- [x] Guardián también para el puente solo; arranque seguro si la ventana no abre (el 9-12 falló 411 veces).
- [x] Gemini: cada dato se compara con la web oficial y la wiki; lo que no figura se descarta (`ficha_gemini.py`).
- [x] Entrenador: la flor del pelo lleva su color. `compilar.py android` ya no le ofrece la APK al celular: lo hace la instalación.
- [x] Mariya Mikhailovna Kujou entrenada (fidelidad 0,04), ficha y retrato corregidos, respaldada en D:.
- [x] 1.6.256 instalada: Funnel activo, APK 2.83 ofrecida, «Reparar todo» a fondo en la PC en 6 s sin fallas.
- [x] Primera reparación real en la PC (26-12, 11:55): la conexión por internet no respondía, se reinició sola y al minuto se verificó.
- [ ] Probar «Reparar todo» en el celular con la 2.83.
- [x] 1.6.256 publicada con el OK del usuario; las notas incluyen lo de 1.6.252 a 1.6.255.
- [x] Ayame (reentreno), Shion, Chloe y Kanata entrenadas; fichas y trajes corregidos contra el arte oficial, imágenes enviadas, LoRA y fichas en D:.
- [x] Usada Pekora reentrenada (364 imágenes, LoRA `Usada-Pekora.safetensors`), ficha corregida (ojos rojos y dorados, pelo blanco, trajes con su nombre) y respaldada en D:.
- [x] Entrenador: reentrenar conserva los trajes de la ficha y sus nombres; el color vecino de un ojo degradé no va al negativo; 15 trajes alternativos elegibles (eran 10).
- [x] La comprobación de los datos de Gemini queda: lo aprobó el usuario el 26-12.
- [ ] El kimono de Año Nuevo de Pekora puede salir con el texto «COVER corp.» en una esquina, copiado del arte oficial.

## 1.6.255 + APK 2.82 (26-12-2026): fondos, entrenador con Gemini y «Agregar un traje»; instalada sin publicar

- [x] Trabajo de Codex unido (`integracion/minifaldas-252` entró en `claude/version-1.6.223`): seguir desde `build/kif221`.
- [x] Fondos: los 541 vistos en imagen (Yuki, Anima Turbo). 16 flojos o con fondo blanco corregidos en `puente/fondos.py` y repetidos en Turbo y Aesthetic.
- [x] Entrenador: serie por sinónimos, página propia del personaje en la web oficial, wiki de fans, y Gemini si está (`puente/ficha_gemini.py`); lo que ninguna página confirma queda «aproximado» y los colores nunca salen de Gemini.
- [x] Traje original = el que más usa en el anime (`traje_habitual`); alternativos solo del anime y del arte oficial, completos.
- [x] Un solo color de ojos en la ficha; la medición de fuerza exige que no queden prendas del traje propio (`entrenador/obediencia.py`).
- [x] «Agregar un traje» desde una imagen, sin reentrenar: PC, puente (`/api/entrenar/traje`) y APK (`windows/traje_imagen.py`). Probado con una imagen real, con Gemini y sin él.
- [ ] Probar «👗 Agregar un traje» en el celular con la 2.82.
- [ ] Volver a desplegar `nube/kizuna-ia/worker.js` en Cloudflare (lo hace el usuario): solo hace falta para quien no tiene clave propia de Gemini.
- [x] La 1.6.255 no se publica aparte: va dentro de la 1.6.256.

## 1.6.247 + APK 2.80 (26-12-2026): el estado al lado del ícono se lee entero; instalada

- [x] Se cortaba («MARCOSPC · Programa de PC c…») porque era una sola línea con el nombre de la PC adelante. Ahora el nombre va solo si entra (`LineaEstado`) y el estado largo pasa al renglón de abajo. Prueba en `pruebas/test_apk_red.py`.
- [x] Instalada en la PC: ofrece la 2.80.
- [x] El usuario actualizó a la 2.80 y confirmó que el texto se lee completo.

## 1.6.246 + APK 2.79 (26-12-2026): cambio de Wi‑Fi a datos sin error; instalada

- [x] Causa: al cambiar de ruta, `Inicio.revisarRuta` rearmaba toda la pantalla; los pedidos viejos caían en `Imagenes` ya cerrado y la app se cerraba (`crash_RejectedExecutionException` en puente.log, 25-12 23:57). Además tardaba unos 10 s en elegir la ruta y mostraba el error crudo.
- [x] Ahora cambia la dirección sin rearmar (`redCambiando`/`redLista`), repite lo que se cortó (`Conexion.pedirFirme`; lo que cambia algo en la PC, solo si no llegó a salir) y con datos prueba primero internet.
- [x] `pruebas/test_apk_red.py` corre `Conexion.java` en la PC con el cambio simulado.
- [x] Instalada en la PC: ofrece la 2.79.
- [x] El usuario cambió de red con la app abierta: funciona sin error.

## 1.6.245 + APK 2.78 (26-12-2026): azul = programa abierto con el motor apagado

- [x] PC: `PowerButton` verde (motor listo), azul (apagado o iniciando), rojo (falló o apagándose). `pruebas/test_boton_encendido.py`.
- [x] APK: punto y texto en azul al lado del ícono (`programaSinMotor`) y botón de encendido azul; rojo con el programa cerrado.
- [x] El usuario actualizó a la 2.78 y confirmó que los colores se ven bien.

## 1.6.243 (25-12-2026): el puente trae su propio Funnel, sin Tailscale instalado; sale en la 1.6.244

- [x] `conector/` (Go, biblioteca oficial de Tailscale 1.106.6): `KizunaFunnel.exe`, un equipo más de la cuenta del usuario («kizuna»). Lo maneja `puente/conector.py`; la sesión queda en `datos\funnel` (es una clave: nunca subirla).
- [x] Guiado en el asistente, Ajustes y una casilla del setup: entrar a la cuenta, aprobar HTTPS y Funnel, y quitar el vencimiento. El Funnel del programa de Tailscale sigue andando hasta que la propia esté publicada.
- [x] Pruebas: `pruebas/test_conector.py` y `conector/main_test.go` (las cabeceras falsas desde internet se descartan).
- [x] Instalada. El conector arranca con el puente, sin aviso del firewall ni puertos TCP abiertos, y llega al paso de entrar. El Funnel del programa de Tailscale sigue respondiendo 200.
- [x] Automático: cada página de Tailscale se abre sola una vez; marcado en el setup, el asistente se abre en ese paso y lo activa.
- [x] El usuario entró con su cuenta: la dirección nueva responde por internet (200; sin código, 401; con cabeceras falsas, 401), también sin sesión de Windows y tras el relevo.
- [x] 1.6.244 (instalada): el celular recibe la dirección nueva recién cuando responde desde internet (estado «propagando»). 1.1.1.1 puede guardar un rato el «no existe»; por eso se consulta también a 8.8.8.8.
- [x] El usuario quitó el vencimiento del equipo «kizuna»: el puente ya no informa fecha.
- [x] El usuario probó la app con datos móviles: funciona.
- [x] (APK 2.78) Sumar Tailscale a los créditos con la próxima APK (hoy su licencia va en `conector\LICENCIAS.txt`).

## 1.6.242 (25-12-2026): el puente arranca al encender la PC, sin iniciar sesión; instalada y publicada

- [x] Tarea «Kizuna Image Forge (encendido)» (S4U, sin guardar la contraseña): al encender, al cerrar sesión y tras un inicio rápido. Va con «Servicios en segundo plano»: setup, asistente y Ajustes.
- [x] Sin sesión, el puente enciende el motor él mismo (no abre el programa, que no se vería). Al iniciar sesión, el puente de siempre lo releva: espera si está generando y, si el motor estaba encendido, abre el programa.
- [x] Probado en esta PC con la tarea real: sesión 0, 200 por internet, motor con la RTX y relevo. `pruebas/test_puente_sin_sesion.py`; las 132 pruebas pasan.
- [x] Reinicio real (26-12, dos arranques: 00:32 y 00:37): Windows abrió la sesión solo a los ~15 s, sin quedarse en la pantalla de inicio; el puente y el Funnel volvieron solos en menos de un minuto (público 200).
- [x] Tras el reinicio, el celular entró con datos móviles (00:42, confirmado por el usuario y por el registro).
- [ ] El caso «pantalla de inicio de sesión» solo se probó simulado (puente en sesión 0): en esta PC el reinicio no la muestra.
- [ ] Sin sesión no se puede entrenar: los entrenamientos necesitan el programa abierto.
- [x] Publicada con el OK del usuario (main, rama y tag en 30918c4).

## 1.6.241 (25-12-2026): reentrenar rehace el prompt; instalada y publicada

- [x] Reentrenar dejaba el prompt con el traje viejo si las medidas le sumaban una etiqueta (`tall_female`): se tomaba por editado a mano. Alisa salía con el moño del uniforme en cualquier ropa. Solo le pasó a ella (149 fichas revisadas).
- [x] Trajes nombrados por versiones viejas con una etiqueta suelta («Apron», «Baseball cap»): `imagenes_web.renombrar_viejos` les pone el nombre de ahora o los saca si se repiten.
- [x] `tucking_hair` es un gesto, no un rasgo.
- [x] «bra» se encontraba dentro de «braid» y «bracelet»: los personajes con trenza o pulsera perdían «general» en el prompt (`etiquetas.EXPLICIT`).
- [x] Dos pedidos a la cola en el mismo instante se pisaban y se perdía uno (`entrenamiento.pedir`).
- [x] Pruebas: `pruebas/test_reentreno_prompt.py`; las 124 pasan.
- [x] Ficha viva de Alisa corregida (respaldo `personajes.json.antes-alisa-prompt`) y probada: casual limpio.
- [x] Alisa con el traje militar: el moño rojo ya no sale. Los uniformes de gala no decían qué va en el cuello; ahora Escena suma `black necktie` si el traje de la ficha lleva moño o corbata (`GALA_NECK` en `puente/escena.py`, Turbo). No servían: menos fuerza, `high collar` ni el negativo con CFG 2. Prueba: `pruebas/test_cuello_militar.py`.
- [x] Solapa marrón del uniforme escolar en el militar de gala (Alisa y Yuki): con blazer en la ficha, la LoRA va a la mitad (`GALA_BLAZER` en `puente/comfy.py`). Pedir el color de la solapa no servía. Seis personajes más conservan la cara.
- [x] Quince «Casual · … con minifalda» nuevas para pasear por la ciudad (29 en total), también en los dos sorteos (pedido del usuario). Probadas: textos de las 149 fichas con las 29 y una imagen por ficha.
- [x] Miku Magical Mirai 2025, Graceful SEKAI y Senbonzakura dibujaban su traje sobre la ropa pedida: fuerza medida 0,16 con otra ropa (`ROPA_MEDIDA` en `puente/loras.py`).
- [x] Miku Magical Mirai 2025 con «tul y campera»: la capa amarilla venía de `magical mirai (vocaloid)`; con otra ropa elegida esa etiqueta sale (`EVENT_OUTFIT` en `puente/escena.py`). Su traje propio sale idéntico.
- [x] Instalado ese arreglo con la 1.6.249.
- [x] 1.6.250 publicada en GitHub con el OK del usuario (incluye la 1.6.249, que no se publicó aparte).
- [x] Lector de registros (pedido del usuario): la app manda el suyo a la PC (`Registro.java` → `POST /api/registro/app`) y todos se leen con `GET /api/registro` o `python -m puente.registro` (`puente/registro.py`), por Wi-Fi o internet, con el código y sin claves a la vista. Prueba: `pruebas/test_registro.py`.
- [x] Lector instalado (1.6.250) y leído por red local y por internet.
- [x] El usuario actualizó a la 2.81 y su registro llegó solo (26-12, 04:17): sin cierres por error; se leyó por red local e internet.
- [ ] `Registro.java`: ponerles nombre a los motivos de salida 13 (la cierra el limpiador del teléfono) y 16 (actualización), en la próxima APK.
- [x] Cambio de Wi-Fi a datos visto en el registro (2.81, 26-12 05:07): 3 segundos, sin errores ni pedidos perdidos, misma pantalla.
- [x] Instalado lo anterior (corbata, solapa, casuales, Miku) con la 1.6.248.
- [x] 1.6.248 publicada en GitHub con el OK del usuario.
- [x] Trajes alternativos de Alisa revisados (26-12): uniforme, kimono, invierno y mucama bien; casual con chaqueta (salía el blazer) y delantal corregidos por código: `complete_outfit` y `otra_chaqueta` en `puente/escena.py`, prueba `pruebas/test_trajes_alternativos.py`. «Verano» y «Vestido» no se generaron.
- [x] Trajes alternativos instalados en la 1.6.251 (sin APK nueva).
- [x] 1.6.251 publicada en GitHub con el OK del usuario.
- [x] Compilada e instalada (07:08), commit 3a7d60c.
- [x] Publicada en GitHub con el OK del usuario (main, rama y tag v1.6.241 en 9fdb370).
- [ ] Ver el prompt rehecho en un reentrenamiento real.

## 1.6.230 (24-12-2026): el entrenador hace la revisión que se hacía a mano

- [x] Al terminar pinta al personaje con otra ropa (`entrenador/revision.py`: militar y dos casuales), el etiquetador mira si conserva sus rasgos distintivos y refuerza los que pierde, solo si mejora. Las imágenes quedan en Pruebas (`prueba-*.png`). Probado con Kiara, Baelz y Miko sin reentrenar.
- [x] `sin_colores_repetidos` borraba un color de pelo si una prenda era del mismo color (el verde de Kiara por su moño), también en las descripciones del entrenamiento. El segundo color de un degradé va a las puntas (`puntas_con_color`).
- [x] Sombreros y plumas a la ropa, el fuego fuera de la ficha y el moño del color de la gargantilla oficial no va al negativo. Prueba: `pruebas/test_revision.py`.
- [x] Instalada (00:12, puente 200, 143 fichas, archivos del entrenador iguales a los del repo).
- [x] Publicada (24-12): huellas iguales, descargas 200, `releases/latest` = v1.6.230.
- [x] La revisión con otra ropa funcionó en un entrenamiento entero (Amelia Watson, 24-12).
- [x] Amelia Watson entrenada (fuerza 1,0, 71 imágenes, ficha `38b26abf624a`). Se pidió con una etiqueta vacía (`amelia_watson`; la buena es `watson_amelia`): ficha completada con el traje de detective y diez trajes.
- [ ] Amelia: probar el traje de detective completo cuando la placa quede libre.
- [ ] Ninomae Ina'nis y Shirakami Fubuki entrenando (`build/encadenar.py`): revisión, envío y respaldo en D: de las tres.

## 1.6.231 (en preparación): instalarla cuando terminen Ina'nis y Fubuki (OK del usuario, 24-12)

- [x] APK 2.75: con el programa cerrado, el botón de encendido ofrece «Programa y motor» o «Solo el programa» (`elegirApertura`); también en el menú del logo y Ajustes, y el menú suma «Apagar el programa» con el motor apagado. Compila; `pruebas/test_abrir_sin_motor.py`. Instalar con `--recompilar`, para que la APK llegue a `datos\movil`.
- [x] El usuario abrió solo el programa desde la APK 2.75 (24-12, 01:44).
- [x] 1.6.232 + APK 2.76 (apagar solo el motor) instalada el 24-12 a las 01:48. Falta publicarla.
- [x] 1.6.233 + APK 2.77 instalada el 24-12 a la 01:54 (`--sin-motor`; la actualización de la APK no se traba). Publicación autorizada, subiendo.
- [x] 1.6.238 instalada: 1.6.234 + todas las medidas del otro agente. Corregido `actualizar`, que cambiaba el talle al reentrenar. Fichas intactas, puente 200. No repetir 1.6.235 a 1.6.237.
- [x] 1.6.238 publicada: descargas 200 y huellas iguales.
- [x] El programa no se reabría si dos actualizaciones se instalaban seguidas (24-12, 04:15). `actualizador.headless` espera ahora al que arranca, se cierra o se instala (`_esperar_transicion`, `procesos.con_nombre`) y, si está colgado, reabre el puente. Prueba: `pruebas/test_reabrir.py`.
- [x] 1.6.239 con ese arreglo, instalada (04:32).
- [x] 1.6.239 publicada y verificada.
- [ ] Ver el arreglo en un caso real: dos versiones seguidas.
- [x] 1.6.234 instalada (03:34) y publicada: huellas iguales y descargas 200. Suma personajes a la cola con el programa abierto (`datos\entrenamientos\agregar`, `entrenamiento.pedir`).
- [ ] Velocidad de entrenamiento: con otro personaje preparándose, Moona iba a 1,0-1,4 s por paso (placa al 41 %, la preparación usaba 5,9 núcleos); Fubuki sola, 0,77. En la 1.6.234 la preparación va con prioridad baja y deja 4 hilos libres (`en_segundo_plano`, `ceder_nucleos`). Falta medirlo en un entrenamiento real.
- [x] Más velocidad, medido el 24-12 con la placa libre (40 pasos por variante): entrenador actual 0,84 y 0,78 s por paso; `fused` 0,80; sin esperar la pérdida 0,80; bf16 0,86 con 8 bloques y 1,71 con 14 (no entra en 8 GB). Ninguna gana: no se aplicó nada. La preparación tarda 144 s y 30 s en el segundo intento.
- [ ] Confirmar en un entrenamiento con cola que la preparación del siguiente ya no frena al que entrena (1.6.234).
- [x] Moona entrenada (fuerza 1,0, 1.650 pasos con segundo intento, fidelidad 0,019, ropa 90 %) e imágenes enviadas.
- [x] Ficha de Moona corregida (violeta por fuera, rubio por dentro) y sus siete trajes oficiales descritos completos, con su peinado: probados contra el arte oficial. El más flojo, «Idol con capa».
- [x] Nene entrenada (fuerza 1,0, 1.700 pasos, fidelidad 0,026) y sus siete trajes con peinado, probados. Flojos: pelo corto y sombrero del jiangshi, patines del idol rosa.
- [x] Houshou Marine: imágenes enviadas, ficha sin parche (pedido del usuario) con un ojo rojo y otro amarillo, y sus nueve trajes completos con peinado, probados.
- [x] Marine: capitana de gala, oficinista y kimono marinero mejorados, probados y respaldados. Las etiquetas que comparten varios trajes (`off_shoulder`, `gold_trim`, `red_ascot`, `obi`) traían el traje original: hay que nombrar el color y la forma de cada prenda.
- [x] El entrenador describe cada traje por lo que lo distingue del principal (`entrenador/trajes_hoja.prendas_propias`): saca lo compartido, suma lo propio que WD ve con poca seguridad, pone color a las prendas genéricas, conserva la forma del torso y agrega el tono general (`pink_theme`). Sirve para la página oficial y para las hojas de personaje.
- [x] Error corregido: `con_nombres` pisaba las etiquetas del traje principal y el largo de pelo propio de cada traje (corto de Moona, Nene y Marine) nunca llegaba a la ficha.
- [x] Escena: un traje con pelo corto saca las coletas de la ficha, y si trae adornos de pelo, también los de siempre.
- [x] Moona (idol con capa) y Nene (jiangshi e idol rosa) corregidos en su ficha y respaldados.
- [x] 1.6.240 con esto, instalada, publicada y verificada.
- [ ] Verlo en un entrenamiento nuevo completo, y en una hoja de personaje real (hoy ningún dataset tiene una; se probó con una armada).
- [x] Trajes con peinado propio: `sitio_oficial.peinado` lo anota al entrenar y `condition_scene` saca el largo y el peinado de la ficha.
- [x] 1.6.231 a 1.6.233 publicadas en GitHub (24-12).
- [x] Trajes de la página oficial de hololive (`puente/sitio_oficial.py`, `trajes_hoja.py --oficiales`, `_sitio_oficial`): el principal entra como `oficial-web-principal-*` y manda en la ropa; los otros, como `captura-oficial-traje-*` y en «trajes-hoja.json». Probado con Nene y Fubuki; falta verlo en un entrenamiento entero (Moona y Nene).
- [x] Ina'nis y Fubuki entrenadas, revisadas y enviadas. Fubuki tenía un traje alternativo como oficial: ficha corregida con el de la página y sus 8 trajes. Amelia, probada con el traje de detective.
- [ ] El retrato de la ficha de Fubuki sigue con el traje azul.
- [x] Respaldo en D: de Amelia, Ina'nis y Fubuki (24-12).
- [x] Una etiqueta de Danbooru vacía se cambia sola por la vigente (`refinador.current_tag`). `deerstalker`, `capelet` y el reloj de bolsillo cuentan como ropa. Prueba: `pruebas/test_revision.py`.

## 1.6.229 (23-12-2026): retoma lo que cortó un apagón

- [x] Al abrir el programa se retoma el entrenamiento que cortó un apagado o reinicio de la PC (hasta 5 veces, una semana), y un número de proceso reutilizado por Windows no pasa por entrenamiento (`procesos.sigue`). Pruebas: `pruebas/test_retomar_apagon.py`; falta verlo con un apagado real.
- [x] Instalada (23:03, puente 200, 142 fichas) y publicada con APK 2.74: huellas iguales, descargas 200, `releases/latest` = v1.6.229.
- [x] Hakos Baelz entrenada (Anima, fuerza 1,0, 49 imágenes): ficha nueva `568506187a6e` sin correcciones, cinco pruebas enviadas y respaldo en D: hecho.
- [ ] La PC tuvo 9 apagados bruscos desde el 27-11-2026, sin pantalla azul: el usuario tiene que revisar corriente, fuente y cable.

## 1.6.228 (23-12-2026): cuerpo entero sin cara de fondo

- [x] Instalada el 23-12 a las 21:54 y verificada (puente 200, 141 fichas, APK 2.74).
- [x] Publicada en GitHub con APK 2.74 (OK del usuario): huellas iguales, descargas 200, `releases/latest` = v1.6.228.
- [x] Takanashi Kiara entrenada (Anima, fuerza 0,85, 97 imágenes): ficha nueva `11e6ad0544eb`, seis pruebas enviadas y respaldo en D: hecho. Un corte de corriente a las 22:01 la interrumpió; se retomó con el relevo.
- [ ] Entrenador: «multiple_hats», «feathers» y «fire» quedaron como rasgos de Kiara y su moño verde oficial fue al negativo; corregido en la ficha, falta en el algoritmo.
- [ ] A Kiara le aparece a veces su boina con ropa de invierno.

- [x] `autocontrol.cuerpo_entero`: Suisei de cuerpo entero salía con su propia cara gigante detrás. En Anima, con un solo personaje, se sacan los detalles finos del ojo y, sin lugar elegido, va «indoors»; lo escrito a mano queda. Nueve uniformes de Suisei rehechos sin la cara. Prueba: `pruebas/test_cuerpo_entero.py`.
- [x] Sakura Miko (VTuber) entrenada el 23-12 (Anima, fuerza 1,0, 55 imágenes, 800 pasos): ficha nueva `44e5ce26d05b`, 12 trajes, seis pruebas enviadas y respaldo en D: hecho.
- [x] Entrenador: «miko», «nontraditional_miko» y «hip_vent» son ropa, no rasgos («sakura_miko» sigue siendo nombre), y las etiquetas «(meme)» no entran en los trajes. Pruebas en `test_trajes_ficha.py`.

## 1.6.227 (23-12-2026): uniformes, casuales y vestimenta al azar

- [x] Nueve vestimentas «Militar · … con minifalda» sin estilo idol (pedido del usuario): ejército de gala, marina de guerra, fuerza aérea, combate, camuflaje desértico, fuerzas especiales, piloto de caza, médica militar y cadete.
- [x] Vestimenta al azar en cada imagen (pedido del usuario): «Militar con minifalda (aleatorio)» y «🎲 Aleatorio», que ya existía, sortean con `escena.draw_outfit`: no repiten las últimas, no sacan el traje oficial y la fuerza de la LoRA se decide con la ropa que salió. Prueba en `pruebas/test_vestimenta_al_azar.py`.
- [x] Catorce «Casual · … con minifalda» y «Casual con minifalda (aleatorio)» (pedido del usuario).
- [x] Probadas con 28 imágenes (Tenka, Yuki, Louise, Miku): corregidos el brazalete de la médica, el parche de combate y el color del cadete.
- [x] Trajes alternativos del entrenador (pedido del usuario): hasta 8 (`outfit_catalog`), `dress_shirt` ya no es «Vestido», «maid» es «Mucama» y no «Delantal», sin accesorios sueltos ni ropa repetida. Prueba en `pruebas/test_trajes_ficha.py`.
- [x] Reentrenar conserva el talle de la ficha sin copa oficial (`actualizar(conservar=True)`), y lo que ya estaba en la ropa no vuelve como rasgo.
- [x] Louise de La Vallière con LoRA propia (Anima, fuerza 1,0, fidelidad 0,026). Ficha corregida: talle, broche fuera de los rasgos y dos «trajes» falsos. Respaldo `personajes.json.antes-louise-ajuste`.
- [ ] Louise: con el uniforme de cadete la capa todavía aparece en algunas imágenes.
- [x] Hoshimachi Suisei: sacado «Earrings»; «Black pantyhose» y «Blue necktie» eran conjuntos completos y pasaron a «Oficina con falda tubo» y «Camisa y falda a cuadros» (ficha viva; respaldo `personajes.json.antes-suisei-trajes`).
- [x] Instalada el 23-12 a las 21:13 y verificada (puente 200, 140 fichas). Respaldo en D: al día con Tenka, Yuki y Louise.
- [x] Publicada en GitHub con APK 2.74 (OK del usuario): huellas iguales a las locales, descargas 200, `releases/latest` = v1.6.227.

## 1.6.226 + APK 2.74 (23-12-2026): la ropa pedida reemplaza el traje

- [x] `puente/a_mano.py`: una prenda suelta escrita a mano («jeans», «minifalda», «remera») reemplaza el traje de una pieza de la ficha, y «ropa casual» reemplaza cualquier traje. Tenka seguía con el vestido armado y Yuki con el uniforme. 7 pruebas en `pruebas/test_a_mano.py` y 7 imágenes.
- [x] «Idol · estilo militar de gala» decía solo «military-inspired formal idol costume» y la LoRA rellenaba con su traje: ahora va prenda por prenda y con colores (18 imágenes de Tenka y Yuki; con eso no hace falta bajar la fuerza).
- [x] Trece vestimentas «Idol · militar con minifalda …» (cinco colores y ocho diseños: marina, aviadora, camuflaje, húsar, oficial con abrigo, gótica, banda de desfile, futurista) para cualquier personaje (pedido del usuario), probadas con Miku, Louise, Tenka, Yuki, Sakiko y Marin. La LoRA del personaje va a 0,6 como mucho (`TRAJE_ARMADO`): con más se mezclaba con el traje propio si compartían colores.
- [ ] Otras vestimentas de `escena_catalogo.py` igual de vagas: revisarlas y describirlas por prendas.
- [x] Instalada el 23-12 a las 20:30 y verificada (puente 200, 140 fichas, APK 2.74 en `datos\movil`).

## 1.6.225 + APK 2.73 (23-12-2026): el entrenador sigue con el programa apagado; instalada y publicada

- [x] `windows/relevo.py`: al apagar, un proceso sin ventana termina el entrenamiento y la cola, arma las fichas y se cierra. Al reabrir el programa, se lo devuelve.
- [x] Apagar (PC y APK) avisa y deja elegir: seguir con todo, detener el que está en curso, terminar ese y detener la cola, o detener todo. La cola detenida queda en `cola-guardada.json` y vuelve al abrir el programa.
- [x] Un corte por falta de memoria de Windows lo dice (el entrenador de Anima reserva unos 14 GB; medido 13,8).
- [x] `compilar.py`: la APK publicada se compara por contenido; la 2.72 y la 2.73 pesan igual y el celular se quedaba con la vieja.
- [x] Pruebas: 15 en `test_relevo.py`, 18 de medidas y fichas, 653.300 cruces de Escena.
- [x] Revisión de registros: los cierres graves terminan en la 1.6.174; las LoRA de SDXL cargadas con Anima son de antes del filtro de la 1.6.210.
- [x] Instalada a las 19:24, antes de Yuki por pedido del usuario (se frenó en la búsqueda, sin perder el pedido). Verificado: puente 200, 140 fichas, APK 2.73 igual a la compilada, cola retomada. Publicada el 23-12 con el OK del usuario: main y rama en 398f32b.
- [ ] Probar en el programa instalado y en el celular: apagar con cada opción y volver a abrir.
- [ ] Con el programa cerrado, el celular ve el avance pero no puede cancelar.
- [x] Louise de La Vallière: sacada la LoRA de Alina Clover (0,45) de la ficha viva, a pedido del usuario (respaldo `personajes.json.antes-louise-lora`). La ficha del repo no la tenía.

## 1.6.224 (23-12-2026): la ficha del entrenador sin contradicciones; instalada, sin publicar

- [x] `un_solo_traje` y `refs_del_traje`: con dos imágenes oficiales de trajes distintos manda el que más se ve en el dataset; antes se sumaban (Suou Yuki: pollera y pantalón, dos peinados).
- [x] Color de pelo: el negro, el blanco y el gris cuentan como color (`etiquetas_comunes`); un solo largo (`un_largo_de_pelo`).
- [x] `GESTO`: `skirt_hold`, `floating_hair`, `v-shaped_eyebrows` y parecidos no van a la ficha. `pantyhose` sale si está `white_pantyhose`.
- [x] `pruebas/test_entrenador_ficha.py` (11 pruebas) y comparación antes/después con los datasets de Yuki, Suisei, Laila, Alina y Lululee (Alina y Lululee, iguales).
- [x] Yatogami Tenka (imagen del usuario, solo Anima): terminada el 23-12 a las 19:19 al tercer intento, fuerza 1,0, fidelidad 0,027, detalles 92 %, ficha nueva (140 en total). Los dos primeros se cortaron: memoria virtual y Apagar desde el celular. Respaldo: `personajes.json.antes-tenka`.
- [x] Lo que el traje deja ver (`navel`, `see-through`, `bare_shoulders`…) va con la ropa y no con el cuerpo: corregido en `entrenar_lora.ROPA` con su prueba, y en la ficha viva de Tenka (respaldo `personajes.json.antes-tenka-rasgos`).
- [x] Tenka con otra ropa (6 imágenes): uniforme escolar bien, sin restos de la armadura; con «Casual» conserva la falda violeta de picos (la LoRA va a 0,85, su medida).
- [ ] Tenka: el pelo sale más negro que en el arte oficial (violeta oscuro, puntas claras).
- [x] Suou Yuki reentrenada con la 1.6.225 instalada (23-12, 19:46): fuerza 1,0, detalles 93 %, 0,342 contra 0,521 de la anterior (menos es mejor). Cambia bien de ropa; el pelo no lo deja cambiar. La anterior está en `datos\entrenamientos\respaldos\Suou-Yuki-20261223-192945.safetensors`.
- [ ] El instructivo se edita en `instalador/instructivo.html`, no en el de la raíz. El de adentro del programa 1.6.225 y de la APK 2.73 no trae lo de Apagar: sale en la próxima versión (subir el número de la APK).
- [ ] Hoshimachi Suisei: reentrenar con esto si el usuario quiere.
- [ ] Tras instalar con el programa cerrado queda solo el puente, que no atiende `cola.json`: los pedidos esperan a que se abra el programa.

## 1.6.223 (23-12-2026): medidas por ficha, sin tapar lo escrito a mano

- [x] De la 1.6.221 y 1.6.222 (otro agente, nunca publicadas): `puente/proporciones.py`, campo `medidas` en la ficha con fuente y estimadas, `respetar_figuras` en Escena y el entrenador con las medidas de la ficha.
- [x] Corregido antes de publicar: la 1.6.222 borraba el cuerpo escrito a mano («musculosa», «muslos gruesos», «alta»). `respetar_figuras(..., a_mano)` lo conserva y, con un solo personaje, sale lo que lo contradice.
- [x] Corregido: Entrenar a mano con ficha buscaba medidas en la web en el hilo de la ventana. Usa las guardadas; la preparación automática sí busca.
- [x] 7 pruebas en `pruebas/test_medidas.py` y 653.300 cruces de Escena por ficha (`pruebas/verificar_escenas.py`).
- [x] Instalada y verificada: puente 200, 139 fichas con medidas y retrato, APK firmada. Publicada con el pedido del usuario.
- [x] 8 imágenes de Miku con Anima Turbo (clásica, V6, Candy Cookie, PPPP y ropa casual de Escena): traje, peinado y proporciones bien; 5 a 8 s cada una.
- [x] Ficha viva de Miku PPPP: `mature femenale` corregido a `mature female` (respaldo `personajes.json.antes-pppp-tipeo`). La imagen casi no cambia. El setup 1.6.223 lleva todavía el error: sale corregido en la próxima versión.
- [ ] «Musculosa» a mano llega al motor con peso 1,1 y en la imagen se nota poco: probar con más peso para el cuerpo.
- [ ] Miku PPPP con ropa casual sale con dos coletas aunque la ficha dice `hair down`: buscar la causa.
- [ ] Miku V6 con fondo Ciudad: el cielo sale blanco.
- [x] LoRA de Roselia de Ako Udagawa: no hizo falta bajarla, es el mismo archivo que `roselia-anima-v1.safetensors` (misma huella SHA-256). La ficha viva y la del repo apuntan a ese (respaldo `personajes.json.antes-ako-lora`). El setup 1.6.223 todavía lleva el nombre anterior.
- [ ] Imágenes con WAI en esta versión: solo se probó el prompt.
- [ ] `compilar.py` con la salida a un archivo falla por el «⏱» si no se corre con `PYTHONUTF8=1`.
- [ ] Muchas medidas son estimadas («≈»): reemplazarlas cuando aparezca una fuente.

## 1.6.220 (23-12-2026): el entrenador mide cuánto deja cambiar la ropa y el pelo (reemplaza a la 1.6.219, instalada unas horas y sin publicar)

- [x] `entrenador/obediencia.py`: tras calibrar pide otro vestido y otro color de pelo, WD mira si aparecen (se exige el color del vestido) y cada fuerza queda en la cabecera de la LoRA (`kif_fuerza_ropa`, `kif_fuerza_diseno`; 0 = con ninguna). La 1.6.219 mezclaba las dos y guardaba 0,40 cuando no obedecía nunca: bajaba la ropa por culpa del pelo.
- [x] `puente/comfy.py`, `a_mano.otro_aspecto`: cada pedido usa su medida; sin medida, los topes de antes. Con el diseño propio no cambia nada.
- [x] `compilar.py` encuentra las LoRA desde un worktree sin el enlace `motor`.
- [x] El motor instalado arranca con «Enabled fp16 accumulation» (visto en `datos\comfyui.log`).
- [x] `entrenador/medir_loras.py --rehacer`: las 43 LoRA de Anima medidas; pesos idénticos al respaldo. 12 no dejan cambiar el pelo con ninguna fuerza.
- [x] Instalada y verificada (15:39: versión, puente 200, 139 fichas); 6 pedidos mirados en imágenes.
- [x] Publicada con la APK 2.72 y el OK del usuario; huellas de los 4 archivos comprobadas.
- [ ] Laila: con «pelo corto y azul» sale azul pero no corto; con ojos verdes le aparecen orejas en punta.
- [ ] Muchas LoRA no dejan cambiar el color de pelo con ninguna fuerza (Teto, Miku V6, Kuroko…): el dataset siempre nombra o muestra el mismo pelo.
- [ ] Laila sin lugar pedido sale sobre fondo blanco, heredado del dataset.

## 1.6.218 (23-12-2026): instalada en la PC, sin publicar en GitHub (la 1.6.217 quedó adentro de esta)

- [x] Prompteador medido con 108 ideas: 60 (de 27 bien a 59) y 48 nuevas que no había visto (47). «Hinata Hyuga», «Tanjiro», «Ryuko Matoi» (vocales largas y los dos órdenes), «Miku Nakano» ya no es Hatsune Miku, «sin lentes» no pone lentes, «barco/fiesta/piso/té/cola» traducidos (el traductor va fijo en castellano), «Zelda con el pelo corto» le gana a su diseño, y Danbooru se reintenta ante un 429.
- [x] Entrenador, personajes secundarios (Laila: 6 imágenes de las 12 que hacen falta): escenas de la web oficial sin extensión de archivo (se perdían todas), dibujos de Danbooru con más gente (recortados), video oficial del personaje (`official_videos`, `_video_oficial`), descarga de Danbooru sin 403, y el filtro de traje compara medio cuerpo con medio cuerpo. Plumas, pergaminos y fotos de cosplay quedan afuera.
- [x] Laila entrenada (solo Anima, pedido del usuario) y ficha corregida. Al instalar la 1.6.217, reponerle `identidad` si la 1.6.216 la borró.
- [x] «Lo escrito a mano manda» (`puente/a_mano.py`): 22 de 22 pedidos bien en Anima y WAI (antes 9 de 16 mal). Medido en prompts; falta verlo en imágenes.
- [x] Refinador: «sin medias/guantes», «campera de cuero», «moto», «columpio», «manos en la cadera».
- [x] Gemini en el refinador (`puente/gemini_refinar.py`): Worker `kizuna-ia` publicado en Cloudflare el 23-12 (versión a45e2046) y contestó de verdad una vez; ese día Gemini estaba saturado (503). Espera 12 s; la respuesta tardía queda en memoria. La APK no muestra todavía el aviso de qué sumó.
- [x] Elegir entre la LoRA nueva y la anterior (`windows/elegir_lora.py`, `/api/entrenar/elegir`), PC y APK 2.72 (compilada; publicada en `datos\movil`; la elección necesita la PC en la 1.6.217). Probado con una copia, falta verlo en la app instalada.
- [x] Lo escrito a mano, mirado en imágenes (23-12): la LoRA a 1,00 tapaba el pelo, la prenda y el lugar pedidos. Tope de fuerza 0,6 (otro diseño) o 0,8 (solo escena) con CFG 1, peso 1,4 e `indoors`/`outdoors` solos (`puente/a_mano.py`). `drop_stale_scene` ya no borra acciones escritas («leyendo un libro»).
- [ ] El refinador deja `hand.` suelto en «saludando con la mano». Con poca escena, Suou Yuki puede salir con letras de cartel de fondo (dataset).
- [x] Velocidad (23-12): el motor calcula en fp16 en las placas RTX (`puente/motor.py`, `opciones_placa`): de 2,05 a 2,71 pasos/s, 5,3 → 4,2 s por imagen, misma calidad. Las muestras del entrenador igual (5,8 → 4,3 s) y la memoria de análisis (`entrenador/memoria_modelos.py`) evita repetir la preparación. Probado y descartado: entrenar en fp16 (pérdida nan y el triple de lento) y apagar la memoria dinámica (más lento). Codificador, VAE y Anima Turbo quedan sin comprimir.
- [ ] Suou Yuki reentrenada: el programa dejó la LoRA anterior (0,522 contra 0,561). El usuario tiene que elegir.
- [x] La prueba de interfaz de Crear se cerraba a veces con salida 139: era `os._exit` del script de prueba con Qt abierto, después de terminar. No es del programa.
- [ ] Tanda 1 de LoRA viejas (OK del usuario, unas pocas por noche): Suou Yuki y Hoshimachi Suisei. Las 27 marcadas «antigua» las da `Entrenador.reentrenables`.
- [ ] Prueba con imágenes, compilar, instalar, verificar y pedir el OK para publicar.

## 1.6.216 + APK 2.71: INSTALADA (23-12-2026, 03:38) y publicada con el OK del usuario

- [x] `diseno_limpio` / `sin_sombra`: el arte oficial entra al entrenamiento sin letras, recuadros ni sombra plana (la sombra es la que no tiene línea de contorno: medias y piel quedan).
- [x] `color_interior`: color del interior del pelo medido a los costados del cuello y nombrado («blue inner hair»). Alina: azul; Lululee y Gabriel: nada.
- [x] Crear, PC y celular: campo «Agregar personaje» para cualquiera, con o sin ficha (`puente/personaje_web.py`, `/api/prompt/personaje`, guardado en `datos\personajes_web.json`). Cuenta como una ficha: Escena le cambia la ropa y suma a la cantidad de gente.
- [x] Refinador: «Yor Forger», «Ganyu», «2b», «Fubuki de One Punch Man», «Levi Ackerman», «Zero Two y Rem»; un lugar («en París») no es un personaje.
- [x] APK 2.71: prueba sola el puerto 10000 de Funnel y el error habla de internet.
- [x] **Alina reentrenada** (02:03-03:25, Anima 1,0 y WAI 1,0) y comparada con la anterior en 4 escenas con la misma semilla: queda la nueva (sin sombra lila, interior del pelo azul también en WAI, donde salía verde; fondos completos). En Anima los volados salen algo más flojos que antes. Muestra de Anima: detalles 91 %, colores 7,1 (fiel hasta 6,2), proporción -11 %; WAI 96 %, 3,0, +8 %.
- [x] El reentrenamiento borró `blue_gem` y `o-ring_belt`, puestos a mano: devueltos a la ficha, y `Entrenador.adornos_a_mano` los conserva de acá en más.
- [x] Imágenes reales de personajes sin ficha: destaparon dos fallas. «short hair» y «cafe» hacían refinar de nuevo un prompt ya armado (Levi sin ropa y con una mujer al lado), y un 429 del traductor apagaba Danbooru 5 minutos (todo WAI sin personajes). Corregidas y vistas en imágenes: Makima, Yor, Levi, Zero Two con Makima, en Anima y WAI.
- [x] Poses editoriales: «for a fashion photoshoot» daba estudio blanco y cara de foto; fuera de las 35 frases. Con Escuela, Playa y Ciudad sale el lugar.
- [ ] «Zero Two y Makima en un cafe» en Anima: las dos bien, pero con fondo blanco (en WAI sale el café).
- [x] Compilada, instalada y verificada (versión, puente en 8870, 139 fichas). Carpeta principal: respaldo en la rama local `respaldo/principal-2026-12-23` (sus poses de Escena son la versión vieja de las de la rama; no falta ninguna ficha ni retrato en `datos`).

## 1.6.215: INSTALADA (22-12-2026, 23:27), sin publicar: adornos chicos y Funnel

- [x] `adornos_del_diseno`: recortes ampliados del cuello, el pecho y la cintura al etiquetador. El broche de Alina pasa de 4-14 % a 61-73 %; Lululee y Gabriel, sin falsos; en 139 retratos marca 10, con adornos que existen (dudoso: el cinturón de Hagumi).
- [x] `cobertura_ropa`: lo faltante es solo lo que entra en el encuadre (con la muestra de medio cuerpo reforzaba los zapatos y dejaba afuera el broche); los adornos van primero y se miden de cerca.
- [x] Funnel activado con el OK del usuario (22-12): `la dirección .ts.net de la PC, puerto 10000` → 8870; probado por internet (200; sin código, 401). El puente que arranca con Windows no sabía la dirección: `BridgeOnly.buscar_funnel`.
- [ ] Confirmar con el usuario que el celular conecta por Wi‑Fi y por datos. El último pedido de un celular fue el 21-12 a las 13:35.
- [x] (APK 2.71) App: una dirección `.ts.net` sin puerto va al 443 y no conecta (Funnel usa el 10000); el ejemplo del campo tampoco lo muestra y el error habla solo del Wi‑Fi.
- [ ] Probar los adornos en un entrenamiento real (hasta ahora, solo la detección y el control de la muestra).

## 1.6.214: INSTALADA (22-12-2026), sin subir a GitHub

- [x] La ropa de la ficha sale de un solo traje oficial (`un_solo_traje`): la web de Alina trae también el traje casual y la ficha mezclaba capucha, shorts y abrigo multicolor con la camisa y la falda. Mandan las imágenes del usuario; sin ellas, el traje que más se repite.
- [x] Lo que muestran las imágenes del usuario queda en la ropa aunque el resto no lo vea (los mary janes de Alina salían «fuera, por no estar en el diseño»).
- [x] Gemini (`revisar_traje`) mira y corrige un solo traje (`traje_principal`): había escrito la capucha y los shorts en las descripciones de las imágenes del traje principal.
- [x] Reentreno: las medidas que el usuario escribió en las notas de la ficha van a `medidas.json` (`medidas_de_notas`, `_medidas_de_ficha`). Leídas bien en Yukina (70-56-80, 155 cm), Lisa, Taki, Yuki y Alina (80-56-84).
- [x] Copa que no cuadra con busto y cintura: se descarta (Nico Yazawa).
- [x] **Alina Clover reentrenada con la 1.6.214** (22-12, 20:23-21:08): ropa de un solo traje (camisa con volados, moño negro, tirantes, cinturón con aro, falda negra, medias blancas, mary janes; el traje casual quedó afuera), 80-56-84 y 155 cm de la ficha. Anima 850 pasos a 0,85: fidelidad 0,034, en cuerpo entero detalles 93-95 % y proporción ±2 %. WAI 850 pasos a 1,0: detalles 94 %, colores 5,3, proporción +7 %. Retrato nuevo puesto. A mano: `blue_gem, brooch, o-ring_belt` en la ropa (Anima no dibujaba la gema del moño; con ellas sale). Respaldo en D: al día (LoRA de Alina y Lululee, fichas, retratos).
- [x] La ropa quedaba con doble espacio después de cada coma al sacar la del fan art: corregido (entra en la próxima versión).
- [x] Adornos chicos del arte oficial: hechos en la 1.6.215.
- El programa completo no se puede abrir desde la consola sin administrador y la tarea «Kizuna Image Forge» no existe (decisión del usuario): la cola se corre con el mismo `Entrenador` desde un script, que llama a `finalizar` igual que la ventana Entrenar.

## 1.6.213: instalada (22-12-2026) y reemplazada por la 1.6.214

Pedido: «el peso de los trajes también sea mayor […] y revisá que las proporciones, sus 3 medidas, sean las correctas».
- [x] `MedidorDiseno` comprobado con imágenes nuevas de Lululee: la ficha actual da detalles 0,94-0,95 (fiel) y una variante con jabot y bolso, 0,88-0,91 (rechazada). Los cortes siguen bien con ella; falta otro personaje.
- [x] Lululee en Anima: el broche con gema del pecho era el error. Ficha viva con `neck_ribbon, white_ribbon` (respaldo `personajes.json.antes-lululee-cinta`) y retrato nuevo sin moño ni chaleco (el anterior en `retratos\anteriores\363f7d843749-antes-cinta.png`). Con Turbo (cfg 1) el negativo no actúa: las correcciones van en positivo.
- [x] Entrenador: recortes de detalle del traje ×2 (`PESO_DETALLE`) y el arte oficial con sus recortes, la mitad de lo que ve el entrenamiento aunque no haya imágenes del usuario (`PARTE_DISENO_OFICIAL`).
- [x] Altura oficial al cuerpo: hasta 155 cm `petite`, desde 168 `tall_female` (`cuerpo_por_medidas`); `medidas.json` se guarda también con solo la altura y, sin busto, el busto sale del escaneo de lo oficial.
- [x] Lululee reentrenada en Anima con los pesos nuevos (900 pasos, fuerza 1,0): detalles 96 % contra el arte oficial (antes 90-93 %), tiras del pecho y cinturón como el diseño; en otra escena respeta el traje pedido. Adoptada; la anterior en su carpeta de entrenamientos (`Lululee-Ashford.antes-1.6.213.safetensors`). Ficha con `petite` (149 cm).
- [x] Revisión de las 139 fichas contra las medidas publicadas (AniList, Fandom, Baidu Baike, web oficial): 42 con medidas. Corregidas en las fichas vivas (respaldo `personajes.json.antes-medidas-20261222`): Kotori de `large_breasts` a `small_breasts` (oficial 145 cm, 72-53-74), `petite` en 15 fichas de 155 cm o menos y `narrow_waist` en Saten (cintura 58). Sin tocar las medidas que dio el usuario.
- [x] El buscador leía «copa E» para Nico Yazawa (74-57-79) de un «(E)» suelto de la wiki francesa: una copa que no cuadra con busto y cintura ahora se descarta (va en la 1.6.214, la 1.6.213 ya estaba compilada). Dia Kurosawa («copa A» con 80-57) queda con `medium_breasts`.
- [x] Prendas oficiales que la muestra no dibuja: reforzadas ×1,2 en la ropa de la ficha (`anotar_faltantes`).
- [x] 1.6.213 compilada; se instala sola cuando la GPU quede libre.
- [x] El setup toma las fichas vivas (139 fichas, 139 retratos): las correcciones llegan a los usuarios nuevos.

## 1.6.212: INSTALADA (21-12-2026, 13:46; APK 2.70 publicada para el celular, sin subir a GitHub)

- [x] El entrenador compara la muestra con el arte oficial de cuerpo entero: detalles, colores del traje y proporciones (`MedidorDiseno`). Decide la fuerza y el segundo intento.
- [x] Prendas falsas del diseño fuera (`ropa_falsa`) y color a las que no lo tienen (`colores_prendas`), sin Gemini.
- [x] Separa al personaje de cualquier arte oficial: letras, marco, escenario u otras personas (`sobre_blanco`, `elector`).
- [x] Trajes alternativos vistos en las imágenes bajadas (`outfits_in_dataset`).
- [x] Gemini solo si responde: un reintento a los 6 s y pausa de 10 minutos (`gemini.responde`). Revisa el traje prenda por prenda (`revisar_traje`).
- [x] Lululee Ashford corregida: ficha, LoRA de Anima nueva (900 pasos, fuerza 1,0) y LoRA de WAI (500 pasos, 1,0). La anterior está en su carpeta de `entrenamientos` como `Lululee-Ashford.anterior.safetensors`.
- [ ] Los cortes (detalles 0,90; colores 6,2; proporciones 15 %) se ajustaron solo con Lululee: revisarlos con los próximos personajes.
- [ ] En Anima, el traje de Lululee todavía no es exacto (cinturón y pecho); en WAI sí.

## 1.6.211 + APK 2.70: instalada y reemplazada por la 1.6.212 (21-12-2026)

- [x] **LoRA para Anima, para WAI o las dos en el mismo entrenamiento**: desplegable «Entrenar para» en la PC y el celular (`Entrenador.destino`, se guarda en `entrenamientos\ajustes.json`; sin elegir nada, las dos si WAI está instalado). `entrenar_lora.py --familia anima|checkpoint|ambas`; la de WAI se llama `<Nombre>-WAI.safetensors`.
- [x] WAI entra en 8 GB: 768 px, fp8, sin descarga, 5,6 GB, 1,65 s por paso. Pérdida con peso min-SNR (el nodo de ComfyUI compara la imagen limpia).
- [x] Probado con Lululee Ashford: 500 pasos, 17 minutos en total, fidelidad 0,015 y el traje calcado, mejor que la de Anima (0,022). Se salteará el segundo intento si la de WAI ya mide 0,025 o menos.
- [x] «Anima + WAI» en un solo trabajo, corto (20 pasos cada una): salen las dos. Si WAI falla o se corta, la de Anima y su ficha se guardan.
- [x] Ficha: las dos LoRA juntas; lo que solo WAI necesita va en `illustrious_ajuste` (`puente/para_illustrious.py`). Sumar la de WAI a una ficha que ya existe no le cambia nada más.
- [x] Gemini mira la muestra de WAI (`gemini_vision.revisar_wai`) y corrige solo ese ajuste. Probado con Gemini real. Lo que aprenden el autocontrol y «Pulir con Gemini» con WAI va aparte.
- [x] Compilada e instalada con el OK del usuario.
- [ ] Un «Anima + WAI» completo desde el programa instalado, y ver el desplegable en pantalla (se probó sin ventana y con javac).
- [x] La LoRA de WAI de Lululee está en su ficha.
- [x] El `bow` falso de Lululee: corregido en la ficha, en la LoRA y en el entrenador.

## 1.6.210 + APK 2.69: instalada en la PC (21-12-2026), sin subir a GitHub

- [x] **WAI-Nsfw-Illustrious-17** en `models\checkpoints` (Civitai, versión 2883731, 6,94 GB, SHA-256 comprobado).
- [x] **Fichas para Anima y para WAI**: campo nuevo `illustrious` y sección «WAI / Illustrious» (etiquetas y LoRA) en el editor de la PC y del celular. En `personajes.json` queda vacío mientras es automático (`puente/para_illustrious.py`, `armar`) y así sigue los cambios de la ficha; solo se guarda lo escrito a mano. Las 138 fichas lo tienen; la parte de Anima no cambió.
- [x] Medido en Danbooru: 50 fichas tienen LoRA de Illustrious; de las otras 88, WAI conoce bien a unas 72.
- [x] Probado con 15 fichas en WAI: 6 comparadas con y sin la adaptación (Kotori, Suzune y Asuna mejoran mucho; Lisa sale igual) y 9 de las menos conocidas o versiones de Miku. Corregido solo para WAI: `eye_reflection` dibujaba un ojo suelto (Noriko) y `round_eyes`, dos círculos por ojos (Himari).
- [x] NoobAI-XL borrado de `models\checkpoints` con OK del usuario. Queda su ControlNet Canny, que se usa con WAI.
- [ ] Parecido flojo en WAI sin LoRA: Alina Clover (mechón verde), Uzen Kyouka (pelo celeste y cuernos), Romelia (chaqueta celeste).
- [ ] LoRA de Illustrious para las que WAI casi no conoce: hay en Civitai para 16 de 17 (no para Snow Miku 2027). Falta el OK del usuario para bajarlas.
- [ ] Ver el editor nuevo en la PC y en el celular (se probó sin ventana y con javac).

## 1.6.209: instalada en la PC (21-12-2026, 05:25) y publicada (main + release v1.6.209)

- [x] **Real-ESRGAN en la instalación** (`windows/instalacion.py`): el asistente baja `RealESRGAN_x4plus_anime_6B.pth` (17,9 MB, GitHub de xinntao, SHA-256 comprobado) con los demás modelos. Si falla, la instalación sigue y lo vuelve a intentar después. Probado en carpetas temporales: descarga real, copia desde otra instalación, archivo dañado, dirección caída y cancelación.
- [x] **«Posando para la foto · Editorial»**: «for an editorial portrait» dibujaba una cara gigante o vistas repetidas al lado del cuerpo (3 de las 10 poses; en esas tres, 9 de 9 imágenes). Ahora dice «for a fashion photoshoot», como las poses de Sesión: 12 de 12 imágenes sin repetición, con tres semillas. Las 10 casuales salieron bien. Probado en Anima Turbo con una mujer adulta sin ficha ni LoRA.
- [x] **Respaldo de personajes y llave de la APK** en `D:\Respaldo Kizuna Image Forge\2026-12-21`: 457 archivos, 16 GB, comparados uno por uno (`SHA256SUMS.txt`). Tiene fichas, retratos, dataset, las LoRA que usan las fichas y `llave-apk\android-dev.jks`.
- [x] Carpeta `traspaso/` con `TRASPASO.md`, `HISTORIAL.md` y la copia de la memoria de Claude (esta última fuera de git: el repo es público).

## Lo que falta

### Para decidir (el usuario)
- [x] (decidido el 23-12: sí, unas pocas por noche) Reentrenar o no las ~32 LoRA propias anteriores a la 1.6.185, que se entrenaron con el error de los latentes. Incluye a Alina Clover (aprendió texto) y a Suou Yuki.
- [x] (hecho el 23-12) Poner al día la carpeta principal: su `main` quedó en la 1.6.108, con 20 archivos cambiados. Su `.gitignore` viejo no excluye `datos/`: no usar `git add -A` ahí.
- [ ] Borrar o no el borrador de release v1.6.187 y los cambios sin guardar de `build\codex-poses-194`. (Respaldos y compilaciones viejas: borrados el 23-12 con su OK, 16 GB.)
- [ ] En Turbo, si vuelve el contraste fuerte de «Dramática», «Iluminación dinámica», «Luz lateral dramática», «Luz Rembrandt», «Halo solar» y «Cine negro» (hoy se saca porque quemaba la imagen).
- [ ] «Sacar la otra IA» (pedido del 18-12): falta saber cuál; el programa no tenía otra IA de búsqueda.

### Entrenador
- [ ] Un entrenamiento real completo con la 1.6.194 o posterior: calibración con CCIP, «Desde una ficha de diseño» y Gemini se probaron por partes. El último (Azuma Yachiho, 21-12 00:12) es anterior.
- [ ] De una ficha de diseño salen 3 vistas (frente, perfil y busto): faltan la espalda y las expresiones.
- [ ] El etiquetador WD confunde muñequeras con `white_gloves`; el entrenador no lo corrige solo.
- [ ] Un reentreno no rehace la ficha aunque nadie la haya tocado a mano (`Entrenador.asignar`).
- [ ] Campo «Medidas oficiales» en la ficha (PC y celular).
- [ ] Mostrar de dónde salió cada imagen (oficial, anime, fan art) y dejar sacar las que no van antes de entrenar.
- [ ] «Desde un video»: no detecta los títulos grandes superpuestos al personaje ni los cuadros de diálogo translúcidos.
- [ ] Lector de hojas: la personalidad en español de la hoja de Yuki sale ilegible.

### Imágenes y Escena
- [ ] Con las poses editoriales, el escenario elegido casi no aparece: con «Escuela» salió pared lisa en 3 de 3. Revisar si pasa también con las de Sesión y otros fondos.
- [ ] Autocontrol: la medición de ojos puede tomar un mechón de pelo (Ran); no mide los ojos si van del mismo tono que el pelo; no distingue lavanda de violeta.
- [ ] Mostrar en Crear (PC y celular) qué corrigió el autocontrol.
- [ ] Ofrecer «Retocar caras» sobre imágenes de la galería.
- [ ] Imágenes de COTE: pies cortados de Horikita, camisa naranja de Amasawa; rehacer el retrato de Horikita.
- [ ] Pulir ~1300 frases en inglés del catálogo de Escena que no son etiquetas de Danbooru.

### Fichas
- [x] Ako Udagawa ya usa `roselia-anima-v1.safetensors`, como sus compañeras (23-12-2026).
- [ ] Hatsune Miku Snow 2027 y Hatsune Miku Candy Cookie Chocolate no tienen personalidad ni rutina. (Nonoka Miyanaga, Miyako Fuji, Yuki (Animates) y Cissia quedan sin personalidad por decisión del usuario.)
- [ ] Hoja de referencia de Kyouka en alta resolución.

### Para mirar a la vista (el usuario)
- [ ] Una pose «Posando para la foto · Editorial» con un personaje propio y su LoRA (se probó sin ficha).
- [ ] Imágenes nuevas de Yuki, Lisa Imai, Yukina, Alina Clover y Taki Shiina con las medidas corregidas.
- [ ] Que «Rutina» y «Desprevenida» salgan fieles y que sin ellas no aparezcan los objetos del personaje.
- [ ] Que el puente arranque solo después de reiniciar la PC.
- [ ] El setup en una PC limpia, con las páginas nuevas del asistente y la de Créditos.
- [x] La app fuera de casa (Funnel con datos móviles): probada por el usuario el 25-12.
  - Revisado el 25-12: la clave de Tailscale de la PC no vence, el Funnel responde por internet (200; sin código, 401) y Tailscale arranca con Windows sin iniciar sesión.
  - [x] El puente arrancaba recién al iniciar sesión en Windows: resuelto en la 1.6.242.

### Sin confirmar
- [ ] Que el guardián relance el programa en una caída real (no hubo ninguna: `datos\guardian.log` no existe).
- [ ] Que RivaTuner ya no se inyecte en el programa: mirar `tasklist /m RTSSHooks64.dll` desde una consola de administrador.
- [ ] Por qué desaparecieron los datasets de Kei, Himari, Nibutani y Kyouka el 10-12. Hoy en `datos\datasets` solo está Gabriel Tenma White.

## Cerrado en la revisión del 21 de diciembre

Figuraba abierto y se comprobó en la PC:
- Entrenadas y en sus fichas: Itsuka Kotori (19-12, fidelidad 0,041, ropa 94 %), Ichinose Honami, Amasawa Ichika, Sakayanagi Arisu, Horikita Suzune, Hatsune Miku Snow 2027 y Candy Cookie Chocolate.
- La biblioteca ya no pisa las fichas que cambió otro proceso (`Biblioteca._cambiado_afuera`).
- Cierres del programa: ninguno registrado desde el 12-12 a las 06:20.
- Clave de Gemini cargada y activa. Licencias de Anima, Camie y DeepGHS en los créditos.
- Interruptores de Autocontrol, Retocar caras y Nitidez (1.6.165). Ropa de Dia Kurosawa cargada.
- El usuario probó las dos apps y se publicaron la 1.6.206 y la 1.6.208.

Las validaciones en el celular de versiones viejas de la APK (1.50 a 2.57) se sacaron de la lista por superadas; no se probaron una por una. Siguen en el historial.


## Entrenador · PC 1.6.283 instalada (140c506), validación visual pendiente

Al reentrenar se vuelve a consultar el perfil web. Los reintentos conservan fuentes, rasgos, trajes y medidas por campo. Gemini, si está habilitado, también puede completar fichas sin detalles o trajes documentados. El informe distingue las comparaciones pendientes por nombre de traje. Antes de dar por validada la fidelidad visual, comparar una muestra real con las láminas de referencia. Las pruebas simuladas no evalúan la calidad de la imagen.

- Revisión instalada en PC 1.6.287 (aaff794). Se separó el sorteo del traje del de la pose y se quitó la acción de baile del traje árabe cuando se elige pose. Cruce de 591 opciones de ropa por 448 poses con semilla 77, ficha de prueba y trajes alternativos simulados. Las diferencias restantes corresponden a falda y calzado. Falta verificación visual.

- Vestimenta instalada en PC 1.6.287 (aaff794). Se sumaron 36 vestidos cortos escotados a los 12 existentes. El selector aleatorio incluye los 48. Prueba de prompts de Anima Turbo con 448 poses y 49 opciones incluido el sorteo, semilla 77. Queda validar imágenes.
