# Lugares reales de Oaxaca (OpenStreetMap)

Capa de puntos de interés por categoría con icono y etiqueta para el atlas, construida **sin red** a partir de
`pipeline/source/osm_lugares.json` (Overpass `out tags geom`, OpenStreetMap contributors, licencia ODbL 1.0).
La fecha base (`timestamp_osm_base`) se lee del archivo: `2026-12-26T18:37:36Z`.

## Archivos

- `pipeline/build_places.py` — generador reproducible:
  `python3 -B pipeline/build_places.py`
- `public/data/lugares.json` — GeoJSON `FeatureCollection` de puntos (**1140 lugares**, 39,550 B gzip, límite 60 KB).
  Atribución: `© OpenStreetMap contributors (ODbL 1.0), datos vía Overpass API`, licencia `ODbL-1.0`,
  `timestamp_osm_base` leído de la fuente, `counts` por categoría y `total`.
- `src/places.ts` — `installPlaces(map, options?)`, `setPlacesVisible(map, visible)` y definiciones de capas.
- `tests/places.test.ts` — pruebas de ids únicos, nombres presentes/exactos, iconos por categoría, coordenadas
  dentro del bbox de Oaxaca, fusión de duplicados, conteos por categoría, tamaño gzip, orden de capas y visibilidad.

`map.ts` y `main.ts` conectan `installPlaces` y `setPlacesVisible`.

## Mapeo de tags OSM a categorías

Cada elemento OSM recibe **una sola** categoría siguiendo este orden de prioridad (gana la primera que coincide):

| `cat` | Tags OSM aceptados | Lugares en `lugares.json` |
|---|---|---:|
| `attraction` | `tourism=attraction` con nombre; `leisure=park` con nombre que contiene `fortín`/`fortin` | 16 |
| `mall` | `shop=mall`, `shop=department_store` | 35 |
| `supermarket` | `shop=supermarket` | 56 |
| `market` | `amenity=marketplace` (gana sobre `shop=mall`, p. ej. Mercado Benito Juárez) | 20 |
| `hospital` | `amenity=hospital` | 44 |
| `school` | `amenity=school` | 388 |
| `university` | `amenity=university`, `amenity=college` | 133 |
| `theatre` | `amenity=theatre`, `amenity=cinema` | 13 |
| `museum` | `tourism=museum` | 20 |
| `church` | `amenity=place_of_worship` | 46 |
| `stadium` | `leisure=stadium` | 2 |
| `square` | `place=square`; también `leisure=park` con nombre que contiene `plaza`, `jardín`/`jardin` o `zócalo`/`zocalo` | 21 |
| `government` | `amenity=townhall`, `amenity=courthouse`, `office=government` | 3 |
| `station` | `amenity=bus_station`, `railway=station`, `railway=halt`, `public_transport=station` | 52 |
| `fuel` | `amenity=fuel` (incluye sin `name`) | 28 |
| `monument` | `historic=monument`, `historic=memorial` | 28 |
| `hotel` | `tourism=hotel` | 217 |
| `library` | `amenity=library` | 18 |
| **Total** | | **1140** |

Notas de fidelidad a los datos reales:

- **Nombres exactos**: se conserva el string `name` de OSM tal cual (sin recortar, abreviar ni inventar).
- **Anónimos**: se descartan todos los lugares sin `name` **excepto `fuel`**. En `fuel` sin `name` se usa
  `brand` u `operator` cuando el tag existe (valor real de OSM); si tampoco existe, `name` recibe la etiqueta
  genérica de categoría **`Gasolinera`** (sustantivo común representativo de la categoría, **no** un nombre propio
  inventado; documentado aquí como texto genérico).
