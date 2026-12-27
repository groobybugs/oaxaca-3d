# CALLES.md · Calles con vida, banquetas, cruces y atmósfera en Oaxaca

Implementación de calles realistas a escala métrica, pasos peatonales reales, suelo cálido, cielo con niebla y controles de vida urbana en Oaxaca de Juárez.

## 1. Calles desde zoom 15.5 y jerarquía al alejar

Fuente vectorial: `city` (`source-layer: 'roads'`). Propiedades reales disponibles en `public/data/city.pmtiles`: `name`, `class` y, solo en z16, `w` (ancho de asfalto medido donde el hueco entre fachadas es más angosto que el ancho de la clase).

### Anchos en metros reales (exponential base 2)
Todas las capas viales usan `['interpolate', ['exponential', 2], ['zoom'], 12, ..., 21, ...]` con conversión exacta de metros de superficie a píxeles CSS (`groundPxPerMeter(z)` en `src/streets.ts`), la misma escala Mercator por latitud que `fill-extrusion-height`. Cada clase duplica su ancho en píxeles al subir un nivel de zoom y coincide con la escala de los edificios.

| Clase OSM | Asfalto (m) | Carcasa banqueta total (m) |
| --- | --- | --- |
| `motorway` | 13 | 17.8 |
| `trunk` | 11.5 | 16.3 |
| `primary` | 10.5 | 15.3 |
| `*_link` (mayores) | 7 | 9 a 9.5 |
| `secondary` | 8.5 | 12.5 |
| `tertiary` | 7.5 | 11.5 |
| `residential` | 6.2 | 9.2 |
| `unclassified` | 6.5 | 9.5 |
| `living_street` | 5.5 | 8.2 |
| `service` | 4.5 | 6.5 |
| `pedestrian` (pavimento cálido) | 5.5 | 6.7 con guarnición |
| `footway` / `path` / `steps` / `track` | 1.2 a 2.2 | línea delgada discreta sin banqueta |

La clase heredada `busway` conserva 7.4 m en la tabla de anchos, pero en esta corrida hay **0 calles `busway`** en `public/data/vida/` y no se pinta ningún carril confinado: no hay trazo publicado de carril exclusivo en los datos de Oaxaca. Los camiones BinniBus se dibujan como vehículos en `traffic-3d` sobre las calles reales de su ruta (`public/data/vida/`), no como pintura de carril.

### Calles que caben entre fachadas
El ancho por clase es un valor típico, no una medida. `fit_roads_between_walls` en `pipeline/build_tiles.py` mide cada 3 m la distancia a las fachadas en ambos lados y, solo en z16:

1. Si el ancho de la clase más 0.7 m de banqueta por lado no cabe, mueve el eje hacia el lado libre (3.5 m como máximo).
2. Si aun así no cabe, guarda en `w` el asfalto que sí cabe (mínimo 1.8 m), con transición gradual.

Resultado de esta corrida sobre `public/data/vida/` (datos de `city.pmtiles` z16):

- **14,431 calles** y **2,322.2 km** de red vial; **12 clases** OSM en la salida.
- **10,185 calles** (1,784.7 km) traen `w` medido entre fachadas, con anchos de **1.8 m a 11.0 m**; el resto usa el ancho de su clase.
- Por longitud: `residential` 11,325 calles y 1,734.9 km; `tertiary` 570 calles y 173.6 km; `service` 1,382 calles y 124.3 km; `secondary` 311 calles y 87.4 km; `primary` 253 calles y 71.4 km; `trunk` 51 calles y 19.8 km; el resto son `unclassified`, `living_street` y enlaces.
- `pipeline/build_stats.json` reporta que el ajuste entre fachadas tocó 1,266.6 km (estrechados) y desplazó el eje en 730.2 km de los 2,350.7 km de la fuente OSM.

Los ejes de OSM se conservan intactos en z12 a z15. Las líneas se guardan 64 unidades (9 m en z16) más allá del borde de cada tesela para que las avenidas en diagonal no queden mordidas en la unión. Coches y peatones usan el mismo ancho (`public/data/vida/`).

