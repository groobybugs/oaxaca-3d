# Vegetación 3D de Oaxaca

Segunda vuelta: copas lejanas suavizadas en dos densidades, arbustos medidos de ladera,
flores al ras sin esferas, Jardín Etnobotánico con suelo claro y plantas recreadas, y
separación mínima de troncos grandes.

## Datos

- **Copas medidas con INEGI** (modelos digitales de elevación de superficie y terreno de 1.5 m, 2019–2021) y **Google Open Buildings 2.5D** (presencia de edificio < 0.5): `pipeline/build_copas.py`.
- **Árboles OSM** (`natural=tree`, `natural=tree_row`, `natural=wood` / `landuse=forest`): `pipeline/source/osm_verde.json` (Overpass, ODbL, base `2026-12-26T18:37:36Z`), ya usados por `pipeline/build_green.py`.
- **Arbustos de ladera**: máximos altimétricos de 1.0 a 2.5 m medidos con INEGI dentro de polígonos OSM `woods` y `scrub` (`pipeline/data/verde.geojson`) y de parques `leisure=park` de >5 ha con pendiente media >8° (DEM `public/data/dem`, misma regla en `build_green.py` y `build_copas.py`, que van pintados como `scrub`).
- **Jardín Etnobotánico**: polígono OSM way **42373046**; suelo `garden_soil` y plantas **recreadas** (`source: recreacion`) con alturas, copas, posiciones y especies inventadas de forma determinista. El jardín es real: exconvento de Santo Domingo, 17.066564, -96.722522, 2.3 ha, cactáceas/biznaga y ~1,300 especies (Wikipedia, «Jardín Etnobotánico de Oaxaca», https://es.wikipedia.org/wiki/Jard%C3%ADn_etnobot%C3%A1nico_de_Oaxaca; la página oficial `jardinoaxaca.mx/el-jardin/` no respondió).

### Medición de copas y arbustos (`pipeline/build_copas.py`)

- Cuadro completo `-96.780,16.985,-96.675,17.110` (15,393.4 ha): copa ≥ 2.5 m fuera de edificios (2 m) y Google < 0.5 = **1,032.2 ha (6.71 %)**.
- **Un árbol por copa**: máximos locales de la superficie suavizada (gaussiana σ=1.8 px, ventana 5×5, umbral 2.0 m) y cuenca de cada máximo; las copas continuas grandes se reparten con k-means determinista hasta 14 m de copa equivalente. Segunda pasada limitada a copas pequeñas junto a bardas (σ=0.8 px, 15 % determinista) para arbustos de 2.5–4 m.
- Árboles medidos en bruto en la última corrida: **97,407** (altura p10/p50/p90/máx 4.0/6.6/12.7/59.3 m; copa 5.9/10.4/13.1/14.0 m). Exclusiones: edificios Overture + `huellas_inegi` opcional (T05c) con margen 2 m, Google ≥ 0.5, agua, piscinas, juegos, pista, verdes de cancha, aeropuerto, vialidades/puentes/torres OSM y huellas de hitos (salvo Zócalo, Alameda y Monte Albán, donde solo van los medidos), más `Clearance`.
- **Arbustos medidos**: máximos de altura H 1.0–2.5 m dentro de `woods`/`scrub` y parques en ladera seca (>5 ha y pendiente media >8°) (superficie suavizada σ=1.2 px, máximo local 3×3), separación mínima **4 m** (se conserva el más alto), ancho medido por el área de matorral en ventana 7×7 px y acotado a 9.3 m; se descartan si tocan troncos (1 m), huellas de hitos (todas), edificios, vialidades o márgenes de cuantización. Zona de arbustos `2,183.5` ha. Resultado en bruto: `86,808` máximos, `85,807` tras separación, **84,897** dentro del bbox en el intermedio y **84,736** tras `filter_shrubs` (0 más por mobiliario); altura p10/p50/p90/máx 1.1/1.8/2.3/2.5 m, copa p10/p50/p90 3.4/7.6/9.3 m.
- **Copas para vista lejana** (`canopy_levels`): densidad de copa con filtro gaussiano y contornos curvos por **Chaikin de dos pasadas** + simplificación, sin celdas rectangulares; dos niveles de densidad (`inner` y `soft`) para dos opacidades en el mapa:
  - `12`: bloque 16 px, σ=1.7 celdas, umbrales 0.38/0.12, simplificación 10 m → 52 / 527 polígonos.
  - `13`: bloque 8 px, σ=1.8, 0.38/0.12, 5 m → 364 / 2,017.
  - `14`: bloque 4 px, σ=1.8, 0.38/0.12, 2.5 m → 2,491 / 9,226.
  - `15`: bloque 2 px, σ=1.9, 0.38/0.12, 1 m → 12,774 / 32,312.
- Salida intermedia: `<workdir>/copas.json.gz` (árboles medidos + arbustos + niveles de copa). CLI: `--bbox`, `--workdir`, `--huellas`, `--out`, `--muestra`, `--pequenos 0.15`.

### Fusión con OSM, zonas y recreación (`pipeline/build_green.py`)

- Carga copas y arbustos; descarta árboles fuera del bbox, sobre vialidades y con margen de cuantización (última corrida: `1,057` calle, `3` edificio, `1` bbox, `51` cuantización) y a menos de 2 m de `plaza.geojson`. Cruza los 100 árboles OSM que coinciden con una copa medida.
- **Separación de árboles grandes**: si dos árboles de copa ≥ 4.0 m están a menos de **0.45 × el diámetro de copa mayor**, se conserva el más alto **sin mover posiciones** (`12,881` descartados en la última corrida). También se descarta vegetación a menos de 0.55 m de puntos de mobiliario/parque/canchas (1 árbol en la última corrida).
- **Suelo del jardín**: polígono OSM 42373046 como `kind: "garden_soil"` en `pipeline/data/verde.geojson`; color de tierra clara `#d2be99` en `src/green.ts` (rango pedido `#CDB993`–`#D9C8A6`).
- **Plantas del Jardín Etnobotánico**: **680** plantas `source: "recreacion"` dentro del polígono (rango 600–750), agrupadas en **manchones de 6 a 12** con separación corta (mediana al vecino más cercano 1.42 m) y dejando libres 2.2 m al borde y **veredas de ~2 m** (cuatro corredores principales con ≥ 2.05 m de ancho libre entre manchones), espejos de agua (±1.35 m), construcciones, vialidades, agua/canchas/aeropuerto, hitos y troncos (0.95 m). **280 órganos** en hileras (4.4–8 m, copa 2.1–3.1 m, junto al espejo y en manchones de 2 filas de 3–6), **150 nopales** (1.6–3.1 m), **120 magueyes** (`agave`, 1.3–2.6 m), **90 candelabros** (3.2–5.8 m) y **40 matas bajas secas** (`árbol seco de ladera` bajo, 1.2–2.2 m de alto y 1.6–2.5 m de copa). Todo ello es **recreación** (`source: recreacion` en las zonas y en el manifiesto).
- **Zócalo y Alameda**: en un buffer de ~80 m domina el laurel de la India; se marca determinísticamente como máximo un 8 % con flor (jacaranda o tulipán), el resto sin flores. **El Llano** combina fresno, laurel, cedro y algunos tulipanes/jacarandas. El resto de la ciudad conserva la mezcla por lugar y tamaño; flores (jacaranda + tulipán + bugambilia) ≈ 13.3 % de los árboles.
- **Especie** es recreación por lugar, tamaño y forma; posiciones/alturas/copas de árboles `copa` y arbustos son medidas INEGI/Google.
- `public/data/arboles.json` (v2, 3,168 B crudos / 1,345 B gzip): `origin`, `zoneM: 1000`, `precisionM: 0.5`, `bytesPerTree: 6`, `bytesPerShrub: 5`, `shrubSpeciesBase: 14`, 17 especies, 6 fuentes (`node`,`row`,`wood`,`copa`,`recreacion`,`arbusto`), 180 zonas, conteos (`total`, `trees`, `shrubs`, `bySource`, `bySpecies`) y overrides `plaza`.
- `public/data/arboles/<cx>_<cy>.json`: `{"n": árboles, "t": base64, "sn": arbustos, "s": base64}`.
  - **6 bytes/árbol o planta** (48 bits, se usan 42): `dx` 11 bits (0.5 m), `dy` 11, altura 7 (0.5 m), copa 5 (0.5 m), especie 5, fuente 3 (`recreacion` = 4).
  - **5 bytes/arbusto** (40 bits, se usan 33): `dx` 11, `dy` 11, altura 4 (1.0 + 0.1 m), copa 5 (0.3 m), especie local 2 (14–16).
- Publicados: **170,940** registros = **86,204** árboles/plantas + **84,736** arbustos en **180 zonas**. Zonas: 1,258,597 B crudos / **875,379 B gzip**; zona mayor `35,302 B` gzip. Primera vista vegetación: 6 zonas (36,696 B gzip) + manifiesto (1,345 B) + `treeGeometry` (12,079 B gzip) = **50,120 B gzip** (< 60 KB). `verde.geojson` (`metadata.counts`) reporta ya el total real incluidos los 48 magueyes del atrio (`trees_total` 86,204, `trees_recreacion` 728, `shrubs_total` 84,736, `vegetation_total` 170,940).

| Fuente | Cantidad |
|---|---:|
| `copa` | 83,143 |
| `node` | 225 |
| `row` | 115 |
| `wood` | 1,993 |
| `recreacion` | 728 |
| `arbusto` | 84,736 |
| **Total** | **170,940** |

| Especie | Cant. | Especie | Cant. |
|---|---:|---|---:|
| laurel de la India | 26,960 | agave | 170 |
| huaje | 18,751 | órgano | 280 |
| árbol seco de ladera | 13,664 | nopal | 150 |
| fresno | 13,113 | candelabro | 90 |
| jacaranda | 4,225 | cactus columnar | 5 |
| arbusto tipo bugambilia | 4,040 | palma o coquito | 1,144 |
| tulipán africano | 3,232 | arbusto seco | 40,541 |
| cedro | 380 | huizache | 23,511 |
| | | cazahuate | 20,684 |

## Geometría procedural (`src/treeGeometry.ts`)

- **14 variantes de árbol/planta** normalizadas a altura 1 y copa 1, escaladas por altura y copa medidas: las 11 anteriores (laurel, jacaranda, tulipán, fresno, huaje, coquito, bugambilia, ladera, cedro, cactus columnar, agave) más **órgano** (8 columnas verticales), **nopal** (13 paletas carnosas) y **candelabro** (tronco y 6 brazos). Near 250–900 triángulos, copa > 200, tronco > 0; LOD lejano 60–90 triángulos por especie.
- **3 arbustos** (`buildShrubGeometry`, 14–16): arbusto seco, huizache y cazahuate; una nube deformada por especie de **20 triángulos** (tope ≤ 40), sin tronco ni sombra de contacto; colores olivo seco/amarillento.
- **Flores al ras**: se quitaron las esferas/lóbulos de flor y el capullo esfera del cactus. Tulipán: muchos racimos chicos rojo-naranja en la mitad alta (color de vértice coherente + 36 triángulos chicos al ras). Jacaranda: manchas anchas lila (color de vértice + 24 triángulos al ras). Bugambilia: manchas magenta (18 triángulos al ras). Cactus columnar: punta rosa de vértice al ras. La mayoría del follaje sigue verde (prueba de proporción de flor 2–45 %).
- `src/vegetation.ts`: carga diferida de `three` + `treeGeometry` + manifiesto + zonas; `treeGeometry` queda en chunk lazy. Radio de selección/zonas: **900 m** en la vista inicial (z ≥ 16.8, seis zonas), **2,100 m** a z ≥ 16.0 y **2,800 m** a z ≥ 15.5 para no dejar cerros pelones atrás. Hasta 4,000 árboles/plantas (250 cercanos con tronco + LOD lejano y sombra) y hasta **10,000 arbustos** propios, repartidos por **celda y distancia** (cada celda con arbustos recibe al menos uno; el resto se pondera por densidad y cercanía) en mallas propias sin sombra. `lastFrameStats` expone triángulos/visibles del último cuadro.
- `src/green.ts`: `green-garden-soil` (`garden_soil`, `#d2be99`, opacidad 0.96); bosque seco `green-woods-fill` `#87905c` con textura de manchas secas `wood.webp`; dos capas de copa (`green-canopy-soft` `#7f9e61` opacidad 0.34→0 y `green-canopy-fill` `#6f9553` 0.72→0, ambas `source-layer: copas`, `maxzoom: 16`).

## Pruebas

- `tests/vegetation.test.ts`: 9 árboles de `plaza.geojson` y overrides; 14 variantes de árbol/planta + 3 arbustos (near/LOD/normalización/gradiente/luminancia/normales/determinismo/flores al ras/sombra); decodificación 6+5 bytes y arbustos; manifiesto/zonas (170,940 registros, fuentes, especies, 4 m entre arbustos, 0.45×copa entre árboles grandes, primera vista = 6 zonas permitidas por `scripts/size-report.mjs`); matrices; visibilidad z ≥ 15.5; radios por zoom; rejilla 250 m / 4,000 árboles / 250 near / 10,000 arbustos.
- `tests/green.test.ts`: verde (239 polígonos incluido `garden_soil` y la ladera seca del Cerro Chapulín como `scrub`), zonas con conteos comparados directo contra `verde.geojson`, árboles y arbustos fuera de edificios/vialidades, 600–750 plantas recreadas (680) dentro del polígono del jardín con ~40 matas secas y flores ≤ 10 % en Zócalo/Alameda, madera OSM dentro de bosques, capas y texturas.
- `tests/placement.test.ts`: nada de árboles, arbustos ni plantas sobre asfalto en `vida/`.
- `tests/surfaces.test.ts`: teselas < 40 KB, capas `verde`, `suelos`, `copas` (kinds `canopy` y `canopy_soft`), props, zooms y cobertura.

Atribución: © OpenStreetMap contributors (ODbL 1.0), datos vía Overpass API; elevaciones INEGI y Google Open Buildings para las copas/arbustos medidos; plantas del Jardín Etnobotánico: recreación.
- Atrio de Santo Domingo: 48 magueyes (`agave`, índice 10, altura 1.3–2.6 m y copa 1.8–2.8 m como el Jardín Etnobotánico, `source: recreacion`) en las 3 jardineras aproximadas (`source: recreacion`) de `plaza.geojson`, ya contados en `verde.geojson` (total general 170,940; 728 `recreacion` = 680 del jardín + 48 del atrio).
