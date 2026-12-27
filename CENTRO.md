# Centro de Oaxaca: distrito real extraído de `city.pmtiles`

Este documento describe el distrito detallado del centro histórico de Oaxaca de Juárez generado sin red, sin datos sintéticos y sin sustitutos. La fuente local es `public/data/city.pmtiles` (teselas vectoriales z12–z16, capas `buildings`, `roads`, `parks` y `park_labels`). La plaza real se toma del polígono del Zócalo (OSM way `30049804`) publicado en `public/data/plaza.geojson`.

## Archivos

| Archivo | Contenido |
| --- | --- |
| `pipeline/centro.py` | Extracción, fusión por ID entre teselas, exclusión de hitos/modelos, limpieza de picos, lectura del Zócalo real, escritura de JSON y QA independiente. |
| `public/data/centro.json` | Salida compacta y determinista: `origin`, `buildings`, `plaza`, `trees`. |
| `qa/centro-report.json` | Reporte de conteos, errores de centro contra la fuente, invariantes y cobertura. |
| `CENTRO.md` | Este documento. |

## Contrato de `public/data/centro.json`

```json
{
  "origin": [-96.725026, 17.061542],
  "buildings": [
    {"id": 79635, "h": 3.0, "source": "estimated", "rings": [[[east, north]]]}
  ],
  "plaza": [[east, north]],
  "trees": []
}
```

- `origin`: centroide configurado de la Catedral (`ciudad.json` → `hitoCentral.centro`; edificio OSM `121991412`). El centro detallado es de **310 m alrededor de la Catedral**, con el radio del distrito de Pachuca 3D pero sin su Reloj.
- `buildings[].id`: ID entero de la fuente PMTiles, único y ordenado ascendente.
- `buildings[].h`: altura en metros, conservada tal como viene en la tesela.
- `buildings[].source`: `measured`, `floors`, `inegi`, `google` o `estimated`, conservado de la fuente.
- `buildings[].rings`: primer anillo exterior y luego huecos, en metros locales `[este, norte]`, sin repetir el último punto. Los picos de menos de 30° se limpian en el centro detallado (ver abajo).
- `plaza`: un solo anillo exterior del **polígono real del Zócalo** (OSM way `30049804`), en las mismas unidades, sin repetir el último punto.
- `trees`: `[]` (ver sección de árboles: los 9 árboles OSM reales viven en `public/data/plaza.geojson`).

## Proyección local

Cada coordenada se decodifica de la tesela MVT a longitud/latitud y luego se proyecta con radio terrestre `6371008.8 m`, relativa al origen y escalada por `cos(lat0)`:

```text
este   = R * rad(lon - lon0) * cos(lat0)
norte  = R * (ln(tan(pi/4 + lat/2)) - ln(tan(pi/4 + lat0/2))) * cos(lat0)
```

con `R = 6371008.8`, `lon0 = -96.725026`, `lat0 = 17.061542`. Las coordenadas se redondean a 2 decimales para compactar el JSON.

## Extracción, exclusiones y limpieza de picos

1. Se cubren 410 m de radio de terreno alrededor de la Catedral (margen sobre los 310 m de corte). Eso selecciona 4 teselas z16: `(15159,29614)`, `(15159,29615)`, `(15160,29614)`, `(15160,29615)`.
2. Se decodifican las instancias de `buildings` y se escanean **3,561 instancias / 3,454 IDs únicos**. Cada ID se fusiona entre costuras de teselas con `shapely.ops.unary_union`.
3. Quedan **496 huellas** con centroide fusionado dentro de 310 m antes de exclusiones.
4. **Exclusiones**: se excluye siempre el id del hito central (**173079**, Catedral) y se leen los `hide_ids` de **cada `public/landmarks/*/meta.json`** para no repetir edificios que ya cubre un modelo propio. De los siete modelos, en el radio de 310 m caen tres: la Catedral (`173079`), el quiosco (`173075`) y el Teatro Macedonio Alcalá (`179700`). Resultado: **493 edificios**.
5. **Techos nuevos**: se incluyen los techos añadidos por `pipeline/huellas_faltantes.py` con `source: "inegi"` e id mayor a `266838`; dentro del radio hay **70** y todos entran.
6. **Picos <30°**: en el radio de 310 m hay **7 edificios** con vértices de ángulo menor a 30° (se quitaron **8 vértices de astilla**, lado adyacente menor a 0.8 m, 0 puntas biseladas), sin mover el resto de los vértices de la fachada. Desplazamiento máximo de centroide: **0.0222 m**; cambio máximo de área: **1.0347 m²**; ángulo mínimo final en `centro.json`: **32.4°**. El QA verifica que ningún vértice quede por debajo de 30°.
7. Se conservan `h` y `source`; si dos teselas repiten un ID, sus propiedades deben coincidir. Se validan anillos, polígonos, IDs, alturas y fuentes antes de escribir.

