# `ciudad.json`

`ciudad.json` en la raíz junta las constantes y textos de la ciudad. El visor importa solo los campos que usa
(`src/ciudad.ts`); la sección `pipeline` la leen únicamente los scripts de Python y **no** entra al paquete web.
Los orígenes locales se guardan separados aunque hoy tengan el mismo valor: cada uno fija la proyección de una capa
distinta y unirlos movería sus datos.

## Ciudad, encuadre y textos

| Campo | Qué es | Quién lo lee | Cómo se obtiene para otra ciudad |
|---|---|---|---|
| `id` | Clave corta sin espacios de la ciudad | `build_tiles.py` (`<id>-city`), `build_surfaces.py` (`<id>-superficies`), `build_airport.py` (`aeropuerto_<id>`) | Minúsculas sin acentos: `pachuca`, `oaxaca`. |
| `nombre` | Nombre corto visible | `index.html` vía `vite.config.ts`; `src/main.ts`, `src/map.ts`, `src/style.ts`; `CURL_UA` de `plaza.py`; metadatos de `build_green.py`, `build_ground.py`, `build_places.py`, `build_surfaces.py` | Nombre usual de la ciudad (`Pachuca`). |
| `nombreLargo` | Nombre completo | `vite.config.ts` (título y descripción); `src/main.ts` (atribución de reserva); `build_tiles.py` (descripción de metadatos) | Nombre oficial (`Pachuca de Soto`). |
| `estado` | Estado o entidad | `vite.config.ts` (antetítulo y meta descripción) | `Hidalgo`, `Oaxaca`. |
| `marcaSubtitulo` | Línea bajo la marca | `vite.config.ts` (`index.html`) | Parte que sigue al nombre en la marca; en Pachuca, `de Soto`. |
| `bbox` | `[oeste, sur, este, norte]` | `src/data.ts` (`PILOT_BBOX`), `src/style.ts` (graticulado), `src/streets.ts` (origen y latitud por defecto); `build_dem.py`, `build_tiles.py`, `build_heights.py`, `overture_range.py`, `build_green.py`, `build_places.py`, `clearance.py`; `run_all.sh` (Overture y las cuatro consultas Overpass; Overpass se escribe en orden sur,oeste,norte,este) | Del contorno urbano que se quiera cubrir; en Pachuca `[-98.795, 20.05, -98.71, 20.155]`. |
| `centroInicial` | `[lon, lat]` de respaldo para cámara y escalas | `src/data.ts` (`PILOT_CENTER`), `src/streets.ts` (`groundPxPerMeter` y respaldo de cruces) | Centro del bbox o centro de la ciudad; la cámara inicial real sale de `hitoCentral`/`landmarks/index.json`. En Pachuca coincide con el centro del bbox. |
| `origenes.plaza` | Origen local de la plaza/distrito/chunks/vegetación | `src/chunkMath.ts` (`DEFAULT_CHUNK_ORIGIN`), `src/chunkWorker.ts`, `src/district.ts` (`DEFAULT_PLAZA_ORIGIN`), `src/treeGeometry.ts` (`VEGETATION_ORIGIN`), `pipeline/plaza.py` (proyección y consulta Overpass) | Centro de la plaza o del distrito histórico en `[lon, lat]`; en Pachuca el centroide del Reloj. |
| `origenes.region` | Origen local de capas de toda la ciudad | `src/courts.ts`, `src/furniture.ts`, `src/matches.ts`, `src/parkProps.ts`; `build_courts.py`, `build_furniture.py`, `build_green.py`, `build_ground.py`, `build_park_props.py`; centro de metadatos de `build_surfaces.py` | Un punto interior al bbox; en Pachuca `[-98.7525, 20.1175]`. |
| `origenes.trafico` | Origen local del tráfico y centro de teselas | `src/traffic.ts`, `pipeline/build_traffic.py`, centro de metadatos de `build_tiles.py` | Centro urbano de referencia para las calles; en Pachuca `[-98.7318, 20.1276]`. |
| `origenes.vuelos` | Origen local de vuelos | `src/flights.ts` | Punto de referencia del aeropuerto/zona de vuelos; en Pachuca `[-98.783, 20.0767]`. |
| `origenes.aeropuerto` | Origen local de las marcas del aeropuerto | `pipeline/build_airport.py` | Centro del aeródromo en `[lon, lat]`; en Pachuca `[-98.7825, 20.0765]`. |
| `origenes.holguras` | Origen local de la comprobación de holguras | `pipeline/clearance.py` (lo usan `build_courts.py`, `build_furniture.py`, `build_matches.py`, `build_green.py` y `check_placement.py`) | Centro del bbox o punto de control de colocación; en Pachuca `[-98.7525, 20.1025]`. |

## Hito central, transporte, modelos y plaza

