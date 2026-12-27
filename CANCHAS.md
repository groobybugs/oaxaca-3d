# Canchas de Oaxaca

Marcas blancas, props 3D y esquema de béisbol de las canchas de
`pipeline/source/osm_verde.json` (Overpass, ODbL, OpenStreetMap contributors, base
`2026-12-26T18:37:36Z`). Sin red. Generador:
`python3 -B pipeline/build_courts.py` (con `python3` del entorno `VENV` del pipeline, p. ej. tras `export PATH="$VENV/bin:$PATH"`).

## Archivos

- `public/data/canchas.json`: `lines` (polilíneas `[lng, lat]`), `props`
  (`["goal"|"hoop", lng, lat, heading]`), `areas` (polígonos `baseball_grass` y
  `baseball_dirt` del Estadio Yu'va) y `schemas` (declaración de los dos campos
  especiales). Heading en grados, sentido horario desde el norte.
  **24,961 B gzip** (`zlib.gzipSync` nivel 9 de Node), bajo el tope de `120 KiB` (`120 * 1024 = 122,880 B` de `tests/courts.test.ts`). 683 líneas, 172 props y 2 áreas (**92,502 B crudos**; `build_courts.py` reporta además `gzip 25466` con `gzip.compress` de Python nivel 9).
- `src/courts.ts`: `installCourts(map)`, `CourtProps3DLayer`, `courtAreaLayerDefinitions()`,
  `ensureCourtLayerOrder(map)` y `parseCourtData(raw)`.
- `tests/courts.test.ts`: marcas dentro del polígono o estadio (0.3 m), porterías en
  ambos extremos, conteos por deporte, campos especiales y capas.

## Qué es real y qué es representativo

El borde de cada cancha es el anillo OSM, sin mover vértices. No hay nodos de portería,
aro ni cotas de pintura en el extracto. El trazado interior y los props son
representativos: proporciones de reglamento escaladas al largo y ancho reales de esa
cancha (rectángulo mínimo rotado) y recortadas al polígono. No son medidas de campo.

Una cancha es aproximadamente rectangular si el área del polígono supera 0.8 veces el
rectángulo mínimo rotado. Si no lo es, o si el deporte no está en la lista, solo lleva borde.

| deporte | canchas OSM | trazado si es rectangular | props |
|---|---:|---|---|
| soccer | 47 | borde, mediocampo, círculo central, áreas grande y chica | portería en ambos extremos |
| basketball | 49 | borde, mediocampo, círculo, zonas | aro en cada extremo |
| tennis | 20 | borde, red, líneas de servicio | ninguno |
| volleyball | 3 | borde, red, líneas de ataque (como líneas de servicio) | ninguno |
| baseball | 8 | borde real; el Estadio Yu'va lleva esquema de campo (abajo) | ninguno |
| sin sport, skateboard, multi, pelota, etc. | 18 | solo borde (más los especiales documentados) | ninguno |

Proporciones representativas usadas al escalar: fútbol 105 x 68 m (círculo 9.15 m,
área 16.5 x 40.32 m, área chica 5.5 x 18.32 m); básquetbol 28 x 15 m (círculo 1.8 m,
zona 5.8 x 4.9 m); tenis 23.77 x 10.97 m (servicio a 6.40 m, ancho de singles 8.23 m);
voleibol 18 m con líneas a 3 m de la red. La portería 3D mide 7.32 x 2.44 m y el aro está
a 3.05 m; ambos son modelos genéricos, no un levantamiento. En esta corrida hay 172 props:
84 porterías (42 canchas de fútbol) y 88 aros (44 canchas de básquetbol).

## Campos especiales declarados como esquema

### Estadio Yu'va (béisbol)

OSM conserva la huella del antiguo Estadio Eduardo Vasconcelos (way `255181842`, 149 x
127 m), en el mismo predio del Yu'va inaugurado el 22 de mayo de 2026. No hay plano
publicado del nuevo estadio: **es un esquema**, no una reproducción del recinto.