Resultado: **493 edificios**, fuentes `inegi: 446`, `google: 19`, `floors: 15`, `estimated: 13`; alturas de **2.5 a 21.5 m** (mediana **8.0 m**, media 7.986 m, p95 12.5 m); huella por edificio de 10.23 a 3,044.73 m² en los anillos locales de `centro.json` (mediana 159.84 m², calculada con área shoelace descontando huecos).

## Plaza: polígono real del Zócalo

`plaza` es el anillo real del Zócalo (OSM way `30049804`, `place=square`), leído de `public/data/plaza.geojson` (parte `kerb`, anillo exterior original). Tiene 4 vértices y **8,852.95 m²** en metros locales. No es un esquema: no se inventó ni se recortó con calles.

Comprobaciones (`qa/centro-report.json`):

- Anillo válido, sin punto final duplicado.
- Contiene el **centro del quiosco** y la huella del quiosco excluido (`173075`, `hide_ids` del modelo del quiosco).
- Intersección con los 493 edificios conservados: **0.0 m²**.
- Edificio conservado más cercano: **4.628 m**; eje de vialidad circundante más cercano: **6.16 m**.
- Contiene el origen de la Catedral: **false** (el origen es la Catedral, no el centro de la plaza; así lo refleja el reporte).

## Quiosco

El quiosco está en el centro del Zócalo. Se midió con el modelo INEGI de 1.5 m (hoja **E14D47F3**, UPC superficie `889463843740` menos terreno `889463847120`): el componente central del Zócalo tiene un máximo de **9.44 m sobre el terreno**; por encima de 4 m ocupa 30 celdas (67.5 m², caja 10.5 × 10.5 m). El centro adoptado en `ciudad.json` (`plaza.quiosco.center`) y en `meta.json` es `[-96.7253456, 17.0605974]`, a 0.33 m del centroide OSM del Zócalo. El componente >2 m mide **139.5 m²** (caja 13.5 × 15.0 m) y guía la planta baja ancha; la huella en `city.pmtiles` z16 `173075` mide **56.94 m²** en UTM 14N (caja mínima orientada de ≈8.64 × 8.77 m en z16) y tiene propiedad `h` `7.5` (`source: "inegi"`); se excluye del distrito porque la reemplaza el modelo propio `public/landmarks/quiosco/` (ver `PLAZA.md`).

El modelo se genera con `geometry/quiosco.py` usando como referencia visual fotos de Wikimedia Commons del quiosco (externas al repo, solo proporciones, partes y color, sin copiar fotos a texturas): cúpula central alta de bulbo alargado con gajos/nervaduras grises azuladas, falda con cuatro medios domos pequeños alternados con paneles bajos, crestería de hierro, guardamalleta recortada, plafón claro, columnas delgadas de hierro con ménsulas curvas, barandales y **basamento de cantera clara de dos niveles** (nivel ancho y bajo con barandal y escalera con pilares; encima el basamento ochavado del quiosco). `lod0.glb` mide 107,960 B y `lod1.glb` 201,416 B (topes 110/250 KB), con 6 paneles, nodo identidad, base y=0 y tope y=9.44 m.

Lo que no está medido en el modelo (planta ochavada, escalera, columnas, ménsulas, barandales, crestería, guardamalleta, techumbre, plafón, remate, colores y reparto de paneles) es **esquema de modelado**, declarado en `geometry/quiosco.py` y en su `meta.json`. En los `meta.json` se declara además `y_min: 0` e `y_max: 9.44` (límites verticales reales del GLB).

