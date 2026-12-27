# Alturas de edificios

De los **270 337 edificios únicos** publicados en `public/data/city.pmtiles` (z14–z16), **234 148 (86.6 %)** tienen altura de alguna fuente y **36 189 (13.4 %)** no la tienen (`estimated`): se dibujan a 3 m y así lo dice la leyenda.

| `source` | Origen | Edificios |
|---|---|---:|
| `inegi` | Superficie menos terreno, modelos de 1.5 m de INEGI | 211 414 |
| `google` | Open Buildings 2.5D Temporal, año 2023 | 22 571 |
| `measured` | Etiqueta de altura en OpenStreetMap u Overture | 28 |
| `floors` | Número de pisos por 3 m | 135 |
| `estimated` | Sin dato, 3 m | 36 189 |

## Fuentes

- **INEGI**, Modelo Digital de Elevación tipo superficie y tipo terreno, 1.5 m, hojas E14D47 (E2, E4, F1 a F4) y E14D57 (C1, C2), edición 2019–2021 según los metadatos. Se obtuvo por fotogrametría de imágenes de satélite de 2017 y 2018; no es LiDAR ni levantamiento en campo. Uso libre con crédito: https://www.inegi.org.mx/inegi/terminos.html. Las alturas son cálculo de este proyecto, no de INEGI. La hoja E14D57B2 no existe en el catálogo 1.5 m de INEGI: su hueco (0.317 km², 616 edificios) se cubre con Google o queda a 3 m.
- **Google Open Buildings 2.5D Temporal**, 2023, derivado de Sentinel-2. Resolución efectiva cercana a 4 m; Google reporta error medio de 1.5 m, evaluado fuera de América Latina. Licencia CC BY 4.0 u ODbL 1.0: https://sites.research.google/gr/open-buildings/temporal/.

## Relieve del mapa