- Se usa la ficha de Wikipedia en español del Estadio Yu'va:
  **jardín izquierdo 330 ft (100.6 m), central 410 ft (125.0 m), derecho 330 ft (100.6 m)**.
  La otra ficha (Wikipedia en inglés, 339/400/339 ft) no se mezcla.
- Se dibuja sobre el polígono OSM: pasto (`baseball_grass`), tierra de infield
  (`baseball_dirt`, radio representativo 42 m), diamante de base paths de 90 ft
  (27.43 m por lado) y dos líneas de foul a 45° de la línea central, recortadas al
  polígono del estadio y a los claros sin edificio/asfalto.
- La orientación de la casa se elige de forma determinista maximizando el área de
  campo dentro del polígono OSM; no es un rumbo levantado.
- Regla general: todo way `leisure=pitch` con `sport=baseball` cuyo polígono queda contenido
  por completo dentro del polígono del estadio de béisbol (como `255182813`, 100 % dentro de
  `255181842`) no emite líneas de cancha propias, porque dentro del estadio ya se pinta el
  esquema de béisbol; queda anotado en `covered` de `placement_report.json` (que en total tiene **15** entradas, ver «Nada encima de nada»).

### Estadio Tecnológico (fútbol)

El way `122061860` (`leisure=stadium`) contiene el terreno completo; la cancha de OSM
(way `621762553`) mide ~124 x 83 m, pero el campo publicado es de **105 x 68 m**
(Wikipedia en inglés). Para ese campo se dibuja un
rectángulo de 105 x 68 m centrado en el polígono OSM, con el trazado de fútbol y las
porterías en sus extremos. El way queda en `placement_report.json` → `resized: [621762553]`.

## Capas

`installCourts` es idempotente, pide `data/canchas.json` con URL relativa y sin
`force-cache`. Dibuja:

- `court-markings` (líneas blancas, desde zoom 16, ~0.12 m con mínimo de 1 px) encima de
  `green-pitch-*` y debajo de vialidades y edificios.
- `court-areas` (`court-baseball-grass` y `court-baseball-dirt`, polígonos de relleno)
  encima de `green-pitch-*`, debajo de las líneas y de vialidades/edificios.

`CourtProps3DLayer` es una capa custom de MapLibre. `setMode3D` la enciende o apaga.
Dibuja porterías y aros como dos `InstancedMesh` (como mucho 2 draw calls) desde zoom 16.5
y solo a menos de 900 m del centro de la cámara. El renderer, la elevación de terreno y
la matriz siguen la técnica de `src/vegetation.ts`. `three` entra solo con `import('three')`.

## Casas sobre canchas: huellas falsas y canchas sobre tejados

Dos reglas generales (sin listas de ids en código):

1. **Huella falsa en cancha (`pipeline/huellas_falsas.py`)**: a los criterios previos de
   `sin_techo` se suma una variante para huellas no-OSM (Microsoft/Google Overture, nunca
   `OpenStreetMap`) de área **≥15 m²** con **≥20 % de su área dentro de polígonos
   `leisure=pitch`** de `pipeline/source/osm_verde.json` y **<15 % de píxeles con INEGI ≥2 m**,
   cuando además Google no ve un techo: **mediana de presencia Google <0.5** o **INEGI máximo
   <1 m junto con altura Google mediana <2 m**. La mediana de presencia se mide en la máscara
   propia del polígono (más robusta que «fracción ≥0.5 <0.15» en huellas de pocos píxeles de
   1.5 m), igual que en la excepción de hangar y en la regla `arbol`. El motivo guardado en
   `pipeline/source/huellas_falsas.json` es **`sin_techo`** (no se pierde al regenerarla: la
   produce `huellas_falsas.py` mismo; dos corridas dieron `sha256`
   `69d4189d20d4b787f352a8e6045d43bb7721cf79801b4e20c84b30ebb6b53898`). Resultado: **569 huellas
   falsas** en total (527 `sin_techo`, 23 `aeropuerto`, 7 `demolido`, 12 `arbol`), **25 más** que
   las 544 previas y **0 quitadas de las anteriores**.

