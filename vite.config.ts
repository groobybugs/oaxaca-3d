import { defineConfig, type Plugin } from 'vite';
import ciudad from './ciudad.json';

const CIUDAD_HTML: Record<string, string> = {
  CIUDAD_DESCRIPCION: `Atlas urbano tridimensional local de ${ciudad.nombreLargo}, ${ciudad.estado}. Cartografía abierta sin servicios externos.`,
  CIUDAD_TITULO: `${ciudad.nombreLargo} · Atlas Urbano 3D`,
  CIUDAD_MAPA_ARIA: `Mapa tridimensional de ${ciudad.nombreLargo}`,
  CIUDAD_MARCA_EYEBROW: `${ciudad.estado} · Atlas urbano local`,
  CIUDAD_NOMBRE: ciudad.nombre,
  CIUDAD_MARCA_SUBTITULO: ciudad.marcaSubtitulo,
  CIUDAD_TRANSPORTE: `Corredor ${ciudad.transporte.nombre}`,
  CIUDAD_LUGARES_ARIA: `Lugares de ${ciudad.nombre}`,
  CIUDAD_ATRIBUCION_LOCAL: '© OpenStreetMap contributors, Overture Maps Foundation',
};

const ciudadHtml: Plugin = {
  name: 'ciudad-html',
  transformIndexHtml(html) {
    return html.replace(/%([A-Z_]+)%/g, (match, key: string) => CIUDAD_HTML[key] ?? match);
  },
};

const LAZY_CHUNK_NAME = /(?:^|\/)(?:three|GLTFLoader|gltf-loader|finishes|vegetation|districtGeometry|treeGeometry)-[^/]+\.js$/;

const THREE_LITE = decodeURIComponent(new URL('./src/threeLite.ts', import.meta.url).pathname);

// src/ usa una parte de Three.js: con la lista de src/threeLite.ts el empaquetador descarta lo demás.
const threeLite: Plugin = {
  name: 'three-lite',
  enforce: 'pre',
  resolveId(id, importer) {
    if (id !== 'three' || !importer) return null;
    const from = importer.replace(/\\/g, '/');
    return from.includes('/src/') && !from.includes('/node_modules/') && from !== THREE_LITE ? THREE_LITE : null;
  },
};

// Este archivo no tiene @types/node instalado: se importan módulos nativos en ejecución.
interface FsLike {
  readFileSync(p: string, encoding: 'utf8'): string;
  existsSync(p: string): boolean;
  readdirSync(p: string): string[];
}
interface PathLike {
  join(...parts: string[]): string;
  dirname(p: string): string;
}

const importNode = new Function('id', 'return import(id)') as (id: string) => Promise<unknown>;

// Licencia BSD-3-Clause completa del archivo LICENSE oficial de protomaps/PMTiles
// (https://github.com/protomaps/PMTiles/blob/main/LICENSE); el tarball npm de pmtiles no la incluye.
const PMTILES_LICENSE = `Copyright 2021 Protomaps LLC

Redistribution and use in source and binary forms, with or without modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice, this list of conditions and the following disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice, this list of conditions and the following disclaimer in the documentation and/or other materials provided with the distribution.

3. Neither the name of the copyright holder nor the names of its contributors may be used to endorse or promote products derived from this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.`;

// nameID 0 dentro de files/source-serif-4-latin-wght-normal.woff2 (el LICENSE de Fontsource solo dice "Google Inc.").
const SOURCE_SERIF_WOFF2_COPYRIGHT = '© 2014 - 2021 Adobe Systems Incorporated (http://www.adobe.com/), with Reserved Font Name ‘Source’.';

function pkgNameFromModule(id: string): string | null {
  const norm = id.replace(/\\/g, '/');
  const idx = norm.lastIndexOf('node_modules/');
  if (idx < 0) return null;
  const parts = norm.slice(idx + 'node_modules/'.length).split('/');
  if (!parts[0] || parts[0].startsWith('.')) return null;
  return parts[0].startsWith('@') && parts[1] ? `${parts[0]}/${parts[1]}` : parts[0];
}

