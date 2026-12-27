# Contrato para hacer un monumento 3D en Oaxaca

Este documento define cómo preparar un monumento 3D de Oaxaca para que el visor lo cargue sin cambios en `src/`. Los campos y comportamientos salen del código del visor (`src/models3d.ts`, `src/data.ts`, `src/types.ts`, `src/map.ts`, `src/ciudad.ts`), de los validadores de `geometry/validar_*.py` y de las pruebas de `tests/`.

## Archivos por monumento

Cada monumento con modelo vive en una carpeta `public/landmarks/<id>/` (donde `<id>` es el `id` de su entrada en el índice) y debe incluir:

- `lod0.glb`: nivel de detalle de carga inicial. Tope de **`110` KB** (`112,640` bytes con `1 KB = 1024` bytes).
- `lod1.glb`: nivel de detalle cercano o seleccionado. Tope de **`250` KB** (`256,000` bytes con `1 KB = 1024` bytes). Este tope coincide con `BUDGET_GLB = 250 * KB` de `scripts/size-report.mjs`, que usa `KB = 1024` para revisar los `.glb` de `dist/`.
- `meta.json`: ficha técnica de generación del modelo. Es documentación de trabajo e integración: **el visor no lee `meta.json` en tiempo de ejecución** (en `src/` solo se menciona en un comentario de `src/map.ts`). Los datos que usa el visor llegan por `public/landmarks/index.json` y por `modelos` en `ciudad.json`.

`scripts/size-report.mjs` (`node scripts/size-report.mjs`) comprueba tamaños sobre `dist/` ya compilado: aplica `250` KiB a todo `.glb` (no distingue el tope menor de `lod0`) y falla si no encuentra ningún `.glb` en `dist/`. Sirve como apoyo tras compilar, pero no sustituye comprobar los topes de `110` y `250` KB en los archivos de `public/landmarks/<id>/`.

Para medir los dos archivos sin compilar puedes usar este comando (sustituye `RUTA_DEL_MODELO` por la carpeta del monumento; sale con código `1` si falta un archivo o supera su tope):

```sh
node --input-type=module -e 'import fs from "node:fs"; const d = process.argv[1]; for (const [f, max] of [["lod0.glb", 110 * 1024], ["lod1.glb", 250 * 1024]]) { const n = fs.statSync(`${d}/${f}`).size; console.log(`${f}: ${n} B (tope ${max} B)`); if (n > max) process.exitCode = 1; }' RUTA_DEL_MODELO
```

## Geometría, unidades y ejes

- Formato: **glTF 2.0 binario (`.glb`)**, con recursos embebidos en el propio archivo (geometría, imágenes y materiales dentro del binario, sin URIs externas a internet). El cargador es `GLTFLoader` estándar de Three.js (`src/models3d.ts` `loadGlb`).
- Unidades: **metros** reales (`units` `"m"`). El visor **no reescala** el modelo por `height_m` (`models3d.ts` no lee `height_m`): aplica una escala isométrica que convierte metros locales a unidades Mercator (`scale = coord.meterInMercatorCoordinateUnits()`). Si el edificio mide `35` m de alto en el mundo real, su punto más alto en el GLB debe quedar a `y = 35`.
- Sistema local del GLB (`up` `"Y"`):
  - `+Y` arriba.
  - `+X` este y `-Z` norte (`+Z` sur) cuando `heading_deg` es `0`. Lo confirma el comentario de `src/models3d.ts` ("model metres (X east, Y up, Z south)") y la matriz `Rx(PI/2)` que mapea el eje `Y` del glTF al eje vertical de MapLibre.
  - **Plano de referencia en `y=0`** (`base_y: 0`): `y=0` es el plano de anclaje del modelo (no uses cotas absolutas sobre el mar como coordenadas Y dentro del GLB). Los límites verticales reales del GLB se declaran en `y_min` e `y_max` de `meta.json`: en la mayoría `y_min = 0`, pero `auditorio-guelaguetza` baja a `-28.26` m por cimentaciones bajo el plano de apoyo y `monte-alban` tiene faldón hasta `-23.0` m con el piso de la plaza a `y = 0.7` m.
  - Centrado en planta respecto al pivote: el eje de rotación vertical pasa por `(x = 0, z = 0)` del GLB. Coloca ahí el punto que quieras que coincida con `center` del índice (habitualmente el centroide de la huella o el centro del cuerpo principal).
