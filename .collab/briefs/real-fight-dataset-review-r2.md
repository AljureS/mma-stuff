# Brief de REVIEW ronda 2 (solo lectura): scraper del dataset de peleas

Objective: confirmar que los 7 hallazgos de la ronda 1 (`.collab/delegations/20261105T162251Z-last-message.md`)
quedaron resueltos en `scripts/build_fight_dataset.py` y `tests/test_build_fight_dataset.py` (cambios sin
commitear sobre HEAD c266997), y detectar regresiones. NO edites nada.

Resumen de lo corregido por Muad'Dib (verifícalo en el código, no lo des por hecho):
1. Escrituras atómicas (`write_atomic`, `write_csv_atomic`); solo se cachea HTML con `</html>`; `cached_html`
   borra cache truncada.
2. Se recorren todas las `tr.b-fight-details__table-row` con ≥10 celdas; el id sale de `data-link` o del
   `<a href=fight-details>`; `bout_order = len(rows)`.
3. Eventos de los últimos 10 días se refrescan cada 6 h (`RECENT_DAYS`, `RECENT_MAX_AGE_S`); `parse_all`
   excluye `pending` de `fights.csv`.
4. `total_seconds` solo para `event_date >= 2001-01-01`.
5. Filas mínimas de peleadores ausentes de la lista se crean ANTES de aplicar DOB.
6. `Fetcher.get` devuelve la copia anterior si la descarga falla; `fetch_events` aborta con mensaje si no hay lista.
7. Tests: 17 (Muad'Dib los corrió: `17 passed`; en tu sandbox read-only pytest no puede escribir tmp, no lo corras).

Report back (formato obligatorio): por cada hallazgo 1–7: RESUELTO / PARCIAL / NO, con `archivo:línea`.
Luego cualquier hallazgo nuevo con severidad (BLOQUEANTE / ALTA / MEDIA / BAJA), evidencia y corrección en una
línea. Termina con `VEREDICTO: SIN BLOQUEANTES` o `VEREDICTO: BLOQUEANTES: <n>`. Sin rediseños. No uses la red.
