# Zócalo, Alameda de León, fuentes, andador, explanada y portales (Oaxaca)

Componente de entorno urbano del atlas local de Oaxaca de Juárez. Funciona de forma autónoma sobre MapLibre (`controller.map`), sin importar módulos de otros workers. Datos reales de OpenStreetMap y de `city.pmtiles`; sin jardineras inventadas ni árboles añadidos por esta tarea.

## Datos abiertos y atribución

- **Fuente OSM**: © OpenStreetMap contributors, licencia **ODbL 1.0**, consultados mediante Overpass API con una sola petición GET (`generic-osm-script/1.0`), guardada como JSON local para generar sin red.
- La consulta incluye:
  - Zócalo: way **`30049804`** (`place=square`, `leisure=park`).
  - Alameda de León: way **`30049809`** (`leisure=park`).
  - Fuentes: ways **`907563216`**, **`907563218`**, **`907563220`**, **`907563221`**, **`907563222`**, **`1423690985`** (`natural=water` / `amenity=fountain`).
  - `natural=tree`, `highway=street_lamp`, y `landuse=grass` / `leisure=garden` / `barrier` alrededor del Zócalo.
- El **andador** usa el way OSM **`467214667`** (`highway=pedestrian`, `name=Calle de Macedonio Alcalá`) de la caché local `osm_highways.json`.
- Los **portales** usan los cuatro ways peatonales nombrados de la misma caché OSM: **`20171582`** Portal de Clavería, **`30428829`** Portal de Palacio, **`30435617`** Portal de Flores y **`30435629`** Portal Benito Juárez.
- **Fotos de referencia**: se miraron 8 fotos del quiosco y varias de la Catedral (Wikimedia Commons, fuera de este repositorio) solo para observar proporciones, partes, color y el tipo de piso; **no se copiaron, recortaron ni usaron como textura** en el repositorio. Todas las texturas siguen dibujadas por código (Pillow/NumPy) .
- **Resultado real verificado** (`public/data/plaza.geojson`, **49 features**):
  - **9 árboles** reales (`natural=tree`), posiciones exactas de nodos OSM; no se movieron ni se añadieron árboles.
  - **Zócalo** (osm_id `30049804`) y **Alameda de León** (osm_id `30049809`) como polígonos reales.
  - **6 fuentes** reales con sus polígonos.
  - **Andador** Macedonio Alcalá con 6 bloques de piso continuo (los cruces viales quedan libres).
  - **Explanada** frente a la Catedral, extendida hasta Alameda y junto al Zócalo: **3 campos** `kind: "explanada"`, `part: "field"`, **10,331.3 m²** (trazado propio, no polígono OSM; los `hide_ids` de los modelos 3D **no** recortan el piso, que pasa por debajo de Catedral).
  - **Atrio de Santo Domingo**: **1 campo** `kind: "atrio"`, `part: "field"`, **15,582.1 m²**; los `hide_ids` (`176895`, `177051`) no recortan la explanada, que pasa bajo el modelo, recortada solo por los **demás** edificios, calles y parques OSM. La consulta Overpass no trajo jardineras.
  - **Jardineras del atrio (`recreación`, no medidas)**: **3 camas** `kind: "jardinera"` (`part: "field"` y `part: "kerb"`), **3 campos de tierra rojiza `#B98F7A` + 3 guarniciones de piedra** (kerb claro `#DED8CA` en `jardinera`), **552.0 m²** en total, todas con `source: "recreacion"`. **Su forma es aproximada y no medida**: son rectángulos recreados del lado de Macedonio Alcalá (a ambos lados del paso, fuera del corredor recto de 9 m a la puerta principal), sin `osm_id`. Encima se colocan **48 magueyes** (`species` `"agave"`, índice 10, altura 1.3–2.6 m y copa 1.8–2.8 m como en el Jardín Etnobotánico, `source: "recreacion"`, en `arboles.json` zona `0_0`).
  - **Plaza de la Soledad**: **1 campo** `kind: "plaza_arena"`, `part: "field"`, **1,200.7 m²** (hueco rectangular frente a la fachada entre los `square` existentes de `superficies` y edificios ajenos al modelo; pasa bajo el modelo porque `174106` no recorta). Piso **arena** `#d6c6a6` con la misma textura `ground_paving` de los cuadrados vecinos.
  - **Monte Albán**: `kind: "pasto_seco"` con **1 campo** (`part: "field"`, **244,008.2 m²**) y 1 línea `part: "edge"`: huella XZ de `lod0.glb` + 20 m que ya no recorta `edificiosTapados` de `ciudad.json` ni edificios que caen dentro de la huella del modelo, pero sí sigue recortando calles y demás edificios ajenos (0.0 m² de solape con calles vehiculares, peatonales y esos edificios en el GeoJSON redondeado); color `#97905A` con borde difuminado (`line-blur`). Evita las astillas de arena junto al Templo Sur, a la derecha de Plataforma Sur y en un muro de la norte.
  - **Quiosco**: 1 polígono de exclusión `kind: "quiosco"`, `part: "footprint"`, **137.4 m²** (planta ancha + escalera, dentro del Zócalo).
  - **0** polígonos `landuse=grass` y **0** `leisure=garden` en el radio del Zócalo: **no se dibujaron jardineras** ni áreas verdes inventadas ahí; 8 `barrier` no se dibujan.