2. **Cancha mal puesta sobre tejados (`pipeline/build_courts.py`)**:
   - `COVERED_SHARE` baja de **0.35 a 0.05**: una cancha con **más de 5 % de su polígono bajo
     edificios** no se pinta (borde, marcas ni porterías/aros) y queda en `covered` de
     `pipeline/placement_report.json`. Antes quedaban canchas con hasta un tercio bajo casas
     reales. Los roces de borde menores (≤5 %) siguen dibujados con las líneas recortadas por
     `clear.clip` para no pasar por edificios.
   - Además, todo `pitch` de `baseball` íntegramente dentro del polígono del estadio de béisbol
     se omite de las líneas de `pitches` (ver arriba).

### Evidencia y decisión caso por caso (cruces >10 m² entre `canchas.json` y `city.pmtiles`)

Un cruce aparte, hecho al revisar y fuera de este repositorio, compara los polígonos de cancha presentes en `canchas.json` y sus
`areas` contra `buildings` de `city.pmtiles` (uniendo por `id` de feature los recortes de
tesela, en EPSG:32614) y reporta m² y porcentaje respecto a cancha y a edificio, junto con
INEGI 1.5 m y Google 2.5D.

- **Huellas falsas añadidas (25 ids, todas motivo `sin_techo`)**: todas son Microsoft o Google
  con `h` estimada por omisión (3.0 m `estimated` en `city.pmtiles`, sin tag `height`), INEGI
  p75 ≤**1.19 m** y fracción INEGI ≥2 m ≤**14 %** en su máscara propia. Columnas: p75 INEGI (m)
  y «mediana presencia Google / mediana altura Google (m)» en la rejilla de 1.5 m del generador:

