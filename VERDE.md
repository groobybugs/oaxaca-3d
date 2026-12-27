# Verde urbano y arbolado de Oaxaca

Segunda vuelta: capa de copas suavizada en dos niveles, arbustos medidos de ladera,
Jardín Etnobotánico con suelo de tierra clara y plantas recreadas, flores al ras y
separación mínima de troncos grandes.

## Archivos generados

- `pipeline/data/verde.geojson` — **238** polígonos OSM: `grass` 25, `garden` 16, `garden_soil` 1, `woods` 27, `scrub` 13, `pitch` 144, `cemetery` 12 (32,044 B con `zlib.gzipSync` nivel 9 de Node, el compresor de `scripts/size-report.mjs`).
- `public/data/arboles.json` — manifiesto v2 (3,168 B crudos / 1,345 B gzip nivel 9 de Node): 180 zonas, 17 especies, 6 fuentes, conteos de árboles/arbustos.
- `public/data/arboles/<cx>_<cy>.json` — 180 zonas de 1,000 m con **6 bytes/árbol-planta** y **5 bytes/arbusto** en base64 (`t`/`s`); 1,258,597 B crudos / 875,379 B gzip; zona mayor 35,302 B gzip.
- `pipeline/textures/grass.png` (74,540 B), `wood.png` (68,235 B), `scrub.png` (61,592 B) — 256×256 px sin costuras con Pillow + ruido periódico; `public/textures/{grass,wood,scrub}.webp` (6,526 / 7,746 / 4,936 B). `pitch.png/pitch.webp` no se tocan.
- `pipeline/build_copas.py`, `pipeline/build_green.py`, `pipeline/build_surfaces.py`, `src/green.ts`, `src/treeGeometry.ts`, `src/vegetation.ts`.
- `tests/green.test.ts` — validez, conteos, exclusiones, jardín, Zócalo/Alameda, capa de copas y orden de capas.

## Polígonos de áreas verdes OSM

| `kind` | Fuente OSM | Cant. |
|---|---|---:|
| `grass` | `landuse=grass`, `grassland`, `recreation_ground`, `golf_course`, `leisure=park` | 25 |
| `garden` | `leisure=garden` | 16 |
| `garden_soil` | polígono del Jardín Etnobotánico (way 42373046), suelo de tierra clara | 1 |
| `woods` | `natural=wood`, `landuse=forest` | 27 |
| `scrub` | `natural=scrub` (12 en `osm_verde.json`) y parques `leisure=park` de >5 ha con pendiente media >8° (1: way 1356798417, de `osm_parks_reloj.json` de `WORKDIR`) | 13 |
| `pitch` | `leisure=pitch` (`sport` cuando existe; 144 tras excluir la cancha partida por calle `556161854`) | 144 |
| `cemetery` | `landuse=cemetery` | 12 |
| **Total** | | **238** |

Los polígonos se simplifican a 0.5 m y se redondean a 6 decimales; se omiten los que
duplican el layer `parks` de `city.pmtiles` (cobertura ≥ 85 %), salvo los parques en ladera
seca que van como `scrub` por encima de `parks-fill`. Alrededor hay buffers
conceptuales de verde en `src/green.ts`.

**Ladera seca en parques (regla general, no por nombre)**: un parque OSM `leisure=park` de
más de **5 ha** con **pendiente media mayor de 8°** (medida sobre `public/data/dem` z13
Terrarium en los centros de píxel dentro del polígono) se emite en `verde.geojson` como
`kind: "scrub"`: `src/green.ts` ya lo pinta como `scrub` (`#b5b98b` + `scrub.webp`) y
`build_copas.py` lo incluye en la zona de arbustos medidos con el mismo criterio (máximos de
1.0–2.5 m, separación ≥ 4 m). En la última corrida solo cambió el way **1356798417** (Cerro
Chapulín: 188.35 ha en metros locales del pipeline / 187.42 ha UTM, pendiente media **20.47°**,
6,952 arbustos medidos dentro); los otros nueve parques de >5 ha tienen pendiente media entre
**0.55° y 6.89°** (por eso no superan el umbral de 8°) y no pasan a `scrub`, igual que los parques de ≤5 ha.

## Arbolado 3D: medido, OSM, arbustos y jardín

`public/data/arboles.json` contiene **170,940** registros en **180 zonas** de 1,000 m:
**86,204** árboles/plantas + **84,736** arbustos. Formato y bitácora completos en
`VEGETACION.md`.

| Fuente | Cantidad |
|---|---:|
| `copa` (INEGI/Google) | 83,143 |
| `node` | 225 |
| `row` | 115 |
| `wood` | 1,993 |
| `recreacion` (680 plantas del Jardín Etnobotánico + 48 magueyes del atrio) | 728 |
| `arbusto` (matorral medido en woods/scrub y ladera seca) | 84,736 |
| **Total** | **170,940** |

Especies: laurel de la India 26,960; huaje 18,751; árbol seco de ladera 13,664;
fresno 13,113; jacaranda 4,225; arbusto tipo bugambilia 4,040; tulipán africano
3,232; cedro 380; agave 170; órgano 280; nopal 150; candelabro 90; cactus columnar 5;
palma o coquito 1,144; arbusto seco 40,541; huizache 23,511; cazahuate 20,684.
Flores (jacaranda + tulipán + bugambilia) = 11,497 árboles (13.3 % de los 86,204 árboles); en
Zócalo/Alameda ≤ 10 % (laurel dominante, flores al ras, sin esferas).

