# SUELOS.md · Estacionamientos, plazas, agua y juegos en Oaxaca

Superficies de suelo urbano construidas **offline** a partir de OpenStreetMap de Oaxaca, con líneas de cajón y carriles representativos documentados abajo.

## Archivos

- `pipeline/build_ground.py`: pipeline offline y generador Pillow de las texturas.
- `pipeline/data/suelos.geojson`: FeatureCollection final (368 features, 116,132 B gzip; límite < 150 KB).
- `src/ground.ts`: exporta `installGround(map)`, `ensureGroundLayerOrder(map)`, `groundLayerDefinitions()` y constantes `GROUND_*`.
- `pipeline/textures/ground_asphalt.png`, `ground_paving.png`, `ground_rubber.png`: texturas originales sin costuras (seamless) de **256×256 px RGB** hechas con **Pillow** (`ground_asphalt`: grano asfáltico con ruido periódico FFT; `ground_paving`: losas cálidas de piedra 16×8 texels escalonadas con rejilla periódica; `ground_rubber`: caucho terracota suave con motas/puntos de colores dibujados con envoltura de bordes ±256 px).
- `tests/ground.test.ts`: pruebas de geometría válida, conteos por kind contra OSM, stalls dentro de lotes y fuera de edificios de `city.pmtiles`, orden de capas en el estilo real e `installGround` idempotente.

## Fuente y licencia (datos reales, sin red)

- Entrada: `pipeline/source/osm_lugares.json` (Overpass `out tags geom`, **OpenStreetMap contributors**, licencia **ODbL-1.0**).
- Base OSM (`osm3s.timestamp_osm_base`): `2026-12-26T18:37:36Z`, leída del archivo (no hay fecha fija en el código).
- Atribución incluida en `suelos.geojson` (`attribution`, `license: "ODbL-1.0"`) y en el source de MapLibre (`GROUND_SOURCE_ATTRIBUTION`).
- Edificios para exclusión de stalls: capa `buildings` z16 de `public/data/city.pmtiles` (misma decodificación local métrica que `pipeline/build_green.py`, índice `STRtree`).

## Qué es dato real y qué reglas de selección se usan

Coordenadas geográficas reales de OSM; ningún nombre, lugar ni posición inventada. Cada polígono conserva `osm_id` (id del way OSM) y `kind` en `properties`:

| `kind` | Regla OSM (ways cerrados con geometría) | Cantidad |
| --- | --- | ---: |
| `parking` | `amenity=parking` (se excluye `parking=underground`) | 142 |
| `square` | `place=square` | 12 |
| `playground` | `leisure=playground` | 19 |
| `water` | `natural=water` | 51 |
| `pool` | `leisure=swimming_pool` o `amenity=swimming_pool` | 17 |
| `track` | `leisure=track` con deporte de atletismo (`sport` vacío, `running` o `athletics`; excluye `cycling` y `horse_racing`) | 2 |

Prioridad de clasificación por way: `pool` → `water` → `parking` → `square` → `playground` → `track` (un way = un `kind`, sin duplicados de `osm_id`).

Límites de los datos de entrada, documentados sin invención:

- Las **relaciones multipolígono** del extracto `out tags geom` no traen `members` ni geometría de miembros (solo `bounds` y `tags`): se omiten 3 relaciones con tags objetivo y se registran en `metadata.dropped.relation_without_member_geometry`.
- Los **nodes** (`amenity=parking`, `place=square`, `leisure=playground` sin geometría de polígono) no son superficies y se omiten (`node_not_polygon`: 46).
- Las ways abiertas no se convierten en polígonos rellenos; el recuento por tipo de `dropped` queda en el GeoJSON.

### Geometría

- Proyección local métrica equirrectangular (`KX = 111320·cos(17.0475°)`, `KY = 110540`) alrededor del origen de `ciudad.json` `(-96.7275, 17.0475)`.
- Reparación puntual con `make_valid` y conservación del polígono mayor si un `MultiPolygon` surge de autointersección previa.
- **Simplificación `0.4 m`** (`simplify(0.4, preserve_topology=True)`) y **redondeo a 6 decimales** lon/lat. Cada anillo queda cerrado con ≥4 posiciones; validez verificada también tras redondear (`shapely.is_valid`, sin auto-intersecciones en `tests/ground.test.ts`).
- Tamaño comprimido verificado en build y test con gzip -9: **116,132 B** (< 150,000 B y < 150 KiB). El archivo es determinista con las mismas entradas.

## Elementos representativos (NO medidos en campo)

### Líneas de cajón de estacionamiento (`kind=stall`, `LineString`)

- **Son representativas, no levantamientos de pintura existente**: OSM no mapea la mayoría de las rayas individuales. `metadata.representative.stall` también lo declara dentro del GeoJSON.
- Módulo **2.5 m × 5 m**: cada segmento mide **5.0 m** antes de redondear y las rayas paralelas se espacian **2.5 m** (ancho de cajón). Tras el redondeo a 6 decimales (paso ~0.11 m en longitud), la longitud medida en lon/lat queda en ~4.86–5.13 m.
- **Orientación**: cada segmento es **paralelo a la arista más larga** del rectángulo envolvente orientado de área mínima del polígono del estacionamiento (lado mayor del OBB del casco convexo).
- **Filas**: paso de fila de **11.0 m** = 5.0 m de fondo de cajón + **6.0 m de pasillo de circulación representativo** (ancho de pasillo no medido; valor convencional documentado).
- **Dónde se generan**: solo en polígonos `parking` con área **> 300 m²** que no tengan `parking=multi-storey` ni tag `building` (estructuras cubiertas).
- **Estrictamente dentro del polígono**: `poly.contains(line)` sobre las coordenadas finales redondeadas y distancia a cualquier borde/hoyo **≥ 0.25 m** (la prueba TS verifica interior estricto sin tocar ningún segmento de los anillos).
- **Nunca sobre edificios**: descartadas si `line.distance(edificio) < 0.35 m` para cualquier huella `buildings` de `city.pmtiles` z16. La prueba TS verifica cero intersección con aristas de huellas y punto medio fuera de ellas.
- **Límites**: **máximo 12,000 segmentos** y presupuesto gzip < 150 KB. Se seleccionan en **round-robin por lote** (orden `osm_id` ascendente) para repartir cobertura por toda la ciudad y no llenar solo los lotes más grandes; se recorta la cola determinísticamente si se supera 145 KB gzip. Resultado de esta corrida: **9,594 segmentos `stall`** agrupados en 115 `MultiLineString` (un objeto por lote).

### Pistas de atletismo (`kind=track` y `kind=track_lane`)

- Para `leisure=track` sin `area=yes` (lazo central), banda de ancho representativo **8.4 m** (semiancho 4.2 m) conservando el campo interior.
- Líneas `track_lane` con separaciones representativas (-2.8, -1.4, 0, 1.4, 2.8 m), recortadas al interior del polígono: **10 líneas** en esta corrida.
- En Oaxaca hay 2 lazos cerrados de atletismo (el resto de `leisure=track` del extracto son ways abiertos o de otros deportes y no se rellenan).

## Colocación y pruebas

- `pipeline/check_placement.py` revisa edificios, asfalto y solapes (<0.5 m) de `mobiliario.json`, `canchas.json`, `parque.json`, `arboles.json` y `partidos.json`; en esta corrida da **0** en todos los conjuntos.
- `tests/ground.test.ts` comprueba geometría, conteos exactos contra `osm_lugares.json`, líneas de cajón dentro de lotes >300 m² y fuera de edificios, `track_lane`, texturas 256×256, definiciones de capa y orden.
