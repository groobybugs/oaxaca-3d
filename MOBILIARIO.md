# Mobiliario urbano 3D

Capa MapLibre `Furniture3DLayer` (`id: 'furniture-3d'`, `renderingMode: '3d'`) que dibuja mobiliario low poly en nodos reales de OpenStreetMap de Oaxaca.

## Datos reales

- Fuente: `pipeline/source/osm_lugares.json`, Overpass `out tags geom`, © OpenStreetMap contributors, ODbL. `timestamp_osm_base`: `2026-12-26T18:37:36Z` (se lee del archivo; el generador no detiene por una fecha fija).
- Salida: `public/data/mobiliario.json`, array compacto `[[type, lng, lat, heading], ...]` en el orden de los nodos de la fuente.
- Solo nodos. Este extracto también tiene ways (`historic=monument`, `historic=memorial`, `amenity=fountain`); no se convierten en centroides ni se agregan puntos. Esos ways monumentales se dibujan en `parque.json` (ver `PARQUES.md`).
- Conteos **de la fuente** (nodos OSM): `traffic_signals` 198, `bus_stop` 1110, `street_lamp` 0, `bench` 83, `fountain` 35, `memorial` 25, `monument` 7; total 1458. Oaxaca no trae nodos `street_lamp` en este extracto; no se inventan lámparas ni paradas.
- Dos nodos del mismo tipo a menos de 0.5 m se dibujarían encimados: se conserva el primero (orden de la fuente) y se reportan los ids en `pipeline/placement_report.json` → `furniture_duplicates` (6 nodos: paradas duplicadas). Salida final: **1452 filas**: `traffic_signals` 197, `bus_stop` 1105, `street_lamp` 0, `bench` 83, `fountain` 35, `memorial` 25, `monument` 7.

`pipeline/build_furniture.py` lee `public/data/city.pmtiles` (z16, capas `roads` y `buildings`) sin red.

## Rumbo y desplazamiento

- `heading` es el rumbo de la tangente de la vialidad z16 más cercana, grados desde el norte en sentido horario.
- Semáforos y paradas se mueven al borde de esa vialidad, como máximo 6 m en el marco local del generador. El ancho medio por clase (`primary` 5.0 m, `residential` 2.4 m, `footway` 0.9 m, etc.) es una suposición de carril, no un ancho medido. Si el nodo ya está sobre el eje, el lado por defecto es el derecho del sentido de la línea (tráfico por la derecha). Si el borde cae dentro de un edificio, se prueba el otro lado y un deslizamiento a lo largo de la vía, siempre con el tope de 6 m.
- Ningún punto de salida queda dentro de una huella `buildings` de `city.pmtiles` (margen 0.6 m al colocar, verificado a 0.05 m). Si el nodo OSM ya cae dentro de una huella o su punto final cae sobre el asfalto, se aparta al claro más cercano (`Clearance.nearest_free`, hasta 14 m). Ese escape puede pasar de 6 m: el tope de 6 m es el del borde de la vía, no el de salir de un edificio o del asfalto. En esta corrida: 1308 nodos desplazados al borde de su calle, 7 pasan de 6 m (máximo 12.0 m), 17 escapes por huella y 1325 filas quedaron a más de 0.05 m de su nodo OSM original (incluye el desplazamiento normal de borde); ninguna se omitió.
- Se descartaron 6 nodos duplicados (<0.5 m del mismo tipo) para no encimar dos objetos.

## Geometría representativa

`src/furnitureGeometry.ts` no usa alturas ni anchos medidos: los nodos no traen dimensiones fiables. Las medidas siguientes son de representación, no un levantamiento.

| Tipo | Malla | Medida representativa |
| --- | --- | --- |
| `traffic_signals` | poste, brazo, lentes rojo / ámbar / verde | poste 4.2 m |
| `bus_stop` | techo, banca, letrero | ancho 3.1 m, techo a 2.32 m |
| `street_lamp` | poste y luminaria | poste 5.7 m |
| `bench` | asiento, respaldo, patas | largo 1.8 m, asiento a 0.45 m |
| `fountain` | taza y disco de agua azul | radio 1.15 m |
| `memorial`, `monument` | la misma peana de piedra | peana hasta 2.06 m |

Cada malla queda bajo 260 triángulos, en metros, con la base en `y=0` y color por vértice. `monument` comparte la peana de `memorial` porque el encargo pide una peana, no dos monumentos medidos.

## Render (`src/furniture.ts`)

- Una `InstancedMesh` por tipo. Three se carga con `import('three')` dentro de `ensureLoaded`; el módulo no importa `three` como valor.
- Visible con la capa lista, modo 3D y `zoom >= 16.5`.
- Solo piezas a 900 m o menos del centro de la cámara. La selección se rellena cuando ese centro se mueve más de 100 m, o al activar la capa. `render` no asigna matrices ni vectores nuevos: reutiliza los buffers creados al cargar.
- Elevación: `map.queryTerrainElevation`, origen Mercator local y la misma composición de matriz que `src/vegetation.ts` (`rotX` de 90°, escala con Y negada, `mainMatrix` de MapLibre). El offset se refresca en `idle` / `terrain` si cambia más de 0.05 m.
- URL relativa `data/mobiliario.json`, sin `force-cache`.

## Instalación

`installFurniture(map)` es idempotente (una promesa por mapa), inserta la capa antes de las etiquetas y vuelve a ordenarla en `styledata`. `ensureFurnitureLayerOrder` y `furnitureLayerFrom` quedan exportados para conectar `setMode3D`. También se puede construir `new Furniture3DLayer(map, MercatorCoordinate)` y llamar `setMode3D` como en la vegetación.

## Pruebas

`tests/furniture.test.ts` compara conteos y orden contra `osm_lugares.json`, exige que ningún punto caiga dentro de `buildings` en `city.pmtiles`, y revisa el presupuesto de triángulos y la base en `y=0`. `tests/placement.test.ts` revisa el asfalto contra `vida/`.

## Nada encima de nada

`pipeline/clearance.py` lee edificios y asfalto de `city.pmtiles` tal como se dibujan. Semáforos y paradas se ponen en la orilla de su calle y, si ahí pasa otra, en el hueco libre más cercano (14 m como máximo; si no hay, se omiten: 0 en esta corrida). `pipeline/check_placement.py` revisa edificios, asfalto y solapes <0.5 m entre objetos: **0** en esta corrida.