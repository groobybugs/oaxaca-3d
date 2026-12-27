import { describe, expect, it } from 'vitest';
import { HEIGHT_LABELS, parseCityInfo } from '../src/data';
import { AIRPORT_SOURCE_ATTRIBUTION } from '../src/airportGround';
import ciudad from '../ciudad.json';
import info from '../public/data/info.json';
import seed from '../pipeline/landmarks_seed.json';
import pkg from '../package.json';

// @ts-expect-error módulo nativo Node sin @types/node en tsconfig
const fs = (await import('node:fs')) as { readFileSync: (p: string | URL, encoding: 'utf8') => string };
const leer = (rel: string): string => fs.readFileSync(new URL(rel, import.meta.url), 'utf8');

const COP_6B =
  'produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved';
const COP_6C =
  'The organisations in charge of the Copernicus programme by law or by delegation do not incur any liability for any use of the Copernicus WorldDEM-30';
const ODBL_URL = 'https://opendatacommons.org/licenses/odbl/1-0/';
const INEGI_URL = 'https://www.inegi.org.mx/inegi/terminos.html';
const CC_BY_URL = 'https://creativecommons.org/licenses/by/4.0/';

const WIKI_PARAFO_ANTIGUO =
  'La Catedral de Nuestra Señora de la Asunción de la ciudad de Oaxaca de Juárez, Oaxaca, México, es la sede de la Arquidiócesis de Antequera. Su construcción fue iniciada en 1535, siendo consagrado el templo el 12 de julio de 1733. Está dedicada a Nuestra Señora de la Asunción.';

const shingle8 = (s: string): Set<string> => {
  const w = s.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
  const out = new Set<string>();
  for (let i = 0; i + 8 <= w.length; i++) out.add(w.slice(i, i + 8).join(' '));
  return out;
};

describe('créditos, licencias y textos publicados (T26)', () => {
  it('INEGI: leyenda sin año fijo (2017) y cita con términos y no aval', () => {
    expect(HEIGHT_LABELS.inegi).not.toMatch(/\d{4}/);
    expect(info.sources[2].url).toBe(INEGI_URL);
    expect(info.sources[2].name).toContain('Fuente: INEGI,');
    expect(info.attribution).toContain('Fuente: INEGI,');
    expect(info.attribution).toContain('sin aval de INEGI');
    expect(JSON.stringify(info)).toContain(INEGI_URL);

    const html = leer('../index.html');
    expect(html).toContain('<span>Medida en imágenes de INEGI</span>');
    expect(html).not.toContain('INEGI (2017)');
  });

  it('Copernicus: avisos literales 6(b) y 6(c) y enlace a la licencia en info.json y README/DATA/LICENSE', () => {
    expect(info.attribution).toContain(COP_6B);
    expect(info.attribution).toContain(COP_6C);
    expect(info.sources[4].url).toBe(
      'https://dataspace.copernicus.eu/sites/default/files/media/files/2025-06/copernicus_contributing_mission_data_access_v2_cop_dem_licenses.pdf',
    );
    for (const rel of ['../README.md', '../DATA.md', '../LICENSE']) {
      const txt = leer(rel);
      expect(txt).toContain(COP_6B);
      expect(txt).toContain(COP_6C);
      expect(txt).toContain(info.sources[4].url);
    }
    expect(parseCityInfo(info).ok).toBe(true);
    expect(info.counts).toEqual({ buildings: 270337, roads: 16480, parks: 108 });
    expect(info.estimated_heights).toBe(36189);
  });

  it('ODbL: URL de licencia en info.json, panel y DATA.md, y subfuentes reales acreditadas', () => {
    expect(info.license).toBe(ODBL_URL);
    expect(info.attribution).toContain(ODBL_URL);
    const panelHtml = leer('../index.html');
    expect(panelHtml).toContain(ODBL_URL);
    expect(leer('../DATA.md')).toContain(ODBL_URL);
    expect(info.attribution).toContain('Microsoft');
    expect(info.attribution).toContain('Google Open Buildings');
  });

  it('Catedral: redacción propia con los mismos hechos y enlace, sin párrafo literal ni CC BY-SA en UI/docs', () => {
    const d = ciudad.hitoCentral.descripcion;
    expect(d).not.toBe(WIKI_PARAFO_ANTIGUO);
    expect(ciudad.hitoCentral.fuente).toBe('https://es.wikipedia.org/wiki/Catedral_metropolitana_de_Oaxaca');
    for (const hecho of ['1535', '12 de julio de 1733', 'Arquidiócesis de Antequera', 'Nuestra Señora de la Asunción']) {
      expect(d).toContain(hecho);
    }
    const prev = shingle8(WIKI_PARAFO_ANTIGUO);
    for (const sh of shingle8(d)) expect(prev.has(sh)).toBe(false);
    expect(seed[0].description).toBe(d);
    expect(seed[0].source).toBe(ciudad.hitoCentral.fuente);
    expect(leer('../README.md')).not.toContain('resumen de Wikipedia en español, CC BY-SA 4.0');
    expect(leer('../DATA.md')).not.toContain('CC BY-SA 4.0) y huella');
  });

  it('LICENSE y package.json: MIT para código, CC BY 4.0 enlazada para modelos y texturas y visible en Fuentes', () => {
    expect(pkg.license).toBe('MIT');
    const lic = leer('../LICENSE');
    expect(lic.startsWith('MIT License\n\nCopyright (c) 2026 groobybugs')).toBe(true);
    expect(lic).toContain('CÓDIGO FUENTE');
    expect(lic).toContain(CC_BY_URL);
    expect(lic).toContain(ODBL_URL);
    const html = leer('../index.html');
    expect(html).toContain(`href="${CC_BY_URL}"`);
    expect(html).toContain('href="LICENCIAS.txt"');
    expect(html).toContain('sin aval de INEGI');
  });

  it('sin restos de Pachuca ni frases falsas de publicación en los archivos tocados', () => {
    expect(AIRPORT_SOURCE_ATTRIBUTION).toContain('Aeropuerto de Oaxaca');
    expect(AIRPORT_SOURCE_ATTRIBUTION).toContain('OpenStreetMap');
    expect(AIRPORT_SOURCE_ATTRIBUTION).not.toMatch(/Villasana|Pachuca|Hidalgo/);
    for (const rel of ['../src/main.ts', '../index.html', '../README.md', '../DATA.md']) {
      const txt = leer(rel);
      expect(txt).not.toContain('127 árboles');
      expect(txt).not.toContain('100% local');
      expect(txt).not.toContain('desde este equipo');
      expect(txt).not.toContain('sin despliegue público');
      expect(txt).not.toContain('Villasana');
    }
  });
});