- **Posiciones**:
  - `node`: coordenadas exactas del nodo OSM (salvo los nodos de combustible/POI sin geometría que caen fuera del bbox).
  - `way`: punto interior garantizado (`representative_point` de Shapely sobre el polígono cerrado, reparado con
    `make_valid` si hace falta). Si el `way` no es polígono cerrado válido, punto medio de la `LineString`
    (`interpolate(0.5, normalized=True)`). Como último recurso, centro de `bounds`.
  - `relation`: en esta extracción `out tags geom` las relaciones solo incluyen `bounds` (sin `members` ni
    `geometry` de miembros); por tanto su posición es el **centro del bounding box** (`bounds` centro). Es una
    aproximación interior documentada, no un centroide calculado de polígonos de miembros.
  - Coordenadas redondeadas a 6 decimales (~0.11 m) y filtradas al bbox de Oaxaca `[-96.780, 16.985, -96.675, 17.110]`;
    1 candidato quedó fuera del bbox.
- **Duplicados y negocios repetidos**:
  - Se ordenan candidatos de forma determinista (`node` primero, luego `way`, luego `relation`, y `osm_id` ascendente).
  - Se normaliza el nombre (minúsculas, sin acentos, solo letras/números) para fusionar el **mismo negocio repetido**
    con distinta mayúscula/acentuación, o cuando un nombre contiene al otro, dentro de **120 m** y de la misma
    categoría; para `museum` el radio es **500 m** porque suele ser un nodo y un edificio del mismo recinto.
    Si el duplicado incluye un `way`/`relation`, se conserva su geometría/posición en vez del nodo suelto
    (sin alterar el texto `name` de OSM).
  - En esta corrida se fusionaron **33 duplicados** (p. ej. Hospital del Valle nodo/way, Hospital Carmen /
    Clínica Hospital Carmen, Pitico/Piticó y Piticó Express cercanos, Museo Infantil de Oaxaca nodo/way,
    Museo Rufino Tamayo con y sin acentos, CNCI, Instituto Tecnológico de Oaxaca).
  - Las gasolineras sin `name` real que usan la etiqueta genérica `Gasolinera` **no** se fusionan entre sí
    (evita unir estaciones distintas por compartir sustantivo común).
  - Ramas distintas de la misma cadena (Coppel, Bodega Aurrera, Piticó, Chedraui, etc.) a más de 120 m se
    conservan como lugares distintos; cada sucursal es un punto real de OSM.
- **Nombres mal escritos en OSM (se reportan, no se corrigen de memoria)**:
  - `Parroquía de San Matías Jalatlaco` (acento indebido; además coexiste con `Templo de San Matías Jalatlaco`).
  - `Mercado Túristico Municipal "La Asunción"` (acento indebido).
  - `Mercado de artesanias José Perfecto García` y `Mercado artesanias` (sin tilde).
  - `Mercado Sanchez Pascuas` (sin tilde).
  - `Uniima Uiniversidad Instituto Monte Alban` (palabras duplicadas/mal escritas y sin tilde).
  - `Hotel Diaz Ordaz` y escuelas con `Jose`/`Maria` sin tilde (topónimos/nombres propios sin acentuar).
  Se dejan tal cual están en OSM o se reportan aquí; no se sustituyen por una forma "corregida" inventada.
  También se reporta la inconsistencia de `Parroquía...` vs `Templo...`: no se decidió borrar uno de los dos
  porque no hay dato de campo en el extracto para saber si son dos elementos distintos.
  - **Nombre desactualizado en OSM**: el way `255181842` aún se llama `Estadio Eduardo Vasconcelos` (el inmueble
    demolido en 2025); el Yu'va se inauguró en ese predio el 22 de mayo de 2026.
    No se sustituye el texto de OSM de memoria; se reporta aquí y el esquema de canchas lo identifica como Yu'va
    en `public/data/canchas.json` (`schemas.baseball.name`).
- **`rank` y orden de lugares importantes (representativo, no medido)**:
  - Entero único `1..N` para `symbol-sort-key` y colisión. Primero salen los lugares destacados en este orden:
    **Zócalo (1), Catedral de Oaxaca (2), Templo de Santo Domingo de Guzmán (3), Basilica de la Soledad (4),
    Teatro Macedonio Alcalá (6), mercados (7–26), Jalatlaco (27–28), Xochimilco (31–32), Cerro del Fortín (33),
    Monte Albán (37)**; después el resto por prioridad de categoría, nombre y `osm_id`.
  - Es un **orden de etiquetado**, no una jerarquía estadística de OSM. `id` (`properties.id` y `Feature.id`)
    combina tipo y `osm_id` real (`n…`, `w…`, `r…`), por lo que es único.

