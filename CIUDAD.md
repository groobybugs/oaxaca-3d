# Ciudad completa con fachadas texturizadas en streaming (`CityChunks`)

Describe el modo de fachadas 3D para toda Oaxaca de Juárez con `CityChunksLayer` (`src/cityChunks.ts`). Usa las teselas vectoriales z16 de `public/data/city.pmtiles` (con `extent` `4096` y compresión gzip, según `DATA.md`), sin dependencias nuevas y sin red externa. Los conteos de edificios, calles y parques se leen de `public/data/info.json`. Los estilos de muro y techo son recreaciones del proyecto, no un levantamiento de fachada por fachada.

## Qué cubre cada capa

| Capa / fuente | Qué dibuja | Cuándo |
| --- | --- | --- |
| `district-3d` (`src/district.ts`) | Distrito del centro definido por `buildings` de `public/data/centro.json` (excluye siempre `hitoCentral.edificioId` de `ciudad.json`) | 3D, Fachadas (`detailEnabled`), `ready` (malla construida con al menos un edificio válido de `centro.json`), `zoom >= 16` (`DISTRICT_MIN_ZOOM`), centro a `<= 1350` m (`DISTRICT_NEAR_PLAZA_METERS`) del `origin` de `centro.json` y `inView` geográfico con `map.getBounds()` más `pad` de `0.0045` grados. |
| `city-chunks-3d` (`src/cityChunks.ts`) | Edificios z16 de toda la ciudad **excepto** los IDs de `public/data/centro.json`, `CHUNK_CLOCK_ID` (`173079`) y los `edificiosTapados` declarados en `ciudad.json` (`modelos`), pasados como `excludedIds` en `src/map.ts` | 3D (`mode3d`), Fachadas (`detailEnabled`) y `zoom >= 16` (`CITY_MIN_ZOOM`), sin límite de radio al centro (`isActive`). |
| `buildings-3d` (`src/style.ts`, `src/farFacades.ts`) | Extrusión base de MapLibre sobre la capa `buildings` | Siempre disponible como respaldo. Solo se marcan con estado `covered` los IDs cuya malla 3D ya está visible o cargada (distrito activo, bloques visibles, modelos con `edificiosTapados` y hito central con GLB cargado). En modo Fachadas pinta texturas lejanas por `id % 8`; en Alturas pinta por `source` de altura. |
| `landmarks-3d` (`src/models3d.ts`) | Modelos GLB de lugares con `model: true` en `public/landmarks/index.json` | Cuando el lugar tiene `model: true` en `public/landmarks/index.json` y su GLB carga sin error. |
| `vegetation-3d` (`src/vegetation.ts`) | Vegetación existente | Se monta en `src/map.ts`. `CityChunksLayer` se inserta con `beforeId` igual a `vegetation-3d` cuando esa capa ya existe, quedando entre `district-3d` y `vegetation-3d`. |

Los IDs de `public/data/centro.json`, los `edificiosTapados` declarados y `CHUNK_CLOCK_ID` no se generan en `CityChunks` y tampoco los devuelve `getHiddenIds()`. Así Centro tiene prioridad sobre sus propios edificios y ningún ID se dibuja dos veces en las mallas de ambas capas. En `src/map.ts` (`coveredSlices`), los IDs de Centro solo se ocultan de `buildings-3d` cuando el distrito está realmente activo y dibujado (`st.drawn && st.active && detailEnabled && is3d`). Si `public/data/centro.json` no aporta edificios válidos (`extractBuildingIds` da `[]`), la lista de exclusión tomada de ese archivo es `[]` (y si la lectura falla también se usa `[]` con `.catch`, `src/cityChunks.ts:305`), `District3DLayer` termina en fallo explícito (`src/district.ts:464-470`) y `CityChunks` construye todos los edificios z16 que ve salvo `CHUNK_CLOCK_ID` y los `edificiosTapados` de `ciudad.json`.

## Archivos propios del streaming