- Normales (`NORMAL`) unitarias y orientadas hacia fuera. `TEXCOORD_0` en los meshes que usan `map` (textura). `COLOR_0` es opcional y se respeta (`vertexColors`). Los índices y posiciones deben formar triángulos válidos (`mode` `4` en glTF). No dependas de `_PANEL`: `src/models3d.ts` no usa ese atributo.

Cómo carga y dibuja el visor (`src/models3d.ts`):

- Solo crea entradas 3D para lugares del índice con `model: true`. `three` y `GLTFLoader` se importan con `import()` diferido solo si hay al menos un lugar con `model: true`.
- Pide los archivos en `landmarks/<id>/lod0.glb` y `landmarks/<id>/lod1.glb` (codificando `<id>` con `encodeURIComponent`, relativo a la URL base). Un monumento con `model: true` debe publicar **los dos** LOD; si `lod1` falla, el visor marca `lod1Failed` y usa `lod0` como respaldo cuando está disponible.
- `lod1.glb` se solicita si el centro está en `map.getBounds()` y además el lugar está seleccionado (`zoom >= 16.4`, `LOD1_SELECTED_ZOOM`) o el mapa está a `zoom >= 17.2` (`LOD1_ZOOM`). `lod0.glb` se solicita cuando el lugar está en pantalla, seleccionado o a menos de `2500` m (`MODEL_LOAD_RADIUS_M`) de la cámara, y no se ha pedido `lod1` o `lod1` falló. Un `lod0` fallido marca `failed = true` y no se reintenta en bucle; un `lod1` fallido tampoco se reintenta en bucle.
- Solo se dibuja el LOD activo cuyo centro proyectado cae dentro del canvas más un margen de `320` px (`shouldDrawModel`), con `frustumCulled = false` en sus meshes.
- Con relieve activo, la cota en la que se apoya el origen (`y=0`) del modelo sale de `map.queryTerrainElevation(center)` (`src/models3d.ts` `groundElevation`), o de la malla 5×5 `highestGround` más `estadio.holguraM` (`0.4` m) si el modelo tiene `semianchoM` en `ciudad.json` (`modelos`), y se aplica con `MercatorCoordinate.fromLngLat(center, elevation)`. Sin relieve, el origen se coloca a cota `0`. Dentro del glTF el origen de referencia es `y=0` siempre (con los vértices en `y_min..y_max` declarados en `meta.json`).

## Materiales, luz y texturas

Al cargar un GLB, `src/models3d.ts` sustituye el material de cada mesh por un **`MeshLambertMaterial` mate** que conserva únicamente:

- `name`, `color`, `map` (la textura de color difusa), `vertexColors` (`COLOR_0`), `side`, `transparent`, `opacity` y `alphaTest`.

Consecuencias directas del código para el modelado:

- **No se conservan `metalness`, `roughness` ni mapas PBR** (`metallicRoughnessTexture`, `normalTexture`, `emissiveTexture`, `occlusionTexture` desaparecen al crear el material nuevo). Un metal o un azulejo brillante tiene que leerse por su **color difuso y textura `map`**, no por reflejos especulares.
- La escena de cada monumento tiene luz hemisférica (`0xfdf7ec` sobre `0x8c7b63`, intensidad `1.35`), sol direccional (`0xffe7c7`, intensidad `2.0`, posición `(-0.6, 0.5, 1.4)`) y relleno (`0xf4efe6`, `0.5`, en `(0.8, -0.4, 0.8)`). Esas luces están en la raíz de la escena y no giran con `heading_deg`.
- Por eso la textura debe ser **propia y clara**: albedos claros o medios con contraste suave, sin hornear sombras muy oscuras, con buena lectura bajo luz lambertiana y sin depender de especular. Si usas `COLOR_0` para oclusión ambiental horneada, mantenlo cerca de blanco para no ensuciar el color difuso.
- **Sin fotos de terceros:** no uses fotografías de prensa, Wikipedia, sitios turísticos, redes sociales ni capturas de imágenes aéreas ajenas como texturas. Genera texturas propias procedurales o pintadas específicamente para el proyecto y embebe esas imágenes en el `.glb` (formato PNG o WebP embebido que `GLTFLoader` abra en navegador, dimensiones moderadas para caber en los topes de KB).
- Paleta y materiales coherentes con Oaxaca según la investigación: cantera verde (`#7F8C7A` aproximado), cantera amarilla de portada como en la Soledad (`#C2A45E` aproximado), azulejos en cúpulas (`#4E6F8A` aproximado), acero (`#8A8D8A`), membrana clara (`#E6E3DA`), piedra (`#A39B85`) y estuco (`#E3D8BB`). Todos esos hex son **aproximaciones de modelado, no carta oficial**: el catálogo municipal de `39` colores existe pero no está publicado.
- Las dimensiones intermedias que no tengan fuente (proporciones de vanos, pliegues, número de escalones) son esquema de modelado y se declaran como tal en la descripción o documentación, sin presentarlas como medidas de campo ni como reconstrucción exacta.
- Licencia de geometría y texturas propias: **CC BY 4.0** (`license: "CC-BY-4.0"` en `meta.json`). No pongas nombres de autores inventados; escribe en `author` quién o qué proceso generó el modelo.

