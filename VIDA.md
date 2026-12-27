# Vida urbana en Oaxaca: tráfico, BinniBus y peatones simulados (`traffic-3d`)

> **Esto es una recreación, no tráfico en vivo.** Los vehículos, camiones BinniBus, taxis y peatones se mueven con un modelo procedural determinista sobre geometría real de calles y rutas de OpenStreetMap. No representan posiciones GPS reales, condiciones actuales del tráfico, frecuencias, horarios ni tiempos de llegada de BinniBus o de los taxis. Las rutas, nombres, referencias y colores provienen de OSM; la asignación de unidades, velocidades y recorridos en pantalla es una simulación.

## Resumen

`Traffic3DLayer` (`src/traffic.ts`, id **`traffic-3d`**, `renderingMode: '3d'`, `type: 'custom'`) dibuja sobre la red vial real de Oaxaca de Juárez:

- **Vehículos**: coches (`car`), combis blancas (`combi`), taxis amarillos (`taxi`) y camiones BinniBus (`bus`). Los camiones salen únicamente en calles que tienen ruta BinniBus y siguen esa ruta mientras exista la calle siguiente; comparten la calle con el resto de vehículos, no hay carril exclusivo.
- **Peatones**: figuras de ~1.7 m caminando dentro del polígono abierto peatonal real de `plaza.geojson` (el campo del Zócalo) y sobre banquetas generadas a los lados de las calles, siempre fuera del asfalto.
- Toda la lógica de datos, geometría, espacio y simulación vive en `src/trafficMath.ts` sin importar `three`, por lo que corre y se prueba directo en Node/Vitest.

**Cantidad según la calle disponible**: la flota de autos se limita por los metros de calle cercanos (2.5 veces la densidad de su clase) y cada banqueta admite un peatón cada 14 m. En cerros y orillas hay menos vehículos, no la flota completa en una sola calle. Los camiones BinniBus son una flota aparte de 3 a 5 unidades cerca de la cámara cuando hay calles con ruta a menos de 900 m (`MAX_BUSES = 18`).

**Dentro de su espacio**: el carril se acerca al eje lo necesario para que el coche quepa en el asfalto medido. Cada peatón camina solo el tramo de banqueta que no toca asfalto de ninguna calle; en calles angostas del centro, si no queda un tramo libre de al menos 4 m, el peatón no se coloca. Ningún peatón camina sobre el asfalto; la prueba lo comprueba sin aflojar su tolerancia.

## 1. Pipeline de datos (`pipeline/build_traffic.py` -> `public/data/vida/`)

Generación (desde la raíz del repo, sin red):

```sh
python3 -B pipeline/build_traffic.py
```

### 1.1 Calles desde `city.pmtiles`

1. Abre `public/data/city.pmtiles` con `pmtiles.reader.Reader` y recorre los mosaicos z16 que intersectan el cuadro de Oaxaca (`-96.780, 16.985, -96.675, 17.110`). En esta corrida: **459** mosaicos con vías y **181,678** características decodificadas de la capa `roads`.
2. Convierte píxeles MVT a **metros locales en superficie** (`east`, `north`) relativos a `origin = [-96.7253, 17.0606]` (Zócalo), con la misma fórmula que `lngLatToLocalMeters` de `src/trafficMath.ts`.
3. Agrupa las piezas por vía OSM (`id` + `class`), iguala extremos a menos de 0.6 m y une con `shapely.line_merge` sin coser calles distintas: **170,740** piezas crudas, **16,480** grupos de vía, **16,310** polilíneas cosidas (todas las clases) y **14,431** calles de clase vehicular en la salida final.
4. Simplifica con Douglas-Peucker a **0.85 m** en metros locales y cuantiza a `unit = 0.2` m con coordenadas delta enteras.
5. Escribe un archivo por zona de **1250 m**; la ciudad ocupa **119 zonas**. `zonas.json` se lee primero y trae el encabezado común; cada archivo de zona trae las calles que la tocan.

### 1.2 Rutas reales BinniBus

Fuente: `pipeline/source/osm_rutas.json` (consulta Overpass del 26 de diciembre de 2026, `timestamp_osm_base: 2026-12-26T18:37:36Z`). El archivo trae **166 relaciones** de ruta:

- **56 relaciones `network=BinniBus`** (28 rutas con sus dos sentidos): son las únicas que se usan y dibujan.
- **86 relaciones `network=Urbano`**: son de antes de la reestructuración de 2025; **no se dibujan ni se emparejan**.
- **24 relaciones `network=Suburbano`**: tampoco son BinniBus; quedan fuera.

De cada relación BinniBus se exige `ref`, `name` y `colour`. La tabla de rutas se arma una sola vez y contiene `ref`, nombre corto y color tal como están en OSM:

```jsonc
// zonas.json (fragmento)
"routes": [
  ["RA-01", "Jnòn", "#C9004B"],
  ["RA-10", "Tza’ TØk", "#5D287C"],
  ["RC-11", "Módulo Azul–La Raya", "#006834"],
  ["RT-01", "Kayaal", "#962950"]
]
```

Dos decisiones documentadas sobre los nombres de OSM:

- Dos relaciones traen el `ref` cambiado: `20658960` dice `ref=RA-04` pero su `name` es `Bus RA-10 ...` y su color `#5D287C` coincide con RA-10; `20781030` dice `ref=RA-03` pero su `name` es `Bus RA-06 ...` y su color `#960098` coincide con RA-06. Se agrupan por el código del `name` (coherente con color y extremos); son las dos únicas discrepancias y se reportan en la salida del pipeline.
- `RC-11` no trae apodo tras el `ref` en OSM (`Bus RC-11: Módulo Azul => La Raya`). Su nombre corto se deriva de los extremos de ese mismo nombre (`Módulo Azul–La Raya`); no se inventó un apodo.

Cada calle guarda **solo los índices** de sus rutas; la tabla con nombres y colores no se repite en las zonas:

```jsonc
// zonas.json
{
  "origin": [-96.7253, 17.0606],
  "unit": 0.2,
  "classes": ["living_street", "primary", "..."],
  "routes": [["RA-01", "Jnòn", "#C9004B"], ["..."]],
  "zoneM": 1250,
  "zones": ["-5_-7", "0_0", "..."]
}
// 0_0.json
{
  "ids": [12, 57, "..."],
  "roads": [
    // [classIndex, [x0, y0, dx1, dy1, ...], width_dm?, [routeIndex, ...]?]
    [0, [12345, -6789, 3, 12, -2, 9]],
    [1, [500, 200, -4, 6], 35, [4, 17]]
  ]
}
```

Los campos opcionales se omiten cuando no aplican: una calle sin ruta no lleva la lista de índices, y una calle sin `w` medido no lleva el ancho. Los índices por calle se guardan ordenados, sin duplicados, y apuntan a la tabla de `zonas.json`.

### 1.3 Empate ruta-calle por geometría (distancia y rumbo)

El id de la tesela no es el id de OSM, así que cada ruta se empata con las polilíneas de `city.pmtiles` por geometría:

- Las polilíneas de ruta y de calle se remuestrean cada 4 m con su tangente local.
- Se exige que el punto esté a **menos de 4.0 m** de la calle y que el rumbo difiera **menos de 25°** (`ROUTE_MATCH_DIST_M`, `ROUTE_MATCH_ANGLE_DEG`).
- Una calle recibe una ruta si al menos **50%** de su longitud empata (`ROUTE_MATCH_MIN_FRAC = 0.5`). La tolerancia de 4 m cubre que `build_tiles.py` centra el eje entre fachadas moviéndolo hasta 3.5 m y que la línea se simplifica a 0.85 m; el rumbo evita confundir calles paralelas o cruzadas.
- La búsqueda usa un `STRtree`; el resultado es determinista y no depende del orden de lectura de las teselas.

Resultado global de esta corrida:

- **943 calles** de Oaxaca tienen al menos una ruta BinniBus, con **2,578** asignaciones calle-ruta y **236.8 km** de calles con ruta (la suma por ruta, con calles compartidas, es 602.0 km).
- Sumando los dos sentidos de cada ruta hay **827.25 km** de geometría de ruta en el archivo de OSM: **692.51 km empataron** con calles de `city.pmtiles` y **134.73 km no empataron**. Todo el km sin empate queda **fuera del cuadro** de `city.pmtiles` (14 de las 28 rutas salen del cuadro); dentro del cuadro el km sin empate es **0.00 km**.
- Los km de ruta son la suma de los dos sentidos de cada relación; una misma calle puede pertenecer a varias rutas. La columna final mide las calles asignadas a cada ruta y suma 602.0 km con calles compartidas contadas en cada ruta; las calles únicas con alguna ruta son 943 y suman 236.8 km.

