# Fachadas y azoteas lejanas

Módulo opcional `src/farFacades.ts` para que los edificios lejanos de `buildings-3d` no se vean planos sin reemplazar la capa cercana ni editar `map.ts` o `style.ts`.

## Texturas

`pipeline/far_textures.py` genera 12 PNG originales de 64x64 px sin costuras en `pipeline/textures/`, con los mismos nombres, orden, índices y tamaño que el atlas base:

- 8 muros (mismo orden que `FAR_WALL_IMAGE_IDS`): blanco cal con cantera verde (`ivory`), amarillo ocre con cantera verde (`sand`), rojo óxido/terracota (`terracotta`), rosado con cantera verde (`pink`), amarillo oro con cantera verde (`yellow`), azul añil (`blue`), verde olivo (`sage`) y block aparente (`block`). Ventanas altas y angostas con marco de piedra, reja de herrería y puerta ventana con balcón de herrería en los cuatro muros que la llevan (válida en cualquier piso); vanos de bajo contraste (vidrio al 42 % hacia el muro) y ningún píxel de muro con luminancia menor de 90. Todo es recreación representativa, no levantamiento por edificio.
- 4 techos: concreto (`concrete`), impermeabilizante rojo (`waterproofing`), lámina (`zinc`) y membrana clara (`membrane`).

Los hex son aproximaciones de modelado, no una carta oficial. La base de cada muro lejano es el color del muro de su fachada cercana en `src/finishes.ts` (sin contar vanos), emparejada por `id % 8` con `NEAR_WALLS_BY_FAR` en `src/districtGeometry.ts`. De lejos cada edificio ocupa unos pixeles y lo que se ve es el muro: calibrar contra la media con ventanas apagaba la ciudad. Los vanos lejanos van claros a propósito, porque el mapa reduce la textura sin suavizar y un vano oscuro se vuelve un punto negro. Las proporciones de techos son recreación: no hay censo publicado de azoteas de Oaxaca.

Regeneración determinista (12 PNG en total 23,004 B, menos de 80 KB; WebP 8,646 B en `public/textures/`):

```sh
python3 -B pipeline/far_textures.py
```

## API exportada

- `installFarFacades(map): Promise<void>`: carga las imágenes faltantes, asigna a `buildings-3d` un `fill-extrusion-pattern` con `match` sobre `['%', ['id'], 8]` y crea `buildings-roofs` (`fill-extrusion`, fuente `city`, `source-layer` `buildings`, `minzoom` 14) con base igual a la altura de `buildings-3d`, altura `+ 0.25` m y patrón `['%', ['id'], 4]`. Las azoteas usan solo texturas de techo para que nunca aparezcan ventanas arriba. Es idempotente y deduplica llamadas concurrentes sobre el mismo mapa.
- `setFarFacadesMode(map, mode)`: con `'heights'` quita el patrón (`undefined`) y oculta `buildings-roofs`; con `'facades'` restaura ambos.
- `unlessCovered(metros)`: expresión de altura para `buildings-3d` y `buildings-roofs`. Un edificio con el estado `covered` se dibuja a 1000 km de altura, detrás de la cámara, así que muro y azotea desaparecen juntos y sin recargar teselas.

## Cableado

Tras crear el estilo y `buildings-3d`, llamar `await installFarFacades(map)`. Qué edificios están cubiertos lo decide `syncCoveredBuildings` en `src/map.ts`. Al activar el modo de alturas planas usar `setFarFacadesMode(map, 'heights')` y volver con `'facades'`.
