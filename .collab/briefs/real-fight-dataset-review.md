# Brief de REVIEW (solo lectura): scraper del dataset de peleas (HalJordan revisa código de Muad'Dib)

Objective: revisar `scripts/build_fight_dataset.py`, `tests/test_build_fight_dataset.py` y el fixture
`tests/fixtures/ufcstats_event_allen_duncan.html` (cambios sin commitear sobre HEAD c266997; ignora docs/, tasks/,
.collab/ y .gitignore). Produce un informe, NO edites nada (sandbox read-only).

Contexto: el script construye `data/fights.csv` (una fila por pelea de UFCStats; `result=f1` = ganó el peleador
listado primero, que en UFCStats es siempre el ganador) y `data/fighters_static.csv`, para entrenar un modelo
real con features point-in-time (brief hermano: `.collab/briefs/real-fight-model.md`). HTML de referencia en
`tests/fixtures/` (evento, lista alfabética "R", perfil de Rosas Jr.). Corre con `MMADataCollector._get`
(`scripts/data_collection.py`), que resuelve el challenge anti-bot y aplica un throttle global de 1 req/s.

Busca, en este orden de importancia:
1. Errores de parseo que produzcan filas mal alineadas o resultados invertidos (celdas 0–9 del evento: W/L,
   peleadores, KD, STR, TD, SUB, categoría, método, round, tiempo).
2. Casos del HTML real no cubiertos: draw/nc/pending, valores '--', peleas sin `data-link`, eventos antiguos
   (1994–2000: rounds sin límite, tiempos raros, "Open Weight"), bonos/cinturón en la celda de categoría.
3. Reanudación y cache: archivos parciales si el proceso muere escribiendo, `max_age_s`, reintentos, que el
   throttle siga siendo 1 req/s global, que `fetch-profiles` priorice bien y no repita descargas.
4. Cualquier cosa que haga engañosos `total_seconds`, `bout_order` o `title_fight` para un modelo.
5. Tests: ¿cubren lo que dicen? ¿qué caso importante falta?

Report back (formato obligatorio): lista de hallazgos, cada uno con severidad (BLOQUEANTE / ALTA / MEDIA / BAJA),
`archivo:línea`, evidencia concreta (qué entrada produce qué salida incorrecta) y la corrección sugerida en una
línea. Termina con una línea `VEREDICTO: SIN BLOQUEANTES` o `VEREDICTO: BLOQUEANTES: <n>`. Sin rediseños.
Comandos permitidos: leer archivos, `git diff`, `git status`, y correr
`/Users/saidaljure/Documents/2026/mma-stuff/venv/bin/python -B -m pytest tests/test_build_fight_dataset.py -q`.
No uses la red. No ejecutes el scraper.