- **Portales**: la foto `20.jpg` confirma arcos de medio punto sobre columnas de cantera en un lado, pero no identifica cuál. Los cuatro lados del Zócalo están sostenidos por los ways OSM **nombrados** Portal de Clavería (norte), Portal Benito Juárez (oriente), Portal de Palacio (sur) y Portal de Flores (poniente); con esa fuente se dibujan arcos en las fachadas de los edificios del centro que miran al Zócalo en los cuatro lados (ver «Portales»).

## Generación offline (Pillow + NumPy + Shapely)

Script: `pipeline/plaza.py` (sin descargas cuando recibe los JSON locales de Overpass y la caché de vialidades). Para el atrio recibe `--atrio-input` o `WORKDIR/osm_atrio_sd.json`:

```sh
python3 -B pipeline/plaza.py \
  --input overpass_plaza_raw.json \
  --streets-cache osm_highways.json \
  --atrio-input osm_atrio_sd.json
```

Artefactos generados (todos offline, deterministas):
- `public/data/plaza.geojson` (WGS84 `[lon, lat]`; origen local `[-96.725343, 17.060595]`, Zócalo).
- `pipeline/textures/cantera_pavers.png`: **losa cuadrada gris cálido claro** (referencia `quiosco/24.jpg`, piezas de ~60 cm en cuadrícula alineada, no a soga), 256×256 RGBA sin costuras, losa 64×64 texeles, juntas de 2 texeles de **muy bajo contraste** (`joint_scale` 0.92). Media medida RGB **(180.06, 178.07, 168.15)** ≈ **`#B4B2A8`**, hue 45–55°, saturación máx. 0.072, p5–p95 relativo **0.0895**, CV **0.021**, razón de continuidad sin costuras 0.99 en x y 0.94 en y.
- `pipeline/textures/cantera_verde.png`: sin cambios (media ≈ `#9aa596`, solo la usa el andador Alcalá). Tampoco cambian `grass.png` ni `tree_canopy_*.png`.
- Copias publicadas: `public/textures/cantera_pavers.webp` y `public/textures/cantera_verde.webp` (sin cambios), escritas por el mismo script junto a sus PNG.
- `pipeline/textures/grass.png` y `tree_canopy_0..3.png`: sin cambios (árboles y parques de otras tareas).

## Piso: Zócalo, Alameda y explanada

