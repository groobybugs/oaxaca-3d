import type {
  CustomLayerInterface,
  CustomRenderMethodInput,
  Map as MaplibreMap,
  MercatorCoordinate,
} from 'maplibre-gl';
import type {
  BufferGeometry,
  Color,
  InstancedMesh,
  Material,
  Matrix4,
  PerspectiveCamera,
  Quaternion,
  Scene,
  Vector3,
  WebGLRenderer,
} from 'three';
import { CIUDAD } from './ciudad';
import { resolveLocalUrl, sharedJson } from './data';
import { placeLocalFrame } from './mapUtils';
import type { DecodedZone, LodGeometry, TreeManifest, TreePoint, VariantGeometry } from './treeGeometry';

type ThreeNS = typeof import('three');
type TreeMod = typeof import('./treeGeometry');

export const VEGETATION_ORIGIN: [number, number] = [...CIUDAD.origenes.plaza];
export const VEGETATION_MIN_ZOOM = 15.5;
export const TREE_GRID_CELL_M = 250;
export const TREE_VIEW_PADDING_M = 250;
export const TREE_SELECTION_RADIUS_M = 900;
export const TREE_MAX_VISIBLE = 4000;
export const TREE_SHRUB_MAX_VISIBLE = 10000;

/** Radio de selección/zonas: 900 m en la vista inicial (z>=16.8) y más amplio al alejar para no dejar cerros pelones. */
export function treeSelectionRadiusForZoom(zoom: number): number {
  if (!Number.isFinite(zoom)) return TREE_SELECTION_RADIUS_M;
  if (zoom >= 16.8) return TREE_SELECTION_RADIUS_M;
  if (zoom >= 16.0) return 2100;
  if (zoom >= VEGETATION_MIN_ZOOM) return 2800;
  return TREE_SELECTION_RADIUS_M;
}
export const TREE_NEAR_LOD = 250;
/** Con la cámara en movimiento, la selección de árboles y arbustos se rehace a lo sumo una vez en este tiempo. */
export const TREE_RESELECT_MOVING_MS = 450;
export const TREE_ORIGIN_REBASE_M = 1000;
export const TREE_GRID_CELL_CAPACITY = 512;
export const ELEVATION_EPSILON = 0.05;
export const VEGETATION_LAYER_ID = 'vegetation-3d';

export interface VegetationVisibilityInput {
  ready: boolean;
  is3d: boolean;
  zoom: number;
}

/** Visible en 3D con zoom >= 15.5. No depende de proyectar el origen ni del centro del mapa. */
export function shouldRenderVegetation(v: VegetationVisibilityInput): boolean {
  return Boolean(v.ready && v.is3d && Number.isFinite(v.zoom) && v.zoom >= VEGETATION_MIN_ZOOM);
}

export function vegetationActiveFromMap(
  map: Pick<MaplibreMap, 'getZoom'>,
  ready: boolean,
  is3d: boolean,
): boolean {
  return shouldRenderVegetation({ ready, is3d, zoom: map.getZoom() });
}

export function elevationChanged(previousOffset: number, nextOffset: number): boolean {
  return Math.abs(nextOffset - previousOffset) > ELEVATION_EPSILON;
}

let cachedManifest: Promise<unknown | null> | null = null;

function fetchTreeManifest(): Promise<unknown | null> {
  if (!cachedManifest) {
    cachedManifest = fetch(resolveLocalUrl('data/arboles.json'))
      .then((res) => {
        if (!res.ok) return null;
        return res.json() as Promise<unknown>;
      })
      .catch(() => null);
  }
  return cachedManifest;
}

interface TreeGridCell {
  key: number;
  cx: number;
  cy: number;
  treeIndices: number[];
  shrubIndices: number[];
}

interface VisibleShrubRecord {
  shrubIndex: number;
  variant: number;
  slot: number;
  east: number;
  north: number;
  crown: number;
  height: number;
  rotation: number;
  elevOffset: number;
}

interface ShrubBucket {
  cellDist2: number;
  items: Array<{ idx: number; dist2: number }>;
}

interface VariantMeshes {
  trunk: InstancedMesh;
  crown: InstancedMesh;
}

interface VisibleTreeRecord {
  treeIndex: number;
  variant: number;
  lod: boolean;
  slot: number;
  shadowSlot: number;
  east: number;
  north: number;
  crown: number;
  height: number;
  rotation: number;
  elevOffset: number;
}

export class Vegetation3DLayer implements CustomLayerInterface {
  readonly id = VEGETATION_LAYER_ID;
  readonly type = 'custom' as const;
  readonly renderingMode = '3d' as const;
  lastFrameStats = { triangles: 0, calls: 0, visibleTrees: 0, visibleShrubs: 0, cells: 0, radius: 0, loadedTrees: 0, loadedShrubs: 0 };

  private map: MaplibreMap;
  private mcClass: typeof MercatorCoordinate;
  private localOrigin: [number, number] = [VEGETATION_ORIGIN[0], VEGETATION_ORIGIN[1]];
  private originInitialized = false;

  private scene: Scene | null = null;
  private camera: PerspectiveCamera | null = null;
  private renderer: WebGLRenderer | null = null;
  private three: ThreeNS | null = null;
  private treeMod: TreeMod | null = null;
  private manifest: TreeManifest | null = null;
  private glContext: WebGLRenderingContext | null = null;
  private rotX: Matrix4 | null = null;

  private variants: VariantMeshes[] = [];
  private lodMeshes: InstancedMesh[] = [];
  private shadowMesh: InstancedMesh | null = null;
  private shrubMeshes: InstancedMesh[] = [];
  private geometries: BufferGeometry[] = [];
  private materials: Material[] = [];

  private treeCount = 0;
  private treeCapacity = 0;
  private gridCells = new Map<number, TreeGridCell>();
  private gridEast = new Float64Array(0);
  private gridNorth = new Float64Array(0);
  private treeCrowns = new Float64Array(0);
  private treeHeights = new Float64Array(0);
  private treeVariants = new Uint8Array(0);
  private treeRotations = new Float64Array(0);
  private treeTints = new Float32Array(0);
  private knownElev = new Float64Array(0);
  private hasElev = new Uint8Array(0);
  private doneZones = new Set<string>();
  private pendingZones = new Set<string>();
  private failedZones = new Set<string>();
  private treesDirty = false;
  private lastSelectionAt = -Infinity;

  private shrubCount = 0;
  private shrubCapacity = 0;
  private shrubEast = new Float64Array(0);
  private shrubNorth = new Float64Array(0);
  private shrubCrowns = new Float64Array(0);
  private shrubHeights = new Float64Array(0);
  private shrubSpecies = new Uint8Array(0);
  private shrubRotations = new Float64Array(0);
  private shrubTints = new Float32Array(0);
  private shrubKnownElev = new Float64Array(0);
  private shrubHasElev = new Uint8Array(0);
  private shrubCandidateDistances = new Float64Array(0);
  private visibleShrubRecords: VisibleShrubRecord[] = [];
  private visibleShrubCount = 0;
  private shrubSlotCounts = new Int32Array(3);
  private selectionRadius = TREE_SELECTION_RADIUS_M;