- `src/chunkMath.ts`: matemática pura sin DOM: decodificador MVT propio, proyección Mercator local respecto a `origin`, recorte a cuadrado de tesela, dueño único y fusión entre costuras (`computeOwnedBuildings`), selección por distancia (`selectCameraTiles`), LOD (`lodForDistance`), planificador de presupuesto/LRU (`ChunkStreamPlanner`) y estados de ocultamiento (`getHiddenIds`).
- `src/chunkWorker.ts`: module Web Worker. Crea el archivo PMTiles con `openArchive` (`src/archive.ts`, que extiende `FetchSource` con peticiones HTTP Range y `AbortSignal`), descarga teselas `z16` con `getZxy`, descomprime gzip con `DecompressionStream('gzip')` cuando los bytes llevan cabecera gzip, decodifica MVT, recorta y fusiona geometría pura y transfiere los buffers numéricos de 32 bits con `postMessage(msg, transfer)`.
- `src/cityChunks.ts`: `CityChunksLayer` (`CustomLayerInterface` con `renderingMode: '3d'`), ciclo de vida GPU, subida incremental, terreno DEM incremental, bloques guardados fuera de vista y `hitTest` para popups.
- `src/archive.ts`: `RangeSource` extiende `FetchSource` y cambia `this.url` a `<base>?r=<offset>-<length>` en cada `getBytes` para evitar que el navegador serialice los rangos de una sola URL. Conserva `getKey()` igual a `base` para que mapa y worker compartan la caché de `PMTiles`.
- `src/districtGeometry.ts`: núcleo geométrico puro reutilizable en Worker (`buildGeometryData`) sin DOM. `buildDistrictGeometry` conserva su salida con `BufferGeometry` para el distrito. Soporta múltiples polígonos (`polygons`) por edificio, LOD (`detail`), exclusión de IDs (`excludeIds`) y selección de acabados por uso (`buildUseStyleMap`) y huella.
- `src/district.ts`: `collectHiddenBuildingIds` y `SharedFacadeRuntime` (un único `createFinishes` y un único `WebGLRenderer` compartidos entre distrito y `CityChunks` mediante `WeakMap` por mapa y conteo de referencias). `shouldRenderDistrict` y `computeActive` mantienen el `inView` geográfico.
- `src/farFacades.ts`: patrones de fachada lejana (`farWallPatternExpression`, `farRoofPatternExpression`), modo Fachadas o Alturas (`setFarFacadesMode`) y `unlessCovered`.
- `src/map.ts`: monta `District3DLayer`, `CityChunksLayer` (cargada con `import('./cityChunks')` diferido) y `Vegetation3DLayer`, sincroniza los edificios planos con estado `covered`, atiende clics (`district.hitTest` y `cityChunks.hitTest`) y propaga 2D/3D, Fachadas/Alturas y `retryAll`.

El origen local de `CityChunks` es `DEFAULT_CHUNK_ORIGIN` (`src/chunkMath.ts`), igual a `origenes.plaza` de `ciudad.json` (`[-96.725343, 17.060595]`). `District3DLayer` parte de `DEFAULT_PLAZA_ORIGIN` (`CIUDAD.origenes.plaza`) y lo sustituye por `origin` de `public/data/centro.json` al cargar (`built.origin`).

## Por qué `@mapbox/vector-tile` y `pbf` no se importan

`@mapbox/vector-tile` y `pbf` no aparecen en `package.json`. Son paquetes transitivos que no resuelven desde la raíz del proyecto (`import.meta.resolve` lanza `ERR_MODULE_NOT_FOUND` para ambos). Por eso `chunkMath.ts` incluye un lector protobuf pequeño para MVT:

- Contenedor: `Tile.layers` (campo `3` del mensaje `Tile` en MVT, etiqueta `26` en varint porque `3` por `8` más wire type `2` da `26`).
- `Layer`: `name` (campo 1), `features` (2), `keys` (3), `values` (4), `extent` (5, por defecto `4096`).
- `Feature`: `id` (1), `tags` (2, empaquetados o no), `type` (3, acepta `3` que es `POLYGON`) y `geometry` (4, empaquetada o no).
- `Value`: `string`, `float`, `double`, `int`, `uint`, `sint` (zigzag) y `bool`. Geometría con comandos `MoveTo` (1), `LineTo` (2) y `ClosePath` (7) con conteo y zigzag, y clasificación de anillos por área firmada equivalente a `classifyRings`.
- Solo procesa la capa `buildings` con `id` entero y `type === 3`. Si `h` falta, no es finito o es `<= 0`, usa `6` como valor de respaldo para la malla; si `source` falta usa `estimated`. (Las extrusiones base de `src/style.ts` tienen su propia expresión de respaldo.)
- Tolera truncamiento sin tumbar al worker: si se corta el contenedor conserva lo ya decodificado (`break`), si se corrompe una capa la salta y si se corrompe una feature la omite para que siga visible su extrusión plana.

No se añadió ninguna dependencia a `package.json`.

## Dueño único y fusión sin medias piezas ni solapes