- **Zócalo** (way `30049804`): área real del polígono **8,852.95 m²**. Se generan con Shapely un campo interior (`field`) con la textura `cantera_pavers` (≈7,901 m²), una banda de borde perimetral de **2.6 m** (`border`), una fileta interior de **0.45 m** (`inlay`) y la línea de kerb (`kerb`, 0.24 m) del borde original.
- **Alameda de León** (way `30049809`): área real **3,683.78 m²**; mismo tratamiento (campo ≈3,004 m², borde 2.6 m, inlay 0.45 m, kerb). Se publica con `kind: "alameda"` para no duplicar el polígono peatonal de simulación de tráfico del Zócalo.
- **Explanada frente a la Catedral y hasta la Alameda**: **su contorno lo traza este proyecto a partir de las huellas, no es un polígono OSM**:
  - Región local de trabajo `(-120, -10, 120, 200)` m y semilla `(-20, 60)`. Se restan huellas z16 de `city.pmtiles` **excepto los `hide_ids` de `public/landmarks/*/meta.json`** (Catedral `173079` no recorta: la losa pasa bajo el modelo), calles vehiculares por `STREET_WIDTH_M`, andadores peatonales a su guarnición de 3.6 m, Alameda, Zócalo, fuentes y bloques del andador Alcalá, con **0.05 m** de holgura.
  - Se toman los componentes que contienen la semilla **o tocan la Alameda** sin tocar el borde de la región, más la banda de **2.5 m junto al Zócalo** (`zocalo.buffer(2.5)` menos máscaras) que cierra la franja beige entre el andador y el Zócalo en la cámara `frente`.
  - Resultado: **3 campos** `kind: "explanada"` (**10,331.3 m²**), sin `osm_id`. Verificado sobre el GeoJSON final redondeado: **0.0 m²** con **edificios que no son del modelo**, calles vehiculares, guarniciones peatonales (3.6 m) y fuentes. Lo mismo para `atrio` (**15,582.1 m²** bajo el modelo, 0.0 m² con los demás edificios y calles).
- En `src/plaza.ts`:
  - `PAVER_TEXTURE_PIXEL_RATIO` sube de **2 a 8**: con losas de 64×64 texeles en textura de 256 px, cada losa mide 8×8 CSS px (~**0.57 m** de lado a z20), en vez de losas gigantes de lejos.
  - `plaza-ground-field` (`fill-pattern: cantera_pavers`) acepta `plaza`, `alameda`, `explanada` y `atrio` (`part: "field"`). Encima se dibuja `plaza-ground-solid` (`fill-color: '#B4B2A8'`) con `fill-opacity` por zoom `14→1, 16→1, 18.5→0.9, 20→0.2`: **entre z16 y z18.5 domina el color liso** (100 % a 90 %) y la losa solo aparece suave de cerca.
  - Tonos neutros cálidos alrededor: borde `#BDBAB0`, inlay `#9C988E` (0.22), hairline `#9A968C`, kerb `#A5A196` para plazas y `#DED8CA` para `jardinera:kerb` (guarnición clara de piedra que contrasta con la tierra rojiza).
  - `jardinera-field` (`#B98F7A`) se dibuja **encima** de `plaza-ground-solid` y **debajo** de `plaza-kerb`, para que la tierra rojiza recreada no quede tapada por el piso del atrio y su guarnición de piedra quede por fuera.
  - `plaza-arena-field` (`kind: "plaza_arena"`) usa `ground_paving.webp` registrada como `plaza-arena-paving` (`pixelRatio: 2`) sobre base `#d6c6a6`: el mismo piso color arena de la plaza de la Soledad.
  - Andadores `highway=pedestrian` de calle (`src/streets.ts`): `pedestrianPaving: '#C9C5B8'` y `pedestrianKerb: '#A5A196'` (cantera clara neutra, distinguible del asfalto `#99958f`). `roads-path` (`src/style.ts`) sin `line-dasharray`, `line-color` `#C4BBA6` (`STREET_COLORS.path`), `line-opacity` máximo **0.5**.

