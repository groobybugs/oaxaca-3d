# Rendimiento y presupuestos de carga

Presupuestos comprobados por `scripts/size-report.mjs` (con `KB = 1024` y `zlib.gzipSync` nivel 9 para gzip):

- **JS inicial gzip** <= **330 KiB** (`337,920 B`): suma de los scripts `<script type="module">` y `modulepreload` del `index.html` más sus `import`/`export` estáticos.
- **Cada GLB crudo** <= **250 KiB** (`256,000 B`): revisa los bytes sin comprimir de todos los `.glb` de `dist/` y falla si no hay ninguno.
- **Datos de primera vista gzip** <= `Math.round(1.2 * 1024 * 1024)` = **1,258,291 B (1,228.8 KiB)**: suma gzip de los activos que entran en la primera vista según las reglas del script.

El script imprime tamaño crudo y gzip de cada activo de `dist/` y sale con código `1` si se excede algún presupuesto.

## Estado actual medido en Oaxaca

Medido en este repositorio con `pnpm build` y `node scripts/size-report.mjs dist` (ambos con **exit 0**; salida final `SIZE REPORT PASS`):

| Medición | Valor medido en Oaxaca | Presupuesto | Uso |
|---|---:|---:|---:|
| JS inicial gzip (2 chunks eager) | **332,581 B (324.8 KiB)** | 337,920 B (330.0 KiB) | 98.4 % |
| Datos de primera vista gzip (66 activos) | **970,699 B (947.9 KiB)** | 1,258,291 B (1,228.8 KiB) | 77.1 % |
| GLB más pesado (`santo-domingo/lod1.glb`, crudo) | **249,448 B (243.6 KiB)** | 256,000 B (250.0 KiB) | 97.4 % |

- **Chunks JS iniciales (`eager JS`)**: `index` (`147,333 B` crudos / `47,673 B` gzip) y `maplibre` (`1,057,004 B` crudos / `284,908 B` gzip). `47,673 + 284,908 = 332,581 B`.
- **`modulepreload`**: solo el chunk de `maplibre` (`explicit modulepreload links` tiene 1 entrada); `OK no eager modulepreload for lazy chunks` (`info eager-preload-of-lazy=0`).
- **Chunks JS diferidos (`lazy JS`, 8)**: `GLTFLoader`, `chunkWorker`, `cityChunks`, `districtGeometry`, `extras`, `finishes`, `three` y `treeGeometry`. `three` y `GLTFLoader` entran por `import()` solo cuando hace falta (`src/models3d.ts` importa `GLTFLoader` de forma diferida); `three` mide `532.29 kB` crudo y `135.87 kB` gzip según la salida de Vite.

### Modelos GLB en Oaxaca

Tamaños **crudos** (los que revisa `scripts/size-report.mjs` con presupuesto `256,000 B` = 250 KiB) de los 14 GLB actuales:

| Modelo | `lod0.glb` | `lod1.glb` | Presupuesto 250 KiB |
|---|---:|---:|---:|
| `auditorio-guelaguetza` | 104,656 B (102.2 KiB) | 222,336 B (217.1 KiB) | OK |
| `catedral` | 103,876 B (101.4 KiB) | 227,548 B (222.2 KiB) | OK |
| `monte-alban` | 109,752 B (107.2 KiB) | 232,304 B (226.9 KiB) | OK |
| `quiosco` | 107,960 B (105.4 KiB) | 201,416 B (196.7 KiB) | OK |
| `santo-domingo` | 105,852 B (103.4 KiB) | 249,448 B (243.6 KiB) | OK |
| `soledad` | 104,320 B (101.9 KiB) | 239,336 B (233.7 KiB) | OK |
| `teatro-macedonio-alcala` | 106,280 B (103.8 KiB) | 247,876 B (242.1 KiB) | OK |

- Los 14 GLB están bajo `250 KiB`. Los generadores y validadores aplican además topes más estrictos a `lod0` (`< 110 KB` o `< 112,640 B` según el modelo; los `lod0` aquí miden entre `101.4` y `107.2 KiB`), y `geometry/santo-domingo.py` con `geometry/validar_santo-domingo.py` exigen `lod1` menor que **`250,000 B`** (`249,448 B` real). El contrato de `LANDMARKS.md` declara `110 KiB` (`112,640 B`) y `250 KiB` (`256,000 B`).
- Los 7 `lod0.glb` suman **742,696 B** crudos (`268,917 B` = 262.6 KiB sumando el `gzipSync` nivel 9 de Node de cada archivo, medido aparte de `size-report.mjs`).

### Datos de primera vista en Oaxaca