| Ruta | Nombre corto | Color | km ruta (2 sentidos) | km empatados | km sin empate | km fuera del cuadro | calles con ruta (km) |
|---|---|---|---:|---:|---:|---:|---:|
| RA-01 | Jnòn | `#C9004B` | 18.29 | 18.29 | 0.00 | 0.00 | 13.62 |
| RA-02 | Mo' | `#00485C` | 30.81 | 30.10 | 0.71 | 0.71 | 21.21 |
| RA-03 | Ladxidó | `#f7ac2f` | 21.68 | 16.45 | 5.23 | 5.23 | 16.73 |
| RA-04 | Naa | `#BC0081` | 23.17 | 23.17 | 0.00 | 0.00 | 20.81 |
| RA-05 | Guie' | `#FA5618` | 36.04 | 36.04 | 0.00 | 0.00 | 31.96 |
| RA-06 | Wagul | `#960098` | 23.79 | 23.79 | 0.00 | 0.00 | 20.31 |
| RA-07 | Uxacha | `#FA7E38` | 20.39 | 20.39 | 0.00 | 0.00 | 13.33 |
| RA-08 | Koo | `#006369` | 35.19 | 35.19 | 0.00 | 0.00 | 29.60 |
| RA-09 | Moog | `#E2B25C` | 28.68 | 28.68 | 0.00 | 0.00 | 22.90 |
| RA-10 | Tza’ TØk | `#5D287C` | 29.40 | 29.40 | 0.00 | 0.00 | 22.65 |
| RA-11 | Tüchi | `#C27217` | 24.88 | 24.88 | 0.00 | 0.00 | 19.75 |
| RA-15 | Xra' | `#b70e65` | 41.80 | 24.52 | 17.28 | 17.28 | 16.77 |
| RA-17 | Bakku Nunni | `#0a89cc` | 17.74 | 17.74 | 0.00 | 0.00 | 13.78 |
| RA-18 | Nave’e | `#55a931` | 34.60 | 26.55 | 8.05 | 8.05 | 22.97 |
| RC-01 | Dugue | `#EE0094` | 36.69 | 30.56 | 6.13 | 6.13 | 27.03 |
| RC-04 | Atlantekomatl | `#7AA2C1` | 36.81 | 24.16 | 12.64 | 12.64 | 24.84 |
| RC-05 | Xuujx | `#267c73` | 20.28 | 10.91 | 9.37 | 9.37 | 11.44 |
| RC-06 | Mondok | `#2d519e` | 35.81 | 30.12 | 5.69 | 5.69 | 28.57 |
| RC-07 | Vitú Vií | `#1A66A3` | 9.17 | 9.17 | 0.00 | 0.00 | 4.65 |
| RC-09 | Kítsian Jan | `#05afa6` | 26.74 | 26.74 | 0.00 | 0.00 | 21.26 |
| RC-10 | Kaimo | `#17738D` | 35.86 | 35.86 | 0.00 | 0.00 | 34.68 |
| RC-11 | Módulo Azul–La Raya | `#006834` | 28.20 | 26.15 | 2.05 | 2.05 | 23.95 |
| RC-12 | Ñunda | `#f3632d` | 22.51 | 13.06 | 9.45 | 9.45 | 13.30 |
| RC-13 | Yuku Tay | `#750066` | 30.64 | 30.64 | 0.00 | 0.00 | 28.13 |
| RC-14 | Laba’ | `#db107a` | 36.16 | 24.04 | 12.12 | 12.12 | 20.49 |
| RC-15 | Yu Ngta' | `#823583` | 53.77 | 28.04 | 25.73 | 25.73 | 28.29 |
| RT-01 | Kayaal | `#962950` | 30.70 | 23.29 | 7.41 | 7.41 | 23.72 |
| RT-02 | Yii Gap | `#C48845` | 37.45 | 24.58 | 12.87 | 12.87 | 25.31 |