## Andador Macedonio Alcalá (losa de cantera verde clara)

- **Centro real**: way OSM `467214667` (`highway=pedestrian`, `name=Calle de Macedonio Alcalá`), longitud **417.7 m**.
  - En OSM el tramo `highway=pedestrian` corre de **Av. Independencia** (a 112 m al noreste del polígono del Zócalo, junto a la Catedral) al cruce con **Allende/Gurrión**, esquina suroeste de Santo Domingo; el enlace de 112 m desde la esquina del Zócalo es `Calle de Doctor Aurelio Valdivieso` (residencial) y la continuación norte `918157678` también es residencial. Por la regla «`highway=pedestrian` en OSM» sólo se pinta el tramo peatonal; no se inventó piso sobre vialidades residenciales.
- **Ancho de fachada a fachada**: se muestrean rayos normales al eje cada 0.5 m contra las **huellas z16 de `public/data/city.pmtiles`** por ambos lados. Ancho medido: **mínimo 6.42 m, mediana 10.74 m, máximo 18.05 m**. Los huecos de más de 12 m (plazas/atrio, bocacalles) se interpolan/rematan con la mediana de fachadas de cada lado; no se usa un ancho nominal.
- **Calles que lo cruzan**: se detectan intersecciones con viales no peatonales de `osm_highways.json` (ángulo >30°; se descartan las continuaciones colineales Valdivieso/Alcalá norte). Se recorta el ancho de calzada por clase de `src/streets.ts`: Allende 6.2 m (s=0), Adolfo Gurrión 6.2 m (s=21.7), Manuel Bravo/Abasolo 7.5 m (s=95.3), Antonia Labastida 6.2 m (s=118.0), Murguía/Matamoros 7.5 m (s=207.1), José María Morelos 7.5 m (s=313.1), Independencia 8.5 m (s=417.7).
- **Geometría resultante**: **6 bloques** de piso continuo, longitud pavimentada **375.4 m**, área **3,905.8 m²**; se deja **0.05 m** de holgura en fachadas y calles para que, aun redondeando el GeoJSON a 7 decimales (~1.1 cm), no pise nada. Verificación con el GeoJSON final convertido de vuelta a metros locales: intersección **0.0 m²** con edificios, **0.0 m²** con calles que lo cruzan, **0.0 m²** con Zócalo/Alameda, **0.0 m²** con fuentes y **0.0 m²** con la explanada; distancia mínima a edificios **0.043 m**.
- **Color claro en el visor**: la textura `cantera_verde` se aclaró y desaturó hasta media ≈ `#9aa596` (antes `#7f8b7a`); las juntas de 3 texeles se ven en las losas. En `src/plaza.ts` la capa `andador-field` usa `fill-color: '#9aa596'` y `fill-pattern: cantera-verde` (pixelRatio 2), y `andador-edge` dibuja un borde gris verdoso `#738176` de 0.12 m. `installPlazaEnvironment` carga `textures/cantera_verde.webp` y `textures/cantera_pavers.webp` y las repone en `styleimagemissing`.
- Medición en la foto del visor (`andador_calle.png`): mediana RGB **(159, 170, 154)**, luminancia **166.6** (p5 133.2, p95 202.8); lectura gris-verde clara cercana a `#9AA596` con juntas visibles.

## Fuentes

- 6 ways reales, área total **309.0 m²**: cuatro fuentes del Zócalo de ~74 m² (9.7 m de diámetro) y dos fuentes pequeñas de la Alameda de 6.4 m² (2.86 m).
- Se publican como `fountain:field` (espejo de agua, color azul grisáceo `#6f97a3`) y `fountain:kerb` (borde de piedra), dentro del piso de su plaza (0.0 m² fuera de Zócalo/Alameda). Las capas `fountain-field` / `fountain-edge` se dibujan por encima del piso.
- En los centros de las seis fuentes coincide el mobiliario 3D de `parque.json` de otra tarea (chorro/ondas); no se tocó ese archivo. Las fuentes quedan legibles como cuenco de agua con el chorro existente.