- Total: **970,699 B gzip** (`2,934,326 B` crudos) en **66 activos**, sobre presupuesto de **1,258,291 B (1228.8 KiB)** (`77.1 %` usado).
- `size-report.mjs` **excluye** de esa suma: los `lod1.glb`, el JS diferido (`lazy JS`), todos los `.pmtiles`, las teselas `data/dem/`, las zonas de `data/vida/` salvo `zonas.json` y `0_0.json`, las zonas de `data/arboles/` salvo las seis iniciales (`-1_-1`, `-1_0`, `-1_1`, `0_-1`, `0_0`, `0_1`) y los `.woff2` con subconjuntos `cyrillic`, `greek`, `vietnamese` o `latin-ext`.

## Formato de los GLB

Leído de las cabeceras glTF JSON de los 14 GLB actuales de Oaxaca:

- Geometría indexada en primitivas por panel y nodo sin transformación (identidad). `base_y` es `0` en los siete `meta.json` como plano de referencia; los límites verticales reales (`y_min`/`y_max`) están en `meta.json` (`y_min = 0` en cinco modelos, `-28.26` en auditorio y `-23.0` de faldón en monte-alban) y los comprueba `scripts/verify-glb.mjs`.
- Todos los accessors `POSITION` de los 14 GLB declaran `min` y `max` (y son `float32`, VEC3, componentType `5126`).
- `NORMAL`: `int8` normalizado (`5120`, `normalized: true`) en seis modelos y `float32` (`5126`) en `quiosco`.
- `TEXCOORD_0`: `float32` (`5126`) en los modelos que lo usan salvo `catedral` (`uint8` normalizado, `5121`); `quiosco` no tiene `TEXCOORD_0` ni texturas `map`.
- `COLOR_0`: `uint8` normalizado (`5121`) en los GLB que lo traen (`teatro-macedonio-alcala` lo trae en `lod1` y no en `lod0`). `_PANEL`: `uint8` (`5121`) sin normalizar en todos.
- `KHR_mesh_quantization` está en `extensionsUsed` y `extensionsRequired` en 4 de los 7 (`auditorio-guelaguetza`, `monte-alban`, `santo-domingo`, `teatro-macedonio-alcala`); `catedral`, `quiosco` y `soledad` no declaran extensiones.
- Alineación de 4 bytes en vistas del buffer BIN y chunks JSON/BIN; texturas `image/png` embebidas, sin `uri` externo en `images` ni `buffers`.

## Comandos y comprobaciones

Usa el intérprete del entorno Python del pipeline (`VENV` apunta a esa carpeta, igual que en `pipeline/run_all.sh`): los generadores y cuatro validadores usan solo stdlib, pero `validar_soledad.py` y `validar_catedral.py` necesitan además `pmtiles`, `mapbox_vector_tile`, `numpy`, `Pillow` y `shapely` del entorno.

```sh
# Generadores por modelo (reescriben public/landmarks/<id>/*.glb y meta.json; son deterministas)
"$VENV/bin/python" -B geometry/catedral.py
"$VENV/bin/python" -B geometry/quiosco.py
"$VENV/bin/python" -B geometry/santo-domingo.py
"$VENV/bin/python" -B geometry/soledad.py
"$VENV/bin/python" -B geometry/teatro-macedonio-alcala.py
"$VENV/bin/python" -B geometry/monte-alban.py
"$VENV/bin/python" -B geometry/auditorio-guelaguetza.py

# Los seis validadores de geometry/ (solo lectura; exit 0 y RESULT PASS)
"$VENV/bin/python" -B geometry/validar_catedral.py
"$VENV/bin/python" -B geometry/validar_santo-domingo.py
"$VENV/bin/python" -B geometry/validar_soledad.py
"$VENV/bin/python" -B geometry/validar_teatro-macedonio-alcala.py
"$VENV/bin/python" -B geometry/validar_monte-alban.py
"$VENV/bin/python" -B geometry/validar_auditorio-guelaguetza.py

# Pruebas, compilación y presupuestos (el quiosco también se prueba en tests/plaza.test.ts)
pnpm test
pnpm build
node scripts/size-report.mjs dist

# Verifica los 14 GLB con GLTFLoader contra los límites y_min/y_max de cada meta.json
node scripts/verify-glb.mjs public/landmarks

# Opcional: además compara triángulos contra una carpeta base BASE_GLB con <id>/lod*.glb
BASE_GLB=/ruta/a/glb_previos   # carpeta base que contiene <id>/lod*.glb
node scripts/verify-glb.mjs public/landmarks "$BASE_GLB"
```