  private visibleRecords: VisibleTreeRecord[] = [];
  private visibleCount = 0;
  private nearSlotCounts = new Int32Array(0);
  private lodSlotCounts = new Int32Array(0);
  private visibleCellKeys = new Array<number>(TREE_GRID_CELL_CAPACITY);
  private visibleCellCount = 0;
  private scratchCells = new Array<TreeGridCell>(TREE_GRID_CELL_CAPACITY);
  private scratchCellKeys = new Array<number>(TREE_GRID_CELL_CAPACITY);
  private candidateIndices: number[] = [];
  private candidateDistances = new Float64Array(0);
  private scratchLocal: [number, number] = [0, 0];
  private scratchCenter: [number, number] = [0, 0];
  private scratchBoundA: [number, number] = [0, 0];
  private scratchBoundB: [number, number] = [0, 0];
  private scratchManifestCenter: [number, number] = [0, 0];
  private scratchOriginOffset: [number, number] = [0, 0];
  private scratchLngLat: [number, number] = [0, 0];
  private queryLngLat = { lng: 0, lat: 0 };

  private scratchMatrix: Matrix4 | null = null;
  private scratchPosition: Vector3 | null = null;
  private scratchQuaternion: Quaternion | null = null;
  private identityQuaternion: Quaternion | null = null;
  private scratchScale: Vector3 | null = null;
  private yAxis: Vector3 | null = null;
  private scratchColor: Color | null = null;
  private renderMv: Matrix4 | null = null;
  private renderLocal: Matrix4 | null = null;
  private renderProj: Matrix4 | null = null;
  private renderScaleVec: Vector3 | null = null;

  private originMercX = 0;
  private originMercY = 0;
  private originElev = 0;
  private shadowFactor = 0.72;

  private loadPromise: Promise<void> | null = null;
  private failed = false;
  private ready = false;
  private active = false;
  private mode3d = true;
  private disposed = false;
  private listenersAttached = false;

  private compareCandidates = (a: number, b: number): number => {
    const diff = this.candidateDistances[a] - this.candidateDistances[b];
    return diff !== 0 ? diff : a - b;
  };

  constructor(map: MaplibreMap, mercatorCoordinate: typeof MercatorCoordinate) {
    this.map = map;
    this.mcClass = mercatorCoordinate;
  }

  onAdd(_map: MaplibreMap, gl: WebGLRenderingContext): void {
    this.glContext = gl;
    this.attachMapListeners();
    this.handleCameraChange();
    this.maybeLoad();
  }

  onRemove(): void {
    this.dispose();
  }

  isReady(): boolean {
    return this.ready;
  }

  setMode3D(is3d: boolean): void {
    this.mode3d = Boolean(is3d);
    this.updateActive(true);
    this.maybeLoad();
  }

  setDetailEnabled(_enabled: boolean): void {
    // La vegetación usa LOD por distancia; se conserva el método por simetría con District3DLayer.
  }

  handleCameraChange(): void {
    this.updateActive(false);
    this.maybeLoad();
  }

  handleIdle(): void {
    if (this.disposed) return;
    if (!this.ready) {
      this.maybeLoad();
      return;
    }
    const changedSelection = this.updateActive(false);
    const changedElev = this.refreshElevations();
    if ((changedElev || changedSelection) && !this.disposed) this.map.triggerRepaint();
  }

  handleTerrainChange(): void {
    if (!this.ready) return;
    this.updateActive(true);
    const changedElev = this.refreshElevations();
    if (changedElev && !this.disposed) this.map.triggerRepaint();
  }

  retryIfFailed(): void {
    if (this.disposed || !this.failed || this.ready) return;
    this.failed = false;
    this.maybeLoad();
  }

  private maybeLoad(): void {
    if (this.disposed || this.ready || this.failed || this.loadPromise) return;
    if (!this.active) return;
    void this.ensureLoaded();
  }

  private attachMapListeners(): void {
    if (this.listenersAttached) return;
    this.map.on('idle', this.handleIdleEvent);
    this.map.on('terrain', this.handleTerrainEvent);
    this.map.on('move', this.handleMoveEvent);
    this.map.on('moveend', this.handleMoveEvent);
    this.listenersAttached = true;
  }

  private detachMapListeners(): void {
    if (!this.listenersAttached) return;
    this.map.off('idle', this.handleIdleEvent);
    this.map.off('terrain', this.handleTerrainEvent);
    this.map.off('move', this.handleMoveEvent);
    this.map.off('moveend', this.handleMoveEvent);
    this.listenersAttached = false;
  }

  private handleIdleEvent = (): void => {
    this.handleIdle();
  };

  private handleTerrainEvent = (): void => {
    this.handleTerrainChange();
  };

  private handleMoveEvent = (): void => {
    this.handleCameraChange();
  };

  private computeActive(): boolean {
    // Independiente de ready: si el mapa ya está en zoom 3D, active dispara la carga diferida.
    return vegetationActiveFromMap(this.map, true, this.mode3d);
  }

  private updateActive(forceRepaint: boolean): boolean {
    if (this.disposed) return false;
    const next = this.computeActive();
    const changed = next !== this.active;
    this.active = next;
    const selectionChanged = next && this.ready ? this.syncViewSelection(false) : false;
    if ((changed || selectionChanged) && forceRepaint) this.map.triggerRepaint();
    return changed || selectionChanged;
  }

  private ensureRenderer(gl: WebGLRenderingContext | WebGL2RenderingContext): void {
    if (this.renderer || !this.three) return;
    const three = this.three;
    this.camera = new three.PerspectiveCamera();
    this.renderer = new three.WebGLRenderer({
      canvas: this.map.getCanvas(),
      context: gl as WebGLRenderingContext,
      antialias: true,
    });
    this.renderer.autoClear = false;
    this.renderer.autoClearColor = false;
    this.renderer.autoClearDepth = false;
    this.renderer.autoClearStencil = false;
    this.renderer.toneMapping = three.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.05;
    this.renderer.outputColorSpace = three.SRGBColorSpace;
  }

