# Oaxaca de Juárez · Local Open Data (`public/data/`)

Datos abiertos locales del atlas 3D de Oaxaca de Juárez, Oaxaca, centrado en la **Catedral de Oaxaca** (OSM way `121991412`, edificio PMTiles `173079`). Sin geometría simulada, sin alturas inventadas; compilación `dist/` publicada como sitio estático en GitHub Pages.

- Cuadro (WGS84, `[oeste, sur, este, norte]`): `[-96.780, 16.985, -96.675, 17.110]`
- Centro del hito: `[-96.725026, 17.061542]` (centroide de la huella OSM way `121991412`)

## Capas y contratos

### `public/data/city.pmtiles`

PMTiles v3 vectorial, `TileType.MVT`, `Compression.GZIP` por tesela, extensión `4096`, zooms `z12`–`z16`. Construido con Python `pmtiles` y `mapbox-vector-tile`; sin binario tippecanoe.

| Source layer | Geometría | Propiedades | Features únicas (`info.json` `counts`) |
|---|---|---|---|
| `buildings` | Polygon / MultiPolygon | `h` (metros), `source` (`measured` \| `floors` \| `inegi` \| `google` \| `estimated`) | 270,337 |
| `roads` | LineString / MultiLineString | `name` (texto, `""` si sin nombre), `class` (clase OSM `highway`); solo z16: `w` (ancho de asfalto medido entre fachadas cuando es menor al de la clase) | 16,480 |
| `parks` | Polygon / MultiPolygon | `name` (texto) | 108 |
| `park_labels` | Point | `name` (texto); `id` de feature = `id` del parque en `parks` | 57 únicos (no añade clave a `info.json` `counts`) |

`info.json` cuenta features únicas de origen antes del recorte por teselas y del adelgazamiento z12/z13; `pipeline/build_stats.json` guarda el conteo previo a codificar por zoom; el conteo decodificado real sobre `city.pmtiles` es el de la columna «Ids únicos decodificados» de la tabla LOD de abajo (comprobado leyendo las 707 teselas direccionadas). De las 270,337 huellas, **4,068 (56.59 ha) son dibujadas por este proyecto a partir de INEGI y Google y no vienen de Overture** (ver `ALTURAS.md`).

`park_labels` (z13–z16) lleva un punto interior (`representative_point()`) por cada parque con `name` no vacío (57 de los 108 parques), emitido **solo en la tesela XYZ que contiene el punto** (sin buffer ni recorte por tesela, por lo que un id de parque aparece a lo sumo una vez por zoom) y con el mismo `id` de feature que `parks` y `name`. La capa `parks-label` de `src/style.ts` usa `source-layer: park_labels` con el filtro general `['has', 'name']` (sin filtro especial para El Tequio); `parks` sigue alimentando `parks-fill-flat`, `parks-fill` y `parks-outline`. Son 228 instancias totales (57 puntos × 4 zooms, en `build_stats.json` → `tiles.layer_feature_instances.park_labels` y `tiles.park_labels_named_parks`).

LOD y tamaño (todas las teselas pesan menos de 400 KB comprimidas; sin subir presupuestos):

| Zoom | Teselas | Edificios (instancias, `build_stats`) | Ids únicos decodificados | Tesela más pesada | Umbral de área (`BUILDING_MIN_AREA_M2_BY_ZOOM`) |
|---:|---:|---:|---:|---:|---:|
| 12 | 6 | 1,959 | 1,946 | 185,641 B (181.3 KiB) `z12/947/1850` | 600 m² |
| 13 | 16 | 17,041 | 16,888 | 194,736 B (190.2 KiB) `z13/1895/3701` | 200 m² |
| 14 | 42 | 274,770 | 270,337 | 310,894 B (303.6 KiB) `z14/3790/7402` | 0 (todos) |
| 15 | 143 | 277,071 | 270,337 | 102,760 B (100.4 KiB) `z15/7577/14807` | 0 (todos) |
| 16 | 500 | 281,600 | 270,337 | 41,719 B (40.7 KiB) `z16/15163/29609` | 0 (todos) |

- Archivo: **18,104,977 bytes** (17.3 MiB). Tesela más pesada global: **310,894 bytes** en `z14/3790/7402` (límite 400,000 B).
- z14, z15 y z16 conservan los 270,337 edificios únicos decodificados (mismos ids de conjunto que antes de añadir `park_labels`, 0 quitados y 0 añadidos); z12/z13 usan los umbrales 600/200 m² sin cambios de Pachuca. No se simplificó más la geometría ni se quitaron calles.
- Las teselas codifican con reparación de geometría inválida tras cuantizar (`on_invalid_geometry_make_valid`) para no perder las 3 huellas (z16) que antes se tiraban; z14–z16 tienen los 270,337 ids únicos.
- Teselas z16 se dividen más que en Pachuca: 500 teselas; calles z16 con `w` miden el asfalto que cabe entre fachadas (`fit_roads_between_walls`).
- Red única de `public/data/vida/`: **14,431** calles únicas por id y **2,322.25 km** de polilíneas reconstruidas desde las 119 zonas (suma exacta `2,322,245.3 m` con `unit` 0.2 m).

