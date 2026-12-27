# SUPERFICIES.md · Áreas verdes, superficies de suelo y copas medidas en teselas vectoriales

## Objetivo

El navegador no descarga los archivos completos `verde.geojson` ni `suelos.geojson`.
Ambas capas leen solo las teselas visibles del archivo vectorial compartido `public/data/superficies.pmtiles` (capas `verde` y `suelos`).
La misma tesela lleva la capa **`copas`** con las copas medidas de INEGI suavizadas en dos niveles de densidad (`canopy` y `canopy_soft`) para la vista lejana (antes de que aparezcan los árboles 3D en z15.5).

## Archivos fuente (no servidos al navegador)

- `pipeline/data/verde.geojson`: 238 features OSM ODbL (25 `grass`, 16 `garden`, 1 `garden_soil`, 27 `woods`, 13 `scrub` —12 `natural=scrub` y 1 parque `leisure=park` en ladera seca >5 ha y pendiente media >8°—, 144 `pitch` y 12 `cemetery`).
- `pipeline/data/suelos.geojson`: 368 features (polígonos OSM, líneas de cajón y carriles representativos documentados en `SUELOS.md`).
- `<workdir>/copas.json.gz`: intermedio de `pipeline/build_copas.py` con `canopy_levels` (dos niveles, `soft` e `inner`, por zoom 12–15) y los árboles/arbustos medidos; no se versiona en `public/`.
- `pipeline/build_ground.py` escribe `pipeline/data/suelos.geojson`; `pipeline/build_green.py` escribe el verde.
  `build_surfaces.py` no modifica sus entradas y con las mismas entradas produce los mismos bytes
  (reproducido sobre `public/data/superficies.pmtiles` versionado: salida byte a byte idéntica).

## Construcción de `public/data/superficies.pmtiles`

Script: `pipeline/build_surfaces.py --workdir <workdir>` (offline, sin red). Usa las mismas librerías
que `pipeline/build_tiles.py`: `mapbox_vector_tile`, `pmtiles.writer.Writer`, `pmtiles.tile`
(`Compression.GZIP`, `TileType.MVT`, `zxy_to_tileid`), `gzip`, `mercantile` y `shapely`.

- **Formato**: PMTiles v3, MVT (`TileType.MVT`), compresión gzip (`Compression.GZIP`, `compresslevel=6`,
  `mtime=0`), orden Hilbert (`zxy_to_tileid`).
- **Capas**: `verde` (polígonos de `verde.geojson`, incluido `garden_soil`), `suelos` (polígonos de `suelos.geojson` más líneas `track_lane` donde aplica el zoom) y `copas` (manchas de copa medida, solo zooms 12–15).
- **Zooms**: `12` a `16` (`min_zoom=12`, `max_zoom=16`).
- **Extent**: `4096`. Las geometrías se recortan (`intersection`) al cuadro de la tesela expandido por un
  **buffer de 64 unidades** (`64/4096` del ancho/alto de tesela en cada eje) y se cuantizan con
  `quantize_bounds` de la tesela sin buffer, por lo que las coordenadas recortadas caen en `[-64, 4160]`.
- **Simplificación solo bajo zoom 15**: tolerancia `span_x * k / 4096` con `k = 3.0` (z12), `2.0` (z13),
  `1.0` (z14), `preserve_topology=True`. En **z15 y z16 no se simplifica**; solo recorte y cuantización entera
  del extent 4096.
- **Propiedades**: únicamente `kind` y `sport` (esta última solo cuando existe en la fuente y no es nula,
  preservando la semántica de `['has', 'sport']` de los filtros de canchas). Sin `name`, `osm_id` ni otros campos.
  En `copas` todas las features llevan únicamente `kind`: `canopy` (densidad interior) o `canopy_soft` (orla suave).

### Capa `copas` (copa medida, vista lejana)