### 1.4 Verificación y presupuestos de esta corrida

`build_traffic.py` vuelve a decodificar todas las coordenadas y comprueba que los puntos muestreados quedan sobre las vías reales de z16 (límite 1.25 m), que ningún índice de ruta esté fuera de tabla, que cada ruta tenga al menos una calle y que los presupuestos gzip se cumplan. En esta corrida, con el mismo comando repetido dos veces, los bytes de `public/data/vida/` fueron idénticos:

| Métrica | Valor |
|---|---|
| Calles | 14,431 |
| Vértices totales | 67,567 |
| Longitud total de red | 2,322.2 km |
| Clases OSM | 12 |
| Zonas de 1250 m | 119 |
| Desviación máxima frente a la geometría fuente z16 | 0.921 m (p99 0.691 m) |
| Puntos de verificación | 212,848 |
| Rutas BinniBus en tabla | 28 (56 relaciones) |
| Calles con ruta | 943; 236.8 km |
| Primera vista, gzip | 5,576 B (`zonas.json` + `0_0.json`) |
| Zona más pesada, gzip | 7,840 B, presupuesto 16,384 B |
| Todas las zonas + `zonas.json`, gzip | 409,048 B, presupuesto 409,600 B |

## 2. Camiones BinniBus, taxis y modelos

Modelos low-poly en `src/trafficMath.ts` (nariz en `-Z`, `+Y` arriba, derecha `+X`):

| Modelo | Triángulos | Color y rasgos |
|---|---:|---|
| `car` | 120 | `instanceColor` con paleta sobria de autos; vidrios oscuros, faros y calaveras |
| `combi` | 112 | Van blanca mexicana; `instanceColor` en blancos cálidos |
| `taxi` | 132 | Sedán con letrero de techo; paleta amarilla (`TAXI_COLORS_HEX`) del servicio tipo A de la capital; sin logotipos ni placas |
| `bus` | 72 | BinniBus de **un solo cuerpo** de 12 m canónicos; carrocería blanca pintada para teñirse con `instanceColor` del color de su ruta; ventanas oscuras; sin articulación ni fuelle |

- **Sin articulado**: se retiró el camión articulado anterior; el BinniBus es un cuerpo único. Los troncales `RT-` usan 12 m y las rutas `RA-` y `RC-` usan 9.3 m. La malla canónica mide 12 m y los alimentadores se escalan en Z a `9.3 / 12 = 0.775` al escribir la instancia. Las longitudes provienen de la investigación de flota (doble piso eléctrico de 12 m: NVI, 31 de octubre de 2026; 9.3 m a gas natural: Heraldo, 15 de diciembre de 2026). El ancho de modelo 2.0 m y el alto 3.05 m son recreación estilizada: con el carril desplazado 1 m del eje y un mínimo de 4.0 m de asfalto, el camión cabe completo dentro del asfalto sin invadir la banqueta. Los camiones no circulan por calles con ancho de asfalto menor a 4.0 m; la calle conserva su ruta en los datos, pero el camión se desvanece al terminar el tramo transitable y la flota repone otra unidad cerca de la cámara.
- **Color de ruta**: cada camión toma el `colour` de su ruta en OSM y lo convierte a RGB lineal para `instanceColor`; no hay librea única para toda la flota. Las rutas se distinguen por su color real de OSM.
- **Tamaño y modelo por instancia**: `VehicleState.length` vale 12 m o 9.3 m según `isTrunkRoute(route)`, y `routeIndex` guarda la ruta del camión. La sombra de contacto y la separación entre vehículos usan la longitud real de cada tipo.
- **Taxis**: la Sección 2 de la investigación identifica el taxi tipo A (amarillo) como servicio de la capital; la paleta de este atlas es toda amarilla, sin logotipos ni placas.
- **Draw calls**: 7 en total (coches, combis, taxis, camiones, cuerpos de peatón, cabezas de peatón y sombras de contacto), dentro del presupuesto de 8. Todas las mallas usan `frustumCulled = false`, `DynamicDrawUsage` y se llenan de forma compacta.
- **Sin carril confinado dibujado**: no hay trazo publicado de carril confinado en `city.pmtiles` (0 calles de clase `busway` en la salida); los camiones BinniBus circulan por las calles reales de su ruta, compartidas con otros vehículos, y no se pinta un carril terracota.