El relieve del visor (`public/data/dem`, z10–z13) sale del **modelo de terreno de INEGI 1.5 m** (`*_mt.tif` de las 8 hojas anteriores, reducido por promedio a cada zoom; escalón de altura 0.1 m en z13), no de Copernicus GLO-30: GLO-30 es un modelo de superficie e inventaba lomas en el centro (en el Zócalo un DEM de superficie mete lomas de techos y arboleda que el modelo de terreno INEGI no tiene). Los huecos (hoja E14D57B2) y las zonas fuera de las hojas INEGI se rellenan con **Copernicus DEM GLO-30** corregido por la diferencia mediana local (`INEGI − GLO-30`) y una transición suave de 300 m, sin escalón en la unión. Créditos: INEGI MDE terreno 1.5 m (https://www.inegi.org.mx/inegi/terminos.html) y Copernicus DEM GLO-30 (https://registry.opendata.aws/copernicus-dem/).

## Regla

1. La etiqueta de OSM u Overture manda. Solo se corrige si queda muy por debajo (más de 4 m y más de 50 %) de dos mediciones que coinciden entre sí: 16 casos. Una etiqueta más alta se respeta, porque el edificio puede ser más nuevo que las imágenes.
2. INEGI: percentil 75 de los pixeles dentro de la huella, desde 2.2 m. La mediana queda corta porque el modelo suaviza las orillas de los techos.
3. Google, si INEGI no ve edificio (construido después de 2017) o si INEGI lo rebasa por más de 5 m en una huella menor de 300 m²: suele ser un árbol. Solo donde su presencia de edificio es de 0.5 o más y su altura es de 2.2 m o más.
4. Sin nada de lo anterior, 3 m.

Las medidas INEGI y Google se redondean a 0.5 m (las etiquetas `height` a 0.1 m). Las huellas de Overture se desplazan al leer la altura por celdas de unos 500 m (`CELL_PX = 334` píxeles, como máximo 2 píxeles = 3 m) solo para medir; su posición en el mapa no cambia.

## Huellas propias (INEGI + Google)

Además de las 266 838 huellas de Overture, el mapa incluye **4 068 huellas (56.59 ha) dibujadas por este proyecto a partir de INEGI y Google**, que **no vienen de Overture**: las genera `pipeline/huellas_faltantes.py` y las guarda `pipeline/source/huellas_inegi.json.gz`. Se agregan al final de la lista (ids 266 839 a 270 906, todos con `source: "inegi"`, comprobados en z14, z15 y z16). De los 266 838 slots iniciales de Overture sobreviven **266 269** ids (`1` a `270 906` sin renumerar: se consumieron **569** slots al omitir las huellas falsas de `huellas_falsas.json`), y `266 269 + 4 068 = 270 337`.

- Candidato: INEGI superficie menos terreno de 2.5 m o más, fuera de toda huella existente con 2 m de holgura, y confirmado por Google con presencia de edificio de 0.5 o más. Las exclusiones reales de `huellas_faltantes.py` son calles (`osm_highways.json` de `WORKDIR`, ancho de asfalto de la clase + 0.7 m de banqueta + 0.25 m de holgura), parques OSM (`osm_parks_reloj.json`), tipos de `land_use` Overture (`overture_land_use_bbox.json.gz`), `pipeline/data/verde.geojson`, `pipeline/data/suelos.geojson` (tipos excluidos), `public/data/plaza.geojson` y objetos de `pipeline/source/osm_lugares.json` (parques, canchas, cementerios, agua, fuentes, etc.). El script admite además un archivo externo opcional `--hitos`, pero `run_all.sh` no lo pasa y ese archivo no está en el repo.
- Mínimo 40 m² y ancho mínimo 4 m; forma ortogonal con lados rectos y esquinas a 90 grados según la orientación de la manzana, patios abiertos y partición por altura cuando la mancha tiene techos de alturas distintas.
- Altura: percentil 75 de INEGI dentro de la huella final, redondeado a 0.5 m, `source: "inegi"`. Se descarta si INEGI queda 5 m o más por encima de Google en una huella menor de 300 m² (árbol) o si Google no ve edificio de 2.2 m o más.
- Las huellas de Overture siguen la regla 1 a 4; las 4 068 propias usan la regla anterior y solo `inegi` como fuente de altura.

## Comprobación

Valores comprobados sobre `public/data/city.pmtiles` (ids únicos de z14–z16 y sus `h`/`source`) y `pipeline/build_stats.json`:

- Conteos por `source`: `inegi` 211 414, `google` 22 571, `measured` 28, `floors` 135 y `estimated` 36 189 (suman 270 337). `build_stats.json` también registra `osm_height_overrides: 28`, `osm_levels_applied: 141`, `low_tags_corrected: 16` y `false_footprints_removed: 569`.
- Percentiles de altura con fuente INEGI/Google (**233 985** edificios): p5 2.5 m, p50 4.0 m, p95 8.0 m, p99 9.5 m; máximo 29.0 m. En el conjunto publicado (**270 337** edificios): p5 2.5 m, p50 3.5 m, p95 7.5 m, p99 9.5 m; máximo 29.0 m.
- Edificio extruido más alto: único con `h = 29.0` m (`inegi`), id `174857` (predio del Auditorio Guelaguetza), centroide `[-96.730968, 17.068765]` y huella de 12 216 m² en UTM 14N (EPSG:32614).

## Regenerar

La vía completa y ordenada es `sh pipeline/run_all.sh` (usa `VENV` y `WORKDIR`, por defecto en `pipeline/.cache/`). Pasos de alturas y teselas con las mismas banderas de `run_all.sh`:

```sh
# VENV y WORKDIR como en pipeline/run_all.sh (por defecto en pipeline/.cache/)
BBOX="-96.780,16.985,-96.675,17.110"
"$VENV/bin/python" pipeline/build_heights.py --bbox="$BBOX" --workdir "$WORKDIR"
"$VENV/bin/python" pipeline/huellas_faltantes.py --bbox="$BBOX" --workdir "$WORKDIR" --out pipeline/source/huellas_inegi.json.gz
"$VENV/bin/python" pipeline/huellas_falsas.py --bbox="$BBOX" --workdir "$WORKDIR" --out pipeline/source/huellas_falsas.json --airport public/data/aeropuerto.geojson
"$VENV/bin/python" pipeline/build_tiles.py \
  --bbox="$BBOX" --workdir "$WORKDIR" \
  --out public/data/city.pmtiles --info-out public/data/info.json \
  --stats-out pipeline/build_stats.json --landmarks-seed-out pipeline/landmarks_seed.json \
  --minzoom 12 --maxzoom 16 --dem-minzoom 10 --dem-maxzoom 13
```

`build_heights.py` descarga los modelos INEGI 1.5 m y Google si no están en caché en `WORKDIR`, y usa los `overture_building_bbox.json.gz` de `WORKDIR` (los descarga `overture_range.py` en el paso previo de `run_all.sh`). Después de regenerar `city.pmtiles`, `python3 -B pipeline/centro.py` actualiza el centro detallado sin red. Estos scripts usan las librerías de `VENV` (`rasterio`, `numpy`, `shapely`, `pmtiles`, etc.), no el `python` del sistema pelado.
