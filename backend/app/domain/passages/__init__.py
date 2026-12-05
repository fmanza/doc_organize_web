"""Índice de pasajes del chat documental (fase 12; ADR-019, §8 del prompt).

Sustituye al índice por documento (``search.db``): ``/search`` y el chat leen las mismas generaciones. Módulos:

- ``model``: tipos (fragmento leído del JSON, pasaje, documento indexado).
- ``text``: normalización (NFC, plegado sin tildes), palabras vacías y resaltado.
- ``build``: construcción pura de pasajes con las reglas del §8.1.
- ``store``: generaciones en ``/data/projects/<id>/passages/`` con puntero atómico (solo el worker escribe).
- ``query``: búsqueda por palabras, frase y código sobre una generación (la API, en solo lectura).
"""