function findPkgDir(name: string, fromDir: string, rootDir: string, fs: FsLike, path: PathLike, createRequire: (f: string) => { resolve(s: string): string }): string | null {
  const req = createRequire(path.join(fromDir, 'package.json'));
  for (const spec of [`${name}/package.json`, name]) {
    try {
      let dir = path.dirname(req.resolve(spec));
      for (let depth = 0; depth < 12; depth++) {
        const pj = path.join(dir, 'package.json');
        if (fs.existsSync(pj)) {
          try {
            if (JSON.parse(fs.readFileSync(pj, 'utf8')).name === name) return dir;
          } catch { /* seguir subiendo */ }
        }
        const up = path.dirname(dir);
        if (up === dir) break;
        dir = up;
      }
    } catch { /* probar siguiente especificador o .pnpm */ }
  }
  const pnpmDir = path.join(rootDir, 'node_modules', '.pnpm');
  if (!fs.existsSync(pnpmDir)) return null;
  const prefix = `${name.replace('/', '+')}@`;
  for (const entry of fs.readdirSync(pnpmDir)) {
    if (!entry.startsWith(prefix)) continue;
    const candidate = path.join(pnpmDir, entry, 'node_modules', ...name.split('/'));
    if (fs.existsSync(path.join(candidate, 'package.json'))) return candidate;
  }
  return null;
}