Los puntos `row` y `wood` son representantes gráficos; `source` los distingue de
`node` y de las copas medidas `copa`. Posiciones y copas de `copa` y arbustos son
mediciones INEGI/Google; la **especie**, el color de flor, las flores simultáneas y
las **680 plantas del jardín** (`source: recreacion`) son recreación. Del jardín:
**280** órganos en hileras (manchones de 6–12 en dos filas, junto al espejo y repartidos
por el jardín), **150** nopales, **120** magueyes (`agave`), **90** candelabros y **40**
matas bajas secas (`árbol seco de ladera` de 1.2–2.2 m de alto), agrupados en manchones
de 6 a 12 con separación corta (mediana al vecino más cercano ≈1.41 m) y veredas libres
entre hileras, dentro del polígono OSM
42373046 (suelo `garden_soil`). El jardín es real (exconvento de Santo Domingo;
Wikipedia «Jardín Etnobotánico de Oaxaca»); su contenido botánico individual es
recreación. Los 48 magueyes de las jardineras del atrio (`plaza.geojson`) también son
`recreacion` y ya están incluidos en `trees_total`, `trees_recreacion` y `vegetation_total`
de `metadata.counts` en `verde.geojson`.

**Colocación**: ningún árbol, arbusto o planta sobre edificio, asfalto, cancha/pista,
agua o aeropuerto; separación ≥ 4 m entre arbustos (`SHRUB_MIN_SEPARATION_M = 4.0` en
`build_copas.py`); entre árboles grandes de copa ≥ 4 m, si están a menos de 0.45 × el
mayor diámetro de copa se conserva el más alto **sin mover posiciones** (12,881
descartados según `metadata.counts.trees_large_separation_dropped` de `verde.geojson`);
sin encimarse (< 0.5 m) con mobiliario, parque o canchas.
`pipeline/check_placement.py` comprueba edificios, asfalto, solapes (< 0.5 m) y que no
haya árboles/arbustos sobre canchas, pistas o agua (exit 0); la comprobación de huellas
de hitos solo corre si recibe `--huellas` o `HUELLAS_HITOS` (si no, la marca como omitida).

**Peso**: primera vista de vegetación = 6 zonas (36,696 B) + manifiesto (1,345 B) +
chunk `treeGeometry` (12,079 B) = **50,120 B** con `zlib.gzipSync` nivel 9 de Node
(< 60 KB). `scripts/size-report.mjs` cuenta en primera vista solo las seis zonas
iniciales en `data/arboles/` (además del manifiesto y el resto de activos iniciales), y
`tests/vegetation.test.ts` falla si el visor pide más zonas.

## Texturas y capas (`src/green.ts`)

- **Bosque** (`green-woods-fill`): verde seco `#87905c`; patrón `wood.webp` desde z15 con manchas secas/olivas dentro de `#7F8A55`–`#9A9A66` (más claros y oscuros), no verde alfombra.
- **Jardín** (`green-garden-soil`): `kind: garden_soil`, tierra clara `#d2be99`, opacidad 0.96, sobre el relleno/patrón del jardín.
- **Canchas** (`kind: pitch`, capas de `src/green.ts`): `soccer`/`futsal` verde `#82aa70` (`green-pitch-soccer-fill`) con patrón `pitch.webp` desde z15 (`minzoom` 15 en `green-pitch-soccer-pattern`); terracota `#c58a65` (`green-pitch-court-warm`) para `pitch` sin `sport` o con `sport` en `basketball`, `baseball` o `chess`; azul `#8ea9bb` (`green-pitch-court-blue`) para cualquier otro `sport` presente.
- **Copas medidas** (`source-layer: copas`, `maxzoom: 16`): `green-canopy-soft` (`kind canopy_soft`, `#7f9e61`, opacidad 0.34→0) y `green-canopy-fill` (`kind canopy`, `#6f9553`, opacidad 0.72→0) se funden con los árboles 3D de z15.5. Ambas provienen de densidad gaussiana + contornos Chaikin (sin rectángulos).
- Orden de capas en `GREEN_LAYER_IDS`: pasto, jardín, suelo del jardín, matorral, cementerio, bosque, canchas, copas (soft, fill), orillas `green-edge`/`green-pitch-edge`. Idempotente, un solo source `superficies`, sin GeoJSON en el navegador.
- Atribución: © OpenStreetMap contributors (ODbL 1.0); copas y arbustos medidos con INEGI y Google Open Buildings; plantas del Jardín Etnobotánico: recreación.

## Verificación

Con `VENV` apuntando al entorno Python del pipeline (como en `pipeline/run_all.sh`) y un `WORKDIR` con los insumos de los pasos previos:

```sh
"$VENV/bin/python" pipeline/build_copas.py --workdir "$WORKDIR"
"$VENV/bin/python" pipeline/build_green.py --workdir "$WORKDIR"
"$VENV/bin/python" pipeline/build_surfaces.py --workdir "$WORKDIR"
pnpm exec tsc --noEmit
pnpm test
pnpm build
```

`tests/green.test.ts` (14 pruebas, pasando en `pnpm test`) revisa: validez y conteos de los 238 polígonos de `verde.geojson` (tamaño menor de 200 KB gzip; 32,044 B medidos con `gzipSync` nivel 9; conteos de árboles/arbustos comparados con las zonas), Jardín (plantas recreadas dentro del polígono y suelo `garden_soil`), arbustos con especies de ladera y separación ≥ 4 m, Zócalo/Alameda con laurel dominante y ≤ 10 % con flor, árboles/arbustos fuera de edificios y vialidades de `city.pmtiles`, puntos `wood` dentro de bosques OSM, capas y texturas.