1. **Recorte por tesela:** cada anillo MVT (que trae buffer alrededor de la tesela) se recorta en `clipRingToTileSquare` contra el cuadrado `[0, extent] x [0, extent]` (Sutherland-Hodgman contra los cuatro ejes con tolerancia `eps` de `1e-6` y limitado final a `[0, extent]`), y luego se limpia y se pasa a metros locales (`tilePxToLocalMeters`). Los fragmentos de teselas vecinas no se solapan en su interior.
2. **Vecindario 3x3 en worker:** para construir la tesela `T`, el worker obtiene y decodifica su vecindario `CITY_NEIGHBOR_RADIUS` (`1`, o sea 3x3 dentro del mundo de teselas). Usa una caché LRU compartida de teselas ya decodificadas (`settledTiles`, tope `MAX_SETTLED_TILES` de `96`) y otra de peticiones en curso (`pendingTiles`) con `Promise` deduplicada, `AbortController` y conteo de referencias (`refs`). Al salir un trabajo se decrementa `refs` y solo se aborta el fetch subyacente si queda en `0` y aún no terminó.
3. **Dueño determinista:** en `computeOwnedBuildings`, para cada ID presente en la tesela central se agrupan los fragmentos de la ventana 3x3 sin repetir objetos y gana el fragmento de **mayor área** (diferencia mayor que `1e-9` m²); en empate gana menor `tileX` y luego menor `tileY`. Solo construye el edificio la tesela del fragmento ganador. Para huellas que caben en un bloque 3x3 (lado menor que una tesela z16: unos `585` m a la latitud del origen de Oaxaca), toda tesela que toca el edificio ve el mismo conjunto completo de fragmentos y calcula el mismo ganador.
4. **Exclusiones y limpieza previa (`buildTileFragments`):** se omiten `CHUNK_CLOCK_ID` y los `excludedIds` antes de recortar. Un hueco recortado se descarta si tiene menos de 3 puntos, si toca la arista del cuadrado (`touchesSquareEdge` con margen de `1.5` unidades MVT) o si su primer punto cae fuera del anillo exterior. Un polígono resultante con área neta menor que `0.35` m² se omite. Esto evita pasar anillos degenerados a la triangulación y huecos cortados a medias.
5. **Fusión completa:** la tesela dueña recibe **todos** los fragmentos del edificio en la ventana (`polygons` concatenados y ordenados por área descendente) y los extruye juntos (`polygons` en `districtGeometry.ts`). El resultado es un ID una sola vez entre chunks y sin huecos por omisión del dueño. Entre fragmentos vecinos del mismo edificio pueden quedar caras internas coincidentes con normales opuestas, ocultas dentro del sólido.
6. **`spans` y `polygons` por edificio:** los metadatos de cada edificio en la respuesta del worker guardan `spans` (rangos `start`/`count` de vértices por tipo y bucket, acumulados sobre todos sus fragmentos) y sus `polygons` reales. `spans` se usa en el hilo principal para desplazar solo los vértices de ese edificio (`applyBuildingOffsetDelta`), y `polygons` para `hitTest`.

## Presupuesto, LOD, LRU y trabajo en hilo principal

- Presupuesto (`src/chunkMath.ts`): objetivo **`12` bloques deseados** (`CITY_TARGET_CHUNKS = 12`), con límite de configuración entre **`9` y `16`** (`CITY_MIN_CHUNKS` y `CITY_MAX_CHUNKS`), máximo de **`16` registros vivos** en el planificador (`maxAlive`, que incluye los que están en `loading`, `ready`, `preparing`, `active` o guardados: `noteLoadStarted` rechaza si `records.size >= maxAlive`) y **`1,500,000` triángulos GPU** (`CITY_MAX_TRIANGLES = 1_500_000`, contando registros con triángulos asignados en `tryAdmit`).
- Candidatos y prioridad: `selectCameraTiles` toma el anillo 3x3 de la tesela del centro de cámara y las teselas z16 que tocan el viewport expandido un `12 %` por lado (con tope de ventana de 16 por 16 teselas), y devuelve hasta `CITY_MAX_CHUNKS` candidatas ordenadas por `distM` (`distanceToTileMeters`: distancia euclidiana en metros al rectángulo de la tesela, `0` si el centro cae dentro), luego distancia al centro de la tesela, `y` y `x`. `planner.setViewport` recorta esa lista a `targetCount` (12 deseados).
- LOD (`lodForDistance`, `CITY_NEAR_RADIUS_M = 380`):
  - **Cercano** (`distM <= 380` m por defecto): `detail: true`, con muros, AO en color de vértice, pretiles y props de azotea, más losa de techo.
  - **Lejano** (`distM > 380` m): `detail: false`, con muros y losas planas de azotea, sin pretiles y con `props` nulo.
  - Ambos se construyen en `src/chunkWorker.ts` con `includeShadow: false`, así que ninguno genera malla de sombra de contacto. En el worker los buffers usan `roofLift` `0.08` m, `wallOutset` `0.06` m y `minHeight` `2.6` m.
  - Cuando un chunk lejano ya activo entra en el radio cercano (`distM <= nearRadiusM`) se pide su versión `near` (`upgradeLoads` / `upgradeQueue`) sin apagar el lejano. En `tryUpgradeOne` se construye la versión cercana, se aplican antes de subir los mismos desplazamientos de altura copiados por ID de edificio, se sustituyen los meshes en el grupo en el mismo paso y luego se encola refinamiento de relieve. No hay downgrades de `near` a `far` por movimiento.