## Rumbo (`heading_deg`)

`heading_deg` es el rumbo en grados **en sentido horario desde el norte** aplicado al modelo (`src/types.ts` y `src/models3d.ts`). Es opcional en `public/landmarks/index.json`: si falta vale `0`, y si está presente debe ser un número finito entre **`-360` y `360`** (inclusive). Cualquier otro valor (texto, `null`, `NaN`, `720`) hace que `parseLandmarks` **descarte la entrada entera** (cuenta en `dropped` y el lugar no aparece).

Matemática aplicada (`buildLandmarkLocalMatrix` en `src/models3d.ts`):

- Con `heading_deg = 0`, el norte del modelo es `-Z` y el este es `+X`.
- Un `heading_deg` positivo rota el modelo en sentido horario visto desde arriba (`makeRotationY(-headingRad)` alrededor del `+Y` del modelo, alrededor del eje `(x=0, z=0)` antes de trasladar a `center`). El modelo se mapea a coordenadas locales con `east = x*cos(h) - z*sin(h)` y `north = -(x*sin(h) + z*cos(h))` (con `x` este, `z` sur, y norte hacia arriba).
- Así, el vector que en el GLB apunta al norte (`(0, 0, -1)`) acaba apuntando a rumbo `h` en la brújula (`(sin h, cos h)` en este/norte locales). Ejemplos:
  - Si en el GLB construiste la fachada principal mirando hacia `-Z` (norte en reposo), `heading_deg` es directamente el azimut real de esa fachada. Por ejemplo, para una fachada al poniente (`270` grados), `heading_deg: 270` da `east = sin(270°) = -1` y `north = cos(270°) = 0`.
  - Si ya modelaste la fachada hacia `+Z` (sur en reposo), el azimut resultante queda desplazado `180` grados respecto a `h`, así que usa `heading_deg = azimut deseado - 180` (por ejemplo `90` para que mire al poniente).
  - Regla práctica para evitar confusiones: modela la fachada principal mirando hacia **`-Z`** en el GLB y escribe en `heading_deg` el azimut real medido de esa fachada.

Comprobación recomendada del rumbo: mide la orientación de la huella en `city.pmtiles` z16 (o del way OSM) y verifica en el visor que la fachada del GLB coincide con la fachada real sobre la calle. La prueba activa de `tests/orientation.test.ts` cubre la validación de `heading_deg` en `parseLandmarks` (default `0`, rango `[-360, 360]`). El archivo tiene además cuatro pruebas antiguas en `it.skip` que comparan contra coordenadas fijas del Reloj y Cristo Rey de Pachuca, así que esas cuatro no sirven como validación de modelos de Oaxaca.

Orientaciones y medidas de referencia del proyecto (fuentes: `public/landmarks/*/meta.json`, `geometry/` y fichas enlazadas en `index.json`; ante una ficha web, declara en la descripción qué dato viene de ella y cuál es medida propia o esquema):