### `public/data/info.json`

```json
{
  "bbox": [
    -96.78,
    16.985,
    -96.675,
    17.11
  ],
  "counts": {
    "buildings": 270337,
    "roads": 16480,
    "parks": 108
  },
  "estimated_heights": 36189,
  "license": "https://opendatacommons.org/licenses/odbl/1-0/",
  "sources": [
    {
      "name": "Overture Maps Foundation - tema Buildings (ODbL 1.0, release 2026-12-16.0) y crédito de subfuentes",
      "url": "https://docs.overturemaps.org/attribution/"
    },
    {
      "name": "© OpenStreetMap contributors - calles, parques, height y building:levels vía Overpass API (ODbL 1.0)",
      "url": "https://www.openstreetmap.org/copyright"
    },
    {
      "name": "Fuente: INEGI, Modelos Digitales de Elevación tipo superficie y terreno 1.5 m (metadatos 2019-2021, insumos 2017-2020) - Términos de Libre Uso",
      "url": "https://www.inegi.org.mx/inegi/terminos.html"
    },
    {
      "name": "Google Open Buildings 2.5D Temporal, 2023 (CC BY 4.0 u ODbL 1.0, a elección del usuario)",
      "url": "https://sites.research.google/gr/open-buildings/temporal/"
    },
    {
      "name": "Copernicus DEM GLO-30 (N16 W097, N17 W097) vía AWS Open Data - licencia COP-DEM GLO-30-F (PDF)",
      "url": "https://dataspace.copernicus.eu/sites/default/files/media/files/2025-06/copernicus_contributing_mission_data_access_v2_cop_dem_licenses.pdf"
    }
  ],
  "dem": {
    "minzoom": 10,
    "maxzoom": 13
  },
  "attribution": "Bases derivadas bajo ODbL 1.0 (https://opendatacommons.org/licenses/odbl/1-0/): © OpenStreetMap contributors, © Overture Maps Foundation. Tema Overture Buildings bajo ODbL 1.0 completo, con subfuentes OpenStreetMap (ODbL 1.0), Global ML Building Footprints de Microsoft / Microsoft ML Buildings (ODbL 1.0) y Google Open Buildings (CC BY 4.0). Calles y parques: © OpenStreetMap contributors (ODbL 1.0) vía Overpass API. Fuente: INEGI, Modelos Digitales de Elevación tipo superficie y terreno 1.5 m (metadatos 2019-11-15, 2020-03-23 y 2021-11-25, insumos 2017-2020): relieve y alturas transformados por este proyecto (no por INEGI), sin aval de INEGI. Google Open Buildings 2.5D Temporal 2023: CC BY 4.0 u ODbL 1.0 a elección. Relleno de relieve GLO-30 modificado: produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved. The organisations in charge of the Copernicus programme by law or by delegation do not incur any liability for any use of the Copernicus WorldDEM-30 (sin aval oficial)."
}
```

### `public/data/dem/{z}/{x}/{y}.webp`

