import { describe, expect, it } from 'vitest';

import { extensionOf, filesFromInput, joinSubpath, runPool } from './collectFiles';

describe('collectFiles', () => {
  it('une subcarpetas sin barras sobrantes', () => {
    expect(joinSubpath(' /facturas/ ', 'Expediente 12/anexos')).toBe('facturas/Expediente 12/anexos');
    expect(joinSubpath('', '')).toBe('');
  });

  it('saca la carpeta de webkitRelativePath', () => {
    const file = new File(['x'], 'a.pdf');
    Object.defineProperty(file, 'webkitRelativePath', { value: 'Exp/anexos/a.pdf' });
    expect(filesFromInput([file])).toEqual([{ file, dir: 'Exp/anexos' }]);
  });

  it('extensión en minúsculas', () => {
    expect(extensionOf('Informe.PDF')).toBe('pdf');
    expect(extensionOf('.bashrc')).toBe('');
  });

  it('nunca pasa del límite de tareas a la vez', async () => {
    let running = 0;
    let peak = 0;
    const done: number[] = [];
    await runPool([1, 2, 3, 4, 5, 6, 7], 3, async (n) => {
      running += 1;
      peak = Math.max(peak, running);
      await new Promise((resolve) => setTimeout(resolve, 5));
      running -= 1;
      done.push(n);
    });
    expect(peak).toBe(3);
    expect(done.sort()).toEqual([1, 2, 3, 4, 5, 6, 7]);
  });
});