  private ensureTreeCapacity(needed: number): void {
    if (needed <= this.treeCapacity) return;
    const next = Math.max(needed, Math.max(1024, this.treeCapacity * 2));
    const grow64 = (old: Float64Array): Float64Array<ArrayBuffer> => {
      const arr = new Float64Array(next);
      arr.set(old);
      return arr;
    };
    this.gridEast = grow64(this.gridEast);
    this.gridNorth = grow64(this.gridNorth);
    this.treeCrowns = grow64(this.treeCrowns);
    this.treeHeights = grow64(this.treeHeights);
    this.treeRotations = grow64(this.treeRotations);
    this.knownElev = grow64(this.knownElev);
    const variants = new Uint8Array(next);
    variants.set(this.treeVariants);
    this.treeVariants = variants;
    const hasElev = new Uint8Array(next);
    hasElev.set(this.hasElev);
    this.hasElev = hasElev;
    const tints = new Float32Array(next * 3);
    tints.set(this.treeTints);
    this.treeTints = tints;
    const distances = new Float64Array(next);
    distances.set(this.candidateDistances);
    this.candidateDistances = distances;
    this.treeCapacity = next;
  }

  private ensureShrubCapacity(needed: number): void {
    if (needed <= this.shrubCapacity) return;
    const next = Math.max(needed, Math.max(512, this.shrubCapacity * 2));
    const grow64 = (old: Float64Array): Float64Array<ArrayBuffer> => {
      const arr = new Float64Array(next);
      arr.set(old);
      return arr;
    };
    this.shrubEast = grow64(this.shrubEast);
    this.shrubNorth = grow64(this.shrubNorth);
    this.shrubCrowns = grow64(this.shrubCrowns);
    this.shrubHeights = grow64(this.shrubHeights);
    this.shrubRotations = grow64(this.shrubRotations);
    this.shrubKnownElev = grow64(this.shrubKnownElev);
    const sp = new Uint8Array(next);
    sp.set(this.shrubSpecies);
    this.shrubSpecies = sp;
    const hasElev = new Uint8Array(next);
    hasElev.set(this.shrubHasElev);
    this.shrubHasElev = hasElev;
    const tints = new Float32Array(next * 3);
    tints.set(this.shrubTints);
    this.shrubTints = tints;
    const distances = new Float64Array(next);
    distances.set(this.shrubCandidateDistances);
    this.shrubCandidateDistances = distances;
    this.shrubCapacity = next;
  }

  private appendShrubData(
    east: number,
    north: number,
    heightM: number,
    crownM: number,
    species: number,
    rotation: number,
    tint: [number, number, number],
  ): void {
    const idx = this.shrubCount;
    this.ensureShrubCapacity(idx + 1);
    this.shrubEast[idx] = east;
    this.shrubNorth[idx] = north;
    this.shrubCrowns[idx] = crownM;
    this.shrubHeights[idx] = heightM;
    this.shrubSpecies[idx] = species;
    this.shrubRotations[idx] = rotation;
    this.shrubTints[idx * 3] = tint[0];
    this.shrubTints[idx * 3 + 1] = tint[1];
    this.shrubTints[idx * 3 + 2] = tint[2];
    const cx = Math.floor(east / TREE_GRID_CELL_M);
    const cy = Math.floor(north / TREE_GRID_CELL_M);
    const key = this.treeMod!.packTreeGridCell(cx, cy);
    let cell = this.gridCells.get(key);
    if (!cell) {
      cell = { key, cx, cy, treeIndices: [], shrubIndices: [] };
      this.gridCells.set(key, cell);
    }
    cell.shrubIndices.push(idx);
    this.shrubCount = idx + 1;
  }

  private appendTreeData(
    east: number,
    north: number,
    heightM: number,
    crownM: number,
    species: number,
    rotation: number,
    tint: [number, number, number],
  ): void {
    const idx = this.treeCount;
    this.ensureTreeCapacity(idx + 1);
    this.gridEast[idx] = east;
    this.gridNorth[idx] = north;
    this.treeCrowns[idx] = crownM;
    this.treeHeights[idx] = heightM;
    this.treeVariants[idx] = species;
    this.treeRotations[idx] = rotation;
    this.treeTints[idx * 3] = tint[0];
    this.treeTints[idx * 3 + 1] = tint[1];
    this.treeTints[idx * 3 + 2] = tint[2];
    const cx = Math.floor(east / TREE_GRID_CELL_M);
    const cy = Math.floor(north / TREE_GRID_CELL_M);
    const key = this.treeMod!.packTreeGridCell(cx, cy);
    let cell = this.gridCells.get(key);
    if (!cell) {
      cell = { key, cx, cy, treeIndices: [], shrubIndices: [] };
      this.gridCells.set(key, cell);
    }
    cell.treeIndices.push(idx);
    this.treeCount = idx + 1;
  }

  private appendPlazaTree(tree: TreePoint): void {
    const treeMod = this.treeMod;
    if (!treeMod) return;
    treeMod.writeLocalMeters(tree.lng, tree.lat, VEGETATION_ORIGIN, this.scratchLocal);
    this.appendTreeData(
      this.scratchLocal[0],
      this.scratchLocal[1],
      tree.heightM,
      tree.crownM,
      tree.species,
      treeMod.treeRotation(tree),
      treeMod.treeTint(tree),
    );
  }

  private addDecodedZone(zone: DecodedZone): void {
    const treeMod = this.treeMod;
    if (!treeMod) return;
    this.ensureTreeCapacity(this.treeCount + zone.count);
    const seed: TreePoint = {
      lng: 0,
      lat: 0,
      heightM: 0,
      crownM: 0,
      species: 0,
      source: 'copa',
      osmId: null,
    };
    for (let i = 0; i < zone.count; i++) {
      const east = zone.east[i];
      const north = zone.north[i];
      treeMod.writeLngLatFromLocalMeters(east, north, VEGETATION_ORIGIN, this.scratchLngLat);
      seed.lng = this.scratchLngLat[0];
      seed.lat = this.scratchLngLat[1];
      this.appendTreeData(
        east,
        north,
        zone.heightM[i],
        zone.crownM[i],
        zone.species[i],
        treeMod.treeRotation(seed),
        treeMod.treeTint(seed),
      );
    }
    this.ensureShrubCapacity(this.shrubCount + zone.shrubCount);
    for (let i = 0; i < zone.shrubCount; i++) {
      const east = zone.shrubEast[i];
      const north = zone.shrubNorth[i];
      treeMod.writeLngLatFromLocalMeters(east, north, VEGETATION_ORIGIN, this.scratchLngLat);
      seed.lng = this.scratchLngLat[0];
      seed.lat = this.scratchLngLat[1];
      seed.heightM = zone.shrubHeightM[i];
      seed.crownM = zone.shrubCrownM[i];
      seed.species = zone.shrubSpecies[i];
      seed.source = 'arbusto';
      this.appendShrubData(
        east,
        north,
        zone.shrubHeightM[i],
        zone.shrubCrownM[i],
        zone.shrubSpecies[i],
        treeMod.treeRotation(seed),
        treeMod.treeTint(seed),
      );
    }
    this.treesDirty = true;
  }

