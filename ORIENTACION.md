# Orientación de los modelos landmark en Oaxaca

El motor de colocación de modelos viene de Pachuca 3D (`buildLandmarkLocalMatrix` en `src/models3d.ts`);
los modelos y sus rumbos son los de Oaxaca, en `public/landmarks/` y `public/landmarks/index.json`.
Los validadores por modelo en `geometry/` comprueban `heading_deg` contra las huellas reales de
`pipeline/source/osm_lugares.json` y los edificios de `public/data/city.pmtiles` (z16), sin red.

## Rumbos publicados en Oaxaca

Valores leídos de `public/landmarks/index.json` (idénticos a `heading_deg` de cada `meta.json`):

| Landmark | `heading_deg` (grados horario desde el norte) | Huella OSM (`meta.json`) | Edificios tapados (`hide_ids`) | Estado en `geometry/validar_*.py` |
| --- | --- | --- | --- | --- |
| `catedral` | `11.89` | way `121991412` | `[173079]` | PASS: giro contra PMTiles `173079` `11.8269°` (error `0.063°`); con `heading` opuesto (`-11.89`) falla por `23.25 m` |
| `quiosco` | `0` (por defecto) | planta centrada en el Zócalo (`plaza_osm_way_id` `30049804`) | `[173075]` | sin `geometry/validar_quiosco.py`; peso, contrato glTF y coherencia meta/índice en `tests/plaza.test.ts` |
| `santo-domingo` | `8.57` | way `121991411`, relación `2084422` | `[176895, 177051]` | PASS: giro `8.57°` a `<1°` de PMTiles (`8.5457°` templo, `8.7060°` exconvento); con `0°` falla por `12.16 m` |
| `monte-alban` | `3.67` | way `26697628` | 60 ids (`meta.json`) | PASS (29 comprobaciones): `heading` `3.67` vs lados de huella `3.669` y vs 35 huellas de `city.pmtiles` error `0.833°` |
| `teatro-macedonio-alcala` | `11.68` | way `253378452` | `[179700]` | PASS: giro medido en `city.pmtiles` `11.6503°` (error `0.0297°`); con `0°` falla por `6.27 m` |
| `soledad` | `9.5549` | way `155296070` | `[174106]` | PASS: rumbo del modelo `9.555°` vs `city.pmtiles` `174106` `9.630°` (diferencia `0.075°`) |
| `auditorio-guelaguetza` | `-53.59` | way `71697237` | `[174857]` | PASS: `heading` `-53.59` vs MRR `-53.586` (error `0.004°`); esquinas MRR contra edificio `174857` a `0.136 m` |

Reproducción desde la raíz del proyecto (comandos que existen hoy):

```sh
python3 -B geometry/validar_catedral.py
python3 -B geometry/validar_santo-domingo.py
python3 -B geometry/validar_soledad.py
python3 -B geometry/validar_teatro-macedonio-alcala.py
python3 -B geometry/validar_auditorio-guelaguetza.py
python3 -B geometry/validar_monte-alban.py
pnpm test
```

Nota: `qa/check_orientation.py`, `qa/orientation-report.json` y las cuatro pruebas `it.skip` de
`tests/orientation.test.ts` siguen siendo datos históricos del motor de Pachuca 3D (de modelos de esa
otra ciudad); no se usan como evidencia de Oaxaca aquí. La evidencia vigente de Oaxaca la dan los `validar_*.py`
anteriores y las fichas `meta.json`.

## Convención de ejes y signo

- Modelo GLB: **X este local, Y arriba, Z sur local** (mano derecha: `X × Y = Z`), en metros (`units: "m"`,
  `up: "Y"`), base en `y=0` (`base_y: 0` en todos los `meta.json`). Por tanto el norte del modelo en `heading_deg = 0` es `-Z`.