- **Santo Domingo de Guzmán:** fachada al **poniente** (azimut `270` para el vector frontal `-Z` si la fachada está alineada al este-oeste; mide la inclinación exacta sobre la huella). Torres de `35` m desde el piso y portada de `26` m son dato publicado (SIC y Oaxaca Mío). Nave unos `16` a `20` m y cúpula unos `22` a `25` m son medida de INEGI.
- **Catedral de Oaxaca:** fachada y torres al **poniente**, hacia la Alameda, **no al sur**. Punto más alto `25.7` m junto a las torres **estimado, no medido** (foto frontal escalada con los `34.8` m que mide la fachada en OSM: barandal `18.7` m, cornisa de campanarios `24.2` m); dentro de la huella INEGI mide como máximo `20.27` m. Cúpula unos `20` m y naves unos `12` a `16` m (INEGI). La cifra de `20` m de Wikipedia en alemán es solo la cúpula y la altura de las torres no está publicada en fuente verificable; no uses `67` m (esa cifra es de otra catedral). Para `height_m` aplica la regla de abajo (`null` si usas como altura representativa las medidas INEGI o no hay publicación de la altura total del edificio).
- **Teatro Macedonio Alcalá:** entrada principal en la esquina noroeste con cúpula, caja escénica unos `22` m en el sureste (INEGI y huella). Cuerpo unos `14` a `16` m (INEGI). Los `6` m de `altura_m` en datos de investigación son la **boca de escena**, no la altura del edificio: no pongas `6` como altura del edificio ni `height_m` de un GLB completo.
- **Auditorio Guelaguetza:** arcos de acero de `55` m de alto y `120` m de claro (Sinfra vía Quadratin), publicados **desde la base más baja de los arcos**. Los `55` m son la cifra publicada de los arcos (`height_m: 55` y `height_source` con la URL de Quadratin), no la altura que sobresale sobre `y=0`: en el GLB `y_min` es `-28.26` m y `y_max` es `26.78` m, porque `y=0` se ancla en `highestGround` (`semianchoM` `44`) más `0.4` m (`1663.31` m s. n. m.) y la lona llega a `1690.09` m s. n. m. (`INEGI`). La `description` del índice debe decirlo de forma explícita.
- **Basílica de la Soledad:** nave de oriente a poniente, cúpula hacia el poniente, unos `15` a `17` m de nave y `24.6` m en lo más alto (INEGI). Sin altura publicada -> `height_m: null` y descripción con la frase obligatoria de medida INEGI.
- **Monte Albán:** el piso de la plaza está a `1910.7` m s. n. m. (cota sobre el nivel del mar, **no** `y` del GLB ni `height_m` del monumento; dentro del GLB el piso de la plaza está a `y = 0.7` m sobre el ancla `y=0` de `1910.0` m s. n. m.). Alturas sobre la plaza medidas con INEGI: Plataforma Norte `+16.5` m (montículos hasta `+27` m), Plataforma Sur `+14` m (montículo hasta `+25` m), patio hundido `+7` m, Edificio J hasta `+7.5` m, fila central `+6` a `+11` m y lado oriente `+7` a `+11` m. Los `40` m que citan algunas fichas de la Plataforma Sur **no** son su altura sobre la plaza: no uses `40` como `height_m` ni como altura sobre el patio. El centro del conjunto arqueológico no es el de la Plaza Grande; para encuadrar la Plaza usa `[-96.7680, 17.0440]`.

## Regla de `height_m` (publicada, medida INEGI o del modelo)

Tres origenes de altura, distinguidos igual en `index.json` y `meta.json`:

- **Publicada con fuente:** `height_m` lleva un número (`> 0`) solo si esa altura está publicada en una fuente citable (`source` del índice `https:` y `height_source` de `meta.json` con esa URL `https`). En `santo-domingo` (`35`) y `auditorio-guelaguetza` (`55`) `meta.json` e `index.json` dan el mismo `height_m`.
- **Medida por el proyecto con INEGI:** `height_m: null` y `height_source: null` en `meta.json` e `index.json` (como `monte-alban`, `soledad` y `teatro-macedonio-alcala`). Las cifras INEGI van en `height_note`/`notes`/`source` de `meta.json`, y la `description` del índice **debe decir literalmente** «medida por este proyecto con el modelo de superficie de INEGI».
- **Del modelo (esquema):** si la cota modelada es esquema del proyecto (proporción de foto o decisión de modelado, sin publicación ni medida INEGI que la respalde en ese punto), `height_m: null` y `height_source: null`, `notes`/`source` de `meta.json` explican de dónde sale la cota y `description` la declara esquema del modelo (por ejemplo las torres de la Catedral, que gestiona su propia tarea).

Reglas comunes:

- **Parte frente a conjunto:** si la cifra publicada corresponde a una parte o a una base distinta del anclaje (las torres `35` m frente a la portada `26` m de Santo Domingo, o los arcos del Auditorio `55` m **desde su base más baja según Sinfra** cuando sobre `y=0` sobresalen `26.78` m), dilo de forma explícita en `description` para que no se lea como altura total del conjunto.
- Esto es independiente de la altura real del GLB: como el renderizador no escala por `height_m` (`src/models3d.ts` no lee `height_m`), el `.glb` mide sus metros construidos y los límites verticales se verifican contra `y_min`/`y_max` de `meta.json`. En la ficha del visor, `height_m: null` oculta la línea «Altura: ...» (`src/main.ts`).
- Tampoco uses `height_m` para cotas del terreno (`ele` de OSM es cota sobre el mar; en Oaxaca el DEM local tiene cotas dentro del cuadro de `1508.40` a `2053.70` m según `DATA.md`, no alturas de edificios).
- En `parseLandmarks` (`src/data.ts`), un `height_m` que no sea número finito mayor que `0` se normaliza a `null` (no descarta la entrada, la deja sin altura mostrada).

## Campos de `public/landmarks/index.json`

El archivo es un **arreglo JSON** (si la raíz no es un arreglo, `parseLandmarks` devuelve error y el índice se trata como no disponible). Cada elemento se valida en `src/data.ts` y su tipo es `Landmark` en `src/types.ts`:

| Campo | Tipo | Regla en el visor |
| --- | --- | --- |
| `id` | string | Obligatorio, con longitud mayor que `0` tras `trim()` y único en el arreglo. Si falta o está repetido, la entrada se descarta (`dropped`). Debe coincidir con la carpeta `public/landmarks/<id>/` y con `id` de `meta.json`. |
| `name` | string | Obligatorio, con longitud mayor que `0` tras `trim()`. |
| `center` | `[lon, lat]` | Obligatorio: arreglo de al menos 2 números finitos (usa exactamente 2), `lon` entre `-180` y `180` y `lat` entre `-90` y `90`. Es la posición donde se coloca el origen `(x=0, z=0)` del GLB. Para los hitos de este atlas debe caer dentro del cuadro `bbox` de `ciudad.json` (`[-96.780, 16.985, -96.675, 17.110]`). |
| `model` | boolean | Obligatorio (`true` o `false`). Con `true` el visor intenta cargar `lod0.glb` y `lod1.glb`. Con `false` el lugar es solo punto de interés (no carga GLB). |
| `height_m` | number o `null` | Opcional en la práctica (si falta queda `null`). Número finito `> 0` solo con altura publicada; `null` en los demás casos según la sección anterior. |
| `description` | string | Texto de la tarjeta de detalle. Si no es string queda `""`. Obligatorio de hecho con la frase de INEGI cuando la altura la midió el proyecto. |
| `source` | string (URL `https`) | URL de la fuente. Solo se conserva si cumple `https:` (`isHttpsUrl`); si no es una URL `https` válida queda `""` pero la entrada no se descarta. |
| `heading_deg` | number (opcional) | Grados horarios desde el norte, finito en `[-360, 360]`. Por defecto `0` si no viene. Fuera de rango o no numérico **descarta la entrada completa**. |

Reglas de orden y selección en el visor:

- `parseLandmarks` recorta espacios de `id` y `name`, guarda `description`, `source`, `model`, `height_m`, `center` y `heading_deg`, e ignora cualquier otra clave extra del objeto sin fallar (pero no pongas claves extra innecesarias).
- El centro inicial del mapa al arrancar (`pickFocusCenter` en `src/data.ts`) busca primero un lugar cuyo `id` sea `CIUDAD.hitoCentral.lugarId` (`catedral` según `ciudad.json`), prefiriendo la entrada con `model: true` si hubiera varias, luego cualquier lugar con `model: true` y luego el primero del índice.
- La interfaz filtra para la búsqueda y la lista por nombre (`src/main.ts`). Conserva el estilo de las entradas que ya están en el archivo (formato de coordenadas en `[lon, lat]`, textos breves en español sin adjetivos de venta y con fuente enlazada en `https`).

## Campos de `meta.json`

`meta.json` documenta cómo se generó el modelo y qué tiene que pasar a los archivos públicos en la integración. Estructura de referencia (campos reales usados por el formato del proyecto, con los valores fijos de Oaxaca):