| Campo | Qué es | Quién lo lee | Cómo se obtiene para otra ciudad |
|---|---|---|---|
| `hitoCentral.lugarId` | `id` del lugar en `public/landmarks/index.json` | `src/data.ts` (`pickFocusCenter`), `src/map.ts` (ocultar la huella plana cuando carga su GLB), `build_tiles.py` (semilla de lugar) | El `id` del lugar destacado del índice de hitos. |
| `hitoCentral.edificioId` | `id` numérico de la huella PMTiles que sustituye el modelo | `src/chunkMath.ts`, `src/chunkWorker.ts`, `src/cityChunks.ts`, `src/district.ts`, `src/districtGeometry.ts`, `src/style.ts`; `pipeline/centro.py` | El feature id de la capa `buildings` de `city.pmtiles` que corresponde al hito (en Pachuca `81099`). |
| `hitoCentral.centro` | `[lon, lat]` del hito | `src/style.ts` (`CLOCK_BUILDING_CENTROID`), `pipeline/centro.py` (origen), `pipeline/validate_tiles.py` (tesela por defecto) | Centroide del hito; en Pachuca `[-98.7318009, 20.1275717]`. |
| `hitoCentral.osmWayId` | `way` de OSM del hito | `pipeline/build_tiles.py` (semilla), `pipeline/plaza.py` (`osm_id` de las piezas de suelo), `pipeline/run_all.sh` (consulta Overpass) | `way` de OSM usado como hito central; en Pachuca `207202263`. |
| `hitoCentral.nombre` | Nombre de reserva del hito | `pipeline/build_tiles.py` (semilla) | Nombre publicado del hito. |
| `hitoCentral.nombreCorto` | Nombre para mensajes de validación | `pipeline/validate_tiles.py` | Nombre breve del hito. |
| `hitoCentral.descripcion` | Descripción de reserva de la semilla | `pipeline/build_tiles.py` | Texto documentado del hito (se sustituye por el resumen de Wikipedia si está en caché). |
| `hitoCentral.fuente` | URL de reserva de la semilla | `pipeline/build_tiles.py` | Ficha o artículo público del hito. |
| `hitoCentral.wikiTitulo` | Título exacto en Wikipedia en español | `pipeline/run_all.sh` (se codifica para la API) | Título de la página de Wikipedia, sin URL. |
| `hitoCentral.alturaM` | Altura documentada en metros | `pipeline/build_tiles.py` (semilla y texto) | Altura publicada con cita; no se inventa. |
| `transporte.nombre` | Nombre visible del transporte propio | `vite.config.ts` (leyenda `Corredor <nombre>`), `pipeline/build_traffic.py` (mensaje de error) | Nombre del sistema de autobús troncal o transporte propio. |
| `transporte.patrones` | Subcadenas del nombre de sus corredores | `src/streets.ts` (filtro, en minúsculas), `src/trafficMath.ts` (`isBusCorridorName`), `pipeline/build_traffic.py` (`is_bus_corridor_name`) | Nombres con y sin acento que aparezcan en `name` de las vialidades OSM. |
| `latitudes.calles` | Latitud del coseno usado al medir huecos de calles | `pipeline/build_tiles.py` (`fit_roads_between_walls`) | Latitud central de la ciudad; en Pachuca `20.1`. |
| `latitudes.canchas` | Latitud del coseno usado en anchos de cancha | `src/courts.ts` (`courtLineWidthExpr`) | Latitud de las canchas; en Pachuca `20.12`. |
| `estadio.modeloId` | Modelo del estadio dentro de `modelos` | `src/mapUtils.ts` (busca su `semianchoM`) | `id` del modelo del estadio; en Pachuca `estadio-hidalgo`. |
| `estadio.wayId` | `way` de OSM del estadio | `pipeline/build_matches.py` | `way` OSM de la cancha principal del estadio; en Pachuca `473611576`. |
| `estadio.holguraM` | Holgura vertical del estadio sobre el terreno | `src/mapUtils.ts`, `src/models3d.ts`, `src/matches.ts` | Ajuste de asiento del modelo del estadio; en Pachuca `0.4`. |
| `modelos.<id>.edificiosTapados` | Huellas PMTiles que tapa ese modelo | `src/map.ts` (`MODEL_BUILDING_IDS`, exclusión de `cityChunks`) | `hide_ids` del `meta.json` de cada modelo en `public/landmarks/<id>/`. |
| `modelos.<id>.semianchoM` | Semiancho de la huella del modelo en metros | `src/models3d.ts` (`MODEL_SPAN_M`), `src/mapUtils.ts` para el estadio | Media anchura de la planta del modelo; en Pachuca 88 (estadio) y 47 (plaza de toros). |
| `modelos.<id>.inclinacionGrados` | Inclinación de cámara al enfocar ese hito | `src/map.ts` (`flyToLandmark`) | Ajuste de cámara por hito; opcional. En Pachuca 35 para `cristo-rey`. |
| `plaza.nombreLugar` | Nombre del lugar de la plaza | `pipeline/plaza.py` (nombre de la colección) | `Plaza Independencia`, `Zócalo`, etc. |
| `plaza.anilloHito` | Polígono local del anillo del hito en la plaza (`[este, norte]`) | `pipeline/plaza.py` (exclusión del suelo) | Polígono del cubo/jardín del hito medido en el origen `origenes.plaza`; no inventar si no hay dato. |
| `plaza.holguraAnilloM` | Holgura del anillo en metros | `pipeline/plaza.py` | Radio de protección alrededor del hito; en Pachuca `1.6`. |
| `teselas.protocoloDem` | Protocolo de las teselas de relieve | `src/data.ts` (`DEM_PROTOCOL`, `parseDemTileUrl`), `src/terrain.ts` (`buildDemSource`) | Usar `atlas-dem` para todas las ciudades. |