| id Overture | Dataset | Área m² | Cruce cancha m² (% del edif.) | Cancha(s) OSM | INEGI p75 (m) | Google med. pres. / altura | Motivo |
|---|---|---:|---:|---|---:|---:|---|
| `1532052b-c1ea-4331-a086-70bd5f81d90d` | Google | 27.0 | 27.0 (100.0 %) | `253385804` | 0.13 | 0.609 / 1.79 | `sin_techo` |
| `2bd32462-fd47-47a6-a84b-61a84f38a6a2` | Google | 299.0 | 269.8 (90.2 %) | `832977165` | 0.03 | 0.431 / 1.52 | `sin_techo` |
| `370f4f61-ff09-490c-9a45-f27f6e7d3d16` | Microsoft | 57.0 | 50.6 (88.7 %) | `629398131` | 0.0 | 0.892 / 0.5 | `sin_techo` |
| `53d177c7-a3ba-408b-820b-8355d61d8858` | Microsoft | 65.2 | 52.5 (80.4 %) | `629398131` | 0.0 | 0.876 / 1.5 | `sin_techo` |
| `58069671-63af-40bc-b98e-7fe5879f0edd` | Google | 21.2 | 21.2 (100.0 %) | `832977167` | 0.0 | 0.240 / 0.02 | `sin_techo` |
| `5969ca7c-1262-4b45-9d3b-91832dca0d9d` | Microsoft | 43.4 | 43.4 (100.0 %) | `835555273` | 0.0 | 0.664 / 0.5 | `sin_techo` |
| `62089704-9602-48c3-baef-72f93aeb6011` | Microsoft | 48.5 | 19.0 (39.2 %) | `253386069` | 0.0 | 0.316 / 0.38 | `sin_techo` |
| `7d617269-1fe3-4f63-a460-e0de45ec1ab3` | Google | 17.0 | 17.0 (100.0 %) | `1342034881` | 0.0 | 0.020 / 0.0 | `sin_techo` |
| `8672b861-0771-44c1-b1e5-f7e76dd570a0` | Google | 29.3 | 11.7 (39.8 %) | `1356793527` | 0.0 | 0.060 / 0.0 | `sin_techo` |
| `8f039c28-f448-4b49-b6d5-93ac879ef5ae` | Google | 39.7 | 30.9 (77.9 %) | `832977167` | 0.0 | 0.301 / 0.49 | `sin_techo` |
| `9a054f22-ce3a-4c20-b385-913f48b9fc5d` | Microsoft | 326.9 | 279.9 (85.6 %) | `1553523302` | 0.0 | 0.462 / 0.05 | `sin_techo` |
| `a3a69da5-897b-46b5-b370-316572f1a7f6` | Google | 84.5 | 84.3 (99.7 %) | `383029121` | 1.19 | 0.295 / 0.0 | `sin_techo` |
| `afd62a5b-7f4f-4af9-8b85-4c38ac36566d` | Google | 40.4 | 40.4 (100.0 %) | `556161854` | 0.02 | 0.197 / 0.72 | `sin_techo` |
| `b0864603-4493-464f-8d6b-1b0e658c611c` | Google | 312.7 | 304.5 (97.4 %) | `123502092`, `123502094` | 0.32 | 0.293 / 0.42 | `sin_techo` |
| `b1c5a380-ab31-40e4-ba35-d41f8b1684e3` | Google | 34.1 | 7.5 (21.9 %) | `120745057` | 0.3 | 0.000 / 0.0 | `sin_techo` |
| `b7163a4c-d0d9-4d9c-99b7-395d324a1173` | Google | 20.1 | 20.1 (100.0 %) | `556161854` | 0.0 | 0.053 / 0.0 | `sin_techo` |
| `b8abd014-bb24-44d2-b821-4a58f54bf801` | Microsoft | 35.4 | 13.3 (37.5 %) | `1434457564` | 0.05 | 0.440 / 1.29 | `sin_techo` |
| `c2b7bd24-2f16-4cfe-ad59-0a4f7c9e2d8f` | Google | 21.5 | 21.5 (100.0 %) | `1342034881` | 0.02 | 0.017 / 0.0 | `sin_techo` |
| `c8cafa10-d50e-44e0-b7c9-0f262ca9a8dc` | Microsoft | 43.7 | 43.7 (100.0 %) | `817679568` | 0.19 | 0.197 / 0.0 | `sin_techo` |
| `d0f396cc-9b02-474e-94fa-5ffafc485a1c` | Microsoft | 374.6 | 369.2 (98.6 %) | `123502097` | 0.05 | 0.296 / 0.53 | `sin_techo` |
| `d3f70b53-4fd0-431a-905b-b8686b8d53b8` | Google | 20.5 | 20.5 (100.0 %) | `122178352` | 0.23 | 0.053 / 0.0 | `sin_techo` |
| `ea440085-6264-4c77-9a19-4422a7138248` | Microsoft | 33.6 | 33.6 (100.0 %) | `383029122` | 0.02 | 0.353 / 0.5 | `sin_techo` |
| `f219c2e7-4109-4dee-90e6-6617631fc80d` | Microsoft | 45.8 | 45.8 (100.0 %) | `1342034876` | 0.28 | 0.207 / 0.4 | `sin_techo` |
| `f89dda52-0425-40a1-b720-cdba265f1d2e` | Google | 32.4 | 32.4 (100.0 %) | `1424076211` | 0.2 | 0.221 / 0.54 | `sin_techo` |
| `fc6ce2ec-08d4-4a17-a7b3-5aaee595ecb1` | Google | 21.7 | 8.0 (36.9 %) | `120745057` | 0.0 | 0.000 / 0.0 | `sin_techo` |

Las tres ubicaciones señaladas se comprueban contra `city.pmtiles`, `canchas.json` y
`placement_report.json` versionados (re-correr `python3 -B pipeline/build_courts.py` da exit 0 y salidas byte a byte idénticas a las versionadas):
- **Sur del aeropuerto** (canchas de básquetbol alrededor de `-96.7204, 16.9985`): la huella
  `f89dda52-0425-40a1-b720-cdba265f1d2e` (área **32.4 m²** e INEGI p75 `0.2` m en la tabla anterior)
  es huella falsa `sin_techo` y ya está omitida del `city.pmtiles` versionado (los slots Overture
  `74650` y `74642`, que son los UUID `fc6ce2ec-08d4-4a17-a7b3-5aaee595ecb1` y
  `b1c5a380-ab31-40e4-ba35-d41f8b1684e3` de la tabla, tampoco existen en `city.pmtiles` z16).
  La cancha vecina `120745057` **ya está dibujada** en el `canchas.json` versionado: figura en
  `cut` de `placement_report.json` (23 recortadas; líneas recortadas por `clear.clip`), no omitida.
