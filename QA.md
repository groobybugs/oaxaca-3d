# QA visual y de rendimiento de Oaxaca

Script automatizado sin dependencias nuevas del paquete: `qa/visual.mjs`. Controla el binario `playwright-cli` (variable de entorno `PLAYWRIGHT_CLI` si se define, o `playwright-cli` en `PATH`) mediante `child_process.spawnSync` en una sesión propia llamada `qa-visual` (abierta headless con `about:blank`) y cierra solo esa sesión al terminar.

Las vistas están en `qa/visual-views.json` y apuntan a lugares de Oaxaca. El script espera una app ya servida y que exponga `window.__atlas` (`map`, `is3d`, `toggle3D`, `districtLayer`).

## Uso

La app sirve por defecto en el puerto `4188` (`package.json` y `vite.config.ts`). En una terminal, desde la raíz del paquete:

```sh
pnpm dev
```

En otra terminal, con el servidor ya arriba:

```sh
node qa/visual.mjs --url http://127.0.0.1:4188/ --out .qa/visual
```

También sirve contra `pnpm preview` (tras `pnpm build`), que usa el mismo puerto `4188`. El directorio `.qa/` está en `.gitignore`.

Opciones:

- `--url URL`: URL de la app ya servida (obligatoria).
- `--out DIR`: directorio de salida (obligatorio; se crea recursivamente si no existe). Las rutas de salida de abajo se refieren a este `DIR`.
- `--views FILE`: vistas JSON alternas (por defecto `qa/visual-views.json`, resuelto respecto a la carpeta del script `qa/`). Si se pasa una ruta por `--views`, se resuelve con `path.resolve` respecto al directorio de trabajo actual.
- `--timeout MS`: tiempo máximo de espera de carga e `idle` inicial en milisegundos (por defecto `45000`, mínimo `1000`). Un valor no numérico o menor que `1000` lanza error de argumentos.
- `--help` o `-h`: imprime la línea de uso y sale con código `0` sin abrir navegador.

Si faltan `--url` o `--out`, o llega una opción desconocida, el script termina antes de abrir sesión con código de salida `1`.

Salida en `DIR`:

- `DIR/report.json`: estado global (`ok`), `globalAssertions`, `failures`, `errors`, estado inicial (`initialState`), métricas de carga (`load`), `webgl`, `benchmark` y detalle de cada vista (`views`, con `requestedCamera`, `state`, `expectedDistrictActive`, `distanceFromPlazaM`, `png`, `assertions`, `ok` y `error`).
- `DIR/index.html`: hoja de contactos en español con título `QA visual Oaxaca · Atlas 3D` y encabezado `QA visual y de rendimiento del atlas de Oaxaca`, todos los PNG, insignias `PASS`/`FAIL` (con la marca `(no aplica)` cuando una aserción tiene `applicable: false`), paneles de resumen de benchmark, WebGL, dibujo y carga, aviso de SwiftShader si aplica y aserciones globales.
- `DIR/NN-<id>.png`: captura de cada vista, numerada desde `01` según el orden del JSON, con los caracteres del `id` fuera de letras, números, punto, guion bajo o guion medio cambiados a `_`. Con las vistas de `qa/visual-views.json` van de `01-ciudad-z14.png` a `20-orilla-norte.png`.
- Código de salida `0` solo si `report.ok` es verdadero (`failures.length` y `errors.length` en `0`, incluida la preparación del benchmark); `1` si falla alguna aserción aplicable, hay un error fatal o falla la escritura de los reportes. `DIR/report.json` y `DIR/index.html` se escriben en el bloque `finally` del `try` principal, por lo que también aparecen si ocurre un error fatal dentro de ese `try`. Los errores lanzados antes de entrar a ese `try` (argumentos inválidos, no poder crear `outDir` o un archivo de vistas cuya raíz no sea un arreglo con al menos un elemento) salen por el `catch` externo con código `1` sin escribirlos.

## Qué verifica