| Campo | Valor o tipo | Regla |
| --- | --- | --- |
| `version` | `1` (number) | Versión de la ficha. |
| `id` | string | Igual al `id` de `index.json` y de la carpeta `public/landmarks/<id>/`. |
| `name` | string | Nombre del monumento, igual o equivalente al `name` del índice. |
| `city_id` | `"oaxaca"` | Debe ser `"oaxaca"`, valor de `id` en `ciudad.json`. |
| `center` | `[lon, lat]` | Igual al `center` de `index.json` (en `[lon, lat]`). |
| `heading_deg` | number | Igual al `heading_deg` aplicado en `index.json` (recuerda que si se omite allí se asume `0`; pon siempre el número explícito aquí). |
| `height_m` | number > 0 o `null` | Igual al `height_m` de `index.json`, siguiendo la regla de altura publicada o `null`. |
| `height_source` | string (URL `https`) o `null` | URL de la publicación que respalda `height_m` cuando es número. `null` cuando `height_m` es `null` (si la medida fue INEGI, las cifras y la fuente de la medida se explican en `height_note`/`notes`/`source` y en la `description` del índice). Excepción documentada de quiosco en «Regla de `height_m`». |
| `y_min`, `y_max` | number | Límites verticales reales del GLB en metros respecto a `y=0` (uniones de `lod0`/`lod1`, que tienen los mismos extremos verticales). Los comprueba `node scripts/verify-glb.mjs public/landmarks` con tolerancia `0.001` m; si faltan en un `meta.json` antiguo se asume `base_y` y `height_m`. |
| `author` | string | Autor real o generación del proyecto. Nunca inventado. |
| `license` | `"CC-BY-4.0"` | Licencia de la geometría y texturas propias. |
| `units` | `"m"` | Unidades en metros. |
| `up` | `"Y"` | Eje vertical hacia arriba. |
| `base_y` | `0` (number) | Base del modelo en `y = 0`. |
| `lod0` | `"lod0.glb"` | Nombre del archivo del primer nivel de detalle. |
| `lod1` | `"lod1.glb"` | Nombre del archivo del segundo nivel de detalle. |
| `attributes` | string[] | Atributos de vértice presentes en los meshes, sin contar `POSITION` (unión de `lod0` y `lod1`, ordenados alfabéticamente: `["COLOR_0", "NORMAL", "TEXCOORD_0", "_PANEL"]` en los modelos con UV y color, `["NORMAL", "_PANEL"]` en quiosco). Es informativo; el render usa posición, normales, UV y `COLOR_0` vía `GLTFLoader` y material. |
| `panels` | object (opcional) | Mapa de índice o nombre de grupo de material a nombre legible si tu generador lo usa. Es informativo: `src/models3d.ts` renderiza los materiales tal como vienen en el glTF (convertidos a Lambert) y no consulta `panels`. |
| `hide_ids` | number[] (enteros) | IDs de elementos `buildings` en `public/data/city.pmtiles` cuya extrusión debe tapar este monumento. Deben ser IDs reales comprobados en las teselas z16, nunca inventados. Puede ser `[]` si el monumento no tapa ninguna huella extruida. |
| `osm_way_id` | number o `null` | Way de OpenStreetMap de la huella principal si aplica; `null` si el punto no proviene de un way o si la referencia principal es otra (en ese caso indica el objeto OSM real en `source` o notas). |
| `height_note` / `notes` | string (opcional) | Cifras de altura medidas con INEGI o de esquema cuando `height_m` es `null`, y notas de origen del `center` (por ejemplo Santo Domingo explica que `center` es el centroide de la unión templo + exconvento). |
| `source` | string | Texto de fuente de la geometría y huella con referencias públicas (`https`) o archivos versionados del repo (OSM contributors ODbL con way/relation, Overture con `public/data/city.pmtiles`, INEGI con edición/hoja, Wikipedia u Oaxaca Mío con URL). No cites recortes o documentos de trabajo que no están en el repo. |
| `attribution` | string | Atribución correspondiente a las fuentes usadas (OSM ODbL 1.0 y, si aplica, Overture Maps). |

Notas sobre `meta.json` y otros archivos que no se deben confundir:

- No pongas `heading_deg` solo dentro de `meta.json`: el renderer lee `heading_deg` de `public/landmarks/index.json` (objeto `landmark` de `Landmarks3DLayer`).
- El visor tampoco lee un manifiesto alternativo distinto de `index.json` para decidir si hay modelo: la bandera que manda es `model` en `index.json`. No hace falta ni se consume otro manifiesto por modelo para el render.

