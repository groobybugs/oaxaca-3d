# Oaxaca de Juárez · Atlas 3D

**Ver el mapa:** <https://groobybugs.github.io/oaxaca-3d/>

## Qué es

Atlas urbano tridimensional de Oaxaca de Juárez, Oaxaca, en español y sin tokens: todos los datos se sirven como archivos estáticos junto con la página. Usa MapLibre GL con teselas vectoriales PMTiles y Three.js con GLTFLoader cargado de forma diferida (`package.json`).

## Qué se puede hacer en el mapa

- Explorar en 3D o 2D y buscar lugares por nombre en el índice y en `public/data/lugares.json` (`src/main.ts`).
- Alternar entre «Fachadas» texturizadas y «Alturas» con color por origen de la altura (`ALTURAS.md`).
- Ver el distrito del centro y las fachadas de toda la ciudad en streaming, además de los monumentos con `model: true` (`CIUDAD.md`, `LANDMARKS.md`).
- Usar el control de relieve Terrarium local cuando el DEM está disponible y hacer clic en un edificio para ver su altura y su fuente (`src/map.ts`).
- Encender o pausar «Vida» (tráfico, partidos y vuelos simulados), usar brújula, zoom y volver al centro, y consultar leyenda y atribución de `public/data/info.json`.

## Cómo correrlo

Desde la raíz del paquete (carpeta de este `README.md`):

```sh
pnpm install --frozen-lockfile
pnpm dev
```

Abre en `http://127.0.0.1:4188` (`--port 4188 --strictPort` en `package.json`, host en `vite.config.ts`), y `base: './'` en `vite.config.ts` permite servir la compilación desde cualquier subruta estática.

```sh
pnpm test
pnpm typecheck
pnpm build
pnpm preview
```

`pnpm build` ejecuta `tsc --noEmit && vite build` y genera `dist/`, `pnpm preview` sirve `dist/` en el puerto `4188` y `pnpm test` corre Vitest sobre `tests/` (`package.json`).

## Datos locales y rutas de datos

Las rutas son relativas a la raíz del paquete y el visor las resuelve respecto a `index.html` (`resolveLocalUrl` en `src/data.ts`); capas y formato en `DATA.md`.

| Ruta local | Contenido |
| --- | --- |
| `public/data/city.pmtiles` | PMTiles v3 vectorial MVT con gzip y `extent` `4096` en zooms `z12` a `z16`, con `buildings` (`h`, `source`), `roads` (`name`, `class` y `w` en `z16`), `parks` (`name`) y `park_labels` (un punto con nombre por parque). |
| `public/data/info.json` | Objeto con `bbox`, `counts`, `estimated_heights`, `license` (ODbL 1.0), `sources`, `dem` (`minzoom` `10` y `maxzoom` `13`) y `attribution` leído por `src/data.ts`. |
| `public/data/dem/` | Teselas locales Terrarium `{z}/{x}/{y}.webp` en WebP sin pérdida (`256` px, zooms `z10` a `z13`) servidas por el protocolo propio `atlas-dem` (`teselas.protocoloDem` en `ciudad.json`). |
| `public/data/centro.json` | Origen y lista `buildings` del distrito del centro que alimenta `district-3d` (`src/district.ts`). |
| `public/landmarks/index.json` | Arreglo de lugares (`id`, `name`, `center`, `description`, `source`, `model`, `height_m` y `heading_deg` opcional) que define puntos de interés y modelos (`LANDMARKS.md`). |
| `public/landmarks/<id>/lod0.glb` y `public/landmarks/<id>/lod1.glb` | Modelos glTF en metros, Y arriba y base en `y=0` para lugares con `model: true` según el contrato de `LANDMARKS.md`. |
| `public/data/vida/` y capas complementarias | Archivos locales de tráfico, lugares (`public/data/lugares.json`), canchas (`public/data/canchas.json`), mobiliario (`public/data/mobiliario.json`), partidos, árboles, plaza, superficies, usos, parque y aeropuerto descritos en `DATA.md`. |