- **Seis monumentos tienen validador** en `geometry/validar_<modelo>.py` (los seis dan `RESULT PASS` y `exit 0` con el Python del entorno, comprobado). El quiosco se genera con `geometry/quiosco.py` y se comprueba en `tests/plaza.test.ts` (pesos, glTF, `_PANEL`, `min`/`max` de altura, `meta` e `índice`) y con `verify-glb.mjs`.
- Los `validar_*.py` comprueban el contrato glTF, topes de peso, cotas y planta, giro `heading_deg` contra huellas reales, `hide_ids` y coherencia entre `meta.json`, `public/landmarks/index.json` y `ciudad.json` según la regla de `height_m` de cada modelo.
- `scripts/verify-glb.mjs` parsea cada GLB con `GLTFLoader` de `three` en Node (sustituyendo la carga de imágenes por un stub) y comprueba sus límites verticales `y_min`/`y_max` de `meta.json` (tolerancia `0.001` m; si faltan usa `base_y` y `height_m`), peso dentro de presupuesto y triángulos no vacíos. Imprime `OK` solo si el archivo pasa todas las comprobaciones; ante cualquier fallo imprime `FAIL` por stderr y termina con código `1`. Si recibe segundo argumento o `OLD_GLB_DIR`, compara además los triángulos del espacio de mundo con `maxPosError < 0.01` m O pasando la carpeta base en la variable de entorno `OLD_GLB_DIR`.
- `scripts/size-report.mjs` sigue los `import`/`export` estáticos desde el HTML de entrada para identificar el JS inicial y falla si un `modulepreload` apunta a un chunk que no es estático inicial.

## Otros datos de primera vista y carga en Oaxaca

- **Verde y suelos** en `public/data/superficies.pmtiles` (`2,107,653 B`): capas `verde`, `suelos` y `copas`, servidas por teselas visibles (`superficies.pmtiles` se consulta por rangos y no entra en el total de primera vista de `size-report.mjs`).
- **Relieve** en `public/data/dem/` (WebP sin pérdida Terrarium): **80 teselas**, **3,693,116 B** sumados (`du -sh` da `3.7M`), paso de altura `0.1` m en z13, `0.5` m en z12 y `1` m en z10–z11. Las teselas individuales no entran en la suma de primera vista.
- **Texturas WebP** en `public/textures/`: 25 archivos `.webp` que suman `86,614 B` crudos (los PNG originales quedan en `pipeline/textures/`).
- **Centro detallado** (`public/data/centro.json`): **493** edificios (`pipeline/centro.py`).
- **JSON compartidos** (`sharedJson` en `src/data.ts`): cada ruta se pide y parsea una sola vez (memoizada por promesa).
- **Animación** con temporizador compartido por mapa (`requestAnimationRepaint` en `src/mapUtils.ts`, `ANIMATION_GAP_MS = 28` ms, unos 30 cuadros por segundo) y solo mientras la capa esté animando y en vista.

### Marcas de edificios cubiertos por bloques (2026-12-27, revisado)

Un bloque visible **se dibuja siempre**, también con la cámara en movimiento, mientras el zoom esté en el rango activo (`enabled`); no se apagan las fachadas por mover la cámara. En un recorrido de 15 s y 600 m a z17.6 los bloques nuevos siguen entrando con ritmo acotado. Mismos bloques objetivo (12), `maxAlive` (16), radio y árboles.

