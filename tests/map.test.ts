import { describe, expect, it, vi } from 'vitest';
// @ts-expect-error Vitest corre en Node; el repo no instala @types/node.
import { readFileSync } from 'node:fs';
// @ts-expect-error Vitest corre en Node; el repo no instala @types/node.
import { createRequire } from 'node:module';
import ts from 'typescript';
import { AtlasController } from '../src/map';

const nodeRequire = createRequire(import.meta.url);
function realSourceFeatureStateClass() {
  const pkg = nodeRequire.resolve('maplibre-gl/package.json') as string;
  const file = pkg.replace(/package\.json$/, 'src/source/source_state.ts');
  const js = ts.transpileModule(readFileSync(file, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  const exp: Record<string, new () => RealSfs> = {};
  new Function('exports', 'require', js)(exp, nodeRequire);
  return exp.SourceFeatureState;
}
type RealSfs = {
  state: Record<string, Record<string, Record<string, unknown>>>;
  updateState(sourceLayer: string, featureId: number | string, state: Record<string, unknown>): void;
  removeFeatureState(sourceLayer: string, featureId?: number | string, key?: string): void;
  getState(sourceLayer: string, featureId: number | string): Record<string, unknown>;
  initializeTileState(tile: unknown, painter: unknown): void;
  coalesceChanges(inViewTiles: unknown, painter: unknown): void;
};
type FakeTile = ReturnType<typeof fakeTile>;

function fakeTile(ids: number[]) {
  const applied = new Map<number, Record<string, unknown>>();
  const fmIds = Float64Array.from(ids);
  return {
    buckets: { 'buildings-3d': { programConfigurations: { _featureMap: { ids: fmIds } } } },
    applied,
    setFeatureState(states: Record<string, Record<string, Record<string, unknown>>>) {
      const bs = states.buildings ?? {};
      for (const id of ids) {
        if (bs[String(id)] !== undefined) applied.set(id, { ...bs[String(id)] });
      }
    },
  };
}

function makeSourceHarness() {
  const Ctor = realSourceFeatureStateClass();
  const st: RealSfs = new Ctor();
  const inView: FakeTile[] = [];
  const inViewTiles = {
    setFeatureState(changed: Record<string, Record<string, Record<string, unknown>>>, painter: unknown) {
      for (const t of [...inView]) (t as unknown as { setFeatureState(s: unknown, p: unknown): void }).setFeatureState(changed, painter);
    },
  };
  const ctl = {
    map: { style: { tileManagers: { city: { _state: st } } } },
  };
  const install = (AtlasController.prototype as unknown as Record<string, () => void>).installCoveredTileFilter;
  install.call(ctl);
  const toView = (t: FakeTile) => {
    if (!inView.includes(t)) inView.push(t);
    st.initializeTileState(t, null);
  };
  const toCache = (t: FakeTile) => {
    const i = inView.indexOf(t);
    if (i >= 0) inView.splice(i, 1);
  };
  const mark = (id: number, covered: boolean) => {
    if (covered) st.updateState('buildings', id, { covered: true });
    else st.removeFeatureState('buildings', id);
    st.coalesceChanges(inViewTiles, null);
  };
  const assertConsistent = (t: FakeTile, ids: number[]) => {
    for (const id of ids) {
      const cub = Boolean(st.getState('buildings', id).covered);
      const enPintado = Boolean(t.applied.get(id)?.covered);
      expect(enPintado).toBe(cub);
    }
  };
  return { st, toView, toCache, mark, assertConsistent };
}

import {
  applyCoveredChanges,
  createCoveredMarksState,
  tileFeatureStatesForBucket,
} from '../src/farFacades';
import {
  CITY_CHUNK_ZOOM,
  ChunkStreamPlanner,
  makeChunkKey,
  type CameraTileCandidate,
} from '../src/chunkMath';

function candidate(x: number, y: number, distM: number): CameraTileCandidate {
  return { key: makeChunkKey(x, y, CITY_CHUNK_ZOOM), z: CITY_CHUNK_ZOOM, x, y, distM, centerDistM: distM };
}

function markChunk(p: ChunkStreamPlanner, x: number, y: number, ids: readonly number[], requestId: number): string {
  const key = makeChunkKey(x, y, CITY_CHUNK_ZOOM);
  p.noteLoadStarted(key, x, y, requestId, 'near', 10, requestId);
  p.noteLoadResult(key, requestId, 10_000, ids);
  p.noteUploaded(key, 10_000, requestId);
  p.noteRevealed(key);
  return key;
}

function makeSyncIO() {
  const set = vi.fn();
  const remove = vi.fn();
  return { set, remove, io: { set, remove } };
}

describe('marcas covered incrementales (map.ts / farFacades.ts)', () => {
  it('un cambio de un solo bloque no vuelve a marcar ni desmarcar los edificios de otros bloques', () => {
    const p = new ChunkStreamPlanner({ targetCount: 4, maxAlive: 8 });
    const tiles = [candidate(100, 200, 0), candidate(101, 200, 50), candidate(102, 200, 100)];
    p.setViewport(tiles, true, 1);
    const keyA = markChunk(p, 100, 200, [10, 11, 12], 1);
    const keyB = markChunk(p, 101, 200, [20, 21, 22], 2);
    const keyC = markChunk(p, 102, 200, [30, 31, 32], 3);

    const state = createCoveredMarksState();
    const { set, remove, io } = makeSyncIO();
    const drain = () => applyCoveredChanges(state, null, p.takeHiddenDelta(), io);

    p.setVisible(keyA, true);
    p.setVisible(keyB, true);
    drain();
    expect(set.mock.calls.map((c) => c[0]).sort((a, b) => a - b)).toEqual([10, 11, 12, 20, 21, 22]);
    expect(remove).not.toHaveBeenCalled();
    set.mockClear();
    remove.mockClear();

    // Solo cambia B (sale B y entra C): A no se toca, ni para marcar ni para desmarcar.
    p.setVisible(keyB, false);
    p.setVisible(keyC, true);
    drain();
    expect(set.mock.calls.map((c) => c[0]).sort((a, b) => a - b)).toEqual([30, 31, 32]);
    expect(remove.mock.calls.map((c) => c[0]).sort((a, b) => a - b)).toEqual([20, 21, 22]);
    for (const call of set.mock.calls) expect([10, 11, 12, 20, 21, 22]).not.toContain(call[0]);
    for (const call of remove.mock.calls) expect([10, 11, 12]).not.toContain(call[0]);

    // Sincronizar sin cambios tampoco vuelve a marcar nada.
    set.mockClear();
    remove.mockClear();
    drain();
    expect(set).not.toHaveBeenCalled();
    expect(remove).not.toHaveBeenCalled();
  });

  it('edificio compartido por dos bloques solo se desmarca cuando ninguno lo cubre, y respeta la base', () => {
    const state = createCoveredMarksState();
    const { set, remove, io } = makeSyncIO();
    applyCoveredChanges(state, new Set([10]), { added: [10, 20, 30], removed: [] }, io);
    expect(set.mock.calls.map((c) => c[0]).sort((a, b) => a - b)).toEqual([10, 20, 30]);

    set.mockClear();
    remove.mockClear();
    // Sale el bloque pero 10 sigue en base y 20 solo estaba en ese bloque; 30 compartido sigue en chunk.
    applyCoveredChanges(state, null, { added: [], removed: [10, 20] }, io);
    expect(remove.mock.calls.map((c) => c[0])).toEqual([20]);
    expect(set).not.toHaveBeenCalled();

    remove.mockClear();
    // 10 sale de chunk pero sigue en base; al salir 10 tambien de base, ya se desmarca una vez.
    applyCoveredChanges(state, new Set<number>(), { added: [], removed: [10] }, io);
    expect(remove.mock.calls.map((c) => c[0])).toEqual([10]);
  });

  it('tileFeatureStatesForBucket filtra a los IDs de la tesela conservando tumbas {}', () => {
    const layerState: Record<string, Record<string, unknown>> = {
      101: { covered: true },
      102: {},
      999: { covered: true }, // no pertenece a esta tesela
    };
    expect(tileFeatureStatesForBucket(layerState, [101, 102, 103])).toEqual({
      101: { covered: true },
      102: {},
    });
  });
});

describe('SourceFeatureState real de MapLibre con teselas en cache (installCoveredTileFilter)', () => {
  it('marca a la vista -> sacar tesela -> quitar marca fuera -> regresar queda sin marca', () => {
    const h = makeSourceHarness();
    const ids = [101, 102];
    const t = fakeTile(ids);
    h.toView(t); // inicializa tesela y apunta lo aplicado antes de marcar
    h.mark(101, true); // marca a la vista: llega por coalesceChanges a inViewTiles
    h.assertConsistent(t, ids);
    h.toCache(t); // pasa a la reserva
    h.mark(101, false); // quita la marca mientras la tesela no esta a la vista
    h.toView(t); // regresa de la reserva
    h.assertConsistent(t, ids);
    expect(Boolean(t.applied.get(101)?.covered)).toBe(false);
  });

  it('quitar marca a la vista -> sacar tesela -> volver a marcar fuera -> regresar queda con marca', () => {
    const h = makeSourceHarness();
    const ids = [201, 202];
    const t = fakeTile(ids);
    h.toView(t);
    h.mark(201, true); // marca al entrar
    h.toCache(t);
    h.toView(t); // cache hit con marca aplicada en initializeTileState
    h.mark(201, false); // quita la marca a la vista (buffers de la tesela ya sin marca)
    h.assertConsistent(t, ids);
    h.toCache(t);
    h.mark(201, true); // vuelve a poner la marca mientras esta fuera
    h.toView(t); // regresa
    h.assertConsistent(t, ids);
    expect(Boolean(t.applied.get(201)?.covered)).toBe(true);
  });
});