- Cola de cargas: hasta `4` a la vez (`maxConcurrentLoads` por defecto `4`, mínimo `1`). Cuando una carga termina o falla se pide la siguiente aunque la cámara no se mueva (hay backoff por clave en `retryAfter` tras fallo).
- LRU: `lastUsed` se refresca en chunks deseados (`setViewport`). Víctimas de `selectLruEvictions`: primero las que no están deseadas, luego `lastUsed` más antiguo, con desempate por mayor `distanceM`, sin tocar `protectKeys`. `parkedToDrop` solo suelta bloques fuera de deseo cuando faltan bloques deseados y no caben bajo `maxAlive`. `tryAdmit` protege el bloque que entra (y los de `protect`) mientras libera lugar o triángulos.
- Hilo principal acotado (`render` en `src/cityChunks.ts`):
  - Decodificación, recorte, fusión y construcción de buffers ocurren en el Worker.
  - **Como máximo 1 chunk subido o intercambiado por frame, nunca ambos**: si `readyQueue` tiene elementos corre `tryUploadOne`; si no, corre `tryUpgradeOne` desde `upgradeQueue`. Al subir desde `readyQueue` se ordena por `distanceM`, se intenta `tryAdmit` soltando antes las víctimas necesarias y se envuelven los typed arrays con `BufferAttribute` sin copiar sus datos.
  - La caja de cada bloque sale de sus límites y cotas (`fitBounds`) sin recorrer vértices. `m.frustumCulled` queda en `false` en el primer dibujo (`renderedOnce`) para que sus datos lleguen a la GPU aunque el bloque esté detrás de la cámara, y en `true` después para que Three.js descarte los que quedan fuera de cámara.
  - Disposición acotada por frame: hasta `18` geometrías por cuadro desde `disposeQueue` (`splice(0, 18)`).
  - Alturas por terreno acotadas por tiempo y número de consultas por frame (`ELEV_BATCH_MOVING`: `1.8` ms y `96` consultas en movimiento; `ELEV_BATCH_STILL`: `10` ms y `1200` consultas con cámara quieta, con mínimos de 16 o 12 consultas antes de cortar por tiempo). Procesa a lo sumo un chunk de preparación inicial y un chunk de refinamiento por frame, aplicando `addUpdateRange` y `needsUpdate` en los atributos modificados.
  - **Sin bucles perpetuos por costumbre:** solo se llama `map.triggerRepaint()` al final del frame si hubo progreso real (subida, intercambio, lote de alturas con cambios, entrada o salida), si quedan geometrías en `disposeQueue` o si `refineQueue` tiene pendientes. Las respuestas del worker también despiertan al mapa bajo demanda.

## Sin parpadeo ni huecos en `buildings-3d`

Un edificio plano cubierto por una malla lleva el estado `covered` (`setFeatureState` y `removeFeatureState` en `syncCoveredBuildings` de `src/map.ts`). La expresión `unlessCovered` (`src/farFacades.ts`) eleva `fill-extrusion-base` y `fill-extrusion-height` a `1e6` m cuando `covered` es `true`, dejando la extrusión fuera de vista. Se usa estado de feature en vez de `setFilter` para que MapLibre no rehaga ni recargue sus teselas guardadas.

1. **Ocultar después de visible:**
   - Un chunk recién subido espera en CPU (`readyQueue`) a que `tryAdmit` confirme que cabe bajo los límites duros, soltando antes los que hagan falta.
   - Con relieve activo, las alturas iniciales se calculan en lotes incrementales **antes** de añadir sus meshes a la escena (fase `preparing`), mientras la extrusión plana sigue visible. Sin relieve (`!this.map.getTerrain()`), se añade a la escena en el mismo frame de subida (`tryUploadOne`).
   - En `render()` entra a lo sumo un bloque por cuadro (`nextToShow`) y sale a lo sumo uno (`nextToHide`). Tras un `renderScene` con éxito se llama `planner.setVisible` y solo entonces `getHiddenIds()` devuelve los `coveredIds` de los registros con `visible === true` (`getHiddenIds` filtra además `neverHideIds`).
   - La malla de `CityChunks` envuelve ligeramente la extrusión plana (`minHeight` `2.6` m, `roofLift` `0.08` m, `wallOutset` `0.06` m) para reducir z-fighting en el cuadro en que coinciden.