1. **Arranque y espera inicial:**
   - Abre la sesión `qa-visual` y navega con `waitUntil: 'domcontentloaded'` tras inyectar `initScriptFn` con `addInitScript`.
   - El script inyectado envuelve `console.error` y escucha `error` y `unhandledrejection` para acumular errores, registra tareas largas de más de `50` ms con `PerformanceObserver` (`longtask`) y anota `firstIdle` en el primer evento `idle` del mapa.
   - `waitForAtlasAndIdleFn` espera `window.__atlas` con `.map` y que el mapa llegue a `idle` (dispara `triggerRepaint`), con timeout `args.timeout`. En el error de timeout incluye el texto de `#data-banner-text` y `document.title`.
   - Después espera a que `districtLayer` tenga `ready === true` o `isFailed() === true` (hasta el mismo límite de `args.timeout`). Es decir, una falla explícita del distrito deja avanzar la carga inicial, pero se refleja después en el estado y en las aserciones por vista donde apliquen.
2. **Aserciones y métricas globales de carga:**
   - `consoleErrorsOnLoad`: cero errores capturados durante la carga inicial (`console.error`, `error`, `unhandledrejection`).
   - `timeToFirstIdleMeasured`: `timeToFirstIdleMs` está medido y es finito (procede de `window.__qa.firstIdle`).
   - Métricas de carga (`load` en el reporte, sin aserción de presupuesto): peticiones totales y de recursos, KB transferidos (`transferSize` si es mayor que `0`, si no `encodedBodySize` y luego `decodedBodySize`), tiempo al primer `idle`, tiempos de `domContentLoaded` y `load`, y conteos por `initiatorType`.
3. **Recorrido de `qa/visual-views.json` (`20` vistas en el archivo actual):**
   - Cada vista exige `id` (sin `id` termina en error fatal con código `1`).
   - Ajusta el viewport a `spec.viewport` o a `1280x720` (`DESKTOP_VIEWPORT`) mediante `resize`, solo si cambió respecto al viewport actual.
   - Aplica `projection`: si difiere de `atlas.is3d` llama `atlas.toggle3D()` y espera `750` ms.
   - Aplica `mode`: compara `spec.mode` (donde solo `'alturas'` pide Alturas y cualquier otro valor pide Fachadas) contra `document.documentElement.dataset.atlasDetail` y, si difiere, pulsa `#btn-fachadas` o `#btn-alturas` y espera `150` ms. Si falta el botón lanza error en esa vista.
   - Llama `map.jumpTo({ center, zoom, pitch, bearing })` y `map.triggerRepaint()`, espera `idle` con `timeoutMs` igual a `min(25000, max(10000, args.timeout))` (en `applyViewFn` el respaldo interno es `25000` ms, pero `main` siempre pasa ese `timeoutMs` calculado) y luego espera dos `requestAnimationFrame`.
   - Guarda el PNG con `playwright-cli screenshot` (timeout `45000` ms) y evalúa tres aserciones por vista:
     - **`districtLayerActive` (cuando aplica):** se calcula la distancia haversine (`R = 6371008.8` m) entre el `state.center` real de la cámara y `PLAZA = [-96.725343, 17.060595]` (constante del script, igual a `origenes.plaza` de `ciudad.json`, el Zócalo). Aplica solo si `state.is3d` es verdadero, `state.zoom >= 16` (`DISTRICT_ZOOM`) y la distancia es `<= 400` m (`DISTRICT_RADIUS_M`). Cuando aplica exige `state.districtActive === true` (`window.__atlas.districtLayer.active`). Cuando no aplica queda registrada como pasada con `applicable: false` y un motivo (no es 3D, zoom menor que `16` o distancia mayor que `400` m), y no suma fallos.
     - **`noConsoleErrors` (siempre aplica):** cero errores nuevos en `window.__qa.errors` desde la vista anterior (`console.error`, `error`, `unhandledrejection`).
     - **`screenshotNotBlank` (siempre aplica):** lee el PNG con `fs` y `zlib` sin librerías externas. Exige firma PNG válida, chunk `IHDR` con ancho y alto mayores que `0`, `bitDepth` `8`, `interlace` `0` y `colorType` válido (`0`, `2`, `4` o `6`). Infla los `IDAT` con `zlib.inflateSync`, reconstruye las filas con filtros `0` a `4` (None, Sub, Up, Average y Paeth) y exige buffer reconstruido suficiente. Marca la imagen como vacía (`blank`) si se cumple cualquiera de estas condiciones: menos de `8` colores únicos en la muestra, desviación estándar de luminancia menor que `3` (luma `0.2126 R + 0.7152 G + 0.0722 B`), más de `0.98` de la muestra totalmente transparente (`alpha === 0`) o archivo de menos de `4000` bytes. Falla si `png.blank` es verdadero. Si el PNG no se puede analizar, la aserción falla con el mensaje del error.

