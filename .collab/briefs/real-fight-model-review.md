# Brief de REVIEW final (solo lectura): pipeline de entrenamiento + metodología + números reales

Objective: revisar, como auditor independiente, `scripts/fight_features.py`, `scripts/train_fight_model.py`,
`tests/test_train_fight_model.py` (+ fixtures mini) y los resultados de la corrida con el dataset completo en
`models/real/` (`metrics.json`, `test_predictions.csv`, `feature_columns.json`) y `docs/evaluacion-real/REPORTE.md`.
NO edites nada (sandbox read-only). Mañana el owner defenderá este número ante un profesor de estadística:
tu trabajo es encontrar cualquier razón por la que el número NO sea defendible.

Contexto: el brief de implementación fue `.collab/briefs/real-fight-model.md` (léelo: es la especificación). El
dataset lo construyó `scripts/build_fight_dataset.py` (lee su docstring: `result=f1` = ganó el listado primero;
UFCStats siempre lista al ganador primero → fuga de orientación que el pipeline debe neutralizar). Chequeo del
dataset en `docs/evaluacion-real/check_dataset_final.txt`.

Busca, en este orden:
1. FUGAS DE INFORMACIÓN. ¿Alguna feature usa algo posterior a la pelea? Revisa: orden de iteración
   (`sort_values` en `build_fight_features`: torneos de una noche en 1994–1997 con `bout_order` descendente),
   el momento en que se captura el snapshot vs. `_add`, `opp_quality`, `days_since_last_fight`, `age_at_fight`
   (DOB es constante: ok), uso de `fighters_static.csv` (solo altura/alcance/stance/DOB permitidos), `weight_lbs`,
   `title_fight`. ¿La orientación aleatoria de validación/test y la duplicación de train están bien hechas?
   ¿La accuracy de `siempre_f1` en test es ≈ 50 %?
2. SPLIT. ¿Alguna pelea de test tiene fecha ≤ max(train ∪ validación)? ¿Se usó test para early stopping,
   imputación, escalado o selección de columnas? (`logistic_columns` se decide con train: verifícalo.)
3. MÉTRICAS. ¿Wilson, log-loss, Brier, AUC, bootstrap pareado y McNemar están bien calculados y sobre las mismas
   peleas? ¿Los baselines usan solo snapshots previos (`a_*`/`b_*`)? ¿La "simetrizada" está bien definida?
4. LECTURA HONESTA. Con los números de `metrics.json`: ¿qué afirmación exacta puede hacer el owner y cuál no?
   (p. ej. "62 % vs 50 % de azar" sí; "mejor que las casas de apuestas" no: no hay cuotas). ¿Qué pregunta de
   un estadístico dejaría al owner sin respuesta?
5. Reproducibilidad: semillas, determinismo, que `fight_model.pkl` + `feature_columns.json` reproduzcan
   `test_predictions.csv`.

Report back (formato obligatorio): hallazgos con severidad (BLOQUEANTE = invalida el número / ALTA / MEDIA /
BAJA), `archivo:línea`, evidencia concreta y corrección en una línea; después una sección "Afirmaciones
defendibles" (lista) y "Afirmaciones NO defendibles" (lista); y la línea final `VEREDICTO: SIN BLOQUEANTES`
o `VEREDICTO: BLOQUEANTES: <n>`. No uses la red. No corras entrenamientos (puedes leer los CSV/JSON con
`/Users/saidaljure/Documents/2026/mma-stuff/venv/bin/python -B -c ...` si es solo lectura).