2. **Guardar en vez de tirar:**
   - Al salir de la vista deseada, al bajar de z16, o al pasar a 2D o a «Alturas», los bloques activos salen de escena uno por cuadro (`nextToHide`): el que sale se sigue dibujando en el cuadro en que su plano se restaura. Los que estaban en `loading` o `ready` y dejan de ser deseados se descartan directamente (`dropChunk` en `refreshCameraPlan`).
   - La malla guardada se queda en memoria bajo los mismos límites. Al volver a ser deseada se vuelve a dibujar desde memoria, sin red, sin worker y sin subirla otra vez.
   - Solo se sueltan los guardados más antiguos cuando hacen falta su lugar o sus triángulos (`parkedToDrop` o `tryAdmit`).
3. **Alturas al volver y al llegar relieve:** un bloque guardado al que le llegó otra generación de relieve (`settledGen !== terrainGen`) se encola para refinamiento incremental al volver a ser deseado.
4. **Popups de clic:** `handleMapClick` (`src/map.ts`) primero busca puntos de lugares, luego un edificio de `buildings-3d` que no tenga `state.covered`, y si no cae en `district.hitTest` y después en `cityChunks.hitTest`. Este último filtra bundles en escena (`groupAdded`), aplica margen de caja y comprueba `pointInFootprint` sobre `polygons` (respeta huecos), abriendo el mismo popup con `h` y `source`.

## Relieve (`queryTerrainElevation`)

Protocolo local y activación del DEM (`src/terrain.ts`, `src/data.ts`, `src/map.ts`):

- Se registra con `maplibregl.addProtocol` el protocolo `DEM_PROTOCOL`, que vale `CIUDAD.teselas.protocoloDem` (`atlas-dem` en `ciudad.json`), en `registerAtlasProtocols`. Las fuentes `raster-dem` (`buildDemSource`) usan URLs `atlas-dem://{z}/{x}/{y}.png` con `encoding` `terrarium`, `tileSize` `256` y `minzoom`/`maxzoom` de `public/data/info.json`, y el terreno se aplica con `exaggeration` `1` en `setTerrain`.
- `demTileHandler` solo pide el WebP local `data/dem/{z}/{x}/{y}.webp` si el zoom está dentro de `[minzoom, maxzoom]` y `tileIntersectsBbox` es verdadero respecto al `bbox`. Fuera de esa ventana, o si la respuesta local no es correcta (`!res.ok`), devuelve una tesela PNG neutra plana a la cota de referencia `fallbackElevation` (medida en `probeDem`), evitando errores de descarga hacia MapLibre.
- Antes de activar el terreno, `probeDem` descarga la tesela `minzoom` del centro inicial de foco y decodifica su píxel central con la fórmula Terrarium (`R*256 + G + B/256 - 32768`). Solo si la prueba tiene éxito `refreshDem` llama a `applyTerrain(true, ...)`. Con `exaggeration` `1` MapLibre suma la cota del DEM una sola vez y `fill-extrusion-base` de `buildings-3d` queda en `0` cuando el edificio no está cubierto (`src/style.ts`).

- Con relieve apagado (`!terrainOn`), el desplazamiento vertical del vértice es `0` (coincide con `buildings-3d` a base `0`).
- Con relieve encendido, `renderScene` se llama con `originElev = 0` y cada edificio desplaza sus vértices por `E * cos(lat0) / cos(latEdificio)`, donde `E` es la cota elegida a partir de `map.queryTerrainElevation(b.centroidLngLat)` y `lat0` es la latitud de `this.origin` (el origen de `CityChunks`). Así la coordenada Mercator `z` del vértice equivale a la cota `E` a la latitud del edificio y no solo en el origen.
- En `queryTerrainElevation` puede devolver `null` o `0` cuando aún no hay tesela cargada (el código solo toma `q` como cota propia si `q !== null && q > 0`). En ese caso usa la última cota conocida del edificio (`elevKnown`) o una cota de respaldo tomada del origen (`queryTerrainElevation(this.origin)`), del centro (`getCenterElevation()`) o `0`.
- El evento `terrain` incrementa `terrainGen`, vacía `refineQueue` y vuelve a encolar todos los bloques que ya están en escena (`groupAdded`). En `src/map.ts` se emite `terrain` al llegar la primera tesela del DEM con cota disponible (`sourcedata` con `seated` aún en falso) y de nuevo en `idle` cuando entraron teselas de relieve nuevas (`finerRelief` y relieve activo), sin reemitirlo en cada `idle` posterior.