  private requestZones(centerLng: number, centerLat: number, radiusM: number): void {
    const manifest = this.manifest;
    const treeMod = this.treeMod;
    if (!manifest || !treeMod) return;
    treeMod.writeLocalMeters(centerLng, centerLat, manifest.origin, this.scratchManifestCenter);
    const keys = treeMod.neededZoneKeys(
      manifest,
      this.scratchManifestCenter[0],
      this.scratchManifestCenter[1],
      radiusM,
    );
    for (const key of keys) {
      if (this.doneZones.has(key) || this.pendingZones.has(key) || this.failedZones.has(key)) continue;
      this.pendingZones.add(key);
      void this.loadZone(key);
    }
  }

  private async loadZone(key: string): Promise<void> {
    try {
      const res = await fetch(resolveLocalUrl(`data/arboles/${key}.json`));
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const raw = (await res.json()) as unknown;
      if (this.disposed || !this.treeMod || !this.manifest) return;
      const decoded = this.treeMod.decodeTreeZone(raw, key, this.manifest);
      if (decoded) {
        this.addDecodedZone(decoded);
        this.doneZones.add(key);
      } else {
        this.failedZones.add(key);
      }
    } catch (err) {
      if (!this.disposed) {
        this.failedZones.add(key);
        console.warn(
          '[atlas] Zona de árboles no disponible:',
          key,
          err instanceof Error ? err.message : String(err),
        );
      }
    } finally {
      this.pendingZones.delete(key);
      if (!this.disposed && this.ready && this.active && this.treesDirty) {
        if (this.syncViewSelection(true)) this.map.triggerRepaint();
      }
    }
  }

  private ensureLoaded(): Promise<void> {
    if (this.loadPromise) return this.loadPromise;
    this.loadPromise = (async () => {
      const [threeMod, treeMod, rawPlaza, rawManifest] = await Promise.all([
        import('three'),
        import('./treeGeometry'),
        sharedJson('data/plaza.geojson'),
        fetchTreeManifest(),
      ]);
      if (this.disposed) return;
      this.three = threeMod;
      this.treeMod = treeMod;
      this.shadowFactor = treeMod.SHADOW_RADIUS;
      this.manifest = treeMod.parseTreeManifest(rawManifest);
      const speciesCount = treeMod.TREE_VARIANT_COUNT;
      this.nearSlotCounts = new Int32Array(speciesCount);
      this.lodSlotCounts = new Int32Array(speciesCount);

      const shadowGeometry = treeMod.buildShadowGeometry(threeMod);
      const crownMaterial = new threeMod.MeshLambertMaterial({ vertexColors: true });
      const trunkMaterial = new threeMod.MeshLambertMaterial({ vertexColors: true });
      const shadowMaterial = new threeMod.MeshBasicMaterial({
        vertexColors: true,
        transparent: true,
        depthWrite: false,
        toneMapped: false,
        polygonOffset: true,
        polygonOffsetFactor: -2,
        polygonOffsetUnits: -2,
      });
      const scene = new threeMod.Scene();
      const hemi = new threeMod.HemisphereLight(0xfff2df, 0xa9bd90, 1.6);
      const sun = new threeMod.DirectionalLight(0xffe2b8, 1.55);
      sun.position.set(-70, 95, 38);
      sun.castShadow = false;
      const fill = new threeMod.DirectionalLight(0xe8f2fa, 0.32);
      fill.position.set(60, 42, -55);
      fill.castShadow = false;
      scene.add(hemi, sun, fill);

      const geometries: BufferGeometry[] = [shadowGeometry];
      const materials: Material[] = [crownMaterial, trunkMaterial, shadowMaterial];
      const variants: VariantMeshes[] = [];
      const lodMeshes: InstancedMesh[] = [];

      const configure = (mesh: InstancedMesh, capacity: number): void => {
        mesh.count = 0;
        mesh.visible = false;
        mesh.frustumCulled = false;
        mesh.matrixAutoUpdate = false;
        mesh.updateMatrix();
        mesh.instanceMatrix.setUsage(threeMod.DynamicDrawUsage);
        const colorAttr = new threeMod.InstancedBufferAttribute(new Float32Array(capacity * 3), 3);
        colorAttr.setUsage(threeMod.DynamicDrawUsage);
        mesh.instanceColor = colorAttr;
      };

      for (let v = 0; v < speciesCount; v++) {
        const geo: VariantGeometry = treeMod.buildTreeVariantGeometry(v, threeMod);
        geometries.push(geo.trunk, geo.crown);
        const nearCapacity = Math.max(1, TREE_NEAR_LOD);
        const lodCapacity = Math.max(1, TREE_MAX_VISIBLE);
        const trunk = new threeMod.InstancedMesh(geo.trunk, trunkMaterial, nearCapacity);
        const crown = new threeMod.InstancedMesh(geo.crown, crownMaterial, nearCapacity);
        configure(trunk, nearCapacity);
        configure(crown, nearCapacity);
        const lodGeo: LodGeometry = treeMod.buildTreeLodGeometry(v, threeMod);
        geometries.push(lodGeo.geometry);
        const lodMesh = new threeMod.InstancedMesh(lodGeo.geometry, crownMaterial, lodCapacity);
        configure(lodMesh, lodCapacity);
        scene.add(trunk, crown, lodMesh);
        variants.push({ trunk, crown });
        lodMeshes.push(lodMesh);
      }

      const shadowMesh = new threeMod.InstancedMesh(shadowGeometry, shadowMaterial, TREE_MAX_VISIBLE);
      configure(shadowMesh, TREE_MAX_VISIBLE);
      shadowMesh.renderOrder = -1;
      scene.add(shadowMesh);

      const shrubMeshes: InstancedMesh[] = [];
      for (let k = 0; k < treeMod.SHRUB_SPECIES_COUNT; k++) {
        const shrubGeo = treeMod.buildShrubGeometry(k, threeMod);
        geometries.push(shrubGeo);
        const shrubMesh = new threeMod.InstancedMesh(shrubGeo, crownMaterial, TREE_SHRUB_MAX_VISIBLE);
        configure(shrubMesh, TREE_SHRUB_MAX_VISIBLE);
        scene.add(shrubMesh);
        shrubMeshes.push(shrubMesh);
      }

      const visibleRecords: VisibleTreeRecord[] = [];
      for (let i = 0; i < TREE_MAX_VISIBLE; i++) {
        visibleRecords.push({
          treeIndex: 0,
          variant: 0,
          lod: false,
          slot: 0,
          shadowSlot: 0,
          east: 0,
          north: 0,
          crown: 1,
          height: 1,
          rotation: 0,
          elevOffset: 0,
        });
      }

      const visibleShrubRecords: VisibleShrubRecord[] = [];
      for (let i = 0; i < TREE_SHRUB_MAX_VISIBLE; i++) {
        visibleShrubRecords.push({
          shrubIndex: 0, variant: 0, slot: 0, east: 0, north: 0, crown: 1, height: 1, rotation: 0, elevOffset: 0,
        });
      }
      this.scene = scene;
      this.variants = variants;
      this.lodMeshes = lodMeshes;
      this.shadowMesh = shadowMesh;
      this.shrubMeshes = shrubMeshes;
      this.shrubSlotCounts = new Int32Array(treeMod.SHRUB_SPECIES_COUNT);
      this.visibleShrubRecords = visibleShrubRecords;
      this.visibleShrubCount = 0;
      this.shrubCount = 0;
      this.shrubCapacity = 0;
      this.geometries = geometries;
      this.materials = materials;
      this.visibleRecords = visibleRecords;
      this.visibleCount = 0;
      this.visibleCellCount = 0;
      this.treeCount = 0;
      this.treeCapacity = 0;
      this.gridCells = new Map<number, TreeGridCell>();
      this.candidateIndices = [];
      this.candidateDistances = new Float64Array(0);
      this.doneZones.clear();
      this.pendingZones.clear();
      this.failedZones.clear();
      this.treesDirty = false;
      this.rotX = new threeMod.Matrix4().makeRotationX(Math.PI / 2);
      this.scratchMatrix = new threeMod.Matrix4();
      this.scratchPosition = new threeMod.Vector3();
      this.scratchQuaternion = new threeMod.Quaternion();
      this.identityQuaternion = new threeMod.Quaternion();
      this.scratchScale = new threeMod.Vector3();
      this.yAxis = new threeMod.Vector3(0, 1, 0);
      this.scratchColor = new threeMod.Color();
      this.renderMv = new threeMod.Matrix4();
      this.renderLocal = new threeMod.Matrix4();
      this.renderProj = new threeMod.Matrix4();
      this.renderScaleVec = new threeMod.Vector3();

      const plazaTrees = treeMod.parseTreeFeatures(rawPlaza, this.manifest?.plaza ?? {});
      for (const tree of plazaTrees) this.appendPlazaTree(tree);

      this.ready = true;
      this.failed = false;
      this.originInitialized = false;
      this.updateOriginMercator();
      this.updateActive(true);
      this.refreshElevations();
      if (!this.disposed) this.map.triggerRepaint();
    })().catch((err) => {
      if (!this.disposed) {
        this.failed = true;
        this.ready = false;
        this.loadPromise = null;
        this.active = false;
        console.warn(
          '[atlas] Vegetación 3D no disponible:',
          err instanceof Error ? err.message : String(err),
        );
        this.map.triggerRepaint();
      }
    });
    return this.loadPromise;
  }

