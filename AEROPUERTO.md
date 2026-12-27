# Aeropuerto en el suelo (`airportGround`)

Pista, plataformas, rodajes, helipuertos y señalética pintada del **Aeropuerto Internacional de Oaxaca (OAX / MMOX)**, en Santa Cruz Xoxocotlán, sobre datos reales de OpenStreetMap (OSM, © OpenStreetMap contributors, ODbL 1.0).

- **Fuente única (offline):** `pipeline/source/osm_aeropuerto.json` (Overpass `out tags geom`).
- **Salida GeoJSON:** `public/data/aeropuerto.geojson` (solo `Polygon`, `properties` con únicamente `"kind"`, 6 decimales, **~15.5 KB gzip** < 25 KB).
- **Capa TS:** `src/airportGround.ts` (`installAirport(map)`), 5 capas `fill` planas, sin texturas, sin `symbol`, sin `line`; ya se monta desde `src/extras.ts`.
- **Pruebas:** `tests/airportGround.test.ts` (11 pruebas, todas activas).
- **Construcción offline:** `python3 -B pipeline/build_airport.py` (también con el `python` del venv del proyecto).

## Qué sale del OSM real

| kind | Origen real en `osm_aeropuerto.json` | Features |
| --- | --- | --- |
| `field` | Way aeródromo `120745055` (Aeropuerto Internacional Xoxocotlán) | 1 |
| `runway` | Way pista `26560969` (`ref=01/19`): rectángulo recto de **45 m** de ancho sobre el eje umbral 01 (SO) → umbral 19 (NE) | 1 |
| `apron` | Ways `29095475` (comercial, junto a terminal) y `662265208` (aviación general, al sur) | 2 |
| `taxiway` | Los **26** ways `aeroway=taxiway` (rodajes A, A1, B, C, D y conectores) con buffer a **18 m** de ancho total (representativo) y unión shapely | 3 polígonos |
| `pad` | Helipuertos reales de OSM: way `662292682`, way `662292683` y nodo `4336406392` convertido en círculo de **14 m** de diámetro (radio representativo) | 3 |
| `mark` | Señalética blanca de pista (abajo), estrictamente dentro del rectángulo de pista | 80 |
| `taxiline` | Líneas amarillas: ejes de los 26 rodajes + 9 posiciones `parking_position` con `ref` 1 a 9 (0.4 m de ancho) + barras de **8 puntos de espera** OSM (`holding_position`, 96 polígonos) | 131 |
| `padmark` | Anillo blanco con hueco y letra `H` por cada uno de los 3 pads | 6 |

### Pista 01/19 y el `width=20` de OSM

- El way `26560969` trae `ref=01/19` y `width=20`. **No se usa `width=20`**: no cuadra con un aeropuerto que opera A320. Se usa el ancho publicado por OurAirports: **2,450 × 45 m** (asfalto). El polígono es un rectángulo recto de 45 m centrado en el eje entre umbrales OSM (extremos SO y NE); la línea central OSM tiene 14 vértices y se separa < 1 m de ese eje, así que todos sus vértices quedan dentro del rectángulo. Medida local del eje OSM: **2,445.27 m** (2,458.5 m geodésicos haversine; el polígono mide 2,445.29 m por OBB, dentro del 2 % de ambas referencias).
- Rumbo verdadero umbral 01 hacia 19: **15.7°** (el way OSM viene dibujado NE → SO; el umbral **01** es el extremo SO y el **19** el NE).
- El relieve del DEM local en el eje sube solo de **1513 m** (SO) a **1520 m** (NE), ~7 m en 2.45 km: prácticamente plano. Las capas `fill` se apoyan en el terreno del visor y las aeronaves usan la cota de terreno consultada (ver `VUELOS.md`).

### Rodajes, posiciones y puntos de espera