Se genera desde la máscara de copa de INEGI/Google de `build_copas.py` (≥ 2.5 m sobre el terreno, fuera de edificios y Google < 0.5).
En la segunda vuelta la densidad se suaviza con filtro gaussiano y se extraen dos umbrales
(`inner` 0.38 y `soft` 0.12) con contornos curvos por **Chaikin de dos pasadas** + simplificación;
ya no hay polígonos de rejilla rectangulares. Parámetros por zoom:

| Zoom | Bloque | σ (celdas) | Umbrales inner/soft | Simplificación | Polígonos inner / soft |
|---:|---:|---:|---|---:|---|
| 12 | 16 px | 1.7 | 0.38 / 0.12 | 10 m | 52 / 527 |
| 13 | 8 px | 1.8 | 0.38 / 0.12 | 5 m | 364 / 2,017 |
| 14 | 4 px | 1.8 | 0.38 / 0.12 | 2.5 m | 2,491 / 9,226 |
| 15 | 2 px | 1.9 | 0.38 / 0.12 | 1 m | 12,774 / 32,312 |

En `src/green.ts`, `green-canopy-soft` (`#7f9e61`, opacidad 0.34→0) va debajo de
`green-canopy-fill` (`#6f9553`, opacidad 0.72→0), ambas con `source-layer: copas`, `maxzoom: 16`;
así la orilla se desvanece y a z14/z15 ya no se distinguen cuadros ni escaleras. Ver `src/green.ts`.

### Omisión por zoom mínimo del estilo (verde/suelos)

- `track_lane` solo está en teselas **z15–z16** (`min_zoom` 15 en `build_surfaces.py`; se omite en z12–z14).
- `stall` solo está en teselas **z16** (`min_zoom` 16 en teselas), y la capa `ground-stall-lines` de `src/ground.ts` tiene `minzoom` `GROUND_STALL_MINZOOM = 17`: el estilo la dibuja desde z17 sobreescalando las teselas z16.
- Todos los demás `kind` de `verde` y `suelos` (`grass`, `garden`, `garden_soil`, `scrub`, `cemetery`, `woods`, `pitch`, `water`, `pool`, `track`, `playground`, `square`, `parking`) tienen `min_zoom` 0 en `KIND_MIN_ZOOM` (`build_surfaces.py`) y aparecen desde z12 cuando la tesela los toca (comprobado decodificando `superficies.pmtiles` z12–z16). Se recortan y cuantizan con el buffer de 64 unidades.

### Tamaños medidos reales

Salida real de `"$VENV/bin/python" pipeline/build_surfaces.py --workdir "$WORKDIR"` sobre el archivo versionado (exit 0; la salida generada es byte a byte idéntica a `public/data/superficies.pmtiles`):

```json
{"archive_bytes": 2107653, "layer_feature_instances": {"copas": 66329, "suelos": 1812, "verde": 2297}, "max_tile_bytes_gz": 22644, "max_tile_bytes_mvt": 33400, "max_tile_gz_by_zoom": {"12": 14654, "13": 17136, "14": 19342, "15": 22644, "16": 1522}, "max_tile_zxy": [15, 7580, 14804], "tiles_written": 1192, "zoom_tile_counts": {"12": 12, "13": 29, "14": 83, "15": 279, "16": 789}}
```

- `tiles_written`: **1,192** teselas direccionadas; teselas por zoom `{"12": 12, "13": 29, "14": 83, "15": 279, "16": 789}`.
- Archivo: **2,107,653 B**. Mayor tesela gzip almacenada: **22,644 B** (22.11 KiB) en `z15/7580/14804`, bajo el límite de **40 KB (`40,000` bytes)**; máximos por zoom `14,654 / 17,136 / 19,342 / 22,644 / 1,522 B` para z12 a z16 (coinciden con el archivo decodificado).
- `layer_feature_instances` (conteo previo a codificar del script): `copas` **66,329**, `suelos` **1,812** y `verde` **2,297** (se repiten en teselas vecinas por el buffer de 64 unidades).
- Metadatos `vector_layers`: `verde` (z12–16, `kind`, `sport`), `suelos` (z12–16, `kind`, `sport`), `copas` (min_zoom 12, max_zoom 15, `kind`).