  private updateOriginMercator(): void {
    const coord = this.mcClass.fromLngLat(this.localOrigin, this.originElev);
    this.originMercX = coord.x;
    this.originMercY = coord.y;
  }

  private updateOriginElevation(): void {
    let next = 0;
    if (this.map.getTerrain()) {
      const q = this.map.queryTerrainElevation(this.localOrigin);
      if (q !== null && Number.isFinite(q)) next = q;
    }
    this.originElev = next;
  }

  private syncViewSelection(forceRebuild: boolean): boolean {
    const treeMod = this.treeMod;
    if (!this.ready || !treeMod) return false;
    // Lo pendiente (treesDirty, celdas nuevas) se atiende en el siguiente turno o en moveend.
    if (this.visibleCellCount > 0 && this.map.isMoving() && performance.now() - this.lastSelectionAt < TREE_RESELECT_MOVING_MS) return false;
    const center = this.map.getCenter();
    const centerLng = center.lng;
    const centerLat = center.lat;
    const dirty = this.treesDirty;
    this.treesDirty = false;
    let rebuild = forceRebuild || dirty;

    if (!this.originInitialized) {
      this.localOrigin[0] = centerLng;
      this.localOrigin[1] = centerLat;
      this.originInitialized = true;
      this.updateOriginElevation();
      this.updateOriginMercator();
      rebuild = true;
    } else if (treeMod.shouldRebaseLocalOriginTo(this.localOrigin, centerLng, centerLat)) {
      this.localOrigin[0] = centerLng;
      this.localOrigin[1] = centerLat;
      this.updateOriginElevation();
      this.updateOriginMercator();
      rebuild = true;
    }

    const selectionRadius = treeMod.treeSelectionRadiusForZoom(this.map.getZoom());
    this.selectionRadius = selectionRadius;
    this.requestZones(centerLng, centerLat, selectionRadius);

    treeMod.writeLocalMeters(centerLng, centerLat, VEGETATION_ORIGIN, this.scratchCenter);
    const centerX = this.scratchCenter[0];
    const centerY = this.scratchCenter[1];

    const bounds = this.map.getBounds();
    treeMod.writeLocalMeters(bounds.getWest(), bounds.getSouth(), VEGETATION_ORIGIN, this.scratchBoundA);
    treeMod.writeLocalMeters(bounds.getEast(), bounds.getNorth(), VEGETATION_ORIGIN, this.scratchBoundB);
    const minX = Math.min(this.scratchBoundA[0], this.scratchBoundB[0]);
    const maxX = Math.max(this.scratchBoundA[0], this.scratchBoundB[0]);
    const minY = Math.min(this.scratchBoundA[1], this.scratchBoundB[1]);
    const maxY = Math.max(this.scratchBoundA[1], this.scratchBoundB[1]);

    const minCx = Math.floor((minX - TREE_VIEW_PADDING_M) / TREE_GRID_CELL_M);
    const maxCx = Math.floor((maxX + TREE_VIEW_PADDING_M) / TREE_GRID_CELL_M);
    const minCy = Math.floor((minY - TREE_VIEW_PADDING_M) / TREE_GRID_CELL_M);
    const maxCy = Math.floor((maxY + TREE_VIEW_PADDING_M) / TREE_GRID_CELL_M);
    const radiusSq = selectionRadius * selectionRadius;

    let count = 0;
    for (let cx = minCx; cx <= maxCx; cx++) {
      for (let cy = minCy; cy <= maxCy; cy++) {
        const key = treeMod.packTreeGridCell(cx, cy);
        const cell = this.gridCells.get(key);
        if (!cell) continue;
        const x0 = cell.cx * TREE_GRID_CELL_M;
        const x1 = x0 + TREE_GRID_CELL_M;
        const y0 = cell.cy * TREE_GRID_CELL_M;
        const y1 = y0 + TREE_GRID_CELL_M;
        const dx = centerX < x0 ? x0 - centerX : centerX > x1 ? centerX - x1 : 0;
        const dy = centerY < y0 ? y0 - centerY : centerY > y1 ? centerY - y1 : 0;
        if (dx * dx + dy * dy > radiusSq) continue;
        if (count < TREE_GRID_CELL_CAPACITY) {
          this.scratchCells[count] = cell;
          this.scratchCellKeys[count] = key;
          count += 1;
        }
      }
    }

    let same = !rebuild && count === this.visibleCellCount;
    if (same) {
      for (let i = 0; i < count; i++) {
        if (this.visibleCellKeys[i] !== this.scratchCellKeys[i]) {
          same = false;
          break;
        }
      }
    }
    if (same) return false;

    for (let i = 0; i < count; i++) this.visibleCellKeys[i] = this.scratchCellKeys[i];
    this.visibleCellCount = count;
    this.refillVisible(count, centerX, centerY, selectionRadius);
    this.lastSelectionAt = performance.now();
    return true;
  }