## `hide_ids` y `edificiosTapados`

Cómo viaja la lista de huellas ocultas hasta el mapa (verificado en `src/`):

1. **En el generador (`meta.json`)**: declaras `hide_ids: [...]` con los IDs enteros de la capa `buildings` de `public/data/city.pmtiles` que el monumento reemplaza. Comprueba que esos IDs existen realmente en z16 dentro de la huella del modelo y que no son de un edificio vecino que debe seguir viéndose.
2. **En integración (`ciudad.json`)**: se pasan a `modelos.<id>.edificiosTapados` dentro de `ciudad.json`. La clave `<id>` de `modelos` debe ser el mismo string que `id` del lugar en `public/landmarks/index.json`, porque `src/map.ts` busca `MODEL_BUILDING_IDS[id]` con el `id` de los modelos cargados. Tipo declarado en `src/ciudad.ts`:
   - `edificiosTapados?: number[]`
   - `semianchoM?: number` (opcional): si se define, `groundElevation` (`src/models3d.ts`) no usa solo la cota del centro, sino la cota más alta de una malla 5x5 de `queryTerrainElevation` alrededor de `center` (`highestGround` en `src/mapUtils.ts`, con paso de malla `semianchoM / 2` en metros este y norte) más `estadio.holguraM` de `ciudad.json` (`STADIUM_CLEARANCE_M`). Sirve para monumentos grandes sobre ladera que, al apoyarse solo en el centro, quedarían enterrados por una pendiente.
   - `inclinacionGrados?: number` (opcional): inclinación (`pitch`) de cámara al volar al lugar (`flyToLandmark` en `src/map.ts`); si falta usa la inclinación inicial del visor (`55` grados).
3. **Qué hace el renderer con `edificiosTapados`** (`src/map.ts` y `src/cityChunks.ts`):
   - `MODEL_BUILDING_IDS` se construye desde `CIUDAD.modelos` al arrancar el módulo `src/map.ts`. Como `ciudad.json` se importa estáticamente en el bundle, **cambiar `ciudad.json` exige recompilar o recargar el build**, no basta con editarlo en el servidor.
   - Al crear `CityChunksLayer`, `src/map.ts` le pasa `excludedIds` con la unión de todos los `edificiosTapados` de `modelos` (cuando `modelos` no declara `edificiosTapados` en ningún modelo, esa unión es `[]`). Esos IDs se excluyen de la malla de `CityChunks` desde el worker y entran en `neverHideIds` para que la capa de bloques nunca los oculte por su cuenta.
   - Para `buildings-3d` (extrusión plana), los `edificiosTapados` de un modelo solo se ocultan **después** de que ese modelo carga (`models3d.loadedIds` incluye su `id`, es decir, cargó al menos uno de sus GLB sin error). En ese momento `syncCoveredBuildings` les pone `setFeatureState({ covered: true })` y `unlessCovered` los saca de la vista subiendo su base y altura. Cuando el modelo deja de estar cargado o falla, se llama `removeFeatureState` y la extrusión plana vuelve a verse.
4. **Caso del hito central (`hitoCentral` en `ciudad.json`):**
   - `hitoCentral` de `ciudad.json` tiene campos como `lugarId` (`catedral`) y `edificioId` (`173079` según la configuración de `ciudad.json`).
   - `District3DLayer` y `CityChunks` excluyen siempre `173079` de sus mallas (`CLOCK_FEATURE_ID` en `src/districtGeometry.ts` y `CHUNK_CLOCK_ID` en `src/chunkMath.ts` y `src/chunkWorker.ts`).
   - La huella plana `173079` en `buildings-3d` solo se oculta cuando el lugar cuyo `id` es `hitoCentral.lugarId` (`catedral`) tiene `model: true` en el índice **y** su GLB está cargado (`clockBuildingHidden` en `src/map.ts`, que alimenta `hideClock` de `collectHiddenBuildingIds` en `src/district.ts`).
   - Por eso para la Catedral basta con poner su entrada del índice en `model: true` para que su huella principal `173079` se oculte al cargar su modelo; `edificiosTapados` en `modelos.catedral` se usa para las huellas adicionales de `city.pmtiles` que abarque el modelo (puede incluir `173079` también sin problema porque `collectHiddenBuildingIds` junta los IDs en un `Set` y elimina duplicados, pero `CityChunks` ya excluye `173079` de todos modos).