## Portales: arcos de medio punto

Las fotos de referencia del Zócalo (Wikimedia Commons, fuera del repositorio) muestran arcos de medio punto sobre columnas de cantera en un lado, sin fijar cuál. Los cuatro lados se sostienen con los ways OSM peatonales (`highway=pedestrian`) **nombrados** `Portal de Clavería` (`20171582`), `Portal Benito Juárez` (`30435629`, nombre exacto de la etiqueta `name` OSM), `Portal de Palacio` (`30428829`) y `Portal de Flores` (`30435617`), presentes en la caché de vialidades `osm_highways.json` de `WORKDIR` (`run_all.sh` la descarga; no está versionada en el repo).

En `src/districtGeometry.ts` (`portalArcadeEdges`, `addPortalArcades`, aplicado sobre `doorsBucket` cuando hay `detail` y `doorsEnabled`) se añaden paramento, entablamento y arcos de cantera sobre las fachadas de `centro.json` que miran al polígono del Zócalo (longitud ≥4 m, altura del edificio ≥4 m, punto medio a ≤10.5 m del anillo del Zócalo, normal hacia el Zócalo con producto punto normalizado ≥0.2 y `hBand` ≥2.6 m para construir la banda). Las puertas de madera se omiten en los frentes con `portalEdges` para no duplicar vanos.

Replicando `portalArcadeEdges` sobre `centro.json` (y con los 4 ways de `osm_highways.json`): **9 edificios** (`173072, 173074, 173076, 173077, 173078, 179727, 179728, 179729, 179730`), **9 frentes**, **319.34 m** de fachada y **100 crujías** (`max(1, round(len / 3.15))` por frente); los puntos medios de los 9 frentes quedan a **≤4.01 m** de los 4 ways OSM de portales. El detalle en `PLAZA.md`.

## Árboles

`centro.json` mantiene `trees: []`. Los **9 árboles OSM reales** (`natural=tree`) están en `public/data/plaza.geojson`, sin duplicar en el distrito; `city.pmtiles` no tiene capa de árboles. No se generaron árboles ficticios ni se tocó el arbolado de otras tareas. El reporte indica `plaza_geojson_osm_trees: 9` y comprueba que no hay árboles dentro del quiosco ni de las fuentes.

## QA independiente y cobertura

`qa/centro-report.json` contiene un QA que vuelve a leer `centro.json` y vuelve a decodificar `city.pmtiles`:

- Fusiona las huellas fuente en metros EPSG:3857 y calcula el centroide fuente; recalcula el centroide del JSON con la fórmula shoelace en Python puro. Error máximo de centro contra la fuente: **0.0203 m** (mediana 0.0019 m, p95 0.0044 m; peor ID `176352`), incluyendo el efecto de la limpieza de picos y el redondeo a 2 decimales.
- Conteo e IDs: **493 contra 493** (excluyendo los mismos IDs en ambas vías), coincidencia total. Cero discrepancias de `h`/`source`.
- Área: error relativo máximo frente a la fuente escalada por `cos²(lat0)` **0.52 %** (mediana 0.22 %).
- Invariantes: todos pasan — IDs únicos ordenados, anillos válidos sin duplicados, coordenadas finitas, centroides dentro de 310 m (máximo 309.88 m), coords dentro de la cobertura de 410 m (máximo 321.56 m), sin picos <30°, 70 techos nuevos INEGI >266838 incluidos, `hide_ids` de modelos excluidos, plaza real del Zócalo válida y sin traslapes, `trees` vacío.
- Cobertura: no faltan edificios dentro de 310 m salvo el hito central y los `hide_ids` de modelos propios. La cuantización z16 y la simplificación de tesela limitan el detalle fino; las alturas son atributos de fuente, no mediciones de campo.

## Reproducir

**Solo el distrito del centro (`centro.json`), sin red** y partiendo de los archivos versionados (`public/data/city.pmtiles`, `public/data/plaza.geojson` y los `meta.json` de `public/landmarks/*/`) basta un comando. Necesita un Python con `shapely`, `mapbox-vector-tile`, `mercantile` y `pmtiles` (por ejemplo el entorno `VENV` del pipeline):