  private refillVisible(cellCount: number, centerX: number, centerY: number, selectionRadius: number): void {
    const three = this.three;
    const treeMod = this.treeMod;
    if (
      !three ||
      !treeMod ||
      !this.scratchMatrix ||
      !this.scratchPosition ||
      !this.scratchQuaternion ||
      !this.identityQuaternion ||
      !this.scratchScale ||
      !this.yAxis ||
      !this.scratchColor ||
      !this.shadowMesh
    ) {
      return;
    }
    treeMod.writeLocalMeters(this.localOrigin[0], this.localOrigin[1], VEGETATION_ORIGIN, this.scratchOriginOffset);
    const originEast = this.scratchOriginOffset[0];
    const originNorth = this.scratchOriginOffset[1];

    const radiusSq = selectionRadius * selectionRadius;
    let candidateCount = 0;
    const candidates = this.candidateIndices;
    candidates.length = 0;
    for (let ci = 0; ci < cellCount; ci++) {
      const cell = this.scratchCells[ci];
      const indices = cell.treeIndices;
      for (let j = 0; j < indices.length; j++) {
        const idx = indices[j];
        const dx = this.gridEast[idx] - centerX;
        const dy = this.gridNorth[idx] - centerY;
        const d2 = dx * dx + dy * dy;
        if (d2 > radiusSq) continue;
        candidates.push(idx);
        this.candidateDistances[idx] = d2;
        candidateCount += 1;
      }
    }
    candidates.sort(this.compareCandidates);

    const visible = Math.min(candidateCount, TREE_MAX_VISIBLE);
    this.nearSlotCounts.fill(0);
    this.lodSlotCounts.fill(0);
    const terrainOn = Boolean(this.map.getTerrain());
    const speciesCount = treeMod.TREE_VARIANT_COUNT;

    for (let rank = 0; rank < visible; rank++) {
      const idx = candidates[rank];
      const variant = this.treeVariants[idx] % speciesCount;
      const lod = rank >= TREE_NEAR_LOD;
      let slot: number;
      if (lod) {
        slot = this.lodSlotCounts[variant];
        this.lodSlotCounts[variant] = slot + 1;
      } else {
        slot = this.nearSlotCounts[variant];
        this.nearSlotCounts[variant] = slot + 1;
      }
      const rec = this.visibleRecords[rank];
      rec.treeIndex = idx;
      rec.variant = variant;
      rec.lod = lod;
      rec.slot = slot;
      rec.shadowSlot = rank;
      rec.east = this.gridEast[idx] - originEast;
      rec.north = this.gridNorth[idx] - originNorth;
      rec.crown = this.treeCrowns[idx];
      rec.height = this.treeHeights[idx];
      rec.rotation = this.treeRotations[idx];
      let up = 0;
      if (terrainOn && this.hasElev[idx]) up = this.knownElev[idx] - this.originElev;
      rec.elevOffset = up;

      const tintOffset = idx * 3;
      this.scratchColor.setRGB(
        this.treeTints[tintOffset],
        this.treeTints[tintOffset + 1],
        this.treeTints[tintOffset + 2],
      );
      if (lod) {
        this.lodMeshes[variant].setColorAt(slot, this.scratchColor);
      } else {
        const mesh = this.variants[variant];
        mesh.trunk.setColorAt(slot, this.scratchColor);
        mesh.crown.setColorAt(slot, this.scratchColor);
      }
      this.writeVisibleMatrix(rec, up);
    }

    this.visibleCount = visible;
    for (let v = 0; v < speciesCount; v++) {
      const mesh = this.variants[v];
      const nearCount = this.nearSlotCounts[v];
      mesh.trunk.count = nearCount;
      mesh.crown.count = nearCount;
      mesh.trunk.visible = nearCount > 0;
      mesh.crown.visible = nearCount > 0;
      mesh.trunk.instanceMatrix.needsUpdate = true;
      mesh.crown.instanceMatrix.needsUpdate = true;
      if (mesh.trunk.instanceColor) mesh.trunk.instanceColor.needsUpdate = true;
      if (mesh.crown.instanceColor) mesh.crown.instanceColor.needsUpdate = true;
      const lodMesh = this.lodMeshes[v];
      const lodCount = this.lodSlotCounts[v];
      lodMesh.count = lodCount;
      lodMesh.visible = lodCount > 0;
      lodMesh.instanceMatrix.needsUpdate = true;
      if (lodMesh.instanceColor) lodMesh.instanceColor.needsUpdate = true;
    }
    this.shadowMesh.count = visible;
    this.shadowMesh.visible = visible > 0;
    this.shadowMesh.instanceMatrix.needsUpdate = true;

    // Arbustos: tope propio, repartidos por celda y por distancia (más cupo a celdas cercanas/densas,
    // pero cada celda con arbustos recibe al menos uno para que el cerro no quede pelón atrás).
    const shrubSpeciesCount = treeMod.SHRUB_SPECIES_COUNT;
    const buckets: ShrubBucket[] = [];
    for (let ci = 0; ci < cellCount; ci++) {
      const cell = this.scratchCells[ci];
      if (cell.shrubIndices.length === 0) continue;
      const x0 = cell.cx * TREE_GRID_CELL_M;
      const x1 = x0 + TREE_GRID_CELL_M;
      const y0 = cell.cy * TREE_GRID_CELL_M;
      const y1 = y0 + TREE_GRID_CELL_M;
      const cdx = centerX < x0 ? x0 - centerX : centerX > x1 ? centerX - x1 : 0;
      const cdy = centerY < y0 ? y0 - centerY : centerY > y1 ? centerY - y1 : 0;
      let bucket: ShrubBucket | null = null;
      for (let j = 0; j < cell.shrubIndices.length; j++) {
        const idx = cell.shrubIndices[j];
        const dx = this.shrubEast[idx] - centerX;
        const dy = this.shrubNorth[idx] - centerY;
        const d2 = dx * dx + dy * dy;
        if (d2 > radiusSq) continue;
        if (!bucket) {
          bucket = { cellDist2: cdx * cdx + cdy * cdy, items: [] };
          buckets.push(bucket);
        }
        bucket.items.push({ idx, dist2: d2 });
      }
    }
    for (const bucket of buckets) {
      bucket.items.sort((a, b) => (a.dist2 !== b.dist2 ? a.dist2 - b.dist2 : a.idx - b.idx));
      if (bucket.items.length) bucket.cellDist2 = Math.min(bucket.cellDist2, bucket.items[0].dist2);
    }
    buckets.sort((a, b) => (a.cellDist2 !== b.cellDist2 ? a.cellDist2 - b.cellDist2 : b.items.length - a.items.length));
    const chosenShrubs: number[] = [];
    if (buckets.length > 0) {
      const quotas = new Int32Array(buckets.length);
      let assigned = 0;
      for (let i = 0; i < buckets.length && assigned < TREE_SHRUB_MAX_VISIBLE; i++) {
        if (buckets[i].items.length > 0) {
          quotas[i] = 1;
          assigned += 1;
        }
      }
      const weights = new Float64Array(buckets.length);
      for (let i = 0; i < buckets.length; i++) {
        weights[i] = 1 / (1 + Math.sqrt(buckets[i].cellDist2) / 800);
      }
      while (assigned < TREE_SHRUB_MAX_VISIBLE) {
        let best = -1;
        let bestScore = 0;
        for (let i = 0; i < buckets.length; i++) {
          const remaining = buckets[i].items.length - quotas[i];
          if (remaining <= 0) continue;
          const score = remaining * weights[i];
          if (score > bestScore) {
            bestScore = score;
            best = i;
          }
        }
        if (best < 0) break;
        quotas[best] += 1;
        assigned += 1;
      }
      for (let i = 0; i < buckets.length; i++) {
        const bucket = buckets[i];
        const q = Math.min(quotas[i], bucket.items.length);
        for (let j = 0; j < q; j++) chosenShrubs.push(bucket.items[j].idx);
      }
    }
    this.shrubSlotCounts.fill(0);
    const shrubVisible = chosenShrubs.length;
    for (let rank = 0; rank < shrubVisible; rank++) {
      const idx = chosenShrubs[rank];
      const rawSpecies = this.shrubSpecies[idx];
      const variant = ((rawSpecies - treeMod.SHRUB_SPECIES_BASE) % shrubSpeciesCount + shrubSpeciesCount) % shrubSpeciesCount;
      const slot = this.shrubSlotCounts[variant];
      this.shrubSlotCounts[variant] = slot + 1;
      const rec = this.visibleShrubRecords[rank];
      rec.shrubIndex = idx;
      rec.variant = variant;
      rec.slot = slot;
      rec.east = this.shrubEast[idx] - originEast;
      rec.north = this.shrubNorth[idx] - originNorth;
      rec.crown = this.shrubCrowns[idx];
      rec.height = this.shrubHeights[idx];
      rec.rotation = this.shrubRotations[idx];
      let up = 0;
      if (terrainOn && this.shrubHasElev[idx]) up = this.shrubKnownElev[idx] - this.originElev;
      rec.elevOffset = up;
      const tintOffset = idx * 3;
      this.scratchColor.setRGB(
        this.shrubTints[tintOffset],
        this.shrubTints[tintOffset + 1],
        this.shrubTints[tintOffset + 2],
      );
      this.shrubMeshes[variant].setColorAt(slot, this.scratchColor);
      this.writeShrubVisibleMatrix(rec, up);
    }
    this.visibleShrubCount = shrubVisible;
    for (let k = 0; k < shrubSpeciesCount; k++) {
      const mesh = this.shrubMeshes[k];
      if (!mesh) continue;
      const count = this.shrubSlotCounts[k];
      mesh.count = count;
      mesh.visible = count > 0;
      mesh.instanceMatrix.needsUpdate = true;
      if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
    }
  }