## 3. Movimiento de vehículos y rutas

- **Carril derecho con offset**: para cada vía conducible (`VEHICLE_CLASSES`: `primary`, `secondary`, `tertiary`, `residential`, `trunk`, `unclassified`, `living_street`, `service`, `busway`, `road` y `*_link`; se excluyen `footway`, `path`, `pedestrian`, `steps`, `cycleway`, `track`...) se crean dos `Lane` dirigidos. Cada `Lane` precomputa su polilínea desplazada a la derecha del sentido de viaje (`r = (ty, -tx)`), con offset `2.1` a `2.8` m según clase, acotado al ancho medido.
- **Unión exacta por miter** y relajación de 5 pasadas para que las curvas cerradas no plieguen el offset sobre el eje. Las posiciones se interpolan sobre esa polilínea (`distancia < 1e-6 m` en la prueba).
- **Rutas en la calle, no en carril aparte**: cada `Lane` lleva una máscara de bits (`routeMask`) con las rutas de su calle; en calles con asfalto de menos de 4.0 m la máscara es 0 para camiones (no caben en el carril sin invadir la banqueta). Los camiones nacen solo en calles con ruta transitable (longitud >= 26 m en el grafo) y eligen una de las rutas de esa calle. En cada cruce el camión solo puede continuar por una calle conectada que contenga **su** ruta; si la ruta se acaba o se vuelve demasiado angosta, el camión se desvanece suavemente en los últimos `24 m` (`DEAD_END_FADE_M`) y la flota repone otra unidad cerca de la cámara. Los autos, combis y taxis pueden circular por cualquier calle conducible, tengan o no ruta.
- **Flota BinniBus**: si hay una calle con ruta a menos de 900 m de la cámara, se mantienen de 3 a 5 camiones activos (`baseDesired` según `maxVehicles`, tope `MAX_BUSES = 18`). Se reciclan los que se alejan más de `SIM_DESPAWN_RADIUS_M = 570 m`, los que quedan fuera de su ruta o los que sobran. En la vista del Zócalo a z18.9 se midieron 5 camiones activos durante toda la prueba.
- **Giros y uniones**: el rumbo se calcula por pure pursuit con lookahead adaptativo (`4.2 m` mínimo en autos, `7 m` en camiones). Al llegar al final de la calle (`newS >= lane.length`) se transfiere al carril siguiente si hay hueco; la transferencia conserva la velocidad real (se corrigió un salto de 1.6 m y una velocidad espuria cuando se transfería antes del final).
- **Velocidades por clase**: troncal/primary 11 a 11.8 m/s, secundaria 9.2 m/s, terciaria 7.8 m/s, residencial 6.0 m/s, unclassified 6.5 m/s, service 4.3 m/s, living_street 3.6 m/s, busway 12 m/s; los camiones se limitan a 10.5 m/s.
- **Sin solapamiento**: separación mínima centro a centro `(La + Lb)/2 + 3.2 m` y despeje de entrada a cruce de 18 m, con procesamiento de líder a seguidor por arista y desempate determinista por slot. La prueba sobre datos reales verifica 0 solapes en miles de cuadros.
- **Semilla determinista**: `20261224` por defecto (`mulberry32`); dos simulaciones con la misma semilla son idénticas bit a bit.
- **Población local**: las aristas se pueblan hasta `SIM_RADIUS_M = 520 m` y se reciclan fuera de `SIM_DESPAWN_RADIUS_M = 570 m`; ~60% de los vehículos activos quedan a menos de 350 m. Tope `MAX_VEHICLES = 260`. El vehículo nunca aparece de golpe a menos de 62 m del espectador tras el primer llenado.

## 4. Peatones fuera del asfalto