- **Histeresis en z16**: los bloques entran en `CITY_MIN_ZOOM` (16) y salen bajo `CITY_EXIT_ZOOM` (15.8); oscilar alrededor de 16 ya no apaga y enciende miles de marcas. Un cruce del rango de zoom se aplica de inmediato.
- **Deltas por referencias en vez de recorrer todo**: `ChunkStreamPlanner` cuenta en cuántos bloques visibles está cada ID y entrega `takeHiddenDelta()` (solo el cambio neto desde la última vez; cargas, subidas y revelados de bloques aún no visibles no invalidan `getHiddenIds()`). `applyCoveredChanges` solo llama `setFeatureState`/`removeFeatureState` por los IDs cuyo valor efectivo cambia (contando la base del Centro/modelos) y nunca re-marca edificios de bloques que no cambiaron.
- **Intercambio atómico en lotes**: los meshes dibujados en cada cuadro son exactamente los de `r.visible` y `setVisible` se confirma después de `renderScene`. En el cuadro siguiente `prepare()` ya aplicó las marcas antes de pintar y `m.visible` toma el nuevo `r.visible`: sin cuadros dobles ni huecos. En movimiento los visibles nunca se ocultan (`hiding` vacío) y la entrada de lotes se confirma cada ~320 ms (hasta 3 por lote; en reposo cada cuadro hasta 4).
- **Streaming con ritmo acotado en movimiento, no detenido**: replanificación de cámara a ~5 Hz (cada 200 ms), 1 inicio de carga nuevo por replanificación (con el tope de 4 cargas simultáneas del planner), 1 subida de malla cada ~300 ms (en reposo 1 por cuadro) y upgrades LOD `far→near` al detenerse. Se cancelan cargas `loading`/`ready` no deseadas (nunca visibles) para que el worker priorice teselas delante de la cámara. Los bloques visibles están protegidos de desalojo por subida (`protect` en `tryAdmit`).
- **Cotas antes de mostrar, refinado en reposo**: un bloque nuevo hace su pasada inicial de cotas (`processElevationBatch` paso 1, también en movimiento con lote acotado de 128 consultas / 2.2 ms por cuadro) antes de pasar a `active`; `batchToShow` solo elige bloques `active` y sus posiciones ya van asentadas en el primer cuadro dibujado. El refinado de cotas de bloques ya visibles espera a que la cámara se detenga.
- **Salida escalonada al alejarse**: al pasar el límite de zoom los bloques salen de dos en dos por cuadro, cada uno en el mismo cuadro en que vuelven sus planos. Antes salían todos juntos y quitar unas 6,600 marcas costaba un cuadro de 230 ms con el procesador limitado a la cuarta parte.
- **Árboles y arbustos por turnos**: con la cámara en movimiento la selección se rehace a lo sumo cada 450 ms y siempre al detenerse (`moveend`). Antes se repetía completa con cada zona que terminaba de cargar.
- **`initializeTileState` con la conducta de MapLibre limitada a la tesela**: se pasa `st.state` filtrado a los IDs del bucket de `buildings-3d` de esa tesela, **incluidas las tumbas `{}`** (`tileFeatureStatesForBucket` / `installCoveredTileFilterOnState`), exactamente igual que MapLibre salvo omitir IDs que esa tesela no contiene (0 posiciones). No se lleva cuenta propia de lo ya aplicado: las marcas puestas o quitadas por `coalesceChanges` en teselas a la vista desfasaban esa cuenta cuando la tesela pasaba por la reserva y dejaban edificios invisibles sin marca.

## Alineación de las capas propias

`placeLocalFrame` (`src/mapUtils.ts`) usa `PROJECTED_RADIUS_M = 6378137` en horizontal (`localMeterScale`) y `MAPLIBRE_RADIUS_M = 6371008.8` en altura, que es el radio de `meterInMercatorCoordinateUnits()` de MapLibre. Según el comentario de `src/mapUtils.ts`, usar el radio de MapLibre en horizontal dejaba todo un `0.11 %` más lejos del origen (hasta `7` m en las orillas). `tests/localFrame.test.ts` vigila `placeLocalFrame`.

## Historial heredado de Pachuca 3D (no medido en Oaxaca)

Todo lo de esta sección se midió en **Pachuca 3D** (otra ciudad, centro del Reloj Monumental, 11 bloques del centro y 347 teselas z16 citadas en la nota original), el **2026-12-25**, y se conserva solo como historial del motor: **no son cifras actuales de Oaxaca** (el centro de Oaxaca tiene 493 edificios y `city.pmtiles` 500 teselas z16). No se repitieron aquí las pruebas de red simulada ni de CPU frenada.

- En Pachuca, la primera optimización histórica bajó el JS inicial de ~504,755 B (492.9 KiB, un solo chunk) a ~311,134 B (303.8 KiB) en ese proyecto, separando `maplibre` y `three` y cargando diferidos con `import()`. En Oaxaca el valor actual medido es el de la tabla superior (`332,581 B`).
- **Primera visita en Pachuca** (celular, CPU 4× frenada, HTTP/2, mediana de 3 corridas; centrales con fachadas): 4G normal (9 Mbps, 85 ms) de `2.9` a `2.3 s`; 4G lento (1.6 Mbps, 150 ms) de `8.2` a `6.1 s`. Datos bajados de `2708` a `1865 KB` (4G normal) y de `2825` a `1892 KB` (4G lento). Con la petición encadenada de bloques, los 11 bloques del centro de Pachuca quedaron listos a los `4.4 s` en 4G normal y `11.9 s` en 4G lento.
- **Acercar y alejar en Pachuca** (entre z14 y z17.6 con animación de 0.9 s): vista completa de `2.0` a `1.0 s`; cuadros de más de 50 ms de `13–19` a `3–11`; trabajo de dibujo al acercar de `2.4` a `1.9 s`. Técnicas citadas del motor (bloques guardados fuera de vista, estado por edificio `covered` en vez de `setFilter`, un bloque entra/sale por cuadro, `cacheTerrainCoords`/`cacheTerrainZoom`, `fitBounds` con esfera por bloque en `CityChunks`, `src/archive.ts` con URLs `?r=` por rango para paralelizar Range) siguen presentes en el motor de Oaxaca.