- **Polígono grande de béisbol al sur del Estadio Vasconcelos/Yu'va** (`255181834`, 11,792 m²,
  entre lat `17.06819` y `17.06913`, fuera del estadio): **lo malo es la cancha**. Las cuatro
  naves dentro (`185569`, `185570`, `185571`, `185572`, 100 % de sus áreas dentro de la cancha,
  1,586 m² sumados = 13.45 % del polígono) son **techos reales**: rectángulos largos de 41–42 x
  8–12 m de largo y forma regular (llenado MRR 0.91–1.00), fuente Microsoft ML con altura
  `inegi` (2.5–3.5 m), INEGI p50 1.74–2.82 m / p75 2.41–3.33 m (40–94 % de píxeles ≥2 m) y Google
  presencia mediana 0.67–0.95 / altura 2.5–3.7 m. Ya existían en INEGI 2017–2018. No se quitan de
  `huellas_falsas.json`: se dejan de pintar las marcas de la cancha por `COVERED_SHARE = 0.05`.
  Además `255182813` (béisbol dentro del estadio) ya no duplica borde encima del esquema de
  béisbol del estadio.
- **Cancha al oriente de la ciudad** (`556161854`, fútbol sobre tierra `surface=dirt`, sin
  iluminación, en `-96.6833, 17.0393`): **las dos casitas eran huellas falsas**. Son de Google
  Open Buildings, sin tag `height` y altura `estimated` 3.0 m:
  `afd62a5b-7f4f-4af9-8b85-4c38ac36566d` (**40.4 m²**, INEGI p75 `0.02` m y presencia Google
  mediana `0.197` en la tabla) y `b7163a4c-d0d9-4d9c-99b7-395d324a1173` (**20.1 m²**, INEGI p75
  `0.0` m y presencia Google mediana `0.053` en la tabla; las áreas UTM de las tres fichas
  corregidas coinciden con la columna `Área m²`). Las tres entradas están en `huellas_falsas.json`
  con motivo `sin_techo` y ya no están en `city.pmtiles`. Además `556161854` está en `covered`
  por el corte de una calle y **no se pinta** (ver «Canchas partidas por una calle dibujada»).

Otras canchas que quedan en `covered` por la regla general (>5 % bajo edificios del
`city.pmtiles` versionado, comprobado calculando la intersección en UTM de cada pitch de
`osm_verde.json` con las huellas de `city.pmtiles` z16 y presentes en `placement_report.json`):
`383029119` (**33.29 %**, bajo el edificio `227653` de 10.5 m `inegi`), `255347891` (**14.55 %**,
bajo `148930` `inegi` y `148931` `google`), `253386069` (**5.71 %**, bajo `167059` de 6.0 m
`inegi`), `629398130` (**6.45 %**, bajo `111103` `google` con `h` 3.0 m redondeado en tesela) y
`832977170` (**8.00 %**, bajo `126327` `estimated` con `h` 3.0 m). Las canchas `123502092`,
`123502097` y `832977165` no están en `covered` (`15` ids en total en la lista versionada).

## Nada encima de nada

`pipeline/clearance.py` lee edificios y asfalto de `city.pmtiles` tal como se dibujan.
De las 145 canchas OSM de Oaxaca contra el `public/data/city.pmtiles` versionado (270,337 edificios):
**15** quedan en `covered` y no se pintan (14 por tejado/béisbol + 1 partida por una calle, abajo);
**23** se recortan; **2** se quedan sin porterías ni canastas porque no caben; **1** (Estadio
Tecnológico) usa el campo de 105 x 68 m. Quedan **172 props** (84 porterías y 88 aros), **683 líneas**
y **2 áreas**. El peor vértice de marca queda a **0.0072 m** del polígono (tolerancia 0.25 m del
generador y 0.3 m de la prueba).