## Pipeline (solo lectura de Python / `run_all.sh`)

| Campo | Qué es | Quién lo lee | Cómo se obtiene para otra ciudad |
|---|---|---|---|
| `pipeline.inegi.utm` | CRS UTM de trabajo | `pipeline/build_heights.py` | Zona UTM del bbox: Pachuca `EPSG:32614`, Oaxaca `EPSG:32614`; verificar con `pyproj`. |
| `pipeline.inegi.url` | Plantilla de descarga INEGI (`{kind}`, `{upc}`) | `pipeline/build_heights.py` | Catálogo de Modelos Digitales de Elevación 1.5 m de INEGI. |
| `pipeline.inegi.anio` | Año de la edición INEGI | `pipeline/build_tiles.py` (metadatos) | Año de la edición descargada; en Pachuca `2025`. |
| `pipeline.inegi.hojas[]` | Lista de hojas: `clave` completa (`F14D81B4`) y UPC de `superficie` y `terreno` | `pipeline/build_heights.py` (descarga y ruta `clave.lower() + _ms/_mt.tif` dentro del zip), `pipeline/build_tiles.py` (claves madre `clave[:6]` en metadatos) | Catálogo INEGI por hoja; una entrada por hoja que cubra el bbox, con la clave completa de 8 caracteres y sus dos UPC. |
| `pipeline.google.url` | Prefijo de Google Open Buildings 2.5D Temporal | `pipeline/build_heights.py` | URL pública del conjunto temporal. |
| `pipeline.google.anio` | Año de Google usado en metadatos | `pipeline/build_tiles.py` | Año de los GeoTIFF descargados; en Pachuca `2023`. |
| `pipeline.google.archivos[]` | Rutas de los GeoTIFF de Google | `pipeline/build_heights.py` | Índice de teselas temporales que intersectan el bbox. |
| `pipeline.relieve.teselas[]` | Nombres de archivo de las teselas Copernicus GLO-30 | `pipeline/run_all.sh` (descarga y lista `--tif`), `pipeline/build_tiles.py` (etiqueta de metadatos) | Bucket público `copernicus-dem-30m`: una tesela de 1° por cada cuadro que cruce el bbox (Oaxaca cruza el paralelo 17 y necesita dos). |
| `pipeline.relieve.cotaRellenoM` | Cota de relleno cuando una tesela de salida queda fuera de las fuentes | `pipeline/build_dem.py` | Cota de respaldo del bbox; en Pachuca `2400.0`. |
| `pipeline.centro.esquema` | Esquema del reporte de `centro.py` | `pipeline/centro.py` (`qa/centro-report.json`) | `pachuca-centro-report-v1`; cambiar solo si cambia el contrato del reporte. |

## Comprobaciones al cambiar de ciudad

- `src/ciudad.ts` importa solo los grupos del visor; `pipeline` queda fuera de `dist/assets`. Se comprueba que
  ningún UPC de INEGI ni clave de hoja aparezca en `dist/assets` después de `pnpm build`.
- `chunkWorker.ts` es un Web Worker: recibe el origen y los IDs excluidos por el mensaje `init` de `src/cityChunks.ts`
  y toma los valores iniciales de `src/ciudad.ts`.
- `pipeline/run_all.sh` lee `bbox`, `hitoCentral`, `pipeline.relieve.teselas` y `hitoCentral.wikiTitulo` con `$PY`
  (el Python del entorno virtual se crea en el paso 1 antes de leerlos).
- Las hojas INEGI se pueden cambiar sin tocar código: `clave` completa y UPC nuevos en `ciudad.json`; la ruta dentro
  del zip se arma con `clave.lower()`.
- Para probar la unión de relieve: `pipeline/build_dem.py --tif tesela1.tif tesela2.tif ...` acepta una o varias
  teselas; con una sola conserva exactamente la salida anterior.