### Aplicación de `districtLayerActive` a las vistas del archivo

Hay `5` vistas donde la condición del script (`3D`, `zoom >= 16` y distancia al Zócalo `<= 400` m) resulta verdadera:

| id | zoom | Distancia aproximada a `[-96.725343, 17.060595]` |
| --- | --- | --- |
| `zocalo-z17-8` | `17.8` | `0` m |
| `catedral-general` | `17.8` | `106.0` m |
| `catedral-poniente` | `18.3` | `106.0` m |
| `teatro-alcala-general` | `18.2` | `225.8` m |
| `teatro-alcala-esquina` | `18.8` | `225.8` m |

Las otras `15` vistas quedan en `(no aplica)` para `districtLayerActive`: las de z14 y z15.5 por tener `zoom < 16` y las restantes (las dos vistas de Santo Domingo, las dos de Soledad, las dos del Auditorio Guelaguetza, las dos de Monte Albán y la del aeropuerto) por superar los `400` m de radio.

Dos advertencias importantes al correrlo:

- **Dependencia de `public/data/centro.json`:** según `src/district.ts` (`shouldRenderDistrict` y `ensureLoaded`), `districtLayer.active` solo es `true` cuando la capa está `ready` y además `detailEnabled` está encendido (modo Fachadas). Para llegar a `ready`, `ensureLoaded` exige que `centro.json` produzca al menos un edificio y `coveredIds` válidos; si no, lanza el fallo explícito `Sin edificios heroicos válidos en centro.json` (`isFailed()` pasa a `true`) y `districtLayer.active` queda en `false`. Por tanto, siempre que `public/data/centro.json` no aporte edificios válidos, las `5` vistas de la tabla anterior fallarán `districtLayerActive`; la aserción no se relaja para ocultarlo.
- **Modo Alturas a zoom cercano:** por la misma razón, una vista 3D en `mode: "alturas"` con `zoom >= 16` a `400` m o menos de `PLAZA` haría aplicable `districtLayerActive` y fallaría (Alturas apaga `detailEnabled`). Para capturar Alturas sin esa aserción conviene usar `zoom < 16` o alejarse de `PLAZA`; para capturar 2D, `projection: "2d"` ya hace que la aserción no aplique.

