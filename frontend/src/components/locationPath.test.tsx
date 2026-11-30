import { screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { describe, expect, it } from 'vitest';

import { renderWithProviders } from '../test/render';
import { fullPath } from './fullPath';
import { LocationPath } from './LocationPath';

/** `\\nas\expedientes`, la forma de la ayuda de «Ruta para mostrar». */
const UNC = String.raw`\\nas\expedientes`;

describe('fullPath (3.4.0)', () => {
  it('une la «Ruta para mostrar» y la subcarpeta con el separador de esa ruta', () => {
    expect(fullPath(UNC, '2024/enero')).toBe(String.raw`\\nas\expedientes\2024\enero`);
    expect(fullPath(String.raw`\\nas\expedientes\ `.trim(), '2024')).toBe(String.raw`\\nas\expedientes\2024`);
    expect(fullPath('/srv/expedientes/', '2024')).toBe('/srv/expedientes/2024');
    expect(fullPath(UNC, '')).toBe(UNC);
  });

  it('sin «Ruta para mostrar», solo la subcarpeta como antes', () => {
    expect(fullPath(null, '2024')).toBe('/2024');
    expect(fullPath(undefined, '')).toBe('/');
  });
});

describe('LocationPath', () => {
  it('enlaza a la ficha de la ubicación y deja copiar cada ruta', () => {
    renderWithProviders(
      <MemoryRouter>
        <LocationPath location={{ id: 3, name: 'NAS', display_path: UNC }} subpaths={['2024', '2025']} />
      </MemoryRouter>,
    );

    expect(screen.getByRole('link', { name: 'NAS' })).toHaveAttribute('href', '/locations/3');
    expect(screen.getByText(String.raw`\\nas\expedientes\2024`)).toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: String.raw`Copiar la ruta \\nas\expedientes\2025` }),
    ).toBeInTheDocument();
  });
});