## Integración en el cliente (`src/green.ts` y `src/ground.ts`)

- Ambos módulos usan un único `source` vectorial compartido con id **`"superficies"`** (`GREEN_SOURCE` y
  `GROUND_SOURCE` valen `'superficies'`).
- El source se crea solo si `!map.getSource('superficies')` con:
  - `type: 'vector'`
  - `url`: `pmtiles://${pmtilesUrl}` con `pmtilesUrl = resolveLocalUrl('data/superficies.pmtiles', ...)`, usando el protocolo `pmtiles://` ya registrado por la app y URLs locales relativas al documento.
  - `maxzoom: 16`
  - `attribution`: la atribución OSM ODbL/INEGI existente de cada módulo.
- Cada capa de `greenLayerDefinitions()` lleva `source: 'superficies'` y `'source-layer': 'verde'` (salvo `green-canopy-fill` y `green-canopy-soft`, que usan `'source-layer': 'copas'`, `maxzoom: 16`). Cada capa de `groundLayerDefinitions()` lleva `source: 'superficies'` y `'source-layer': 'suelos'`.
- `greenLayerDefinitions()` define las capas verdes: pasto, jardín, **suelo del jardín** (`green-garden-soil`, `kind: garden_soil`, `#d2be99`), matorral, cementerio, **bosque seco** (`green-woods-fill` `#87905c`), canchas, **copas** (`green-canopy-soft` y `green-canopy-fill`) y orillas con desenfoque; `groundLayerDefinitions()` define las superficies.
- **Instalación idempotente sin GeoJSON**: `installGreen` e `installGround` conservan sus promesas memoizadas en
  el mapa (`__greenEnvironmentPromise`, `__groundSurfacesPromise`), sus banderas de escucha `styledata` separadas
  y el manejo seguro durante transiciones de estilo. Solo hacen `fetch` de texturas relativas (`textures/*.webp`) sin `force-cache`; se eliminó el fetch y la opción `geojsonUrl`. Como ambos chequean `map.getSource('superficies')`, en conjunto agregan la source una sola vez.
- `installGreen(map)` e `installGround(map)` se llaman sin opciones desde `map.ts` y `extras.ts`. La app registra el protocolo `pmtiles`, por lo que `superficies` funciona con el mismo registro.

## Verificación

`tests/surfaces.test.ts` revisa, sobre las 1,192 teselas reales del archivo:
  - Cabecera PMTiles (`minZoom` 12, `maxZoom` 16, MVT, gzip), capas `verde`, `suelos` y `copas`, propiedades limitadas a `kind`/`sport` (más `name`, `rot` y `minz` en los rótulos del río), kinds `canopy`/`canopy_soft` en `copas`, y ninguna tesela almacenada supera `40000` bytes gzip (verificados los `numAddressedTiles` del archivo; máximo real 22,644 B).
  - Cada feature poligonal con área mayor a 20 m² de ambos GeoJSON (incluido `garden_soil`) está presente en teselas z16 con el mismo
    `kind` y `sport`, comprobado con puntos interiores deterministas alejados del borde mediante unión de polígonos z16 decodificados.
  - `track_lane` ausente en z12..z14 y presente en z15..z16; `stall` ausente en z12..z16.
  - Capa `copas`: presente en z12..z15 con ambos niveles, ausente en z16, áreas separadas inner 300–2,000 ha / soft mayor y < 4,000 ha; anillo del Zócalo y El Llano cubiertos; pista del aeropuerto no cubierta.
  - Instalaciones `installGreen` e `installGround` idempotentes sobre el mismo mapa: una sola llamada a `addSource`, cero peticiones GeoJSON, solo texturas relativas sin `force-cache`, `source-layer` correcto y orden de capas base y de ambos grupos intacto, incluso tras eventos `styledata`.
- Tests originales de `green.test.ts` y `ground.test.ts` mantienen todas sus aserciones de datos (geometría, áreas, bbox, decimales, conteos OSM, atribución, tamaños gzip de los GeoJSON fuente, árboles y stalls).