## Exclusión de peatones: fuentes y quiosco

- Los polígonos de exclusión son los **4 campos de fuente del Zócalo** (`kind: "fountain"`, `part: "field"`) y el **contorno del quiosco** (`kind: "quiosco"`, `part: "footprint"`, 137.4 m²). El contorno del quiosco es un octágono de 6.80 m de circunradio (muro ancho medido ~139.5 m² en INEGI >2 m) más la escalera sur de 2.20 m × 3.0 m; queda dentro del campo del Zócalo.
- `parsePedestrianAreas` en `src/trafficMath.ts` convierte todas las fuentes (`fountain:field`) y el quiosco en **huecos** del polígono peatonal que los contiene (el campo del Zócalo pasa a tener 5 huecos: 4 fuentes + quiosco). `sampleInteriorPoints` y `pointInPolygonRings` ya respetaban huecos, así que los peatones ya no nacen ni caminan dentro de esos polígonos; el área ponderada del polígono descuenta los huecos.
- Prueba nueva en `tests/traffic.test.ts`: exige los 5 huecos y simula 1500 pasos comprobando que ningún peatón de plaza pisa una fuente ni el quiosco. **Antes del arreglo fallaba** (`expected 1 to be 6`: `zocalo.rings.length` sin huecos); después pasa. No fue necesario modificar `src/traffic.ts`; el permiso extra se usó solo en `src/trafficMath.ts` y `tests/traffic.test.ts` para esta exclusión.

## Portales del Zócalo: arcos de medio punto sobre columnas de cantera

- **Fuente y alcance**: la foto `20.jpg` se usó solo para mirar la forma (arcos de medio punto, columnas de cantera); los lados se sostienen con los cuatro ways peatonales **nombrados** de OSM (`Portal de Clavería`, `Portal de Palacio`, `Portal de Flores`, `Portal Benito Juárez`), que rodean los cuatro lados del Zócalo. No se copió la foto ni se inventaron lados.
- **Geometría**: en `src/districtGeometry.ts` (`portalArcadeEdges`, `addPortalArcades`), solo con `doors: true` (distrito detallado) y usando el anillo `plaza` de `centro.json` como referencia. Se seleccionan los frentes de edificios de `centro.json` que miran al Zócalo: longitud ≥4 m, altura ≥4 m, distancia del punto medio al anillo del Zócalo ≤10.5 m y normal saliente hacia el Zócalo (dot >0.2).
- **Resultado**: **9 edificios** del centro con arcada (`173072, 173074, 173076, 173077, 173078, 179727, 179728, 179729, 179730`), **9 frentes**, **319.3 m** de fachada y ~**100 crujías** de arcos; los frentes quedan dentro de 12 m de los 4 portales OSM (Clavería 2, Palacio 1, Flores 2, Benito Juárez 5).
- **Aspecto**: paramento de cantera clara que tapa los vanos de planta baja, pilastras/columnas de cantera con basa y capitel resaltadas ~0.18 m, arcos de medio punto con dovela de cantera, entablamento superior y vano rehundido en **gris azulado claro** (no negro; color lineal `[0.20, 0.24, 0.28]` ≈ sRGB (124,136,147)). Se omiten las puertas de madera en los frentes con arcada para no duplicar vanos; el resto de frentes conserva las puertas T13. Va en el mismo bucket/malla `doors` con material de vértices.
- Medición en foto del visor (`zocalo_18_9_s.png`): cantera iluminada mediana RGB **(174,169,154)**, luminancia **167.9** (p5 152.6, p95 199.2), dentro de 150–215; vanos en sombra mediana RGB **(99,105,106)**, luminancia **103.8** (gris azulado, >60, sin negro).

## Árboles

