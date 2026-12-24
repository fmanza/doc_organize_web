# Etiquetar preguntas de control

Las **preguntas de control** dicen si el chat responde bien: son preguntas de las que una persona sabe qué documentos
las responden. Esta guía explica cómo añadir más. El objetivo es pasar de 21 a **60 o más**: con pocas, una sola pregunta
cambia mucho el resultado.

Hace falta alguien que **conozca los documentos**. No se puede pedir a una IA que las etiquete: se mediría una IA con
las respuestas de otra.

!!! warning "Es información privada"
    El libro lleva preguntas, títulos y fragmentos de documentos reales. Guárdalo en `build/private/`, que git ignora. No
    lo subas al repositorio ni lo adjuntes a una incidencia.

## Antes de empezar

- La carpeta `Conversión/` del proyecto (las salidas en Markdown y JSON).
- El fichero de consultas que ya existe (`consultas.json`), con las preguntas de siempre.
- El entorno del backend instalado ([Entorno de desarrollo](desarrollo.md)). Los comandos se ejecutan desde `backend/`.

Ningún paso de esta guía llama a un modelo de IA, salvo que añadas `--embeddings` a `candidates`.

## 1. Crear el libro

```bash
uv run --frozen python scripts/heldout_labeling.py template --workbook ../build/private/control_2.xlsx --count 40
```

Crea un libro con tres hojas: **Instrucciones** (con ejemplos inventados), **Preguntas** y **Candidatos**. Los
identificadores empiezan por `c`; si ya usaste esa letra en otro libro, elige otra con `--prefix`.

## 2. Escribir las preguntas

En **Preguntas**, una por fila, **sin buscar antes en el chat**. Si miras primero lo que encuentra, escribirás preguntas
que ya sabe responder y la medida saldrá mejor de lo que es.

| Columna | Qué poner |
|---|---|
| tipo | Ya viene uno propuesto; cámbialo si no encaja |
| pregunta | Como se la harías al chat |
| documentos que recuerdas | Opcional: nombres de memoria, uno por línea |
| versiones antiguas que recuerdas | Opcional, solo como nota para ti |

Tipos, con ejemplos inventados:

| Tipo | Cuándo | Ejemplo |
|---|---|---|
| `natural` | Pregunta con frase completa | ¿Cada cuánto se revisa el alumbrado del faro? |
| `keywords` | Palabras sueltas o un código | PR-FARO-001 revisión lámpara |
| `versions` | El documento tiene varias versiones | ¿Cuál es el horario vigente del faro? |
| `table` | La respuesta está en una tabla | ¿Cuántas lámparas se compraron en marzo? |
| `pptx` | La respuesta está en una presentación | ¿Qué fases tiene el plan de visitas al faro? |
| `unanswerable` | Ningún documento la responde | ¿Qué menú hay en la cantina del faro? |

Incluye preguntas sin respuesta (alrededor de una de cada diez): miden si el chat sabe callarse. No repitas preguntas
que ya estén en el conjunto. Las filas sin pregunta se ignoran.

## 3. Buscar candidatos

```bash
uv run --frozen python scripts/heldout_labeling.py candidates --workbook ../build/private/control_2.xlsx \
  --conversion "//nas.example.internal/salidas/Conversión"
```

Rellena **Candidatos** con documentos que podrían responder a cada pregunta. Cierra el libro antes de ejecutarlo. Puedes
repetirlo: conserva las marcas de las filas que siguen saliendo. Una fila añadida a mano que la búsqueda no propone se
pierde al repetirlo, así que añádelas al final.

## 4. Marcar

Abre cada documento, no te fíes solo del fragmento, y elige una marca:

| Marca | Cuándo |
|---|---|
| `responde` | El documento, él solo, responde a la pregunta |
| `en parte` | Aporta algo necesario, pero no la respuesta entera |
| `versión anterior` | Es una versión antigua del que responde |
| `no` | Trata otro tema, o el mismo sin responder. Dejarla vacía vale lo mismo |

- **Copias**: marca todas. La columna «copias y versiones» las señala.
- **Versiones**: solo la vigente es `responde`. Marcar las antiguas importa: evita que cuenten como una copia.
- **Falta un documento**: añade una fila con el `id` de la pregunta, su ruta dentro de `Conversión/` (terminada en `.md`)
  y la marca.
- **Preguntas `unanswerable`**: no marques nada. Si encuentras un documento que la responde, cámbiale el tipo.
- **Dudas**: decide y anótalo en «notas». Lo ideal es que otra persona revise una parte.

## 5. Pasarlas al conjunto

Primero solo se comprueba; no escribe nada:

```bash
uv run --frozen python scripts/heldout_labeling.py convert --workbook ../build/private/control_2.xlsx \
  --conversion "//nas.example.internal/salidas/Conversión" --queries ../build/private/consultas.json \
  --tag control_2 --check
```

Corrige lo que diga (da el identificador y el motivo, nunca el texto) y repite sin `--check`. Guarda una copia del fichero
anterior con el final `.bak`.

!!! warning "Una etiqueta nueva por libro"
    `convert` sustituye las consultas que ya tuvieran la etiqueta de `--tag`. Con la del primer libro (la que se usa si no
    pones ninguna), se perderían las 21 de antes. Comprueba que «se sustituyen» sea 0 la primera vez.

## Después

Las preguntas quedan como `held_out`: sirven para **confirmar** un cambio ya decidido, no para ajustarlo. Si se prueban
variantes hasta que salgan bien, dejan de medir. Medir las respuestas sí llama al modelo configurado, le envía texto de los
documentos y puede costar dinero: decide antes con qué proveedor ([Entorno de desarrollo](desarrollo.md)).