Comandos (con `VENV` y `WORKDIR` como en `pipeline/run_all.sh`; `build_copas.py` requiere los insumos de `WORKDIR` de los pasos previos):
```sh
"$VENV/bin/python" pipeline/build_copas.py --workdir "$WORKDIR"
"$VENV/bin/python" pipeline/build_green.py --workdir "$WORKDIR"
"$VENV/bin/python" pipeline/build_surfaces.py --workdir "$WORKDIR"
pnpm exec tsc --noEmit
pnpm build
pnpm test
```
## Río Atoyac y afluentes (cauce OSM `waterway`)

- **Por qué no salía el río**: `build_ground.classify` solo admite polígonos `natural=water` (y albercas/estacionamientos/etc.), mientras el Atoyac en OSM es una línea central `waterway=river` (way `485904119`, `name="Río Atoyac"`, `width="12"`). Además los parques ribereños (`Rivera del Atoyac`, `Riveras del Atoyac`), la hierba de `verde` y las copas de `copas` cubrían el corredor.
- **Fuente OSM (una sola descarga Overpass)**: `pipeline/source/osm_rio_atoyac.json` (84 ways del cuadro `16.985,-96.780,17.110,-96.675`, `osm3s.timestamp_osm_base` `2026-12-27T07:09:01Z`, ODbL, User-Agent `generic-osm-script/1.0`; consulta `way(485904119); way["waterway"](bbox); way["water"="river"](bbox); out tags geom`). En ese extracto no hay polígonos `waterway=riverbank` para estos cauces; `natural=water` ya venía de `osm_lugares.json`.
- **Selección y longitudes dentro del cuadro** (función `_river_local_data` en `build_ground.py`; recorte al `bbox` de `ciudad.json`):
  - Eje principal `485904119` (`Río Atoyac`, `waterway=river`, **17,133.9 m**) más vías abiertas `waterway=river` que tocan su eje (distancia ≤ 2 m) dentro del cuadro: continuaciones/brazos sin nombre `533654414` (239.2 m) y `533647606` (408.2 m), y la desembocadura del `906083343` `Río Salado` (**7,788.8 m**).
  - Afluentes con nombre (`waterway` `river`/`stream`, `name` distinto de vacío o `Ninguno`) que tocan la red seleccionada por cierre transitivo (≤ 2 m): `903263980` `Rio Chiquito` (865.7 m, sobre el Salado) y `917364271` `Río San Felipe` (1,173.3 m, sobre el Salado). No aparece ningún `waterway` con nombre Jalatlaco dentro del cuadro: no se dibuja ni se inventa. Se excluyen tramos en túnel/alcantarilla (`tunnel` distinto de `no`, `layer` negativo) y acueductos (`bridge=aqueduct`, p. ej. `Arcos de Xochimilco`).
- **Anchuras representativas y cauce** (declaradas como recreación salvo `width` de OSM):
  - **Agua (`river_water`)**: si OSM trae `width`, manda ese ancho (**12 m** en el Atoyac por `width="12"`). Si no trae, ancho constante por clase: `waterway=river` **8 m** (Salado, Rio Chiquito y brazos) y `waterway=stream` **4 m** (San Felipe).
  - **Orillas de arena/tierra (`riverbank`)**: banda de lecho centrada en el eje con semiancho constante por clase **20 m** en `river` (lecho total **40 m**) y **8 m** en `stream` (lecho total **16 m**), siempre mayor que el semiancho de agua. Se rellena con arena `#dcc392` opaca y encima agua `#3f92a6` opaca; el pasto ya existente queda fuera de las orillas. Las líneas centrales se suavizan con Chaikin de 2 pasadas (extremos fijos) para quitar escalones de trazo de OSM. Unión disuelve las confluencias sin líneas internas.
  - **Debajo de puentes/calles y sin agua en edificios**: a agua y orillas se les restan las huellas de edificios de `city.pmtiles` z16 con margen de **0.6 m** (en z16 MVT el solape agua–edificio medido es **0.000 m²**). No se cortan por calles para que el cauce siga continuo bajo los puentes, y se dibujan en capas `ground-riverbank-fill` y `ground-river-water-fill` (dentro de `GROUND_LAYER_IDS`), **debajo de todas las capas `roads-*` (incluido `roads-path` para pasarelas `footway`/`path` con puente) y de `buildings-3d`**. Para que pasto y copas no tapen el cauce, `src/green.ts` ancla el grupo verde delante de `ground-riverbank-fill` cuando ya existe el suelo, y `ensureGroundLayerOrder` reordena también el grupo verde (orden convergente: `parks` < `green` < `ground` con orillas/agua < `roads-path` < demás calles < edificios).
