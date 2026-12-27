# Partidos en vivo sobre canchas reales (Oaxaca)

Capa 3D de partidos simulados y deterministas sobre canchas reales de OpenStreetMap en Oaxaca, construida sin red a partir de `pipeline/source/osm_verde.json` (© OpenStreetMap contributors, ODbL 1.0) y del contorno del **Estadio Tecnológico de Oaxaca** (way `122061860`) en `pipeline/source/osm_lugares.json`. Los partidos y jugadores son una **recreación**: no son encuentros reales ni planteles reales.

## Archivos

- `pipeline/build_matches.py` — generador offline reproducible: `python3 -B pipeline/build_matches.py` (con el `python` del venv del proyecto).
- `public/data/partidos.json` — lista compacta JSON.
- `src/matchMath.ts` — simulación pura determinista (sin DOM ni three.js) y utilidades geométricas.
- `src/matches.ts` — `Matches3DLayer(map, MercatorCoordinate)` (`CustomLayerInterface` de MapLibre), ya montada desde `src/extras.ts`.
- `tests/matches.test.ts` — 16 pruebas: datos OSM, estadio, tamaños por equipo, contención, determinismo, presupuesto gráfico y pausa de `triggerRepaint`.

## Formato de `partidos.json`

Arreglo de tuplas compactas:

```
[sport, lng, lat, length_m, width_m, heading]
[sport, lng, lat, length_m, width_m, heading, "stadium"]   // cancha dentro del Estadio Tecnológico
```

- `sport`: `soccer`, `futsal`, `basketball`, `tennis` o `volleyball`. Canchas sin `sport` u otros deportes no generan partido.
- `length_m`, `width_m`: lados del rectángulo mínimo rotado (Shapely en metros locales), `length_m >= width_m`; solo polígonos con **fill** `area / area(rect) > 0.8`.
- `heading`: rumbo brújula en grados (horario desde el Norte, `[0, 180)`) del eje largo.
- Flag `"stadium"`: solo la cancha de fútbol cubierta por la huella del Estadio Tecnológico (`way 122061860`).
- **Total generado:** **80 canchas** (37 soccer, 30 basketball, 11 tennis, 2 volleyball), 1 con `"stadium"`. Se descartaron 38 por edificio o calle sobre más de 3 % de la cancha (`no_match` en `pipeline/placement_report.json`).

### Campo del Estadio Tecnológico

La única cancha de fútbol dentro de la huella del estadio en OSM mide **124.4 × 82.8 m** porque es el terreno completo, no la cancha reglamentaria. Siguiendo el brief, el campo publicado en `partidos.json` es de **105 × 68 m**, **centrado** en esa misma cancha/rectángulo OSM y con el mismo rumbo (`soccer, -96.74647, 17.080404, 105.0, 68.0, 177.0, "stadium"`). El test comprueba el centro (contra el rectángulo mínimo OSM, < 0.5 m) y el flag dentro del contorno del estadio.

### Sin canchas en techos, calles ni edificios

- Se excluyen explícitamente polígonos con etiquetas `building` o `location=roof` y cualquier cancha donde `pipeline/clearance.py` (edificios y asfalto de `city.pmtiles` tal como se dibujan) ocupe más de **3 %** de su área; el centro tampoco puede quedar dentro de un edificio ni sobre asfalto.
- `pipeline/check_placement.py` revisa `partidos.json`: **79** canchas no-estadio, **0** en edificios y **0** sobre asfalto. Una revisión adicional del rectángulo completo de las 80 canchas da **0** con más de 3 % de edificio/asfalto.

## Simulación (`src/matchMath.ts`)

- `MatchSimulation(pitch, seed?)`: pasos con `step(dt)` (`dt` en segundos, acotado a `0..0.1`), RNG mulberry32 determinista, cero asignaciones de heap por paso; coordenadas locales `(x, y)` en metros respecto al centro de la cancha.
- Tamaños por equipo: soccer 11 si `length_m >= 80` (el Estadio Tecnológico, 105 m, juega 11 vs 11), 7 si `45 <= length_m < 80`, 5 si `< 45`, más árbitro; futsal y basketball 5; tenis 2 (dobles); voleibol 6. Nadie sale de la cancha (contención estricta por paso) y en tenis/voleibol cada jugador permanece en su mitad.
- Balón con altura `z`, vuelos parabólicos, goles con saque de centro, atajadas, pases, disparos, rebotes y rallys; determinista con la misma semilla.

## Capa 3D (`src/matches.ts`)

- Visible en modo 3D con **zoom ≥ 17** y solo las **3 canchas más cercanas al centro de cámara dentro de 600 m** (`MATCHES_MIN_ZOOM = 17`, `MATCHES_MAX_DIST_M = 600`), adaptándose al `ciudad.json` de Oaxaca.
- Presupuesto gráfico: **5 `InstancedMesh` = máximo 5 draw calls**; 56 triángulos por jugador (< 60), `frustumCulled = false`.
- Simulación a **30 pasos/s** (`FRAME_INTERVAL_MS`), buffers reutilizados y `triggerRepaint` solo cuando se puede animar; nunca pide cuadros si no hay cancha en rango, zoom < 17, modo 2D, pestaña oculta, Vida pausada (`atlas-life`/`setPlaying(false)`) o `prefers-reduced-motion`.

## Verificación

- `build_matches.py`: `wrote 80 pitches ... by sport: {'soccer': 37, 'tennis': 11, 'basketball': 30, 'volleyball': 2} | stadium flags: 1 | blocked: 38`; `stadium pitch: ['soccer', -96.74647, 17.080404, 105.0, 68.0, 177.0, 'stadium']`.
- `check_placement.py`: `partidos.json: 79 objects, 0 in buildings, 0 on asphalt` (exit 0).
- `pnpm test`: `tests/matches.test.ts` **16/16** y `tests/placement.test.ts` (partidos) en verde.