## Verificación antes de entregar a integración

- Los dos GLB parsean con `GLTFLoader` sin error ni warnings de `min`/`max` en `POSITION`, y sus límites verticales `box.min[1]`/`box.max[1]` coinciden con `y_min`/`y_max` de `meta.json` dentro de `0.001` m (`node scripts/verify-glb.mjs public/landmarks`, que sale con código `0`).
- Pesos dentro de los topes (`lod0.glb` <= `110` KB y `lod1.glb` <= `250` KB) con el comando de `node` de arriba.
- Sin texturas externas ni fotos de terceros: las imágenes van embebidas en el GLB y son propias.
- `center` cae dentro del cuadro de Oaxaca y coincide con el eje de rotación del modelo; `heading_deg` deja la fachada mirando al rumbo real comprobado en el mapa.
- `height_m` cumple la regla de publicado contra INEGI, y `description` trae la frase exacta de INEGI cuando `height_m` es `null` por esa causa.
- `hide_ids` en `meta.json` existen en `city.pmtiles` z16 y están listos para pasarse a `modelos.<id>.edificiosTapados` en `ciudad.json`.
- Comprobaciones generales del paquete (desde la raíz del repo) siguen en verde tras la integración:

```sh
node scripts/verify-glb.mjs public/landmarks
pnpm test
pnpm build
```

## Monumentos

Tabla de monumentos del atlas con los valores actuales de `public/landmarks/index.json`, `meta.json` y `ciudad.json` (`modelos.<id>.edificiosTapados`):

| id | name | center [lon, lat] | model | heading_deg | height_m (índice) | height_source (meta) | edificiosTapados |
| --- | --- | --- | --- | ---: | ---: | --- | --- |
| `catedral` | Catedral de Oaxaca | `[-96.725026, 17.061542]` | `true` | 11.89 | `null` | `null` | [173079] |
| `quiosco` | Quiosco del Zócalo | `[-96.7253456, 17.0605974]` | `true` | 0 | null | null | [173075] |
| `santo-domingo` | Templo y exconvento de Santo Domingo de Guzmán | `[-96.7229537, 17.0660707]` | `true` | 8.57 | 35 | [fuente](https://www.oaxaca-mio.com/atrac_turisticos/santo_domingo.htm) | [176895, 177051] |
| `monte-alban` | Monte Albán, la Plaza Grande | `[-96.7680012, 17.0439487]` | `true` | 3.67 | `null` | `null` | 60 ids (lista en `meta.json`) |
| `teatro-macedonio-alcala` | Teatro Macedonio Alcalá | `[-96.7234094, 17.0614311]` | `true` | 11.68 | `null` | `null` | [179700] |
| `soledad` | Basílica de Nuestra Señora de la Soledad | `[-96.7301915, 17.0635006]` | `true` | 9.5549 | `null` | `null` | [174106] |
| `auditorio-guelaguetza` | Auditorio Guelaguetza y su velaria | `[-96.7309682, 17.0687644]` | `true` | -53.59 | 55 | [fuente](https://oaxaca.quadratin.com.mx/Colocaran-velaria-en-el-auditorio-Guelaguetza-el-29-de-febrero-Sinfra/) | [174857] |

Notas de la tabla:
- `meta.height_m` e `index.height_m` coinciden en `santo-domingo` (`35.0`/`35` en JSON, mismo número), `auditorio-guelaguetza` (`55.0`/`55`), `monte-alban` (`null`), `soledad` (`null`), `teatro-macedonio-alcala` (`null`) y `quiosco` (`null`; sus 9.44 m son medida propia con INEGI). En `catedral` ambos son `null`: sus 25.7 m son estimados con una foto, no medidos, y van en `height_note`, `y_max` y la `description`.
- Los 7 `edificiosTapados` de `ciudad.json` son exactamente `hide_ids` de cada `meta.json` (67 ids en total).
- Para los siete monumentos, `y_min`/`y_max` reales del GLB están en `meta.json` y se verifican con `node scripts/verify-glb.mjs public/landmarks` (`exit 0`). En `monte-alban` `y_min` es `-23.0` m (faldón) y en `auditorio-guelaguetza` `-28.26` m (cimentaciones bajo `y=0`); el resto parte de `y_min = 0`.