- Los **9 árboles** `kind: "tree"` de `plaza.geojson` son exactamente los 9 nodos `natural=tree` de OSM consultados; sus `osm_id`, coordenadas, `tone`, `crown_m`, `leaf_type` y `leaf_cycle` quedaron idénticos a la corrida base. No se tocaron ni se añadieron árboles (el arbolado del Zócalo/Alameda es de T14v).
- Comprobación: en `public/data/arboles.json` (2,372 árboles de otra tarea) y en los 9 árboles OSM, **0** caen dentro del contorno de exclusión del quiosco (137.4 m²) y **0** dentro de las 6 fuentes. Árbol más cercano al quiosco: **138.08 m**; a una fuente: **69.84 m**.

## Quiosco del Zócalo (rehecho con fotos de referencia)

- Ver también `CENTRO.md` y `geometry/quiosco.py`. Centro y altura medidos por este proyecto con INEGI 1.5 m (hoja **E14D47F3**, UPC superficie `889463843740` menos terreno `889463847120`): centro `[-96.7253456, 17.0605974]`, máximo **9.44 m**. El componente >2 m mide **139.5 m²** (caja 13.5×15.0 m) y guía la planta baja ancha; la huella `173075` de `city.pmtiles` (57.1 m², 8.74×8.66 m) guía el basamento ochavado superior.
- **Reconstrucción** tras mirar 8 fotos del quiosco (solo proporciones, partes y color; **sin adornos navideños**):
  - **Cubierta**: cúpula central alta de **bulbo alargado** con gajos/nervaduras de lámina gris azulada (dos tonos alternados y 8 nervaduras resaltadas), falda con **cuatro medios domos** pequeños en los lados diagonales alternados con paneles bajos en los cardinales, **crestería de hierro** (postes alternos + riel) alrededor de la cúpula y **guardamalleta recortada** de puntas colgantes en el alero.
  - **Plafón claro** crema bajo el alero con 8 nervios radiales de hierro.
  - **Columnas** delgadas de hierro oscuro gris azulado con basa, capitel y dos **ménsulas curvas** tangentes por columna (LOD1 con 3 tramos; LOD0 con 1).
  - **Barandales** de hierro en las dos terrazas (hueco al sur para las escaleras).
  - **Basamento de cantera clara de dos niveles**: nivel ancho y bajo (octágono R=6.80 m, muro + plinto/moldura, barandal, 8 pilastras en LOD1) con **escalera exterior de 7 pasos**, muros laterales inclinados y 4 pilares con remate; encima el basamento ochavado del quiosco (R=4.55 m) con piso de madera y 3 pasos cortos al sur.
- **Contrato y tamaño**: GLB con nodo identidad, base y=0, tope y=9.44 m, `NORMAL` unitarias y `_PANEL` uint8 sin normalizar; **6 paneles** (`basamento_cantera`, `hierro`, `plafon_crema`, `lamina_gris_azul`, `lamina_gris_azul_rib`, `piso_madera`). `lod0.glb` **107,960 B** (1,824 triángulos, 3,762 vértices) y `lod1.glb` **201,416 B** (3,474 triángulos, 7,104 vértices), dentro de los topes **110 / 250 KB**. Materiales lineales claros; sRGB/luminancia Rec.709: cantera (194,191,177)/190.5; hierro (108,115,121)/113.6; plafón (215,208,189)/208.1; lámina (162,173,186)/171.8; nervadura (142,153,166)/151.8; madera (170,147,115)/149.2.
- `meta.json` conserva `hide_ids: [173075]`, `height_m: null` (los 9.44 m son medida propia, no publicada), `y_max` 9.44, centro, `panels` y `source`; `public/landmarks/index.json` tiene descripción de visitante de **306 caracteres** (≤350) que cita la altura medida por este proyecto con INEGI. Lo no medido (geometría fina, ménsulas, crestería, guardamalleta, colores y reparto vertical) es **esquema de modelado**, no levantamiento.

## Capas MapLibre en `src/plaza.ts`