- Terrarium raster DEM, `z10`–`z13`, numeración XYZ estándar, 256×256 WebP sin pérdida, 80 teselas (12 + 12 + 20 + 36; incluye un anillo extra de relleno por zoom). Paso de altura 0.1 m en z13, 0.5 m en z12, 1 m en z10–z11. Tamaño en disco `du -sh`: 3.7 MB (3 693 116 bytes de contenido, límite 4.5 MB).
- Fórmula: `elevación_m = R * 256 + G + B / 256 - 32768`.
- Fuentes: fuente principal **INEGI MDE tipo terreno 1.5 m** (`*_mt.tif` dentro de los `*_t.zip` de las 8 hojas de `pipeline.inegi.hojas`), reducido por **promedio** (`Resampling.average`) a la rejilla EPSG:3857 de cada zoom y promediado donde se solapan las hojas. Relleno en huecos (hoja E14D57B2, inexistente en el catálogo) y teselas fuera de INEGI: **Copernicus DEM GLO-30** (`..._N16_00_W097_00_...` y `..._N17_00_W097_00_...`, también con promedio) corregido por la **diferencia mediana local** `INEGI terreno − GLO-30` (bloques de 300 m suavizados con σ ≈ 200 m) y mezcla `smoothstep` de **300 m** desde el borde INEGI hacia afuera, prolongando el terreno INEGI de forma armónica (Dirichlet) durante esa transición. Fuera de ambas fuentes se aplica `cotaRellenoM` (1550 m) con la misma transición.
- Cota dentro del cuadro (centros de píxel z13 dentro del bbox): **1508.40 a 2053.70 m** (mediana 1565.70 m; 464 971 píxeles). Las 36 teselas z13 completas delimitan 1495.20–3302.30 m. No hay teselas constantes en z11–z13; las 3 teselas más al oeste del anillo z10 (`10/235/461`, `462`, `463`) quedan fuera de INEGI y de GLO-30 y usan la cota de relleno constante de 1550 m.
- Continuidad en la malla z13 publicada: el mayor salto absoluto entre píxeles vecinos dentro de cualquiera de las 36 teselas z13 decodificadas desde los `.webp` Terrarium es de **53.6 m** (`53.60 m` exactos en la malla, medido sobre el relleno Copernicus corregido).
- **Rebaje local bajo Monte Albán** (solo `z12` y `z13`): dentro de la huella del modelo (`monte_alban_footprint()` de `pipeline/plaza.py`, sin el faldón/buffer exterior) **bajo el modelo el relieve se rebaja** para que el terreno no asome sobre la geometría: cada píxel que influye en la huella baja a `min(terreno, superficie mínima del modelo en la celda − 1.0 m)` (con mínimo 3×3 sobre el mínimo por celda para cubrir el soporte bilineal). El píxel del centro y sus 3 vecinos bilineales no se tocan y el centro sigue dando `1910.0 m` (`ANCLA` no se mueve). Solo cambian 4 teselas que tocan/influyen en la huella (`z12/946/1851`, `z12/947/1851`, `z13/1893/3702`, `z13/1894/3702`); las otras 76 quedan byte a byte iguales. `APRON_V` del modelo se recalculó sobre el DEM nuevo (`geometry/monte-alban.py`) para cerrar el faldón sin huecos.

### Alturas (`buildings.h` y `buildings.source`)

La regla completa está en `ALTURAS.md`.

| `source` | Significado | Regla | Edificios |
|---|---|---|---:|
| `measured` | Altura explícita de OSM u Overture | `height` OSM superpuesto (28 overrides) o `height` Overture; rango 1.5–500 m | 28 |
| `floors` | Derivada de pisos | `building:levels` OSM (141 aplicados) o `num_floors` Overture × 3.0 m | 135 |
| `inegi` | INEGI superficie − terreno 1.5 m | Percentil 75 dentro de la huella desde 2.2 m; corrige a Google si INEGI rebasa 5 m en huellas <300 m²; incluye las 4,068 huellas propias | 211,414 |
| `google` | Google Open Buildings 2.5D Temporal 2023 | Presencia ≥0.5 y altura ≥2.2 m cuando INEGI no ve edificio o lo rebasa en huellas <300 m² | 22,571 |
| `estimated` | Sin dato | 3.0 m por omisión | 36,189 (13.4 %) |

- 234,148 edificios (86.6 %) tienen altura medida o derivada. De los 270,337 edificios, 4,068 huellas son propias de INEGI+Google y no vienen de Overture.
- La hoja INEGI `E14D57B2` no existe en el catálogo 1.5 m y no está en `ciudad.json` `pipeline.inegi.hojas` (que tiene 8 hojas); sus zonas quedan cubiertas por Google o por el valor por omisión de 3 m.
- Percentiles de altura `h` decodificados de z16 con fuente INEGI/Google (**233,985** edificios): p5 `2.5`, p50 `4.0`, p95 `8.0`, p99 `9.5` m; máximo `29.0` m. Conjunto final (**270,337**): p5 `2.5`, p50 `3.5`, p95 `7.5`, p99 `9.5` m; máximo `29.0` m.

### Huellas faltantes INEGI+Google (`pipeline/source/huellas_inegi.json.gz`)