const licenciasTxt: Plugin = {
  name: 'licencias-txt',
  async generateBundle(_options, bundle) {
    const fs = (await importNode('node:fs')) as FsLike;
    const path = (await importNode('node:path')) as PathLike;
    const { createRequire } = (await importNode('node:module')) as { createRequire: (f: string) => { resolve(s: string): string } };
    const rootDir = decodeURIComponent(new URL('.', import.meta.url).pathname).replace(/\/$/, '');

    const mlBundledOrigin = 'empaquetado dentro de maplibre-gl/dist/maplibre-gl.js';
    const origins = new Map<string, Set<string>>();
    const addOrigin = (name: string, origin: string) => {
      if (!origins.has(name)) origins.set(name, new Set());
      origins.get(name)!.add(origin);
    };

    for (const item of Object.values(bundle)) {
      if (item.type === 'chunk') {
        for (const id of Object.keys(item.modules)) {
          const name = pkgNameFromModule(id);
          if (name) addOrigin(name, 'módulos JS en los chunks de dist/');
        }
      } else if (item.fileName.endsWith('.woff2')) {
        if (item.fileName.includes('manrope-')) addOrigin('@fontsource-variable/manrope', 'archivos WOFF2 en dist/assets/');
        if (item.fileName.includes('source-serif-4-')) addOrigin('@fontsource-variable/source-serif-4', 'archivos WOFF2 en dist/assets/');
      }
    }

    const mlDir = findPkgDir('maplibre-gl', rootDir, rootDir, fs, path, createRequire);
    if (!mlDir) throw new Error('LICENCIAS.txt: no se encontró maplibre-gl en node_modules');
    const mlMap = JSON.parse(fs.readFileSync(path.join(mlDir, 'dist', 'maplibre-gl.js.map'), 'utf8'));
    let tslibHeader = '';
    (mlMap.sources as string[]).forEach((src, i) => {
      const name = pkgNameFromModule(src);
      if (name && name !== 'maplibre-gl') {
        addOrigin(name, mlBundledOrigin);
      }
      if (src.includes('node_modules/tslib/')) {
        const content = String(mlMap.sourcesContent?.[i] ?? '');
        const m = content.match(/^\/\*[\s\S]*?\*\//);
        if (m) tslibHeader = m[0];
      }
    });

    const names = [...origins.keys()].sort((a, b) => a.localeCompare(b));
    const sections: string[] = [];
    for (const name of names) {
      const fromDir = origins.get(name)!.has(mlBundledOrigin) ? mlDir : rootDir;
      const dir = findPkgDir(name, fromDir, rootDir, fs, path, createRequire);
      let version = '';
      let licenseField = name === 'tslib' ? '0BSD' : '';
      let text = '';
      if (dir) {
        const pkg = JSON.parse(fs.readFileSync(path.join(dir, 'package.json'), 'utf8'));
        version = String(pkg.version ?? '');
        licenseField = String(pkg.license ?? '');
        const files = fs.readdirSync(dir);
        const licFile = files.find((f) => /^license(\.(txt|md))?$/i.test(f)) ?? files.find((f) => /^(licen|copying)/i.test(f));
        if (licFile) text = fs.readFileSync(path.join(dir, licFile), 'utf8').trim();
        if (!text && name === 'pmtiles') text = PMTILES_LICENSE;
        if (!text && name === 'murmurhash-js') {
          const readme = fs.readFileSync(path.join(dir, 'README.md'), 'utf8');
          const m = readme.match(/## License[^\n]*\n([\s\S]*?)(?:\n## |$)/);
          if (m) text = m[1].trim();
        }
      } else if (name === 'tslib' && tslibHeader) {
        text = tslibHeader;
      }
      if (!text) throw new Error(`LICENCIAS.txt: sin texto de licencia para ${name}`);
      if (name === '@fontsource-variable/source-serif-4' && !text.includes('Adobe')) {
        text = `${SOURCE_SERIF_WOFF2_COPYRIGHT}\n\n${text}`;
      }
      const note = name === 'pmtiles'
        ? 'https://github.com/protomaps/PMTiles/blob/main/LICENSE'
        : name === 'tslib'
          ? 'cabecera de licencia de tslib.es6.js en maplibre-gl.js.map'
          : name === 'murmurhash-js'
            ? 'sección «License (MIT)» del README.md del paquete (no trae archivo LICENSE)'
            : 'archivo LICENSE del paquete instalado';
      const licLabel = name === 'tslib' ? `Licencia: ${licenseField}` : `Licencia (campo license de package.json): ${licenseField || 'ver texto'}`;
      sections.push(
        [
          '='.repeat(80),
          `Paquete: ${name}${version ? `@${version}` : ''}`,
          licLabel,
          `Origen en dist/: ${[...origins.get(name)!].sort().join('; ')}`,
          `Fuente del texto: ${note}`,
          '='.repeat(80),
          text,
        ].join('\n'),
      );
    }

    const header = [
      'LICENCIAS DE BIBLIOTECAS Y TIPOGRAFÍAS INCLUIDAS EN ESTE PAQUETE (dist/)',
      'Generado durante `pnpm build` por el plugin licencias-txt de vite.config.ts.',
      `Paquetes incluidos (${names.length}): ${names.join(', ')}`,
      '',
      'Para licencias de modelos, texturas y datos (CC BY 4.0, ODbL 1.0, INEGI y Copernicus),',
      'véase el panel «Fuentes» del visor, LICENSE en la raíz del repositorio y DATA.md.',
      '',
    ].join('\n');
    this.emitFile({ type: 'asset', fileName: 'LICENCIAS.txt', source: `${header}${sections.join('\n\n')}\n` });
  },
};

export default defineConfig({
  base: './',
  plugins: [threeLite, ciudadHtml, licenciasTxt],
  server: {
    port: 4188,
    strictPort: true,
    host: '127.0.0.1',
  },
  preview: {
    port: 4188,
    strictPort: true,
    host: '127.0.0.1',
  },
  build: {
    target: 'es2022',
    sourcemap: false,
    chunkSizeWarningLimit: 1200,
    modulePreload: {
      resolveDependencies(_filename, deps) {
        // Never eagerly preload lazy 3D chunks from the entry or other chunks.
        return deps.filter((dep) => !LAZY_CHUNK_NAME.test(dep));
      },
    },
    rollupOptions: {
      output: {
        manualChunks(id) {
          const norm = id.replace(/\\/g, '/');
          if (norm.includes('/maplibre-gl/')) return 'maplibre';
          if (norm.includes('/three/examples/jsm/loaders/GLTFLoader.js')) return 'GLTFLoader';
          if (norm.endsWith('/src/threeLite.ts')) return 'three';
          if (norm.includes('/node_modules/three/') || norm.includes('/node_modules/.pnpm/three@')) return 'three';
          return undefined;
        },
      },
    },
  },
});