- `ANDADOR_IMAGE = 'cantera-verde'` y `ANDADOR_TEXTURE_PIXEL_RATIO = 2` (sin cambios). `PAVER_TEXTURE_PIXEL_RATIO = 8`.
- En `GROUND_LAYER_IDS` están también `pasto-seco-field` (`#97905A`) y `pasto-seco-edge` (orilla suave con `line-blur`), `plaza-arena-field` (`plaza_arena` arena `#d6c6a6`), `plaza-ground-solid` (velo liso `#B4B2A8`) y `jardinera-field` (`#B98F7A`, ordenada después de `plaza-ground-solid` y antes de `plaza-kerb`). `plaza-ground-field` incluye `plaza`, `alameda`, `explanada` y `atrio`.
- `installPlazaEnvironment` carga `cantera_pavers.webp`, `cantera_verde.webp` y `ground_paving.webp` (como `ARENA_IMAGE` `plaza-arena-paving`, `pixelRatio` 2), las repone en `styleimagemissing` y respeta `ensurePlazaLayerOrder`.
- Los arcos de portales no añaden capas: son geometría de la malla `doors` del distrito detallado (`src/districtGeometry.ts`), con el mismo material de props.

## Pruebas

`tests/plaza.test.ts` (14 pruebas) verifica, entre otras cosas:
- `plaza.geojson`: 49 features; 9 árboles reales ODbL; Zócalo `30049804` y Alameda `30049809`; 6 fuentes; 6 bloques de andador `467214667`; **3 campos de explanada** sin `osm_id` (suma >9500 m², `explanada_fields=3`); **1 campo de atrio** bajo modelo (>3500 m²); **3 campos + 3 kerb de jardinera** (`2–4`, `source: "recreacion"`) y `plaza_arena` (1 campo); `pasto_seco` (>150,000 m² con línea `edge`, 1 campo tras no recortar `edificiosTapados`); quiosco y conteos previos.
- Texturas: `cantera_pavers.png` gris cálido claro `#B4B2A8` (180,178,168 ±1), hue 35–70° sin verde, sat <0.10, p5–p95 5–14 %, CV 1–4 %, junta <12 % más oscura que el centro, seamless en malla 64×64; `cantera_verde.png` y `andador-field` sin cambios; `plaza-ground-field` acepta `explanada` y `atrio`; velo `plaza-ground-solid` y colores `jardinera`/`pasto_seco`; andadores peatonales `#C9C5B8`/`#A5A196` y `roads-path` continuo `#C4BBA6` con opacidad ≤0.5.
- `validateStyleMin` oficial de MapLibre sobre estilo base + ciudad + capas de plaza + nuevas capas, sin errores.
- Quiosco: `lod0 <110 KB`, `lod1 <250 KB`, nodo identidad, `_PANEL`, base y=0/tope 9.44, 6 paneles, `meta.json`/`index.json` coherentes y descripción ≤350 caracteres con INEGI.

`tests/district.test.ts` añade la prueba de arcos de portales (arcos de medio punto, vanos gris azulado, cantera, altura de entablamento >3.1 m solo en fachadas frente al Zócalo; sin Zócalo cerca no hay arcada). `tests/traffic.test.ts` añade la prueba de exclusión de fuentes y quiosco en los peatones de plaza.

## Reproducir y verificar

```sh
python3 -B pipeline/plaza.py --input overpass_plaza_raw.json --streets-cache osm_highways.json --atrio-input osm_atrio_sd.json
python3 -B pipeline/centro.py
python3 geometry/quiosco.py
pnpm test
pnpm build
node scripts/size-report.mjs dist
```

Atribución: © OpenStreetMap contributors (ODbL 1.0); texto de atribución incluido en `public/data/plaza.geojson`, en la fuente GeoJSON de MapLibre (`attribution` en `addSource`) y en el panel «Fuentes» de la interfaz. El quiosco y el arbolado conservan sus propias atribuciones.