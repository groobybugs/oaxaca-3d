# Juegos, fuentes y monumentos 3D

Capa MapLibre `ParkProps3DLayer` (`id: 'park-props-3d'`, `renderingMode: '3d'`) que coloca objetos low poly en parques y plazas reales de OpenStreetMap de Oaxaca.

## Datos reales

- Fuente: `pipeline/source/osm_lugares.json`, Overpass `out tags geom`, © OpenStreetMap contributors, ODbL. `timestamp_osm_base`: `2026-12-26T18:37:36Z` (se lee del archivo, no está fijo en código).
- Salida: `public/data/parque.json`, array compacto `[[type, lng, lat, heading], ...]`. **165 filas**.
- Sin red. `pipeline/build_park_props.py` solo lee ese JSON y `city.pmtiles` vía `clearance.py`.

Etiquetas usadas y filtros de esta corrida:

| Etiqueta | Elementos OSM en Oaxaca | Tipo de salida | Filas |
| --- | --- | --- | ---: |
| `leisure=playground` | 34 (19 ways cerrados + 15 nodos) | `slide`, `swing`, `climber`, `seesaw` | 136 |
| `amenity=fountain` | 44 (35 nodos + 9 ways) | `fountain` | 9 ways |
| `historic=memorial` o `monument` | 39 (32 nodos + 7 ways) | `bust` | 6 ways |
| `historic=wayside_cross` | 2 | `cross` | 2 |
| `leisure=fitness_station` | 12 | `gym` | 12 |
| `man_made=obelisk` | 0 en el extracto | `obelisk` | 0 |
| **Total** | | | **165** |

- **Sin duplicados entre capas**: los nodos `amenity=fountain` (35) y los nodos `historic=memorial|monument`
  (32) ya los dibuja `mobiliario.json` (`Furniture3DLayer`); `parque.json` omite **67 nodos** para no encimar dos
  objetos en el mismo punto. Los ways de fuente y monumento (9 y 7) sí se quedan aquí, con el centroide de su
  polígono.
- **Duplicado dentro de `parque.json`**: dos ways de memorial casi en el mismo punto (`907563212`,
  `Monumento a Benito Pablo Juárez García`, a 0.395 m del way `313778925`); se conserva el primero y se reporta
  en `placement_report.json` → `park_duplicates: [907563212]`. Queda 1 `bust` menos (6 filas en vez de 7).
- **Sin edificio ni asfalto**: cada punto y cada pieza de juego se coloca fuera de huellas `buildings` y de
  vialidades de `city.pmtiles` (margen 0.2 m en el generador, revisado a 0.0 m en `check_placement.py`).
  4 elementos puntuales se movieron al claro más cercano (≤14 m): `park_moved` = 7 ids (incluye 3 nodos de juegos).
  Ninguno se omitió (`park_omitted: []`).
- **Nodos de juegos**: el nodo 6222133307 estaba dentro de una huella y su cuadro de 1.2 m se movió 8.0 m al
  claro más cercano; el nodo 7184984847 se movió 3.0 m y el nodo 12434802331 6.0 m. Es una reubicación
  representativa para que nada quede dentro de un edificio o sobre asfalto; se documenta aquí y en
  `placement_report.json` → `park_moved`. Los demás nodos quedan en su coordenada OSM.

Un elemento, una categoría. El way con dos etiquetas `historic` y `man_made` cuenta solo como obelisco; en
Oaxaca no hay obelisco en este extracto, por eso el tipo se conserva en la malla/pruebas pero tiene 0 filas.

`heading` es grados desde el norte, en sentido horario. Si el elemento trae `direction` numérico, se usa ese
valor; si no, el punto queda en 0. No se inventa un frente medido.

## Juegos: representativos

OSM no trae inventario de juegos. Cada playground recibe cuatro piezas genéricas: resbaladilla, columpio,
trepador y subibaja. No son el equipo real del parque.

Huellas usadas solo para sentarlas, en metros, largo a lo largo del eje y ancho cruzado:

| Pieza | Huella |
| --- | --- |
| `slide` | 3.2 x 0.8 |
| `swing` | 1.9 x 2.5 |
| `climber` | 1.7 x 1.7 |
| `seesaw` | 2.8 x 0.6 |

El eje es el lado largo del polígono, no un rumbo levantado. Las cuatro anclas quedan dentro del polígono,
fuera de edificio/asfalto y sus huellas no se solapan cuando el polígono alcanza. El generador prueba línea,
rejilla y puntos voraces a escala 1.0, 0.85, 0.7, 0.55 y 0.4; los 19 ways de Oaxaca cupieron en esta corrida
(la nota de cada uno con su método y escala sale en la salida de `build_park_props.py`).

Los 15 nodos de playground no tienen polígono. Cada uno recibe un cuadro representativo de 1.2 m al este/norte
del nodo; si el cuadro cae en edificio o asfalto se busca el centro libre más cercano hasta 14 m (3 nodos
movidos, ver arriba). Es representativo, no una posición medida.

## Otras mallas: representativas, salvo la altura del obelisco

`src/parkPropsGeometry.ts` funde cada tipo en una sola geometría con color por vértice, base en `y=0`, menos de
400 triángulos.

| Tipo | Qué se dibuja | Medida |
| --- | --- | --- |
| `slide` | escalera, plataforma, rampa roja | 3.2 m, representativa |
| `swing` | marco y dos asientos | 2.5 m de ancho, representativa |
| `climber` | cuatro postes y barrotes | 1.7 m, representativa |
| `seesaw` | tabla y fulcro | 2.8 m, representativa |
| `fountain` | tres tazas y discos de agua | radio 1.2 m, representativa. Los ways de fuente no escalan la malla |
| `bust` | peana y cabeza genérica | 1.78 m, representativa. No es el retrato de la persona nombrada; placas, estelas y estatuas comparten esta malla |
| `obelisk` | fuste y pirámide | alto 12.5 m, tag `height` de OSM cuando existe; ancho representativo. En Oaxaca no hay filas de este tipo |
| `cross` | cruz de camino | 2.2 m, representativa. Sin tag de altura |
| `gym` | aparato de barras, asiento y banca | representativo. Los `fitness_station` son áreas/nodos sin inventario: un aparato en el centroide/punto marca el sitio |

## Capa y pruebas

`ParkProps3DLayer` es una capa custom de MapLibre, idempotente, que pide `data/parque.json` con URL relativa
sin `force-cache`, dibuja desde zoom 16.5 a menos de 900 m del centro de la cámara, no llama `triggerRepaint`
tras cargar y quedar en `idle`, y usa un solo material `MeshLambertMaterial`. `tests/parkProps.test.ts`
compara conteos y posiciones contra `osm_lugares.json` (con los filtros de nodos duplicados y reubicaciones
declaradas), comprueba que cada juego queda dentro de su polígono y sin pisarse, y revisa que no pide cuadros
en reposo. `pipeline/check_placement.py` revisa edificios, asfalto y solapes <0.5 m: **0** en esta corrida.