## Iconos y etiquetas en el mapa (`src/places.ts`)

- **Iconos canvas 2D originales**: insignia circular (anillo blanco, sombra suave y relleno) con glifo geométrico
  blanco por categoría, dibujado con primitivas Canvas2D (`arc`, `ellipse`, `moveTo`/`lineTo`, `rect`) — **sin
  emojis, sin archivos externos, sin imágenes remotas**. Cada categoría tiene **un color propio** y armonioso
  (`PLACE_CATEGORY_COLORS`, 18 colores, saturación y luminosidad medias para convivir con la paleta cálida del atlas).
  Los glifos son **pictogramas representativos de categoría**, no reproducciones de logotipos reales.
  Se generan en `<canvas>` de **56×56 px** (28×28 lógicos a **2× pixel ratio**) y se registran con
  `map.addImage(id, bitmap, { pixelRatio: 2 })` bajo `place-icon-<cat>`. Solo se llaman si `!map.hasImage(id)`.
- **Capas symbol con colisión y prioridad por `rank`**: dos capas comparten fuente `lugares-places`
  (`PLACES_SOURCE`), iconos y etiquetas para cumplir los umbrales de zoom (el filtro de MapLibre no admite
  `['zoom']`):
  - `places-secondary` (`PLACES_SECONDARY_LAYER`): `minzoom: 16`, las 12 categorías restantes.
  - `places-major` (`PLACES_MAJOR_LAYER`): `minzoom: 14`, `mall`, `stadium`, `square`, `hospital`, `museum`,
    `attraction`. Se inserta **encima** de `places-secondary` para ganar colisión frente a las demás desde zoom 16.
  - Ambas: `symbol-sort-key: ['get', 'rank']` (menor `rank` se coloca primero), `icon-allow-overlap: false`,
    `text-allow-overlap: false`, `icon-ignore-placement: false`, `text-ignore-placement: false`.
  - Etiqueta bajo el icono: `text-field: ['get', 'name']`, `font: ['Manrope Regular']` (renderizado local TinySDF,
    sin `glyphs` externos, igual que `roads-label-*`), `text-anchor: 'top'`, `text-offset: [0, 1.35]`,
    `text-halo-color: '#ffffff'` (halo blanco, grosor 2 px).
- **Prioridad bajo etiquetas de landmarks**: ancla `beforeId` en `landmarks-halo` (o `landmarks-label` /
  `landmarks-dot` como respaldo), de modo que todas las capas de lugares quedan **debajo** de `landmarks-halo`,
  `landmarks-dot` y `landmarks-label` tanto en orden de dibujo como en prioridad de colisión, y por encima de
  `roads-label-*` cuando los anchors existen. `ensurePlacesLayerOrder(map)` mantiene el grupo contiguo.
- **Patrón de `src/green.ts`**:
  - Idempotente mediante promesa cacheada en el mapa (`__placesInstallPromise`); si falla la carga, limpia la
    promesa para permitir reintento. Segunda llamada no vuelve a hacer `fetch` ni duplica fuente, imágenes o capas.
  - URL relativa por defecto `'data/lugares.json'` (personalizable con `installPlaces(map, { geojsonUrl })`) y
    `fetch(geojsonUrl)` sin `force-cache`.
  - Listener `styledata` con microtarea (una vez por mapa) que re-asegura orden de capas dentro de `try/catch`
    durante transiciones de estilo.
- **Visibilidad**: `setPlacesVisible(map, visible)` guarda el estado en el mapa y aplica
  `layout.visibility = visible ? 'visible' : 'none'` a todas las capas de lugares presentes. Si se llama antes
  de `installPlaces` (o antes de resolver su `fetch`), las capas se crean ya respetando ese estado.