  private writeShrubVisibleMatrix(rec: VisibleShrubRecord, up: number): void {
    const matrix = this.scratchMatrix;
    const position = this.scratchPosition;
    const quaternion = this.scratchQuaternion;
    const scale = this.scratchScale;
    const yAxis = this.yAxis;
    const mesh = this.shrubMeshes[rec.variant];
    if (!matrix || !position || !quaternion || !scale || !yAxis || !mesh) return;
    position.set(rec.east, up, -rec.north);
    quaternion.setFromAxisAngle(yAxis, rec.rotation);
    scale.set(rec.crown, rec.height, rec.crown);
    matrix.compose(position, quaternion, scale);
    mesh.setMatrixAt(rec.slot, matrix);
  }

  private writeVisibleMatrix(rec: VisibleTreeRecord, up: number): void {
    const matrix = this.scratchMatrix;
    const position = this.scratchPosition;
    const quaternion = this.scratchQuaternion;
    const scale = this.scratchScale;
    const yAxis = this.yAxis;
    const identity = this.identityQuaternion;
    const shadow = this.shadowMesh;
    if (!matrix || !position || !quaternion || !scale || !yAxis || !identity || !shadow) return;
    const crown = rec.crown;
    const height = rec.height;
    position.set(rec.east, up, -rec.north);
    quaternion.setFromAxisAngle(yAxis, rec.rotation);
    scale.set(crown, height, crown);
    matrix.compose(position, quaternion, scale);
    if (rec.lod) {
      this.lodMeshes[rec.variant].setMatrixAt(rec.slot, matrix);
    } else {
      const mesh = this.variants[rec.variant];
      mesh.trunk.setMatrixAt(rec.slot, matrix);
      mesh.crown.setMatrixAt(rec.slot, matrix);
    }
    scale.set(crown * this.shadowFactor, 1, crown * this.shadowFactor);
    matrix.compose(position, identity, scale);
    shadow.setMatrixAt(rec.shadowSlot, matrix);
  }

  private markVisibleMatricesDirty(): void {
    const count = this.variants.length;
    for (let v = 0; v < count; v++) {
      const mesh = this.variants[v];
      mesh.trunk.instanceMatrix.needsUpdate = true;
      mesh.crown.instanceMatrix.needsUpdate = true;
      const lodMesh = this.lodMeshes[v];
      if (lodMesh) lodMesh.instanceMatrix.needsUpdate = true;
    }
    if (this.shadowMesh) this.shadowMesh.instanceMatrix.needsUpdate = true;
    for (const mesh of this.shrubMeshes) mesh.instanceMatrix.needsUpdate = true;
  }