## Pruebas y verificación

Archivos: `tests/cityChunks.test.ts` y `tests/district.test.ts`. Combinan casos sintéticos con lectura de `public/data/city.pmtiles` real desde disco mediante `pmtiles`.

En `tests/cityChunks.test.ts`:

- Decoder MVT con datos sintéticos: Polygon con hueco, MultiPolygon en dos exteriores, valores double/float y tags empaquetados o no, y tolerancia a entrada vacía o con bytes truncados/corruptos.
- Lectura de `public/data/city.pmtiles` real con `pmtiles` en Node: cabecera MVT con `minZoom` 12 y `maxZoom` 16; las teselas z16 `15159/29615` y `15158/29615` decodifican `678` y `1317` features con `extent` `4096`, IDs enteros únicos dentro de cada tesela, `h > 0` y `source` válido, y más de 10 IDs compartidos entre ambas. Verifica además que `CHUNK_CLOCK_ID` está en la tesela z16 que contiene `DEFAULT_CHUNK_ORIGIN`.
- La comparación de posiciones y áreas contra `public/data/centro.json` está marcada `it.skip` en el código (`tests/cityChunks.test.ts:278`); cuando se habilita, exige al menos 5 edificios de `centro.json` comparables con sus fragmentos de `city.pmtiles`.
- `extractBuildingIds` devuelve IDs enteros únicos y ordenados, y `[]` ante entrada nula.
- Dueño único: rectángulo sintético partido entre dos teselas (un dueño, área completa sin solape) y prueba real en ventana 7x7 de teselas z16 alrededor de `DEFAULT_CHUNK_ORIGIN`: 25 teselas interiores de 5x5 como dueñas con vecindarios 5x5 propios, cero IDs duplicados entre dueñas, todos los IDs del 3x3 interior cubiertos exactamente una vez (más de 500 instancias contadas), más de 30 IDs en dos o más teselas y más de 20 comprobaciones de fusión con área del dueño mayor o igual a su mayor fragmento y suma de áreas de polígonos consistente.
- `clipRingToTileSquare` recorta buffers MVT negativos o mayores que `extent` con limitado a `[0, extent]`.
- Malla sobre edificio multipolígono fusionado conserva el área de losa y devuelve typed arrays transferibles.
- LOD `near` frente a `far`, prioridad por distancia, límites LRU de `maxAlive` y `1_500_000` triángulos, ocultamiento solo tras dibujar, bloques guardados que vuelven sin otra carga y se sueltan por antigüedad cuando falta lugar, y `neverHideIds` respetado.
- Integración real de `src/chunkWorker.ts` en Node con `self` y `fetch` simulados sirviendo HTTP `206` por cabecera `Range` (con `Content-Range`, `ETag` y URL con `?r=`) desde `public/data/city.pmtiles` real (teselas gzip que el worker descomprime) y latencia de `6` ms en rangos de datos para probar cancelación: mensajes `init`, `build`, `cancel` y `dispose`; respuestas `far` sin `props` y `near` con `props` y más triángulos, con los mismos `coveredIds` y sin IDs excluidos; y cancelación en vuelo con respuesta `cancelled`.
- Cola de `CityChunksLayer`: con la cámara quieta pide todos los bloques deseados de cuatro en cuatro aunque alguna carga falle.

En `tests/district.test.ts`:

- Anillos limpios, `parseCentroData` que excluye `CLOCK_FEATURE_ID` (`173079`), conversión de metros locales a lngLat y viceversa, ejes `X` este, `Y` arriba y `Z` sur (`-north`) con huecos en azoteas.
- Fusión por variante de material, UVs contractuales (muro con repetición horizontal de `WALL_BAY_METERS = 3.3` m y vertical de `STOREY_METERS = 3.2` m desde `v` base 0; techo con `ROOF_REPEAT_METERS = 6` m), AO y pretiles/props, y `pointInFootprint` con huecos.
- `shouldRenderDistrict` solo en 3D, `z >= 16`, cerca de plaza y en vista; `chooseRoofVariant` y `chooseWallVariant` coherentes con las reglas de `src/districtGeometry.ts`.
- `collectHiddenBuildingIds` une distrito, bloques y hito sin duplicados (el hito solo se añade cuando `hideClock` es verdadero), `SharedFacadeRuntime` crea una sola vez `createFinishes` y un solo `WebGLRenderer` con ref-count, y `District3DLayer` mantiene `inView` geográfico con `getBounds` y `pad`.