- **4,068 huellas (56.59 ha)** dibujadas por este proyecto a partir de INEGI y Google, que **no vienen de Overture**; se agregan al final de `buildings` (ids **266,839–270,906**, todas con `source: "inegi"` en z14–z16). De los **266,838** slots iniciales de Overture sobreviven **266,269** ids en `city.pmtiles` (el contador numérico avanza también sobre las 569 falsas omitidas y no rellena huecos: `266,269 + 4,068 = 270,337` ids únicos en z14, z15 y z16, comprobado decodificando las teselas).
- Generadas por `pipeline/huellas_faltantes.py` (`pipeline/run_all.sh:119`) y leídas por `pipeline/build_tiles.py`: candidato INEGI superficie−terreno ≥2.5 m, fuera de toda huella Overture existente con 2 m de holgura, confirmado por Google con presencia ≥0.5; exclusiones reales en `huellas_faltantes.py` de calles (`osm_highways.json` de `WORKDIR`, ancho de clase + 0.7 m de banqueta + 0.25 m), parques OSM (`osm_parks_reloj.json`), `land_use` Overture excluido (`overture_land_use_bbox.json.gz`), `pipeline/data/verde.geojson`, `pipeline/data/suelos.geojson` (tipos excluidos), `public/data/plaza.geojson` y objetos excluidos de `pipeline/source/osm_lugares.json`. El script admite un archivo externo opcional `--hitos` para huellas de hitos, pero `run_all.sh` **no** lo pasa (y ese archivo no está en el repo), así que esa exclusión opcional queda omitida en `run_all.sh`. Mínimo 40 m² y ancho 4 m; forma ortogonal a la orientación de la manzana; altura percentil 75 de INEGI redondeada a 0.5 m.
- Comprobación en el repo: `pipeline/source/huellas_inegi.json.gz` es una lista de **4,068** features cuya área proyectada a UTM 14N (EPSG:32614) suma **56.59 ha** (`56.592`), y las 4,068 ids `266,839–270,906` están presentes en `city.pmtiles` con `source: "inegi"`. La tesela más pesada del `city.pmtiles` versionado es de **310,894 B** (`z14/3790/7402`, bajo 400,000 B).

**Huellas falsas, picos, aeropuerto y demolidos:** `pipeline/source/huellas_falsas.json` guarda `{id Overture (UUID): motivo}` (objeto ordenado por UUID; `pipeline/huellas_falsas.py` lo regenera, sha256 real `69d4189d20d4b787f352a8e6045d43bb7721cf79801b4e20c84b30ebb6b53898` igual al citado en `CANCHAS.md`) con **569 huellas de Overture (12.14 ha, 12.1364 ha exactas en UTM)** —**308** de `Microsoft ML Buildings` y **261** de `Google Open Buildings` (`source_datasets` de Overture, 0 de OSM)— y conteos por motivo: **`sin_techo` 527**, **`aeropuerto` 23**, **`demolido` 7** y **`arbol` 12** (incluye el slot Overture `119122` de `overture_building_bbox.json.gz`). Las reglas y umbrales por motivo (`sin_techo` y variante en canchas `leisure=pitch`, `aeropuerto` en runway/taxiway/apron, `demolido` dentro de `255181842` y `arbol` con INEGI p75 >15 m y presencia Google <0.15) están en `pipeline/huellas_falsas.py` y descritas en `CANCHAS.md`.

Se omiten en `build_tiles.py` con un contador `next_id` que avanza también en las omitidas. **Estado del repo ya actualizado:** el `city.pmtiles` y el `canchas.json` versionados **ya** corresponden a la corrida con las **569** falsas omitidas, no a las 544 previas: `pipeline/build_stats.json` tiene `false_footprints_removed: 569` y `buildings: 270,337`, y `pipeline/placement_report.json` tiene `covered` = **15**, `cut` = **23** (incluye `120745057`, que ya se dibuja recortada) y `resized` = `[621762553]`. Re-correr `python3 -B pipeline/build_courts.py` contra el `city.pmtiles` versionado reproduce `canchas.json` y `placement_report.json` byte a byte (exit 0, comprobado). En las huellas de Microsoft que quedan `clean_spikes` limpió vértices con ángulo <30° (cambio de área ≤3 %): `spike_footprints_cleaned: 140` huellas y `spike_vertices_removed: 219` vértices en `build_stats.json`. **Límite:** INEGI procede de imágenes de 2017–2018 y Google 2023 es de 2023 (~4 m efectivos), por lo que un edificio posterior a 2023 (o pequeño/opaco para ambos sensores) puede quedar fuera o no detectarse.

### Catedral de Oaxaca (`public/landmarks/index.json`, `pipeline/landmarks_seed.json`)

- `id`: `"catedral"`; `name`: `"Catedral de Oaxaca"` (tag `name` de OSM way `121991412`).
- `center`: `[-96.725026, 17.061542]`. En la semilla `pipeline/landmarks_seed.json` figura `model`: `false` y `height_m`: `null`; en el índice publicado `public/landmarks/index.json` ya figura `model`: `true`, `height_m`: `null` y `heading_deg`: `11.89` (la altura técnica de modelado se documenta en `meta.json`, pero la altura representativa del índice es `null` porque no hay altura total publicada).
- `source` en `index.json` es la URL de Wikipedia en español **`Catedral metropolitana de Oaxaca`** (`https://es.wikipedia.org/wiki/Catedral_metropolitana_de_Oaxaca`); `description` publicada en `index.json` es un texto propio del proyecto, **no** la cita literal de Wikipedia. También es texto propio el de `ciudad.json` (`hitoCentral.descripcion`) y `pipeline/landmarks_seed.json`.
- `hitoCentral.edificioId`: `173079` (edificio de `buildings` z16 con 99.89 % de su área dentro de la huella de la Catedral).