- **Etiqueta "Río Atoyac" desde zoom 14 sin repetirse por tesela**:
  - Puntos `kind: river_label` sobre el eje suavizado del Atoyac cada **720 m** (desde 600 m a `L−600 m`): 1 de cada 4 lleva `minz=14` (6 puntos espaciados ~2.88 km, suficientes a escala ciudad) y los demás `minz=16` (se ven además a partir de z16, p. ej. en z16.5). Todos llevan `name="Río Atoyac"` (con acento, tal cual OSM) y `rot` (ángulo de tangente local normalizado a `(-90, 90]` para texto derecho).
  - Capa `ground-river-label` en `src/ground.ts` (`type: symbol`, `source-layer: suelos`, `minzoom: 14`, filtro `kind == 'river_label'` y `minz <= zoom`, `symbol-placement: point`, `text-rotate: ['get','rot']`, `text-rotation-alignment: 'map'`, `text-pitch-alignment: 'map'`). Se coloca junto a las etiquetas (`landmarks-halo` delante como ancla), fuera de `GROUND_LAYER_IDS`, de modo que el grupo de suelo sigue contiguo bajo calles. Al ser puntos con lon/lat fijos, MapLibre asigna el mismo `crossTileID` entre teselas y dibuja cada etiqueta una sola vez por cuadro; además cada posición de etiqueta aparece una única vez por zoom en `superficies.pmtiles` (o con ancla idéntica si cae en el buffer de 64 unidades), nunca una ancla nueva por tesela.
  - **Excepción de propiedades en `suelos`**: solo en features `river_label` las teselas llevan también `name` (String), `rot` (Number) y `minz` (Number); `riverbank` y `river_water` solo llevan `kind`. `build_surfaces.py` añade estos elementos directamente desde `build_ground.river_surface_items()` a la capa `suelos` de `superficies.pmtiles`, sin modificar los GeoJSON versionados `suelos.geojson` ni `verde.geojson` (sus conteos y metadatos siguen siendo los de OSM `osm_lugares.json`/`osm_verde.json`).
- **Árboles y arbustos en la corriente** (`build_green.relocate_river_trees_and_shrubs`, ejecutado al final de los filtros y justo antes de `write_tree_zones`):
  - Mueve (no borra) a las orillas los troncos dentro del lecho de cauce + 1 m, colocándolos a ≥ 1.5 m fuera del lecho en la cuadrícula cuantizada de 0.5 m y verificando fuera de agua existente, calles, edificios, huellas de hitos, mobiliario, separación de copas y separación de arbustos; los `source="wood"` quedan dentro de su polígono OSM de bosque. Conserva el número exacto de árboles por `source` y de arbustos (por eso `verde.geojson` y sus conteos coinciden byte a byte). Cuenta: **1,115 árboles movidos** (`copa` 1,056, `row` 57, `wood` 2), **0 arbustos**; dentro del lecho quedan **0** (antes **1,115**) y dentro del agua del río **0** (antes **239**). `build_copas.py` no se modifica para no cambiar los conteos medidos de `copas.json.gz`.
- **Atribución interna de `superficies.pmtiles`**: `metadata.attribution` incluye OSM y ODbL, INEGI 1.5 m y Google Open Buildings: `© OpenStreetMap contributors (ODbL 1.0), datos vía Overpass API; copas y arbolado medidos con INEGI 1.5 m y Google Open Buildings`.