### Mismo ancho cerca y lejos
Con la cámara inclinada, MapLibre dibuja lo lejano con teselas de menor zoom y ahí topaba el ancho de línea: una calle se angostaba de golpe en la orilla de la tesela y dejaba banquetas y puntas cortadas. `keepLineWidthsInMeters` (`src/mapUtils.ts`) quita ese tope solo a los anchos exponenciales de base 2, que son los que están en metros.

Las capas `roads-local*` excluyen además clases no viales presentes en los datos (`platform`, `construction`, `ladder`, `services`).

### Colores y transición
- **Lejanía (jerarquía limpia)**:
  - Avenidas doradas: `#c48d24`.
  - Secundarias durazno suave: `#e8ad87`.
  - Locales blancas: `#ffffff`.
- **Transición suave hacia asfalto**:
  - Mayor y secundaria interpolan color entre z14.5 y z15.5.
  - Local interpola de blanco a asfalto entre z14.8 y z15.8.
- **Asfalto gris cálido** `#99958f` en todas las clases. Con un gris por clase, la punta redonda de cada calle se veía encima de la avenida.
- **Orden**: guarniciones, banquetas, y luego asfalto local, secundario y mayor.
- **Banquetas y guarnición**:
  - Banquetas como carcasa clara `#d9d2c6` (`roads-casing`, `roads-local-casing`).
  - Línea de guarnición delgada `#a69c8c` (`roads-kerb`, `roads-local-kerb`) en anillo exterior de 0.8 m adicional, de modo que asoma 0.4 m por lado.
- **Líneas centrales discontinuas**: `roads-centerline-major`, color `#f2ece0`, `line-dasharray: [3, 5]`, `minzoom: 15.5`, fundido de opacidad hasta z16.4, excluyendo enlaces (`*_link`) y la clase `busway` (ausente en Oaxaca).
- **Peatonales y senderos**:
  - `pedestrian`: pavimento cálido `#dcc6a3` (5.5 m) con borde `#b7a58a` (`roads-pedestrian`).
  - Resto de `path` (`footway`, `steps`, `track`, `cycleway`, etc.): `roads-path` delgado y sutil `#b2a38c`, discontinuo, opacidad contenida.
- **Carril de transporte**: la capa `roads-bus-corridor` del estilo solo coincide con `class = 'busway'` o los patrones de nombre de `ciudad.json`. En Oaxaca `transporte.patrones` está vacío y la red de `public/data/vida/` no tiene ninguna calle `busway`, así que no se pinta carril terracota. Las 28 rutas BinniBus y sus colores viven en `public/data/vida/zonas.json`; los camiones se simulan en `traffic-3d` (943 calles con ruta, 236.8 km). Ver `VIDA.md`.

### Mediana amarilla (limitación del dato)
Las teselas actuales **no incluyen `oneway` ni `lanes`**, por lo que no se puede afirmar qué avenidas son de doble sentido sin inventar información. La capa `roads-median-two-way` existe con color `#d6ae45` pero su filtro exige explícitamente `oneway == 'no'`, `lanes >= 2` y clase mayor. Con las teselas actuales no se pinta ninguna mediana; si una futura regeneración de teselas añade esos atributos, aparecerá solo en vialidades que lo acrediten.

### Sin solape sobre edificios
- Todas las capas de calles, banquetas y guarniciones se ordenan **antes** de `buildings-3d` (`fill-extrusion`), por lo que los volúmenes de edificios se dibujan por encima de calles y banquetas en 3D y en planta (2D).
- Los anchos son métricos (6.2 m local, 8.5 a 10.5 m arterial) y se ajustan al hueco medido entre fachadas.
- Las cebrazas se dibujan en una capa `fill` (`roads-crosswalks`) insertada inmediatamente antes de `buildings-3d` y por encima de todas las líneas viales.

## 2. Pasos de peatones (cebras) en cruces reales