### Otras capas

- `vida/`: `zonas.json` más 119 archivos de zona (`119` zonas), `origin` `[-96.7253, 17.0606]`, 14,431 ids únicos de calle (`2,322.25 km` de polilíneas); `zonas.json` `routes` tiene 28 triples `[ref, etiqueta, color]` con las 28 etiquetas no vacías y no conserva etiquetas `operator` de OSM en los JSON empaquetados. El nombre `BinniBus` y `patrones: []` vienen de `ciudad.json` `transporte`.
- `partidos.json` (80 filas: 79 sin bandera `stadium` y 1 en Estadio Tecnológico), `lugares.json` (1,140 lugares, `osm3s.timestamp_osm_base` `2026-12-26T18:37:36Z`), `arboles.json` (170,940 registros: 86,204 árboles —225 `node`, 115 `row`, 1,993 `wood`, 83,143 `copa` y 728 `recreacion`— y 84,736 `arbusto`), `plaza.geojson` (49 features: 9 árboles `kind: "tree"`, 0 peatonales con `metadata.counts.pedestrian_ways: 0`, y el way de Zócalo `30049804` publicado en 3 `Polygon` `field`/`border`/`inlay` y 1 `LineString` `kerb`, todos con `kind: "plaza"`), `pipeline/data/verde.geojson` (238 polígonos, 144 `pitch`), `pipeline/data/suelos.geojson` (368 features), `superficies.pmtiles` (2,107,653 B, máx. tesela 22,644 B gzip, capas `verde`, `suelos` y `copas`), `usos.json` (`school` 1,105; `health` 134; `retail` 106; `worship` 47; `civic` 22), `parque.json` (165 filas), `aeropuerto.geojson` (15,481 B con `gzip.compress` nivel 9 de Python como calcula `build_airport.py`; pista `01/19` de 45 m de ancho según `AEROPUERTO.md`).
- `centro.json` (493 edificios, `trees: []`), `mobiliario.json` (1,452 objetos según `check_placement.py`), `canchas.json` (683 líneas, 172 props, 2 áreas) y `vuelos.json` ya están generados y no están vacíos (los producen `pipeline/centro.py`, `build_furniture.py`, `build_courts.py` y `build_flights.py`).

## Fuentes, licencias y créditos

### ODbL 1.0: bases derivadas, licencia de reparto y subfuentes de Overture

- **Licencia de las bases derivadas (ODbL 1.0)**: https://opendatacommons.org/licenses/odbl/1-0/ (también en `info.json` campo `license` y en `attribution`, y en metadatos `license` y `attribution` de `city.pmtiles`). Conforme a los §4.2, §4.3 y §4.4 de ODbL 1.0, toda base derivada se comparte bajo **ODbL 1.0** con aviso de fuente y enlace a la licencia; el acceso a la base derivada queda asegurado por los propios archivos servidos en `dist/data/` (§4.6) y el código que los genera (`pipeline/`, §4.6(b)).
- **Cuáles archivos son bases derivadas y bajo qué licencia se comparten**:
  - `public/data/city.pmtiles` (**base derivada de Overture Maps y OpenStreetMap**): capas `buildings` (huellas Overture y propias), `roads`, `parks` y `park_labels`. Se comparte bajo **ODbL 1.0**, conservando para los componentes de INEGI los Términos de Libre Uso de INEGI y para los de Google CC BY 4.0 u ODbL 1.0.
  - Bases derivadas de **OSM** en `public/data/` compartidas bajo **ODbL 1.0**: `lugares.json`, `plaza.geojson` y `aeropuerto.geojson` (campo `"license": "ODbL-1.0"`), `vuelos.json` (geometría de aeropuerto OSM), `canchas.json` (geometrías deportivas OSM; las cotas de estadios tomadas de Wikipedia son hechos sueltos citados aparte), `mobiliario.json` (Overpass OSM, ODbL), la red vial derivada de OSM en `vida/` (`zonas.json` y zonas; los nombres de corredores son etiquetas de recreación del proyecto), las capas `verde` y `suelos` de `superficies.pmtiles`, y el subconjunto de huellas OSM/Overture de `centro.json` y los IDs de edificios de `usos.json`.
  - `arboles.json` y `arboles/*.json`: las posiciones procedentes de nodos/vías OSM (`node`, `row`, `wood`) se comparten bajo **ODbL 1.0**; las copas (`copa`/`arbusto` medidas con INEGI) están sujetas a los **Términos de Libre Uso de INEGI** y el filtrado por presencia Google a **CC BY 4.0 u ODbL 1.0**; la categoría `recreacion` es del proyecto. (La etiqueta agregada `"ODbL-1.0 / datos abiertos INEGI"` de `arboles.json` resume esa mezcla; el nombre formal del instrumento INEGI es «Términos de Libre Uso».)
  - `superficies.pmtiles` en conjunto mezcla capas OSM (**ODbL 1.0**) y `copas` medidas con **INEGI/Google** (Términos INEGI y CC BY 4.0 u ODbL 1.0); los extractos OSM crudos `pipeline/source/osm_*.json` son ODbL 1.0.
  - **Obras producidas (`Produced Works`, §4.3 y §4.5.b)**: el mapa renderizado, las imágenes/fotos del visor y los modelos 3D (`public/landmarks/*.glb`, CC BY 4.0 en geometría y texturas propias) **no** son bases derivadas y no se relicencian en ODbL; muestran el aviso de contenido ODbL (`© OpenStreetMap contributors, Overture Maps Foundation` con enlace ODbL).