4. **Benchmark `camera sweep`:**
   - Antes del barrido restaura el viewport de escritorio `1280x720` y aplica `benchmark-prep` en `center: PLAZA` (`[-96.725343, 17.060595]`), `zoom` `17.5`, `pitch` `55`, `bearing` `-14`, `projection` `"3d"` y `mode` `"fachadas"`. Si esta preparación falla se anota en `report.errors` y el reporte global termina en `ok: false` con código `1`.
   - El barrido dura `4000` ms (llamada `benchmarkSweepFn` con `4000`, con timeout interno de `16000` ms). Orbita con `map.jumpTo` en cada `requestAnimationFrame` alrededor de `origin = [-96.725343, 17.060595]` (Zócalo): recorre `1.5` vueltas en `durationMs`, con radio de `0.0011` grados de longitud y `0.00095` de latitud, `zoom` solicitado entre `16.4` y `18.0` (`17.2 + 0.8 * sin(2 * ang)`), `pitch` solicitado entre `47` y `63` (`55 + 8 * sin(ang)`, limitado a `60` por el `maxPitch` por defecto de MapLibre porque `src/map.ts` no lo sobrescribe) y `bearing` con módulo `360` (`(ang * 180 / PI) % 360`).
   - Reporta p50, p95, mínimo y máximo de tiempo entre cuadros (ms), FPS aproximado a partir de p50, cuadros por `requestAnimationFrame` y cuadros `render` del mapa, tareas largas JS de más de `50` ms dentro del intervalo del barrido, draw calls y triángulos por cuadro (envolviendo temporalmente `drawElements`, `drawArrays`, `drawElementsInstanced` y `drawArraysInstanced` del contexto WebGL y restaurándolos en `finally`) y renderer/vendor WebGL con `WEBGL_debug_renderer_info` cuando está disponible.
   - Si el renderer es SwiftShader (`/swiftshader/i`) imprime un aviso en consola y guarda `fpsNote` en el reporte y en la hoja indicando que los FPS no representan una GPU real. **Nunca falla por FPS**: no hay ninguna aserción de umbral de FPS.

## Esquema de `qa/visual-views.json`

El archivo es un arreglo JSON de vistas en el orden en que se capturan, con al menos un elemento (`qa/visual.mjs` rechaza raíces que no sean arreglo o con longitud `0`). Las entradas de `qa/visual-views.json` usan exactamente estas nueve claves:

- `id` (string, obligatorio y único en el uso previsto): identificador en el reporte y en el nombre del PNG.
- `title` y `description` (string): título y descripción mostrados en `index.html` (`title` usa `id` como respaldo si falta, y `description` queda vacía si no se declara).
- `center` (`[lon, lat]`): centro pasado a `map.jumpTo`.
- `zoom` (number), `pitch` (number) y `bearing` (number): valores pasados sin cambios a `map.jumpTo` (`main` pasa `spec.zoom`, `spec.pitch` y `spec.bearing` directamente, así que deben estar presentes y ser válidos).
- `projection` (`"3d"` o `"2d"`; en `main` el respaldo si falta es `"3d"`).
- `mode` (`"fachadas"` o `"alturas"`; en `main` el respaldo si falta es `"fachadas"`).

Opcionalmente una entrada puede traer `viewport: { width, height }` para vistas móviles (el código lo lee en `spec.viewport || DESKTOP_VIEWPORT`). Las `20` vistas de `qa/visual-views.json` no llevan `viewport`, por lo que todas se capturan en escritorio `1280x720`, en 3D y modo Fachadas, y todas tienen `center` dentro del cuadro `[-96.780, 16.985, -96.675, 17.110]` de `ciudad.json` y `public/data/info.json`. Al restaurar el escritorio antes del benchmark, el script devuelve el viewport a `1280x720` en 3D Fachadas.

### Las 20 vistas de `qa/visual-views.json`

