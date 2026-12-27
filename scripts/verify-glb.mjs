#!/usr/bin/env node
// Parse GLBs with the real three.js GLTFLoader (image decode stubbed in Node),
// check their Y bounds against each landmark's meta.json (y_min/y_max, falling
// back to base_y/height_m) and optionally compare triangles against a baseline dir.
// Usage: node scripts/verify-glb.mjs [landmarks-dir] [baseline-dir]
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { Texture, TextureLoader, Vector3 } from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';

globalThis.self = globalThis;
if (typeof URL.createObjectURL !== 'function') URL.createObjectURL = () => 'blob:stub';
if (typeof URL.revokeObjectURL !== 'function') URL.revokeObjectURL = () => {};

const here = path.dirname(fileURLToPath(import.meta.url));
const project = path.resolve(here, '..');
const currentRoot = path.resolve(process.argv[2] || path.join(project, 'public', 'landmarks'));
const oldRoot = process.argv[3] || process.env.OLD_GLB_DIR || null;

// Replace only image decode; geometry/accessor/node parsing remains stock GLTFLoader.
TextureLoader.prototype.load = function stubLoad(_url, onLoad) {
  const texture = new Texture();
  texture.name = 'stub';
  texture.image = { width: 1, height: 1 };
  if (onLoad) onLoad(texture);
  return texture;
};

function makeLoader() {
  return new GLTFLoader();
}

function normalizeValue(attr, array, index, component) {
  const value = array[index * attr.itemSize + component];
  if (!attr.normalized) return value;
  const max = attr.array instanceof Int16Array ? 32767
    : attr.array instanceof Int8Array ? 127
    : attr.array instanceof Uint16Array ? 65535
    : 255;
  return attr.array instanceof Int8Array || attr.array instanceof Int16Array
    ? Math.max(value / max, -1)
    : value / max;
}

function trianglesFromScene(scene) {
  scene.updateMatrixWorld(true);
  const triangles = [];
  scene.traverse((child) => {
    if (!child.isMesh) return;
    const geom = child.geometry;
    const pos = geom.getAttribute('position');
    if (!pos) return;
    const index = geom.getIndex();
    const count = index ? index.count : pos.count;
    const v = new Vector3();
    const points = [];
    for (let i = 0; i < count; i++) {
      const vi = index ? index.getX(i) : i;
      v.set(
        normalizeValue(pos, pos.array, vi, 0),
        normalizeValue(pos, pos.array, vi, 1),
        normalizeValue(pos, pos.array, vi, 2),
      ).applyMatrix4(child.matrixWorld);
      points.push([v.x, v.y, v.z]);
    }
    for (let i = 0; i + 2 < points.length; i += 3) {
      triangles.push([points[i], points[i + 1], points[i + 2]]);
    }
  });
  return triangles;
}

async function parseGlb(file) {
  const data = fs.readFileSync(file);
  const ab = data.buffer.slice(data.byteOffset, data.byteOffset + data.byteLength);
  const gltf = await makeLoader().parseAsync(ab, '');
  const triangles = trianglesFromScene(gltf.scene);
  const box = {
    min: [Infinity, Infinity, Infinity],
    max: [-Infinity, -Infinity, -Infinity],
  };
  for (const tri of triangles) {
    for (const p of tri) {
      for (let k = 0; k < 3; k++) {
        box.min[k] = Math.min(box.min[k], p[k]);
        box.max[k] = Math.max(box.max[k], p[k]);
      }
    }
  }
  return { triangles, box, bytes: data.length };
}

function maxError(a, b) {
  if (a.length !== b.length) {
    throw new Error(`triangle count mismatch ${a.length} vs ${b.length}`);
  }
  let max = 0;
  let maxAt = null;
  for (let t = 0; t < a.length; t++) {
    for (let v = 0; v < 3; v++) {
      for (let k = 0; k < 3; k++) {
        const d = Math.abs(a[t][v][k] - b[t][v][k]);
        if (d > max) {
          max = d;
          maxAt = { tri: t, vertex: v, axis: k };
        }
      }
    }
  }
  return { max, maxAt };
}

function walk(dir) {
  const out = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) out.push(...walk(full));
    else if (entry.name.endsWith('.glb')) out.push(full);
  }
  return out;
}

const files = walk(currentRoot).sort();
if (!files.length) {
  console.error('No GLB files found');
  process.exit(1);
}
const Y_TOL_M = 0.001;
let failed = false;
for (const file of files) {
  const rel = path.relative(currentRoot, file);
  const dir = path.dirname(file);
  const metaPath = path.join(dir, 'meta.json');
  const errors = [];
  if (!fs.existsSync(metaPath)) {
    console.error(`FAIL ${rel} missing ${path.relative(currentRoot, metaPath)}`);
    failed = true;
    continue;
  }
  const meta = JSON.parse(fs.readFileSync(metaPath, 'utf8'));
  const yMin = typeof meta.y_min === 'number' ? meta.y_min : meta.base_y;
  const yMax = typeof meta.y_max === 'number' ? meta.y_max : meta.height_m;
  const current = await parseGlb(file);
  const yOk = Number.isFinite(yMin) && Number.isFinite(yMax) &&
    Math.abs(current.box.min[1] - yMin) <= Y_TOL_M &&
    Math.abs(current.box.max[1] - yMax) <= Y_TOL_M;
  if (!yOk) {
    errors.push(`bounds y=${current.box.min[1]}..${current.box.max[1]} expected ${yMin}..${yMax}`);
  }
  if (!current.triangles.length) {
    errors.push('no triangles decoded');
  }
  const sizeBudget = file.endsWith('lod0.glb') ? 110 * 1024 : 250 * 1024;
  if (current.bytes > sizeBudget) {
    errors.push(`bytes ${current.bytes} exceed budget ${sizeBudget}`);
  }
  let old = null;
  let err = null;
  if (oldRoot) {
    const oldFile = path.join(oldRoot, rel);
    if (!fs.existsSync(oldFile)) {
      errors.push(`missing baseline ${oldFile}`);
    } else {
      old = await parseGlb(oldFile);
      try {
        err = maxError(old.triangles, current.triangles);
        if (err.max >= 0.01) errors.push(`max position error ${err.max} m >= 0.01 m`);
      } catch (e) {
        errors.push(e.message);
      }
    }
  }
  if (errors.length) {
    failed = true;
    console.error(`FAIL ${rel} ` + errors.join('; '));
    continue;
  }
  console.log(`OK ${rel} triangles=${current.triangles.length} ` +
    (old ? `bytes=${old.bytes}->${current.bytes} ` : `bytes=${current.bytes} `) +
    `y=${current.box.min[1].toFixed(4)}..${current.box.max[1].toFixed(4)} (meta ${yMin}..${yMax})` +
    (err ? ` maxPosError=${(err.max * 1000).toFixed(3)} mm` : ''));
}
process.exit(failed ? 1 : 0);
