/** Ficheros soltados o elegidos, con la carpeta relativa de la que vienen (web 3.18). */
export interface PickedFile {
  file: File;
  /** Carpeta relativa dentro de lo soltado (`Expediente 12/anexos`); vacía para ficheros sueltos. */
  dir: string;
}

/** Entradas que se recorren como mucho al soltar carpetas, para no colgar el navegador con árboles enormes. */
export const MAX_ENTRIES = 1000;

interface Walk {
  seen: number;
}

function readAll(reader: FileSystemDirectoryReader): Promise<FileSystemEntry[]> {
  // `readEntries` devuelve lotes (100 en Chrome): se llama hasta que no quede nada.
  return new Promise((resolve, reject) => {
    const found: FileSystemEntry[] = [];
    const next = () =>
      reader.readEntries((batch) => {
        if (batch.length === 0) {
          resolve(found);
          return;
        }
        found.push(...batch);
        next();
      }, reject);
    next();
  });
}

function fileOf(entry: FileSystemFileEntry): Promise<File> {
  return new Promise((resolve, reject) => entry.file(resolve, reject));
}

async function walk(entry: FileSystemEntry, dir: string, out: PickedFile[], state: Walk): Promise<void> {
  if (state.seen >= MAX_ENTRIES) {
    return;
  }
  state.seen += 1;
  if (entry.isFile) {
    out.push({ file: await fileOf(entry as FileSystemFileEntry), dir });
    return;
  }
  if (entry.isDirectory) {
    const inside = dir ? `${dir}/${entry.name}` : entry.name;
    const children = await readAll((entry as FileSystemDirectoryEntry).createReader());
    for (const child of children) {
      await walk(child, inside, out, state);
    }
  }
}

/** Ficheros de un `drop`, recorriendo las carpetas si el navegador lo permite (si no, solo los sueltos). */
export async function filesFromDrop(data: DataTransfer): Promise<PickedFile[]> {
  const entries = Array.from(data.items ?? [])
    .map((item) => (typeof item.webkitGetAsEntry === 'function' ? item.webkitGetAsEntry() : null))
    .filter((entry): entry is FileSystemEntry => entry !== null);
  if (entries.length === 0) {
    return Array.from(data.files).map((file) => ({ file, dir: '' }));
  }
  const out: PickedFile[] = [];
  const state: Walk = { seen: 0 };
  for (const entry of entries) {
    await walk(entry, '', out, state);
  }
  return out;
}

/** Ficheros elegidos con el botón (con `webkitRelativePath` si se eligió una carpeta). */
export function filesFromInput(files: File[]): PickedFile[] {
  return files.map((file) => {
    const relative = file.webkitRelativePath ?? '';
    const dir = relative.includes('/') ? relative.slice(0, relative.lastIndexOf('/')) : '';
    return { file, dir };
  });
}

/** Extensión en minúsculas, sin punto. */
export function extensionOf(name: string): string {
  const dot = name.lastIndexOf('.');
  return dot > 0 ? name.slice(dot + 1).toLowerCase() : '';
}

/** `base/dir`, sin barras sobrantes. */
export function joinSubpath(base: string, dir: string): string {
  return [base, dir]
    .map((part) => part.trim().replace(/^\/+|\/+$/g, ''))
    .filter(Boolean)
    .join('/');
}

/** Ejecuta `task` sobre `items` con como mucho `limit` a la vez, en orden de llegada. */
export async function runPool<T>(items: T[], limit: number, task: (item: T) => Promise<void>): Promise<void> {
  let next = 0;
  const worker = async () => {
    while (next < items.length) {
      const item = items[next] as T;
      next += 1;
      await task(item);
    }
  };
  await Promise.all(Array.from({ length: Math.min(limit, items.length) }, worker));
}