- **Overture Maps Foundation**, release `2026-12-16.0`, https://docs.overturemaps.org/attribution/. Crédito: `© Overture Maps Foundation`. **Tema `buildings` completo bajo ODbL 1.0** (no únicamente lo derivado de OSM, como decía antes este apartado) y tema `base` también ODbL 1.0.
  - **Subfuentes de Overture que SÍ se usan** en los `buildings` de `city.pmtiles` (verificado uniendo los `id` únicos de z14 de `city.pmtiles` con `source_datasets` de `overture_building_bbox.json.gz`): **OpenStreetMap** (`1,710` huellas, ODbL 1.0), **`Global ML Building Footprints` de Microsoft** (`source_datasets` = `Microsoft ML Buildings`, `167,379` huellas, licencia ODbL 1.0 de Microsoft) y **`Google Open Buildings`** (`97,180` huellas, CC BY 4.0 dentro del tema ODbL 1.0), más `4,068` huellas propias dibujadas desde INEGI y Google. Créditos de subfuentes: `© OpenStreetMap contributors`, `Global ML Building Footprints © Microsoft (ODbL)` y `Google Open Buildings (CC BY 4.0)`. No hay huellas con `Esri Community Maps` ni `USGS 3DEP` en el extracto (`0` en `source_datasets`).
  - **Overture `base` (`land_use`) y `transportation` (`segment`)**: `land_use` solo actuó como máscara de exclusión al generar huellas propias y añadió `0` parques (`parks_overture_added: 0`; los `108` parques publicados son `leisure=park` de OSM); `segment` no aportó calles (`roads_origin: osm_overpass_highway`). Por tanto los polígonos `land_use` y segmentos de Overture no viajan en `city.pmtiles` y no se atribuye ESA WorldCover (que no se usa en el producto publicado). Overture `land_use` en crudo conserva su licencia ODbL 1.0 del tema Base.

### Créditos por fuente

1. **OpenStreetMap contributors**, vía Overpass API (calles, parques, alturas `height`/`building:levels`, lugares, verde, aeropuerto, canchas, mobiliario y posiciones de árboles OSM). Licencia **ODbL 1.0**: https://opendatacommons.org/licenses/odbl/1-0/ y https://www.openstreetmap.org/copyright. Crédito visible: `© OpenStreetMap contributors`.
2. **INEGI**, modelos cuyos títulos oficiales en XML son «Modelo Digital de Elevación Tipo Superficie … 1.5 metros» y «Modelo Digital de Elevación Tipo Terreno … 1.5 metros», hojas `E14D47E2`, `E14D47E4`, `E14D47F1`–`F4`, `E14D57C1` y `E14D57C2` (8 hojas; `E14D57B2` no existe en el catálogo).
   - Cita en el formato exigido por sus términos: **`Fuente: INEGI, Modelos Digitales de Elevación tipo superficie y terreno 1.5 m`** con fecha de actualización de metadatos **`2019-11-15`, `2020-03-23` y `2021-11-25`** (años `2019–2021`).
   - Fechas comprobadas en `date_creation`/`dateStamp` de los XML dentro de los 16 `.zip` INEGI: E14D47E2/E4 insumos `2018-02-07` y `2019-07-25` (metadatos `2019-11-15`); E14D47F1–F4 —incluida **`E14D47F3`**— insumos **`2018-02-07` y `2019-10-15`** (metadatos `2020-03-23`); E14D57C1/C2 insumos `2017-03-01` y `2020-02-17` (metadatos `2021-11-25`). Es decir: insumos entre **2017 y 2020** (no solo «2017») y metadatos de **2019 a 2021**. Por eso la leyenda ya no fija un año único.
   - Términos de Libre Uso (enlazados también en la página y en `info.json` `sources[2].url`): https://www.inegi.org.mx/inegi/terminos.html. Notificación de transformación: el relieve Terrarium (promedio, relleno, mezcla) y las alturas (`superficie − terreno`, percentil 75) fueron **transformados/calculados por este proyecto y no por INEGI**. **Sin aval de INEGI** (uso sin postura oficial ni respaldo del INEGI).
