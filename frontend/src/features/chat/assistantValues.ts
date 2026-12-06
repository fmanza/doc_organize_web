import type { Assistant } from '../assistants/useAssistants';
import type { DocumentChoice } from './DocumentPicker';

/** Valores de las variables: texto, opción, dominio, o el documento elegido (con su etiqueta, para el buscador). */
export type VariableValues = Record<string, DocumentChoice | null>;

/** Lo que va en `AssistantUse.variables` (las vacías no se mandan). */
export function variablesBody(values: VariableValues): Record<string, string> {
  return Object.fromEntries(
    Object.entries(values).flatMap(([name, value]) =>
      value?.value.trim() ? [[name, value.value.trim()]] : [],
    ),
  );
}

/** Las obligatorias tienen valor y las versiones A y B (comparar) son distintas. */
export function variablesComplete(assistant: Assistant, values: VariableValues): boolean {
  const variables = assistant.spec.variables ?? [];
  const versions = variables.filter((v) => v.type === 'version').map((v) => values[v.name]?.value);
  return (
    variables.every((v) => !v.required || Boolean(values[v.name]?.value.trim())) &&
    (versions.length < 2 || versions[0] !== versions[1])
  );
}