- **Ancho de rodaje:** OSM no trae ancho de rodaje; se usa **18 m** como dimensión representativa (semiancho 9 m), declarado como recreación y no como medición.
- **Nueve posiciones:** los 9 ways `parking_position` con `ref` `1` a `9` (excluidos los `4A` duplicados) se pintan como ejes amarillos de 0.4 m. Las líneas amarillas se recortan contra la pista para no cruzar numerales ni barras de umbral.
- **Ocho puntos de espera:** los 8 nodos OSM `aeroway=holding_position` se pintan en amarillo (`taxiline`) como el patrón de espera de pista: 2 líneas sólidas y 2 discontinuas (trazo/hueco 1.8 m), 0.15 m de ancho, longitud 16 m a través del rodaje de 18 m. Los 8 nodos quedan fuera de la pista y dentro de la plataforma/rodaje pintado.
- **Helipuertos:** solo existen **3** `aeroway=helipad` en el cuadro de Oaxaca (1 nodo SO + 2 polígonos NE). No hay azotea de Vía Dorada en Oaxaca; el código filtra cualquier `location=roof` o `height` por si apareciera. Los dos ways traen su geometría real; el nodo se convierte en círculo de 14 m (dimensión representativa para un punto sin diámetro OSM).
- **Terminal:** el way `869047127` (`aeroway=terminal`) ya forma parte de los edificios 3D de `city.pmtiles` (huella OSM/INEGI, ~10.5 m de altura), por eso no se duplica como `kind` nuevo en `aeropuerto.geojson`. En el visor se ve como el edificio blanco junto a la plataforma.

## Señalética `mark` (45 m de ancho)

**Dimensiones fijas del brief / estándar:**
- Línea central discontinua: trazos de **30 m**, hueco **20 m**, ancho **0.9 m**, centrada en el eje y simétrica respecto al punto medio de la pista (45 trazos, paso 50 m).
- Dos líneas de borde continuas de 0.9 m centradas a `|t| = 20.6 m` (borde exterior a 21.05 m, a 1.45 m del borde de pista de 22.5 m de semiancho).
- Barras de umbral: **12 por cabecera (6 por lado del eje)** para pista de 45 m, de 1.8 m de ancho por 30 m de largo, desde 6 m hasta 36 m del extremo; ocupan `|t|` hasta 18.6 m.
- Numerales **`01`** (umbral SO) y **`19`** (umbral NE) en bloque sobre retícula 3×5 de celdas de 1.7 m (glifo 5.1 × 8.5 m, hueco 3.6 m, par 13.8 m), centro a 52.25 m de cada umbral (`s` en `[48.0, 56.5]` m). El test muestrea un mapa de bits independiente y verifica caracteres, orden izquierda→derecha y que la parte superior apunta hacia el interior de la pista según el rumbo de cada cabecera.
- Bloques de **aiming point**: pares de rectángulos de 40 × 4.5 m a 300 m de cada umbral, con borde interior a 9.0 m del eje (`|t|` en `[9.0, 13.5]` m), sin tocar la línea central.

Todos los `mark` se recortan contra la pista interior (`buffer(-0.15)`) y además se comprueba vértice a vértice que quedan estrictamente dentro del polígono de pista. Los puntos de espera van en `taxiline` (amarillo), no en `mark`.

## Capas y orden

Cinco capas `fill` planas (colores decorativos, no mediciones de material):

| Capa | Kinds | `minzoom` | `fill-color` |
| --- | --- | --- | --- |
| `airport-field-fill` | `field` | 11 | `#8c987e` |
| `airport-apron-taxiway-fill` | `apron`, `taxiway`, `pad` | 11 | `#7f8287` |
| `airport-runway-fill` | `runway` | 11 | `#5f6267` |
| `airport-taxiline-fill` | `taxiline` | 14 | `#e8c326` |
| `airport-mark-fill` | `mark`, `padmark` | 14 | `#f5f5f2` |

`ensureAirportLayerOrder(map)` mantiene las 5 capas contiguas y en orden canónico, inmediatamente encima de las capas de `src/ground.ts`, debajo de calles/edificios, de forma idempotente.

## Verificación

- `build_airport.py`: `aeropuerto.geojson` **95,986 B crudos / 15,481 B gzip** (< 25,600 B), 80 marcas dentro de pista, 8 puntos de espera, 3 pads, 2 plataformas y 26 rodajes.
- `pnpm test`: `tests/airportGround.test.ts` **11/11** (incluye pista 45 m, numerales 01/19, marcas dentro de pista, puntos de espera, nueve posiciones y helipuertos OSM).
- `pnpm build`: exit 0; `scripts/size-report.mjs`: JS inicial **326.7 KiB** < 330 KiB (el único fallo del reporte es "no GLB assets found", de otra tarea).
- Fotos en el visor: pista completa, cabeceras 01 y 19 legibles, plataforma con aviones estacionados y aeronave rodando/despegando.