`python3 -B pipeline/check_placement.py` revisa además que ningún prop quede dentro de un
edificio, sobre el asfalto o a menos de 0.5 m de otro objeto: contra el
`public/data/city.pmtiles` versionado da (exit 0, comprobado) `canchas.json: 172 objects, 0 in
buildings, 0 on asphalt`, `arboles.json: 0 arboles/arbustos/plantas sobre canchas, pistas o agua`
y `overlaps < 0.5 m: 0`. Sin `--huellas` ni variable `HUELLAS_HITOS` imprime además
`huellas_hitos: archivo no encontrado (usa --huellas o HUELLAS_HITOS); omitido` y aun así sale
con `0` (esa comprobación queda omitida si no se le pasa huella externa). `pnpm test` incluye
`tests/placement.test.ts` y pasa.

### Canchas partidas por una calle dibujada

Regla general en `pipeline/build_courts.py` y `pipeline/build_green.py` (helpers compartidos
`load_street_surfaces` e `is_street_split_court` en `pipeline/build_tiles.py`, sin lista de ids):
se resta del polígono OSM de la cancha la banda de la calle dibujada en z16 (asfalto + banqueta,
es decir la carcasa de `roads-casing`/`roads-local-casing`/`roads-bus-casing`, siempre más ancha
que el asfalto `w` o de clase; senderos `path` y andadores `pedestrian` sin banqueta no cuentan).
Si quedan **2 o más partes** poligonales (>1 m²) y la **segunda mide ≥10 % del área** del polígono,
esa cancha no se dibuja: ni borde, ni marcas, ni porterías/aros en `canchas.json`, ni piso `pitch`
en `verde.geojson` y `superficies.pmtiles`. El id queda en `covered` de `placement_report.json`,
como las tapadas (`build_courts` lo escribe directo y `build_green` lo une con los `covered` previos).

Salió **1 cancha** (≤8, así que se quitó):

| OSM way | Deporte y posición | Área OSM (metros locales) | Partes tras restar calle | 2.ª parte | Calle que la parte |
|---|---|---:|---|---:|---|
| `556161854` | `soccer` (`-96.6833, 17.0393`) | 1,807.7 m² | 2 (809.6 y 559.6 m²; 438.5 m² bajo la calle) | 30.96 % (559.6 m²) | `residential` sin nombre (asfalto `w`=6.2 m, carcasa 9.2 m) |

Comprobado sobre los archivos versionados (y en corrida de los scripts sobre copia temporal):

- **0** líneas de `canchas.json` intersectan el interior de `556161854` recortado `1` m hacia dentro (buffer `-1 m` en UTM 14N), porque está en `covered` y `build_courts.py` no genera líneas para `covered`.
- `verde.geojson` tiene **144** polígonos `pitch` (de 145 pitches OSM) y `metadata.dropped.pitch_street_split: 1`, sin ninguna feature con `osm_id: 556161854`; `superficies.pmtiles` empaqueta ese `verde.geojson` (no lee `556161854` de otro lado), así que tampoco aporta polígonos `pitch` de ese way. Las áreas de la fila de la tabla coinciden exactas con `load_street_surfaces` e `is_street_split_court` en metros locales del pipeline (`1,807.7 m²`, partes `809.6` y `559.6` m², calle `438.5` m², `30.96 %`).
- La exclusión de arbustos/plantas usa los polígonos `pitch` de la propia corrida (no releyendo el `verde.geojson` anterior del disco). Verificado en copia temporal: `build_courts.py` deja `canchas.json` y `placement_report.json` byte a byte iguales a los versionados, y dos corridas seguidas de `build_green.py` dan `verde.geojson`, `arboles.json` y las 180 zonas byte a byte idénticas entre sí y a las versionadas.