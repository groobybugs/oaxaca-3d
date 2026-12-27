# Vuelos: aeronaves y helicópteros (`flights-3d`)

> **Es una recreación, no tráfico aéreo en vivo.** No hay horarios, matrículas, operadores, rutas reales ni posiciones reales de aeronaves. Lo real es el terreno de juego: pista 01/19, rodaje B, posición 3, posiciones 7-9 y los 3 helipuertos de OpenStreetMap (© OpenStreetMap contributors, ODbL 1.0).

## Qué se ve

- **Flota representativa en circuito** (`PLANE_COUNT = 4`): **dos reactores de pasillo único tamaño A320** (37.6 m de largo × 35.8 m de envergadura), **un regional tamaño E190** (36.2 × 28.7 m) y **un turbohelice monomotor tamaño Cessna 208B** (12.7 × 15.9 m). Librea genérica blanca/gris, **sin nombres, colores ni logotipos de aerolíneas**. Cada modelo mide < 400 triángulos (límite del brief: < 600).
- **Ciclo:** cada avión despega desde la intersección del rodaje B, vuela el circuito por el este, aterriza en la 01, frena, sale por el rodaje **B** real (way `26560972`), sigue la línea real de la **posición 3** (way `913817263`), se detiene 15 s, da la vuelta sobre la plataforma y regresa por B a la pista. El centro se detiene 18.8 m antes del tope OSM para que la nariz del A320 quede en el tope real; el giro de 180° (radio 6 m) y el tramo de reincorporación son representativos y quedan dentro de la plataforma. Nunca hay dos aviones en la pista y la separación entre aeronaves se mantiene (> 28 m en la prueba).
- **3 aviones estacionados quietos** en posiciones reales de OSM que el circuito activo no usa: `ref` **7** (regional), **8** (turbohelice) y **9** (reactor), todas con su nariz hacia el tope de su línea `parking_position`. Las posiciones 1, 2, 4, 5 y 6 tienen huellas pequeñas de edificio de 3 m en `city.pmtiles` (Overture/Google "estimated"); se dejan libres para no incrustar aviones en esos edificios.
- **3 helicópteros** recorriendo ida y vuelta solo entre los **3 helipuertos reales de OSM**: nodo `4336406392` (SO) y ways `662292682` / `662292683` (NE). Rutas `[0,1]`, `[1,2]`, `[2,0]`; no se inventan helipuertos ni se usa ninguna azotea (Vía Dorada no existe en los datos de Oaxaca).

## Archivos

| Archivo | Contenido |
| --- | --- |
| `pipeline/build_flights.py` | Genera `public/data/vuelos.json` (~1.9 KB) desde `osm_aeropuerto.json` y comprueba el relieve con `public/data/dem` |
| `src/flightMath.ts` | Circuito, rodaje y rutas de helicóptero, sin `three`; tablas muestreadas a 0.2 s |
| `src/aircraftGeometry.ts` | Cinco modelos propios low-poly (A320, E190, C208B, 2 helicópteros), todos < 400 triángulos |
| `src/flights.ts` | Capa `CustomLayerInterface`; **8 llamadas de dibujo** (5 modelos + palas + discos + sombras) |
| `tests/flights.test.ts` | Pista/rodaje/posiciones OSM, pista liberada, alturas, helicópteros, modelos y pausa de repintado |

## Datos y relieve

- **Pista:** `data.runway[0]` = umbral 01 (SO, último vértice del way `26560969`), `data.runway[1]` = umbral 19 (NE, primer vértice). Largo local 2,445 m, rumbo 15.7°.
- **Circuito representativo por la derecha (este), lejos de la ciudad:** `upwind 5400 m`, `offset 1800 m`, `base -6000 m`, altura de crucero **300 m** sobre la pista. Aproximación y ascenso son rectos y largos sobre el eje; los virajes son amplios. `build_flights.py` muestrea el recorrido contra el DEM Copernicus GLO-30 y falla si no libra 100 m:
  - **margen mínimo del circuito en vuelo (fuera del eje de pista): 194 m**;
  - **margen mínimo en todas las muestras con altura ≥ 100 m: 102 m**;
  - helicópteros: mínimo 180 m en la ruta y 177 m en crucero sobre el terreno.
  El ascenso/descenso final toca la pista por definición (0 m en el momento de aterrizar/despegar); las cotas de las aeronaves en tierra se consultan al relieve del visor y la cota de referencia del aeropuerto es la máxima del eje (1520 m) para que el ascenso no quede por debajo del terreno.
- **Posiciones:** `parked` son `[lon, lat, heading]` del centro del avión, respaldado desde el tope de la línea OSM según el largo del modelo. `taxiHoldIndex` marca el punto de espera sobre la línea de la posición 3.

## Rendimiento y encuadre

- Visible desde **zoom ≥ 14**. Solo pide cuadros (`triggerRepaint`) si la capa está en 3D, **Vida** activa (`atlas-life` con `detail: true` y no `prefers-reduced-motion`), pestaña visible y alguna aeronave en movimiento cae dentro de la vista. Con el mapa quieto y Vida apagada no se dibuja ningún cuadro; sin aeronaves en movimiento a la vista tampoco. Los aviones estacionados no animan.
- La carga de `vuelos.json` y `import('three')` es diferida; si el aeropuerto no está en el encuadre no se pide ningún cuadro al terminar la carga, así que no tapa la primera carga de la ciudad 3D.
- De lejos las aeronaves en vuelo se agrandan hasta 3.2× para distinguirse; en tierra van a escala real. Los aviones en tierra se apoyan en `queryTerrainElevation` (ruedas a cota de terreno) y los helicópteros en la cota de su helipuerto.

## Verificación

- `build_flights.py`: `pista 2445 m, rumbo 15.7, aeropuerto 1520 m, margen minimo circuito 194 m (z>=100: 101 m), helicopteros 180 m (crucero 177 m)`.
- `pnpm test`: `tests/flights.test.ts` **11/11** (incluye circuito sobre OSM, pista libre, separación > 28 m, 3 helipuertos reales, modelos A320/E190/C208B, sin repintado fuera de zoom/2D y con Vida apagada/sin aeronaves en vista).
- `pnpm build`: exit 0; 8 llamadas de dibujo, JS inicial 326.7 KiB.