Comandos desde la raíz del paquete:

```sh
pnpm test
pnpm typecheck
pnpm build
```

## Datos y atribución

- Huellas, `h` y `source`: `public/data/city.pmtiles` capa `buildings`. Fuentes: Overture Maps Foundation (ODbL), OpenStreetMap contributors (ODbL 1.0) y huellas propias del proyecto calculadas desde INEGI y Google (`DATA.md` y `public/data/info.json`). Todas las teselas de `city.pmtiles` pesan menos de `400,000` bytes gzip (`DATA.md` y `pipeline/validate_tiles.py`). Los estilos de uso público salen de `public/data/usos.json` (`src/districtGeometry.ts` `USE_WALL_STYLE_INDEX`).
- Relieve: DEM Terrarium local en `public/data/dem/` con fuente principal **INEGI MDE tipo terreno 1.5 m** (modelo de terreno DTM, no de superficie) y relleno de **Copernicus DEM GLO-30** corregido por diferencia mediana local fuera de la cobertura INEGI (`DATA.md` y `ciudad.json` `pipeline.relieve`).
- Alturas: `h` sigue la semántica de `DATA.md` (`measured` altura explícita en fuente, `floors` derivada de pisos, `inegi` superficie menos terreno, `google` modelo 2.5D de Google, `estimated` `3 m` por omisión). Las mallas usan convención local `Y` arriba y `Z = -north` igual que Centro.
- Límites conocidos: las teselas z16 cuantizan a `extent` `4096` (unos `14` cm por unidad a la latitud de Oaxaca, con teselas de unos `585` m de lado) y sufren simplificación y reparación geométrica al codificar (`DATA.md`), por lo que la fachada reproduce la huella de la tesela y no necesariamente la huella original sin cuantizar. Los huecos interiores que quedan junto a una línea de corte se omiten en ese fragmento de costura. Entre fragmentos vecinos del mismo edificio pueden existir caras internas coincidentes.

## Materiales y color de fachadas

Los materiales cercanos se crean en `src/finishes.ts` (`createFinishes`) como `MeshLambertMaterial` con textura procedural en canvas, `vertexColors: true` y `userData.finish` igual a la familia del estilo. Hay `15` estilos de muro (`WALL_STYLES`, índices 0 a 14) y `5` de techo (`ROOF_STYLES`). Los hex son aproximaciones de modelado, no colores oficiales medidos: existe un catálogo municipal de `39` colores, pero no está publicado.

Muros de `WALL_STYLES` (nombre interno, `base` y `trim` en hex):

| Índice | Nombre en `src/finishes.ts` | `base` | `trim` | Uso |
| --- | --- | --- | --- | --- |
| 0 | `blanco-cal-cantera-verde` | `#ede7d9` | `#7f8b7a` | vivienda común |
| 1 | `amarillo-ocre-cal` | `#ddc18b` | `#7f8b7a` | vivienda común |
| 2 | `rojo-oxido-balcon` | `#c5907b` | `#e6ddcc` | vivienda común |
| 3 | `azul-anil-deslavado` | `#a3bed1` | `#e9e1d1` | vivienda común |
| 4 | `amarillo-oro-balcon` | `#ddc68a` | `#7f8b7a` | vivienda común |
| 5 | `rosado-cal-cantera` | `#e5b7a9` | `#7f8b7a` | vivienda común |
| 6 | `azul-anil-balcon` | `#8cb1d0` | `#e9e1d1` | vivienda común |
| 7 | `ladrillo-aparente` | `#c6937c` | `#ddd4c0` | vivienda común |
| 8 | `block-aparente-balcon` | `#bebdb2` | `#dad4c6` | vivienda común |
| 9 | `verde-olivo-cal` | `#b2be8b` | `#e9e1d1` | vivienda común |
| 10 | `escuela-blanco-banda-verde` | `#f0efe7` | `#e0e5da` | `school` en `usos.json` |
| 11 | `salud-blanco-banda-celeste` | `#f2f5f5` | `#dfeaee` | `health` en `usos.json` |
| 12 | `comercio-paneles-gris` | `#d6d5cf` | `#c3c2ba` | `retail` en `usos.json` |
| 13 | `templo-cantera-verde` | `#8b9d87` | `#c4cbbb` | `worship` en `usos.json` |
| 14 | `gobierno-cantera-verde` | `#90a18a` | `#c8cec0` | `civic` en `usos.json` |