Archivo: `src/streets.ts` (`computeCrosswalks`, `installCrosswalks`).

- Se calculan en tiempo de ejecución a partir de geometría vectorial real cargada en la fuente `city` (`map.querySourceFeatures`, `source-layer: 'roads'`), nunca de puntos inventados ni de extensiones de segmentos.
- Clases admitidas: `primary`, `secondary`, `trunk` (en Oaxaca hay 253, 311 y 51 calles de esas clases, respectivamente, de las 14,431 calles de la red). No se generan en autopistas, enlaces (`*_link`), calles locales ni senderos.
- Detección de intersección de segmentos en metros locales (incluye nodos compartidos OSM donde termina una vía y empieza otra), exigiendo ángulo entre ejes de al menos 30 grados (descarta empalmes rasantes y calles paralelas).
- **Verificación de brazos reales**: cada cruce se coloca a `ancho_otra_via/2 + 2.83 m` del centro del cruce a lo largo de la vía que se cruza, y solo se dibuja si ese centro cae a menos de 2.5 m de la polilínea real de esa vía (o de otras vías del mismo nombre). En intersecciones en T el brazo inexistente queda vacío.
- **Geometría de cada cebra**: 4 franjas blancas de 0.5 m de grosor separadas 0.42 m (banda total de 3.26 m), largo igual al ancho de asfalto menos 0.7 m de margen por acera, separadas 1.2 m del borde del asfalto de la vía transversal. Las franjas quedan estrictamente dentro de la calzada.
- **Cercanía y deduplicación**: solo intersecciones a menos de 850 m del centro de cámara (cuando el zoom de la capa es >= 15.5), agrupando puntos a menos de 18 m, ordenadas por cercanía y limitadas a 16 intersecciones por actualización.
- **Capa y rendimiento**: GeoJSON propio `atlas-crosswalks` (`MultiPolygon` por intersección), capa `roads-crosswalks` desde z15.5 con fundido hasta z16.4, color `#f6f3ec`. `setData` solo se llama cuando cambia la geometría (sin bucles en `idle`).
- Limitación honesta: al no existir etiquetas `bridge`, `tunnel` ni `layer` en las teselas, si un paso a desnivel del mismo grupo de clases cruza en planta sin etiquetas de nivel, la geometría por sí sola no puede distinguir un puente de un cruce a nivel. Por eso se filtra por ángulo, continuidad real y cercanía, y se omiten enlaces y autopistas. No se dibujan cebrazas si no hay intersección real de geometría.

## 3. Suelo terroso cálido
- Capa de fondo `paper` con color `GROUND_COLOR = '#c9bfa3'` (arena ocre con matiz oliva muy leve).
- Contrasta con banquetas `#d9d2c6`, con asfaltos grises y con parques verdes (`PARKS_FLAT_COLOR = '#b6cd9f'` y `grass.png` intactos).
- Graticulado atenuado en tonos compatibles (`#b3a586`, `#9f8f70`).

## 4. Luz y cielo
- Propiedad raíz `sky` nativa de MapLibre v5 (cargada por `Style` vía `this.sky = new Sky(stylesheet.sky)`):
  - `sky-color` azul `#5b97d6` a `#7bb5e6` según zoom.
  - `horizon-color` cálido `#f2cfa4` a `#f5dfc3`.
  - `fog-color` `#ecdcc5`, `fog-ground-blend` interpolado por zoom (0.6 a 0.32), `horizon-fog-blend` 0.8, `sky-horizon-blend` 0.85 y `atmosphere-blend` por zoom (0.8 a 0.45).
- Luz solar más fuerte: `intensity: 0.72` (antes 0.58), color `#ffedd2`, `position: [1.5, 210, 48]`, anclaje `viewport`.