| # | `id` | `center` `[lon, lat]` | `zoom` | `pitch` | `bearing` | Origen de la coordenada |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `ciudad-z14` | `[-96.7275, 17.0475]` | `14` | `0` | `0` | `ciudad.json` `centroInicial` |
| 2 | `ciudad-z15-5` | `[-96.7275, 17.0475]` | `15.5` | `45` | `45` | `ciudad.json` `centroInicial` |
| 3 | `zocalo-z17-8` | `[-96.725343, 17.060595]` | `17.8` | `55` | `45` | `ciudad.json` `origenes.plaza` (`plaza.nombreLugar` es `Zócalo`) |
| 4 | `catedral-general` | `[-96.725055, 17.061508]` | `17.8` | `50` | `45` | Centro de Catedral en la investigación de hitos |
| 5 | `catedral-poniente` | `[-96.725055, 17.061508]` | `18.3` | `40` | `90` | Mismo centro de Catedral; mira a la fachada de poniente |
| 6 | `santo-domingo-general` | `[-96.723001, 17.065641]` | `17.6` | `50` | `0` | Centro del templo de Santo Domingo en los hitos |
| 7 | `santo-domingo-poniente` | `[-96.723001, 17.065641]` | `18.4` | `38` | `90` | Mismo centro de Santo Domingo; mira a su fachada de poniente |
| 8 | `teatro-alcala-general` | `[-96.723408, 17.061433]` | `18.2` | `50` | `45` | Centro del Teatro Macedonio Alcalá (way OSM) en los hitos |
| 9 | `teatro-alcala-esquina` | `[-96.723408, 17.061433]` | `18.8` | `38` | `135` | Mismo centro del Teatro Alcalá; mira a la esquina noroeste de entrada |
| 10 | `soledad-general` | `[-96.730162, 17.063501]` | `17.8` | `50` | `45` | Centro de la Basílica de la Soledad (way OSM) en los hitos |
| 11 | `soledad-cupula` | `[-96.730162, 17.063501]` | `18.2` | `42` | `90` | Mismo centro de la Soledad; mira a nave y cúpula hacia poniente |
| 12 | `guelaguetza-general` | `[-96.730974, 17.068785]` | `17.2` | `50` | `90` | Centro del Auditorio Guelaguetza en los hitos |
| 13 | `guelaguetza-arcos` | `[-96.730974, 17.068785]` | `17.8` | `45` | `225` | Mismo centro del Auditorio Guelaguetza; segunda vista de la velaria |
| 14 | `monte-alban-plaza` | `[-96.768, 17.044]` | `16.2` | `45` | `0` | Centro indicado de la Plaza de Monte Albán (`-96.7680, 17.0440`) |
| 15 | `monte-alban-oriente` | `[-96.768, 17.044]` | `17` | `55` | `90` | Mismo centro de la Plaza de Monte Albán (`-96.7680, 17.0440`) |
| 16 | `aeropuerto` | `[-96.726024, 16.998667]` | `16.4` | `55` | `45` | `ciudad.json` `origenes.aeropuerto` |
| 17 | `orilla-oeste` | `[-96.779, 17.0475]` | `14` | `30` | `270` | Calculado del `bbox` de `ciudad.json`: `0.001°` al este del borde oeste `-96.780`, latitud media |
| 18 | `orilla-sur` | `[-96.7275, 16.986]` | `14` | `30` | `180` | Calculado del `bbox` de `ciudad.json`: `0.001°` al norte del borde sur `16.985`, longitud media |
| 19 | `orilla-este` | `[-96.676, 17.0475]` | `14` | `30` | `90` | Calculado del `bbox` de `ciudad.json`: `0.001°` al oeste del borde este `-96.675`, latitud media |
| 20 | `orilla-norte` | `[-96.7275, 17.109]` | `14` | `30` | `0` | Calculado del `bbox` de `ciudad.json`: `0.001°` al sur del borde norte `17.110`, longitud media |

Notas de uso de este listado:

- Los centros de hitos son los `centro` de la investigación de hitos del proyecto (para Catedral se usa el de la investigación, `[-96.725055, 17.061508]`, mientras `hitoCentral.centro` de `ciudad.json` es el centroide PMTiles `[-96.725026, 17.061542]`). Para Monte Albán se usa `-96.7680, 17.0440` como centro de la Plaza y no el centroide general de la zona arqueológica.
- Las cuatro orillas usan el centro medio del cuadro (`ciudad.json` `centroInicial` es `[-96.7275, 17.0475]`, que coincide con el punto medio del `bbox`) con un pequeño margen de `0.001` grados hacia adentro de cada borde para que el centro de la vista quede estrictamente dentro del cuadro y la cámara mire hacia ese borde (`bearing` `270` hacia oeste, `180` hacia sur, `90` hacia este y `0` hacia norte).