  private refreshElevations(): boolean {
    const treeMod = this.treeMod;
    if (!this.ready || !treeMod) return false;
    const terrainOn = Boolean(this.map.getTerrain());
    let nextOriginElev = 0;
    if (terrainOn) {
      const originQuery = this.map.queryTerrainElevation(this.localOrigin);
      if (originQuery !== null && Number.isFinite(originQuery)) nextOriginElev = originQuery;
      else nextOriginElev = this.originElev;
    }
    let changed = false;
    if (nextOriginElev !== this.originElev) {
      const diff = Math.abs(nextOriginElev - this.originElev);
      this.originElev = nextOriginElev;
      this.updateOriginMercator();
      if (diff > 0.001) changed = true;
    }

    let wrote = false;
    for (let i = 0; i < this.visibleCount; i++) {
      const rec = this.visibleRecords[i];
      const idx = rec.treeIndex;
      let targetAbs = 0;
      if (terrainOn) {
        treeMod.writeLngLatFromLocalMeters(this.gridEast[idx], this.gridNorth[idx], VEGETATION_ORIGIN, this.scratchLngLat);
        this.queryLngLat.lng = this.scratchLngLat[0];
        this.queryLngLat.lat = this.scratchLngLat[1];
        const q = this.map.queryTerrainElevation(this.queryLngLat);
        if (q !== null && Number.isFinite(q)) {
          this.knownElev[idx] = q;
          this.hasElev[idx] = 1;
          targetAbs = q;
        } else if (this.hasElev[idx]) {
          targetAbs = this.knownElev[idx];
        } else {
          targetAbs = nextOriginElev;
        }
      }
      const targetOffset = terrainOn ? targetAbs - nextOriginElev : 0;
      if (!elevationChanged(rec.elevOffset, targetOffset)) continue;
      rec.elevOffset = targetOffset;
      this.writeVisibleMatrix(rec, targetOffset);
      wrote = true;
      changed = true;
    }
    for (let i = 0; i < this.visibleShrubCount; i++) {
      const rec = this.visibleShrubRecords[i];
      const idx = rec.shrubIndex;
      let targetAbs = 0;
      if (terrainOn) {
        treeMod.writeLngLatFromLocalMeters(this.shrubEast[idx], this.shrubNorth[idx], VEGETATION_ORIGIN, this.scratchLngLat);
        this.queryLngLat.lng = this.scratchLngLat[0];
        this.queryLngLat.lat = this.scratchLngLat[1];
        const q = this.map.queryTerrainElevation(this.queryLngLat);
        if (q !== null && Number.isFinite(q)) {
          this.shrubKnownElev[idx] = q;
          this.shrubHasElev[idx] = 1;
          targetAbs = q;
        } else if (this.shrubHasElev[idx]) {
          targetAbs = this.shrubKnownElev[idx];
        } else {
          targetAbs = nextOriginElev;
        }
      }
      const targetOffset = terrainOn ? targetAbs - nextOriginElev : 0;
      if (!elevationChanged(rec.elevOffset, targetOffset)) continue;
      rec.elevOffset = targetOffset;
      this.writeShrubVisibleMatrix(rec, targetOffset);
      wrote = true;
      changed = true;
    }
    if (wrote) this.markVisibleMatricesDirty();
    return changed;
  }

  render(
    gl: WebGLRenderingContext | WebGL2RenderingContext,
    options: CustomRenderMethodInput,
  ): void {
    if (this.disposed || !this.ready || !this.active || !this.scene || !this.rotX) return;
    const defaultProj = (
      options as unknown as { defaultProjectionData?: { mainMatrix?: ArrayLike<number> } }
    ).defaultProjectionData;
    const mv = defaultProj?.mainMatrix;
    if (!mv) return;

    if (!this.renderer || !this.camera) {
      const glCtx = this.glContext ?? gl;
      this.glContext = glCtx as WebGLRenderingContext;
      this.ensureRenderer(glCtx);
    }
    const three = this.three;
    const renderMv = this.renderMv;
    const renderLocal = this.renderLocal;
    const renderProj = this.renderProj;
    const renderScaleVec = this.renderScaleVec;
    if (
      !this.renderer ||
      !this.camera ||
      !three ||
      !renderMv ||
      !renderLocal ||
      !renderProj ||
      !renderScaleVec
    ) {
      return;
    }

    for (let i = 0; i < 16; i++) renderMv.elements[i] = Number(mv[i]);
    placeLocalFrame(
      this.map, renderLocal, renderScaleVec, this.originMercX, this.originMercY, this.localOrigin[1], this.originElev,
    ).multiply(this.rotX);
    renderProj.copy(renderMv).multiply(renderLocal);
    this.camera.projectionMatrix.copy(renderProj);
    this.camera.projectionMatrixInverse.copy(renderProj).invert();
    this.camera.matrixWorld.identity();
    this.camera.matrixWorldInverse.identity();

    this.renderer.resetState();
    this.renderer.render(this.scene, this.camera);
    this.lastFrameStats = {
      triangles: this.renderer.info.render.triangles,
      calls: this.renderer.info.render.calls,
      visibleTrees: this.visibleCount,
      visibleShrubs: this.visibleShrubCount,
      cells: this.visibleCellCount,
      radius: this.selectionRadius,
      loadedTrees: this.treeCount,
      loadedShrubs: this.shrubCount,
    };
    this.renderer.resetState();
  }

  dispose(): void {
    if (this.disposed) return;
    this.disposed = true;
    this.detachMapListeners();
    for (const mesh of this.variants) {
      mesh.trunk.dispose();
      mesh.crown.dispose();
    }
    this.variants = [];
    for (const mesh of this.lodMeshes) mesh.dispose();
    this.lodMeshes = [];
    for (const mesh of this.shrubMeshes) mesh.dispose();
    this.shrubMeshes = [];
    this.shadowMesh?.dispose();
    this.shadowMesh = null;
    for (const geometry of this.geometries) geometry.dispose();
    this.geometries = [];
    for (const material of this.materials) material.dispose();
    this.materials = [];
    this.scene?.clear();
    this.scene = null;
    this.renderer?.dispose();
    this.renderer = null;
    this.three = null;
    this.treeMod = null;
    this.camera = null;
    this.rotX = null;
    this.glContext = null;
    this.treeCount = 0;
    this.shrubCount = 0;
    this.shrubCapacity = 0;
    this.visibleShrubRecords = [];
    this.visibleShrubCount = 0;
    this.gridCells.clear();
    this.doneZones.clear();
    this.pendingZones.clear();
    this.failedZones.clear();
    this.visibleRecords = [];
    this.visibleCount = 0;
    this.visibleCellCount = 0;
    this.candidateIndices = [];
    this.scratchMatrix = null;
    this.scratchPosition = null;
    this.scratchQuaternion = null;
    this.identityQuaternion = null;
    this.scratchScale = null;
    this.yAxis = null;
    this.scratchColor = null;
    this.renderMv = null;
    this.renderLocal = null;
    this.renderProj = null;
    this.renderScaleVec = null;
    this.ready = false;
    this.active = false;
  }
}
