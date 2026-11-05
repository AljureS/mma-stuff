# Brief: modelo real de peleas UFC con features point-in-time (HalJordan)

Contexto: la auditoría `docs/auditoria-72/AUDITORIA_72.md` (léela, sección "Resumen") demostró que el "72 %" del
proyecto era un literal y que el `.pkl` actual se entrenó con datos sintéticos. Mañana el owner necesita un
porcentaje REAL, con intervalo, baselines y sin fugas. Muad'Dib está scrapeando UFCStats en paralelo
(`scripts/build_fight_dataset.py`, ya escrito; lee su docstring para el esquema exacto de los CSV).

Objective (one sentence, observable result):
`python scripts/train_fight_model.py --fights data/fights.csv --fighters data/fighters_static.csv --out models/real`
entrena un XGBoost sobre peleas reales con features calculadas SOLO con información anterior a cada pelea,
evalúa en un split temporal y escribe `models/real/metrics.json`, `models/real/test_predictions.csv`,
`models/real/fight_model.pkl` y `docs/evaluacion-real/REPORTE.md` (en español, con todas las cifras y su n).

Acceptance criteria (how the owner will check it — commands, expected outputs):
1. `tests/test_train_fight_model.py` verde con `pytest tests/test_train_fight_model.py -v` usando un fixture
   CSV pequeño hecho a mano (sin red). Debe cubrir como mínimo:
   a. point-in-time estricto: las features de un peleador en la pelea k NO incluyen la pelea k ni posteriores
      (test con 3 peleas del mismo peleador: la 1ª tiene estado vacío/debut, la 3ª solo acumula las dos previas);
   b. orientación: para cada pelea, `features(A,B)` numéricas diff = −`features(B,A)` y la etiqueta se invierte;
   c. split temporal: ninguna pelea de test tiene fecha menor que la última de train/validación;
   d. draws/NC quedan fuera de train y test (pero SÍ cuentan en el estado point-in-time como pelea disputada,
      sin sumar a wins/losses);
   e. `result == 'pending'` se descarta.
2. Con el dataset real: `python scripts/train_fight_model.py ...` termina en < 10 min en la Mac y escribe los
   4 artefactos. `metrics.json` incluye, para test: `n`, `accuracy`, `ic95_wilson`, `log_loss`, `brier`,
   `roc_auc`, y las mismas 4 métricas para CADA baseline, más `diff_vs_baseline` (bootstrap pareado 10k, seed
   fija) y McNemar exacto; además el corte de fechas de cada partición y los conteos excluidos.
3. Sin fuga de orientación: la accuracy de la baseline "siempre f1" en test debe quedar ~50 % (si sale ~100 %
   es que no aleatorizaste: en el CSV el ganador siempre va primero).
4. `models/real/fight_model.pkl` carga con `pickle` y `predict_proba` sobre `models/real/feature_columns.json`
   (lista de nombres, en orden) produce las mismas probabilidades que `test_predictions.csv` (tolerancia 1e-6).

Files/directories you own for this task (edit nothing else):
- `scripts/train_fight_model.py` (nuevo)
- `scripts/fight_features.py` (nuevo; la lógica point-in-time, importable, sin I/O de red)
- `tests/test_train_fight_model.py` (nuevo) y `tests/fixtures/fights_mini.csv`, `tests/fixtures/fighters_mini.csv`
- `docs/evaluacion-real/REPORTE.md` (lo genera tu script; puedes dejar una plantilla)
- `models/real/` (artefactos generados; no commitear tú nada)

Context to read first (paths, AGENTS.md sections, existing tests):
- `scripts/build_fight_dataset.py` (docstring: esquema de `fights.csv` y `fighters_static.csv`; el campo
  `result` es `f1|f2|draw|nc|pending`, `f1` = ganó el listado primero).
- `docs/auditoria-72/AUDITORIA_72.md` → "Fase 2" (fugas a evitar) y "Fase 4" (baselines pedidas).
- `docs/auditoria-72/metricas.py` (Wilson, log-loss, Brier, AUC, bootstrap pareado, McNemar exacto): copia o
  importa esas funciones, no las reescribas distinto.
- `AGENTS.md` → "Stack Tecnológico" (versiones fijas: numpy 1.24.3, pandas 2.0.3, scikit-learn 1.3.0,
  xgboost 1.7.6, scipy ya instalado).
- Datos para desarrollar: `data/fights_sample.csv` y `data/fighters_static.csv` en este worktree (muestra
  real de los primeros eventos scrapeados; el dataset completo llega después por la misma ruta `data/`).

Especificación del modelo (sigue esto; si algo es imposible, repórtalo en vez de improvisar):
- Orden cronológico por `event_date`, luego `event_id`, luego `bout_order` descendente (preliminares antes que
  la estelar dentro de una misma noche; da igual para point-in-time porque nadie pelea dos veces por noche).