## 5. Etiquetas de calles
- Halo blanco `rgba(255, 254, 250, 0.96)` con ancho 1.8 a 1.9 y texto oscuro (`#26211c` mayor, `#2f2923` local/secundaria), contraste WCAG >= 4.5:1 sobre el asfalto correspondiente.
- `symbol-spacing` 780 px en mayores y 700 px en secundarias/locales (antes 250 px por defecto), `text-max-angle: 30`, `text-keep-upright: true`.
- Filtro `has name` y `name != ''`, excluyendo la clase `busway` (ausente en Oaxaca): nunca se repite un nombre de carril de transporte como etiqueta de calle.

## 6. UI y contrato `atlas-life`
- Botón compacto `Vida` en `.map-controls` (`#btn-vida`), entre `3D` y `Relieve`:
  - Texto visible `Vida`, `aria-label="Activar o pausar tráfico simulado"`, `aria-pressed` dinámico, estado activo terracota `.is-active` de alto contraste.
  - Por defecto encendido; apagado inicial si `prefers-reduced-motion: reduce` coincide (y se apaga si la preferencia del sistema cambia a reducir movimiento).
  - Al hacer clic alterna estado y despacha `window.dispatchEvent(new CustomEvent('atlas-life', { detail: boolean }))` mediante `createAtlasLifeEvent`. También emite el estado inicial al arrancar y en `load` del mapa, y expone `data-atlas-life="on|off"` en `<html>`.
- Leyenda:
  - Pie pequeño «Tráfico simulado» (`#legend-life-caption`) con indicador visual de encendido/pausa.
  - Muestras sincronizadas desde las constantes reales del estilo en `main.ts` (asfalto, banquetas, muestra de carril de transporte `STREET_COLORS.busLane` que permanece como constante del estilo aunque en Oaxaca no haya carril pintado, avenida dorada, parques `PARKS_FLAT_COLOR` y fachadas `FACADE_SWATCH_COLORS`, más las muestras de Alturas `HEIGHT_COLORS`). Se retiró el azul `#c8d8df` que no existía en la paleta de fachadas.
  - Mini muestras de la cabecera de leyenda actualizadas a colores reales de calle.
- Pantallas pequeñas (`< 860 px`):
  - La leyenda inicia plegada (`aria-expanded="false"`, `legend-body` oculto, clase `.is-collapsed`).
  - En `.is-collapsed` se oculta también el bloque Fachadas/Alturas dentro de `@media (max-width: 859px)`, dejando únicamente una barra compacta «Leyenda» que no tapa el mapa. Al expandirla aparecen Alturas y el resto de la leyenda, con altura máxima `min(46vh, 340px)` y scroll propio.

## 7. Compatibilidad conservada
- Modo «Alturas» y evento `atlas-detail` (`createAtlasDetailEvent`) sin cambios; `buildings-3d` y el ocultamiento de edificios cubiertos por modelos 3D intactos.
- Botón `3D`/`2D` (`toggle3D`), símbolos de árboles en 2D y relieve Terrarium (`btn-relief`) sin cambios.
- Capas de parques (`parks-fill-flat`, `parks-fill` con `GRASS_IMAGE`, `parks-outline`) y capas de plaza/árboles de `plaza.ts` conservadas; las líneas de senderos (`roads-path`) quedan debajo del suelo de plaza según `ensurePlazaLayerOrder`.
- El tráfico simulado (`src/traffic.ts`, `src/trafficMath.ts`) usa la red de `public/data/vida/` con calles de Oaxaca, rutas BinniBus reales y taxis amarillos; ver `VIDA.md`.
- Sin neón, sin emojis, sin guiones largos (em dashes) en textos de interfaz ni documentación.

## Verificación
Desde la raíz del repo:

```sh
pnpm test
pnpm build
node scripts/size-report.mjs dist
```

En esta corrida: `pnpm test` deja 26 archivos y **237 pruebas pasadas, 23 en espera** de otras tareas; `tests/traffic.test.ts` tiene 31/31 en verde y `tests/streets.test.ts` 10/10. `pnpm build` termina correctamente. `size-report` da JS inicial 334,547 B (326.7 KiB) de 337,920 B (330 KiB), 99.0%; su único fallo es `no GLB assets found`, de otra tarea.