3. **Google Open Buildings 2.5D Temporal**, 2023, teselas `85c74_2023_06_30/tile_{IdxRqmmTZwY,xdKV9A1GFmc,gwZPkE5M1f4,SBZKEuX9rME}.tif`. La página oficial indica doble licencia **CC BY 4.0 u ODbL 1.0, a elección del usuario** (https://creativecommons.org/licenses/by/4.0/ o https://opendatacommons.org/licenses/odbl/1-0/): https://sites.research.google/gr/open-buildings/temporal/. `Google Open Buildings` dentro de Overture Buildings: CC BY 4.0 como componente del tema ODbL 1.0.
4. **Copernicus DEM GLO-30**, `Copernicus_DSM_COG_10_N16_00_W097_00_DEM.tif` y `..._N17_00_W097_00_DEM.tif`, AWS Open Data `copernicus-dem-30m` (https://registry.opendata.aws/copernicus-dem/). Relleno del relieve modificado (promedio a rejilla de zoom, corrección por diferencia mediana local y mezcla `smoothstep`) en el hueco `E14D57B2` y fuera de las hojas INEGI; publicado en `public/data/dem/` (`dist/data/dem/`).
   - Licencia aplicable: **Licence for Copernicus DEM instance COP-DEM-GLO-30-F** («Licence for the use of the Copernicus WorldDEM-30»). Texto oficial PDF: https://dataspace.copernicus.eu/sites/default/files/media/files/2025-06/copernicus_contributing_mission_data_access_v2_cop_dem_licenses.pdf
   - Avisos literales del Artículo 6 (presentes también en `public/data/info.json` `attribution`, en el panel «Fuentes», en `README.md` y en `LICENSE`):
     - Art. 6(a) fuente: `© DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved`
     - Art. 6(b) producto adaptado/modificado: `produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved`
     - Art. 6(c) exención de responsabilidad: `The organisations in charge of the Copernicus programme by law or by delegation do not incur any liability for any use of the Copernicus WorldDEM-30`
     - Art. 6(d) sin aval oficial: este uso no representa respaldo oficial del proveedor, del licenciante ni de las organizaciones a cargo del programa Copernicus.
     - Art. 6(e) usuarios posteriores: las obligaciones anteriores se hacen extensivas a quienes redistribuyan o comuniquen este producto (véase `LICENSE`, punto 5).
5. **Catedral de Oaxaca**: `description` (`ciudad.json` `hitoCentral.descripcion` y `pipeline/landmarks_seed.json`) es **texto de redacción propia del proyecto** («Templo de Nuestra Señora de la Asunción que sirve como sede de la Arquidiócesis de Antequera en Oaxaca de Juárez. Las obras empezaron en 1535 y la consagración se celebró el 12 de julio de 1733.»), ya **no** el párrafo de Wikipedia; por tanto **ya no aplica CC BY-SA 4.0** a ese texto. Fuente de los hechos citados (con enlace en `fuente`/`source`): artículo `Catedral metropolitana de Oaxaca`, https://es.wikipedia.org/wiki/Catedral_metropolitana_de_Oaxaca (sus colaboradores publican los textos originales bajo CC BY-SA 4.0, licencia que sigue rigiendo solo lo que se copie literalmente de ellos). Huella: OSM way `121991412` (**ODbL 1.0**).
6. **Modelos 3D propios y texturas propias**: **CC BY 4.0** con enlace https://creativecommons.org/licenses/by/4.0/ (visible en el panel «Fuentes» y declarado en `LICENSE`); huellas OSM/Overture que sirvieron de base, ODbL 1.0. **Código fuente**: **MIT** (`LICENSE`, que delimita su alcance al código, y campo `"license": "MIT"` en `package.json`).
7. **Bibliotecas y tipografías empaquetadas en `dist/`**: `dist/LICENCIAS.txt` se genera en `pnpm build` (`vite.config.ts`) con los textos completos de MapLibre (BSD-3-Clause, con avisos de Mapbox, glfx.js y d3-color y de los paquetes compilados dentro de `maplibre-gl.js`), PMTiles (BSD-3-Clause), Three.js (MIT), fflate (MIT) y las tipografías Manrope y Source Serif 4 (**SIL OFL 1.1**, incluyendo el copyright Adobe del WOFF2 de Source Serif 4). Enlace público en el panel «Fuentes» (`LICENCIAS.txt`).

Proyecto independiente, **sin aval de INEGI** ni de las demás fuentes.

## Notas

- Datos crudos leídos de `WORKDIR` (`pipeline/run_all.sh`) y de archivos versionados de `pipeline/source/` (`osm_verde.json`, `osm_lugares.json`) y `public/data/aeropuerto.geojson` (además de `public/data/plaza.geojson` en `build_green.py`), que `run_all.sh` **no** regenera en sus pasos 1–8 (para `aeropuerto.geojson` existe `pipeline/build_airport.py`, fuera de `run_all.sh`).
- `osm_parks_reloj.json` y `reloj_wiki.json` son nombres heredados de Pachuca que `run_all.sh` escribe en `WORKDIR` (`run_all.sh:87` y `:91-96`): la consulta Overpass ya pide explícitamente `way(121991412)` (el way OSM de la Catedral desde `ciudad.json` `hitoCentral.osmWayId`), así que una caché recién descargada sí trae ese way. Como respaldo, `write_landmark_seed` (`build_tiles.py`) también lee `pipeline/source/osm_lugares.json` (versionado) y admite `alturaM: null` (`height_m: null`, `model: false` en `pipeline/landmarks_seed.json`).
- `build_places.py` lee `osm3s.timestamp_osm_base` de `pipeline/source/osm_lugares.json` (termina con error si falta) y lo escribe en `public/data/lugares.json` (`2026-12-26T18:37:36Z`, `1,140` features). Se comprobó re-corriéndolo tras limpiar las etiquetas de contacto de `osm_lugares.json`: salida byte a byte idéntica a la versionada.
- `build_green.py` lee `public/data/plaza.geojson` para **no colocar** árboles/arbustos/plantas generados a menos de `2` m (`PLAZA_EXCLUDE_M = 2.0`) de los 9 puntos `kind: "tree"` del Zócalo; no excluye superficies por un identificador `node_plaza` (ese identificador no existe en el código ni en los datos). `build_surfaces.py` solo empaqueta `pipeline/data/verde.geojson`, `pipeline/data/suelos.geojson` y `<WORKDIR>/copas.json.gz` y no lee `plaza.geojson`.

### Verificación y comandos comprobados

Comandos reales (en la raíz del repo; `VENV` es la carpeta del entorno Python del pipeline, igual que en `run_all.sh`, necesario para los scripts que importan `pmtiles`, `shapely`, `numpy` o `PIL`):

```sh
export PATH="$VENV/bin:$PATH"   # python3 pasa a ser el del entorno con dependencias

# Validación completa de city.pmtiles e info.json y DEM (exit 0, termina en VALIDATION PASSED;
# en copia temporal deja pipeline/validation_report.json byte a byte idéntico al versionado)
python3 pipeline/validate_tiles.py \
  --pmtiles public/data/city.pmtiles --info public/data/info.json \
  --dem-dir public/data/dem --report-out pipeline/validation_report.json \
  --max-tile-gz-bytes 400000

# qa/check_tiles.py exige ruta posicional (sin ella sale con exit 2) y revisa cabecera/metadata
# de city.pmtiles (exige capa buildings: en superficies.pmtiles sale exit 1). Solo stdlib, exit 0:
python3 qa/check_tiles.py public/data/city.pmtiles

# Capas complementarias offline sobre los archivos ya versionados (todas exit 0):
python3 -B pipeline/centro.py
python3 -B pipeline/build_courts.py
python3 -B pipeline/build_places.py
python3 -B pipeline/check_placement.py

# Comprobaciones JS del paquete (4 pruebas quedan en it.skip)
pnpm test
pnpm build
node scripts/size-report.mjs dist
```

La tesela máxima de `city.pmtiles` versionado es **310,894 B** (`z14/3790/7402`, en `pipeline/validation_report.json` → `global_max_tile_gz_bytes` y en la decodificación directa del archivo). `check_placement.py` sale con `0`, pero omite la comparación contra huellas de hitos si no recibe `--huellas` o `HUELLAS_HITOS` (ver `CANCHAS.md`).

`qa/orientation-report.json` y `qa/check_orientation.py` existen en `qa/` y siguen siendo los históricos de Pachuca (ver `ORIENTACION.md`); `qa/centro-report.json` tiene esquema `oaxaca-centro-report-v1` y `pass: true` (`true` en el archivo versionado).
