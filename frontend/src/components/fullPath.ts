/**
 * Ruta completa de una carpeta del proyecto: la «Ruta para mostrar» de la ubicación más la subcarpeta, con el
 * separador que use esa ruta (`\` en una ruta de Windows como `\\nas\expedientes`, para pegarla en el Explorador).
 * Sin «Ruta para mostrar», solo la subcarpeta (`/2024`), como antes de 3.4.0.
 */
export function fullPath(displayPath: string | null | undefined, subpath: string): string {
  const parts = subpath.split('/').filter(Boolean);
  if (!displayPath) {
    return `/${parts.join('/')}`;
  }
  const separator = displayPath.includes('\\') ? '\\' : '/';
  const base = displayPath.replace(/[\\/]+$/, '');
  return parts.length === 0 ? displayPath : [base, ...parts].join(separator);
}