- Matriz local del renderer (`buildLandmarkLocalMatrix` en `src/models3d.ts`, función pura exportada):

  ```ts
  new Matrix4()
    .makeTranslation(tx, ty, tz)
    .scale(new Vector3(scale, -scale, scale))
    .multiply(new Matrix4().makeRotationX(Math.PI / 2))
    .multiply(new Matrix4().makeRotationY(-headingRad))
  ```

  donde `scale` convierte metros de terreno a unidades Mercator en la latitud del hito y `(tx, ty, tz)` es la posición Mercator del centro.
- En MapLibre Mercator local, `+X` es este, `+Y` es **sur** y `+Z` es arriba. Tras `Rx(π/2)` y `S(s,-s,s)` (con `heading = 0`), un punto `(x, y, z)` del modelo cae en ENU `(este = x, norte = -z)`. Es decir, sin rotación el modelo ya queda alineado a norte/este con X este, Y arriba y Z sur.
- Para `heading_deg = h` (sentido horario visto desde arriba), el norte del modelo `-Z` debe quedar apuntando a ENU `(sin h, cos h)` (rumbo `h` grados horario desde el norte). Como `makeRotationY(a)` de Three.js lleva `-Z` a `-X` (oeste, o sea giro antihorario) para `a > 0`, se aplica **`makeRotationY(-headingRad)`** dentro del espacio del modelo, antes de `Rx(π/2)` y del escalado.
  - Comprobación con la Catedral (`h = 11.89°`): el norte del modelo `-Z` queda a `78.11°` CCW desde el este, es decir rumbo `11.89°` horario desde el norte, y `+X` queda a `-11.89°` CCW desde el este; coincide con la huella (`11.8888°`).
- **Luces fijas al mundo**: las luces se añaden a la raíz de la escena, nunca dentro de un nodo rotado del modelo. La rotación se aplica en la matriz local de colocación del modelo; las luces no rotan con el modelo.

## Medición de la huella y control de errores

### Escala isotrópica y manejo de coordenadas de tesela vectorial

- Referencia local ENU en metros relativos a `landmark.center`, con escala local isotrópica de Mercator `R·cos(lat0)` en ambos ejes (`R = 6378137 m`).
- Gotcha: multiplicar el northing Mercator `ln(tan(π/4+φ/2))` por `R` sin `cos(lat0)` mientras el este usa `R·cos(lat0)` estira norte-sur por `sec(lat0)` y corre los ángulos de la huella. Con escala isotrópica `R·cos(lat0)` el marco es conforme.
- Decodificación con `mapbox_vector_tile.decode(..., default_options={"y_coord_down": True})`: `px` crece al este (`0..extent`) y `py` crece **hacia abajo** desde el borde norte de la tesela.
- Conversión a latitud: `fy = (tile_y + py/extent) / 2**z`, `lat = atan(sinh(π·(1 - 2·fy)))`.
- Ángulo CCW desde el este en coordenadas locales norte-arriba: `atan2(dNorte, dEste)`, que equivale a `atan2(-dpy, dpx)` en píxeles crudos MVT.

### Cómo lo verifican los validadores de Oaxaca

- Cada validador calcula el rumbo de la huella (lados de huella OSM y/o rectángulo mínimo rotado) y lo compara con `heading_deg` de `meta.json` e `index.json` con tolerancia `< 1°`.
- Verifica además que las esquinas o la planta del modelo transformadas con la matriz del renderer caen dentro de la huella de `city.pmtiles` (errores medidos de `0.004°` a `0.83°` y centros a `< 1 m`), y que rumbos de control equivocados (`0°` o el signo opuesto) fallan por varios metros: la Catedral con `-11.89°` falla por `23.25 m`, Santo Domingo con `0°` falla por `12.16 m` y con `-8.57°` por `24.22 m`, y el Teatro Macedonio Alcalá con `0°` falla por `6.27 m`.
- `heading_deg` vive en `public/landmarks/index.json` y en cada `public/landmarks/<id>/meta.json` (el validador comprueba que coincidan), junto con `center`, `height_m`, `hide_ids` y `base_y`. Los valores inválidos (`NaN`, `Infinity`, fuera de `[-360, 360]`) se descartan en `parseLandmarks` (`src/data.ts`).