```sh
# VENV apunta al entorno Python del pipeline (como en pipeline/run_all.sh)
export PATH="$VENV/bin:$PATH"
python3 -B pipeline/centro.py
```

Ejecutado sobre el repo produce **exit 0**, imprime `PASS: buildings=493 center_error_max_m=0.0203 clock_excluded=True hidden_excluded=True spikes_cleaned=7 plaza_vertices=4 plaza_area_m2=8852.95 trees=0` y deja `public/data/centro.json` y `qa/centro-report.json` byte a byte iguales a los versionados (determinista, sin red ni rutas personales).

**Si además se quiere regenerar antes `public/data/plaza.geojson`**, la receta correcta de `plaza.py` es la de `PLAZA.md` (la versión anterior de este documento omitía `--atrio-input` y fallaba con `ValueError: Falta --atrio-input ...`):

```sh
export PATH="$VENV/bin:$PATH"   # para que python3 tenga shapely, Pillow, pmtiles, etc.

# Receta de PLAZA.md (con los JSON ya en el directorio actual):
python3 -B pipeline/plaza.py \
  --input overpass_plaza_raw.json \
  --streets-cache osm_highways.json \
  --atrio-input osm_atrio_sd.json

# O con rutas dentro de WORKDIR (definida, p. ej. WORKDIR=pipeline/.cache/work de run_all.sh;
# sin red solo si esos 3 archivos ya existen ahí):
python3 -B pipeline/plaza.py \
  --input "$WORKDIR/overpass_plaza_raw.json" \
  --streets-cache "$WORKDIR/osm_highways.json" \
  --atrio-input "$WORKDIR/osm_atrio_sd.json"
python3 -B pipeline/centro.py
```

Esos tres JSON son entradas locales y **no están versionados en la raíz del repo** (ni `osm_atrio_sd.json` lo genera `run_all.sh`):

- `--input` debe ser un JSON Overpass local de la consulta `OVERPASS_QUERY` de `plaza.py` y contener los ways `30049804` (Zócalo), `30049809` (Alameda) y las 6 fuentes (`907563216`, `907563218`, `907563220`, `907563221`, `907563222`, `1423690985`); si falta la fuente lanza `ValueError`. Si la ruta de `--input` no existe (o se pasa `--fetch`), `plaza.py` **descarga por Overpass usando red** (`_fetch_overpass`). Para corrida sin red pasa rutas reales a archivos ya existentes en tu máquina (por ejemplo `"$WORKDIR/..."`).
- `--streets-cache` es el `osm_highways.json` descargado por `run_all.sh` en `WORKDIR` (por defecto `pipeline/.cache/work/osm_highways.json`); debe contener el way del andador `467214667` y los ways peatonales. También reescribe texturas `cantera_pavers` y `cantera_verde` (requiere además `numpy` y `Pillow`/`PIL`).
- `--atrio-input` es el JSON Overpass del atrio de Santo Domingo (`osm_atrio_sd.json`); si se omite la bandera, `plaza.py` busca `WORKDIR/osm_atrio_sd.json` solo cuando la variable de entorno `WORKDIR` está definida. Si tampoco existe ahí, sale con error antes de cualquier descarga. `plaza.py` necesita además `numpy`, `Pillow` y `shapely`.

Verificación del resultado: `qa/centro-report.json` (incluido en el repo, `schema: "oaxaca-centro-report-v1"`, `pass: true`, 493 edificios, 70 techos INEGI nuevos, 7 edificios con picos limpiados, plaza de 4 vértices y `trees: []`) y `pnpm test` (`tests/plaza.test.ts`, `tests/district.test.ts`, `tests/uses.test.ts`, entre las 294 pruebas activas del paquete).

## Atribución

Edificios: Overture Maps Foundation y contribuidores de OpenStreetMap (ODbL 1.0). Vialidades y parques: contribuidores de OpenStreetMap (ODbL 1.0). Zócalo: OpenStreetMap way `30049804` (ODbL 1.0). Quiosco: medición propia con INEGI (modelos digitales de elevación). Ver `public/data/info.json` y `DATA.md`.