- Pool fijo de hasta **`MAX_PEDESTRIANS = 190`** peatones. Caminan dentro del único polígono abierto `kind=plaza, part=field` de `public/data/plaza.geojson` (el Zócalo, 8,710.8 m²) o sobre las banquetas generadas a ambos lados de cada calle con `walkOffset = ancho/2 + 0.75 m` (o `w/2 + 0.3 m` cuando hay ancho medido entre fachadas), más líneas peatonales de `plaza.geojson` si existieran.
- **Causa encontrada en Oaxaca**: la prueba de que nadie camina por el asfalto fallaba de verdad con los datos de Oaxaca. El peatón 79 caminaba por la banqueta de la calle residencial 6967 y pasaba a 0.57 m del eje de la calle de servicio 12736 (ancho nominal 4.5 m, semiancho 2.25 m). Esa calle de servicio mide solo **6.51 m** de longitud en `0_0.json`, y `buildTrafficLanes` descarta calles de menos de 8 m, así que no tenía `Lane` y `onAsphalt` no la veía, aunque la tesela la sigue dibujando como asfalto.
- **Arreglo en código**: `TrafficSimulation` construye ahora un índice espacial (`roadGrid`) con **todas** las calles de clase vehicular de la red cargada, tengan o no carril en el grafo dirigido, usando su geometría real y su semiancho (`widthM` o `ASPHALT_WIDTH_M[cls]`, menos 0.1 m de margen). `onAsphalt` consulta ese índice. Además el tramo libre de banqueta se muestrea cada **0.5 m**; si no hay al menos 4 m libres, la persona no se coloca (`active = false` y se reintenta al mover la cámara). La tolerancia de la prueba (`half - 0.6`) no se tocó.
- **Aspecto**: dos `InstancedMesh` (cuerpo y cabeza) con ropa y tonos de piel variados; altura base 1.52 m por escala `1.05` a `1.19` (media ~1.70 m); bobbing vertical proporcional al paso (`±3.2 cm` máximo).
- **Comportamiento**: caminan con vaivén suave dentro de su tramo libre o entre puntos interiores verificados del polígono del Zócalo; si salen del radio o cambia la cámara, se reubican en fuentes cercanas sin aparecer a menos de 62 m cuando no es el primer llenado.

## 5. Eficiencia, altura de terreno y reglas de parada

- **Visible desde zoom 16.2 en 3D** (`TRAFFIC_MIN_ZOOM = 16.2` y `mode3d === true`). `shouldRenderTraffic` y `computeActive` solo usan `ready`, `is3d`/`mode3d` y el zoom; nunca proyectan un punto origen.
- **Animación con `map.triggerRepaint()` a un máximo de 30 fps**: el avance de la simulación y la escritura de matrices se limita a `FRAME_INTERVAL_MS = 1000/30`; se detiene por completo (sin `step`, sin `triggerRepaint` y sin reescritura continua) con zoom `< 16.2`, modo 2D, pestaña oculta, pausa (`setPlaying(false)` o evento `atlas-life` con `detail: false`) y `prefers-reduced-motion: reduce`. Con el mapa quieto y **Vida** apagada no se dibuja ningún cuadro.
- **Cero allocations por frame en rutas calientes**: `sim.step` y `updateCamera` no crean arreglos ni objetos; se usan `Int32Array`/`Float32Array` preasignados, sellos de conteo y listas enlazadas por carril. La prueba estática revisa que el cuerpo de `step` no contenga `new Float32Array`, `new Int32Array`, `Array.from`, `.map(` ni `.push(`.
- **CPU**: la prueba sobre datos reales verifica `< 2 ms` por paso de simulación y por tick completo de la capa.
- **Altura de terreno**: se consulta `map.queryTerrainElevation` y se cachea por vértice de polilínea en `lane.absElev` (`Float32Array` con centinela `UNKNOWN_ELEV`), refrescada en `idle` y `terrain` y con presupuesto acotado al reciclar. En render se interpola por segmento y se resta `originElev`; si el terreno está apagado, usa altura local 0.

## 6. API pública e integración

Constructor y métodos solicitados:

```ts
new Traffic3DLayer(map: MaplibreMap, mercatorCoordinate: typeof MercatorCoordinate)
layer.setMode3D(is3d: boolean): void
layer.setPlaying(playing: boolean): void
layer.isPlaying(): boolean
```

También expone `id` (`traffic-3d`), `type` (`custom`), `renderingMode` (`3d`), `onAdd`, `onRemove`, `setDetailEnabled`, `handleCameraChange`, `handleIdle`, `handleTerrainChange`, `isReady`, `isFailed`, `retryIfFailed` y `getRenderState`. Se integra en `src/extras.ts` (`installExtras`) y escucha el evento global:

```ts
window.dispatchEvent(new CustomEvent('atlas-life', { detail: false })); // pausa total
window.dispatchEvent(new CustomEvent('atlas-life', { detail: true }));  // reanudar
```

El botón `Vida` de la interfaz despacha ese evento; el estado inicial respeta `prefers-reduced-motion`. `onRemove`/`dispose` elimina listeners de mapa, ventana, documento y `MediaQueryList`, y libera geometrías, materiales, mallas y renderer.

## 7. Pruebas y verificación

Archivo `tests/traffic.test.ts` (**31 pruebas, todas en verde**). Se reactivaron las tres pruebas que estaban en espera:

1. `mantiene posiciones sobre offset derecho y sin solapamiento en calles compartidas con BinniBus`: verifica offset derecho, ausencia de solapes, transferencias entre aristas, fundido monótono en callejones y que **todo camión** esté en una lane con su ruta; admite autos en calles con ruta.
2. `zoom 18.9 en el Zócalo [-96.7253, 17.0606]`: simula un salto de cámara al Zócalo y 15 s a 30 Hz. Medido con semilla 20261224 en esta corrida: **7 a 20 vehículos** en el frustum (rango de prueba 5 a 24), **59% a 61%** de los activos a menos de 350 m (rango 54% a 66%), `<= 260` vehículos, **5 camiones BinniBus** (rango 3 a 6) y **190 peatones** a menos de 300 m (rango 120 a 200, tope del pool), bobbing de `±3.2 cm`, ropa variada, todos los peatones dentro de polígono o sobre banqueta y 0 solapes. Los rangos se justifican con esos valores medidos, no con los de otro escenario.
3. `ningún peatón camina por el asfalto, tampoco en calles angostas del centro`: recorre seis rondas de pasos en tres cámaras del centro, barrio norte y poniente de Oaxaca y comprueba con la tolerancia original `half - 0.6` que ningún peatón de sendero queda dentro del asfalto de ninguna calle vehicular.

Prueba nueva:

- `todo camión circula en una calle que tiene su ruta, con el color y la longitud de esa ruta`: simula 900 pasos en el Zócalo, toma muestras de todos los camiones activos y comprueba que cada uno tenga `routeIndex` válido, que su calle y su lane contengan esa ruta, que el asfalto de la calle sea de al menos 4.0 m y que `2 * lane.laneOffset >= 2.0 m` (así no se enciman dos camiones en sentidos opuestos), que su longitud sea 12 m en `RT-` o 9.3 m en las demás, y que su color RGB lineal sea exactamente el `colour` de su ruta en OSM.

Otras pruebas relevantes de la suite: tabla de 28 rutas en `zonas.json`, solo índices de ruta por calle, primera vista en una zona, presupuesto de 16 KB por zona, red real dentro de Oaxaca sin calles inventadas, 60 a 150 triángulos por vehículo con normales y winding consistentes, bus de cuerpo único con color de ruta por `instanceColor`, taxis amarillos, 7 draw calls (`<= 8`), determinismo con semilla fija, reciclado sin apariciones a menos de 60 m, parada total al pausar o alejar el zoom, e integración de la capa con `fetch` simulado.

Comandos ejecutados en esta corrida:

```sh
pnpm test
pnpm build
node scripts/size-report.mjs dist
```

- `pnpm test`: 26 archivos, **237 pruebas pasadas, 23 en espera** (las 23 restantes son de otras tareas: aeropuerto, canchas, mobiliario, vuelos, orientación y colocación; tráfico ya no tiene pruebas en espera).
- `pnpm build`: correcto.
- `size-report`: JS inicial **334,547 B (326.7 KiB)** de 337,920 B (330 KiB), 99.0%; primera vista de datos 595,589 B (581.6 KiB) de 1,258,291 B (1,228.8 KiB), 47.3%. El único fallo del reporte es `no GLB assets found`, que corresponde a otra tarea y no a tráfico.
- `pipeline/build_traffic.py` ejecutado dos veces seguidas produjo los mismos bytes en `public/data/vida/` (mismo hash SHA-256 del conjunto de archivos y `diff -rq` vacío).