Lo técnico de relieve (`atlas-dem`), estado `covered`, glifos locales y capas 3D se trata en `CIUDAD.md`, y alturas, leyenda y presupuestos en `ALTURAS.md` y `RENDIMIENTO.md`.

### Cifras

Estas cifras salen de `public/data/info.json` y cambian al regenerar los datos.

| Campo de `public/data/info.json` | Valor |
| --- | --- |
| `counts.buildings` | `270337` |
| `counts.roads` | `16480` |
| `counts.parks` | `108` |
| `estimated_heights` | `36189` |

## Cómo regenerar

`sh pipeline/run_all.sh` (desde la raíz, con `ciudad.json` como configuración) regenera relieve, alturas INEGI y Google, huellas faltantes, `public/data/city.pmtiles` e `public/data/info.json`, y los valida con `pipeline/validate_tiles.py`; acepta `WORKDIR` y `VENV` y detalla pasos en `DATA.md`.

Las capas complementarias se generan después con los scripts de `pipeline/` documentados en `DATA.md` (`pipeline/plaza.py`, `pipeline/build_green.py`, `pipeline/build_traffic.py`, `pipeline/build_places.py`, `pipeline/build_furniture.py`, `pipeline/build_courts.py`, `pipeline/build_flights.py`, `pipeline/build_airport.py`, `pipeline/centro.py`, `pipeline/compress_textures.py` y `pipeline/build_surfaces.py`) y se comprueban con `pipeline/check_placement.py` y `qa/check_tiles.py`. Después de regenerar `public/data/city.pmtiles` hay que recargar la página para renovar los datos que el navegador guardó en memoria.

## Fuentes y licencias

Fuentes y atribución declaradas en `public/data/info.json` (`sources` y `attribution`), visibles en el panel «Fuentes» del visor y detalladas en `DATA.md`:

- **ODbL 1.0 y bases derivadas**: `public/data/city.pmtiles` y las demás bases derivadas enumeradas en `DATA.md` se comparten bajo la Open Database License 1.0 (<https://opendatacommons.org/licenses/odbl/1-0/>). Crédito: `© OpenStreetMap contributors, Overture Maps Foundation` (`© OpenStreetMap contributors` en <https://www.openstreetmap.org/copyright> y `© Overture Maps Foundation` en <https://docs.overturemaps.org/attribution/>). El tema Buildings de Overture (`2026-12-16.0`) se comparte bajo ODbL 1.0 completo, no solo su parte de OSM.
- **Subfuentes de Overture presentes en `city.pmtiles`** (comprobadas en `source_datasets` de las huellas publicadas): OpenStreetMap (ODbL 1.0), `Global ML Building Footprints` de Microsoft (`Microsoft ML Buildings`, ODbL 1.0) y `Google Open Buildings` (CC BY 4.0). No hay huellas de Esri ni de USGS en el extracto usado, ni polígonos de Overture `land_use` o `segment` en las capas finales (`parks_overture_added: 0` y calles `osm_overpass_highway`).
- **INEGI**: Fuente: INEGI, Modelos Digitales de Elevación tipo superficie y terreno `1.5 m` (hojas `E14D47` y `E14D57`; metadatos de actualización `2019-11-15`, `2020-03-23` y `2021-11-25`; insumos entre `2017-03-01` y `2020-02-17`, por ejemplo `E14D47F3` con insumos `2018-02-07` y `2019-10-15`). Términos: [Términos de Libre Uso de INEGI](https://www.inegi.org.mx/inegi/terminos.html). El relieve y las alturas están transformados o calculados por este proyecto (no por INEGI); **sin aval de INEGI**.
- **Google Open Buildings 2.5D Temporal** (`2023`): doble licencia **CC BY 4.0 u ODbL 1.0**, a elección del usuario (<https://sites.research.google/gr/open-buildings/temporal/>). `Google Open Buildings` dentro de Overture: CC BY 4.0 (tema ODbL 1.0).
- **Relieve**: INEGI MDE terreno `1.5 m` con relleno de Copernicus DEM GLO-30 (`N16 W097`, `N17 W097`) fuera de INEGI, modificado por promedio, corrección por diferencia mediana local y mezcla `smoothstep` (`public/data/dem/`). Licencia **COP-DEM GLO-30-F** (`Licence for the use of the Copernicus WorldDEM-30`, [PDF oficial](https://dataspace.copernicus.eu/sites/default/files/media/files/2025-06/copernicus_contributing_mission_data_access_v2_cop_dem_licenses.pdf), [registro AWS](https://registry.opendata.aws/copernicus-dem/)). Avisos literales exigidos por el Artículo 6:
  - 6(a) fuente: `© DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved`
  - 6(b) producto modificado: `produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved`
  - 6(c) no responsabilidad: `The organisations in charge of the Copernicus programme by law or by delegation do not incur any liability for any use of the Copernicus WorldDEM-30`
  - 6(d) y 6(e): sin aval oficial del proveedor, licenciante ni programa Copernicus; los usuarios posteriores quedan vinculados por estas obligaciones del Art. 6 (también escritas en `LICENSE`).
- **Texto de la Catedral**: redacción propia del proyecto (`ciudad.json` `hitoCentral.descripcion`), con enlace al artículo de Wikipedia como fuente de los hechos (<https://es.wikipedia.org/wiki/Catedral_metropolitana_de_Oaxaca>). No reproduce el párrafo de Wikipedia, por lo que no se licencia bajo CC BY-SA 4.0. Huella: OSM way `121991412` (ODbL 1.0).
- **Código**: MIT (`LICENSE` delimita su alcance; `"license": "MIT"` en `package.json`). **Modelos 3D propios y texturas propias**: CC BY 4.0, <https://creativecommons.org/licenses/by/4.0/> (enlace visible en el panel «Fuentes»).
- **Bibliotecas y tipografías del paquete publicado (`dist/`)**: `pnpm build` genera `dist/LICENCIAS.txt` con el texto completo de MapLibre (BSD-3-Clause y sus avisos incluidos de Mapbox/glfx/d3-color y subdependencias), PMTiles (BSD-3-Clause), Three.js (MIT), fflate (MIT), las dependencias que quedan dentro del bundle precompilado de MapLibre y las tipografías Manrope y Source Serif 4 (SIL OFL 1.1). Está enlazado desde el panel «Fuentes».

Proyecto independiente, sin aval de INEGI ni de las demás fuentes.

## Límites

- Alturas estimadas a 3 m por omisión donde no hay dato de altura ni de pisos en las fuentes (`DATA.md`).
- El modelo de superficie de INEGI suaviza puntas y mide superficie menos terreno, no levantamiento arquitectónico (`DATA.md`).
- La altura de la Catedral (25.7 m) es estimada con una foto frontal, no medida ni publicada (`LANDMARKS.md`).
- El ancho del Río Atoyac es el de OpenStreetMap; el de sus afluentes y las orillas es representativo (`SUPERFICIES.md`).
- Los árboles salen de OpenStreetMap y de mediciones con INEGI y Google; arbustos de ladera, especies y jardineras son recreación (`VEGETACION.md`, `VERDE.md`).
- Edificios nuevos pueden faltar en las fuentes o diferir por la cuantización de la huella de tesela (`DATA.md`, `CIUDAD.md`).
- Tráfico, vuelos y partidos son recreación simulada del proyecto, no datos en vivo (`index.html`).
- Fachadas, colores y detalles de azotea o monumentos son esquema de recreación, no un levantamiento fachada por fachada (`CIUDAD.md`, `LANDMARKS.md`).

Hecho a partir de Pachuca 3D (`https://github.com/groobybugs/pachuca-3d`).