- Estado por peleador ANTES de cada pelea (todo solo con peleas UFC previas del dataset): `ufc_fights`,
  `ufc_wins`, `ufc_losses`, `ufc_draws_nc`, `win_rate_smooth` = (wins+1)/(fights+2), `streak` (racha actual,
  + victorias / − derrotas), `last3_wins`, `finish_wins` (KO/TKO o SUB), `finish_rate` (NaN si 0 wins),
  `finished_losses` (perdió por KO/TKO o SUB), `avg_kd_landed`, `avg_kd_absorbed`, `avg_str_landed`,
  `avg_str_absorbed`, `avg_td_landed`, `avg_td_absorbed`, `avg_sub_att`, `avg_fight_seconds`,
  `days_since_last_fight` (NaN en debut), `is_debut`, `age_at_fight` (de `dob`; NaN si falta),
  `height_cm`, `reach_cm`, `stance` (orthodox/southpaw/switch/other → one-hot o código), y
  `opp_quality` = media del `win_rate_smooth` que tenían sus rivales previos al enfrentarlo (NaN si debut).
- Features de la pelea: `title_fight`, `is_womens` (weight_class contiene "Women"), `weight_class` codificada
  como peso ordinal (Strawweight 115 … Heavyweight 265; catch/open → NaN).
- Vector del modelo: diferencias f1 − f2 de cada feature numérica + las dos edades/alturas/alcances crudos +
  features de pelea. XGBoost maneja NaN; no imputes con constantes mágicas.
- NO uses como feature nada de `fighters_static.csv` que sea agregado de carrera actual (wins/losses/draws
  de hoy, ni ninguna stat del perfil): son información del futuro. Solo `height_cm`, `reach_cm`, `stance`, `dob`.
- Orientación: en TRAIN duplica cada pelea con los lados invertidos y la etiqueta invertida. En VALIDACIÓN y
  TEST aleatoriza el orden 50/50 con `seed=20261014` y reporta además la predicción simetrizada
  p = (p(A,B) + 1 − p(B,A)) / 2 como métrica secundaria.
- Split: por fecha. Test = último 20 % de las peleas válidas (reporta la fecha de corte y n); validación =
  el 20 % inmediatamente anterior (solo para early stopping); train = el resto. Nunca uses test para parar ni
  elegir nada. Reporta también la métrica en el subconjunto de test con fecha ≥ 2024-01-01 (era moderna).
- Modelo: `xgb.XGBClassifier(n_estimators=2000, learning_rate=0.02, max_depth=4, min_child_weight=5,
  subsample=0.8, colsample_bytree=0.8, reg_lambda=1.0, random_state=42, eval_metric='logloss')` con
  `early_stopping_rounds=100` sobre validación (en xgboost 1.7.6 pásalo en `fit`, aunque avise deprecación,
  o en el constructor). Referencia adicional: regresión logística (sklearn, `StandardScaler` ajustado SOLO
  en train, imputación por mediana de train) con las mismas features.
- Baselines en el MISMO test (mismas peleas, misma orientación aleatoria): `siempre_f1`, `clase_mayoritaria`
  (calculada en train), `mejor_win_rate_smooth` (empate → f1), `mas_victorias_ufc`, `mas_joven`,
  `mayor_racha`, `mayor_alcance`. Para cada una: accuracy + IC Wilson, diferencia vs XGBoost con bootstrap
  pareado (B=10000, seed fija) y McNemar exacto. Para XGBoost y la logística además log-loss, Brier, AUC y
  una tabla de calibración (10 bins: p media, frecuencia observada, n).
- Importancia de features (`total_gain`) en `metrics.json` y en el reporte (top 15).
- `REPORTE.md`: en español, conclusión primero: n total, n excluidos (draw/nc/pending), rango de fechas,
  cortes, tabla de resultados (modelo, logística, baselines) con IC, diferencias y p-valores, calibración,
  importancias, y una sección "Límites" (sin cuotas de apuestas; features de carrera UFC únicamente; DOB
  faltante en X %; etc.). Cero números inventados: todo sale de la corrida.

Constraints: no new dependencies; usa el intérprete `/Users/saidaljure/Documents/2026/mma-stuff/venv/bin/python`
(absoluto; este worktree no tiene venv) con `-B` para no dejar `.pyc`; determinismo total con las semillas dadas;
no modifiques `api/`, `scripts/build_fight_dataset.py`, `scripts/data_collection.py` ni `data/`.

Do not: run anything that use la red; touch .env*, migrations, CI, or credentials; do not commit; no edites
`CLAUDE.md`/`AGENTS.md` (Muad'Dib los sincroniza al cerrar).

Tests to run before finishing (exact commands) and what "green" means:
- `/Users/saidaljure/Documents/2026/mma-stuff/venv/bin/python -B -m pytest tests/test_train_fight_model.py -v`
  → todos passed.
- `/Users/saidaljure/Documents/2026/mma-stuff/venv/bin/python -B -m pytest tests/ -q` → la suite existente
  (67 tests) sigue verde.
- `/Users/saidaljure/Documents/2026/mma-stuff/venv/bin/python -B scripts/train_fight_model.py --fights
  data/fights_sample.csv --fighters data/fighters_static.csv --out models/real_sample` → termina sin error y
  escribe los 4 artefactos (con la muestra los números no importan; con el dataset completo los correrá
  Muad'Dib).

Report back: files changed, commands run with results (pega el bloque final de pytest y las métricas de la
corrida con la muestra), open questions, anything you skipped. Si una regla de arriba resulta inaplicable con
los datos reales (p. ej. una columna vacía), dilo explícitamente y qué hiciste.