Los muros 13 y 14 llevan cantera verde como muro principal; los índices 0, 1 y 5 la usan en marcos (`trim` `#7f8b7a`). Los estilos 10 a 14 son lenguajes representativos por uso (sin texto, logotipos ni cruces, según la prueba correspondiente en `tests/uses.test.ts`). Techos (`ROOF_STYLES`): azotea de concreto cálido (0, `concrete`), teja de barro roja (1, `clay`), lámina galvanizada (2, `zinc`), impermeabilizante rojo (3, `membrane`) y azotea de concreto lavado (4, `gravel`).

Elección de muro cercano (`chooseWallVariant` en `src/districtGeometry.ts`):

1. Si el edificio está en el mapa de `usos.json` (`buildUseStyleMap`), usa el estilo de su grupo (10 a 14).
2. Si no, y tiene más de 5 pisos (`h / STOREY_METERS > 5`, con `STOREY_METERS` de `3.2` m), elige entre los muros sobrios de los índices 0 a 9 según `isSoberWall` y `SOBER_FINISH` (con los `finish` de `WALL_STYLES` en `src/finishes.ts` son los índices 4, 6, 7, 8 y 9).
3. En los demás casos elige de forma determinista por `id` dentro de `NEAR_WALLS_BY_FAR[Math.abs(id) % 8]`, para que el edificio no cambie de familia al acercarse.

Lejano (`pipeline/far_textures.py` y `src/farFacades.ts`): 8 muros y 4 techos de `64` px (`SIZE = 64`, generados en PNG y servidos como WebP según `FAR_TEXTURE_FILES`; detalle en `LEJOS.md`). `farWallPatternExpression` hace `match` directo de `id % 8` con los IDs de `FAR_WALL_IMAGE_IDS` y `NEAR_WALLS_BY_FAR` empareja cada uno con los muros cercanos de su familia:

| `id % 8` | Textura lejana | Cercana(s) del paso 3 |
| --- | --- | --- |
| 0 | `far-wall-ivory` | `blanco-cal-cantera-verde` (0) |
| 1 | `far-wall-sand` | `amarillo-ocre-cal` (1) |
| 2 | `far-wall-terracotta` | `rojo-oxido-balcon` (2) o `ladrillo-aparente` (7) |
| 3 | `far-wall-pink` | `rosado-cal-cantera` (5) |
| 4 | `far-wall-yellow` | `amarillo-oro-balcon` (4) |
| 5 | `far-wall-blue` | `azul-anil-balcon` (6) o `azul-anil-deslavado` (3) |
| 6 | `far-wall-sage` | `verde-olivo-cal` (9) |
| 7 | `far-wall-block` | `block-aparente-balcon` (8) |

Techos lejanos y cercanos comparten familia por `Math.abs(id) % 8`, con salvedades por uso o área en el cercano:

- **Lejano** (`farRoofPatternExpression`, sobre `FAR_ROOF_IMAGE_IDS`): `id % 8` en `{0, 3, 6}` usa `far-roof-concrete`; `1` usa `far-roof-waterproofing`; `5` usa `far-roof-zinc`; el resto (`2`, `4`, `7`, por valor de salida del `match`) usa `far-roof-membrane`. Proporciones: `6/8` claros (concreto o membrana), `1/8` impermeabilizante rojo y `1/8` lámina.
- **Cercano** (`chooseRoofVariant`): toma `far = Math.abs(id) % 8`. Si `far === 5` elige categoría `zinc` (índice 2). Si `far === 1` elige `membrane` (índice 3), salvo en huellas con área menor de `300` m² donde un sorteo determinista sembrado por `id` elige `clay` (teja de barro, índice 1) la mitad de las veces. Para los demás valores de `far` usa `light` (índices 0 y 4); si el área es mayor de `800` m² restringe a `concreteIdx`, que con los `finish` de `ROOF_STYLES` en `src/finishes.ts` es solo el índice 0 (`isConcreteRoof` excluye `gravel` del índice 4).
- La distribución resultante es aproximadamente `3/4` techos claros, `1/8` de familia roja (impermeabilizante y, solo en techos pequeños, teja) y `1/8` de lámina, como comprueba `tests/district.test.ts`. Es una recreación: no hay censo publicado de azoteas de Oaxaca.

## Glifos locales

`buildBaseStyle` en `src/style.ts` no incluye la propiedad `glyphs`, por lo que MapLibre no consulta servidores de glifos y rasteriza los caracteres localmente con TinySDF. Los textos del estilo usan los alias tipográficos `Manrope Regular` y `Source Serif Semibold`, declarados con `@font-face` en `src/styles.css` sobre los archivos variables `.woff2` de `@fontsource-variable/manrope` y `@fontsource-variable/source-serif-4` (`package.json`). El estilo define `light` con color cálido en `src/style.ts`.
