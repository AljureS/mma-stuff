# Auditoría del 72 % — MMA Fight Predictor

> **Addendum 2026-11-05 — ya existe un número real.** Tras esta auditoría se construyó el dataset de peleas de
> UFCStats (`data/fights.csv`, 8,974 peleas 1994–2026) y se entrenó un XGBoost con features calculadas solo con
> información anterior a cada pelea, evaluado en un split temporal: **64.0 % (1,132/1,768), IC 95 % [61.8 %, 66.2 %]**
> en las últimas 1,768 peleas (2023-06-24 → 2026-10-31), log-loss 0.645, AUC 0.683; +14.0 pp sobre el azar
> (McNemar p < 0.0001) y +3.5 pp [+1.1, +6.0] sobre "mejor % de victorias en UFC" (p = 0.006). Sin cuotas de
> apuestas, no se compara con el favorito. Detalle: `docs/evaluacion-real/REPORTE.md` y `CLAUDE.md` → "Componente 5".
> El bullet corregido del punto 8 puede incorporar esa cifra con su intervalo y su n; nada de lo que sigue cambia:
> el 72 % original nunca fue una medición.

- Fecha: 2026-10-12. Repo auditado: `main` @ `c266997` (árbol limpio al empezar).
- Modo: solo lectura sobre lo existente.
  - Todo lo creado vive en esta carpeta, `docs/auditoria-72/`. Se creó como `_audit/` y se movió aquí el 2026-10-13. No está commiteada.
  - Sin red, sin levantar la API ni Redis.
  - Versiones del venv del repo: numpy 1.24.3, pandas 2.0.3, scikit-learn 1.3.0, xgboost 1.7.6.
- Etiquetas:
  - **[VERIFICADO]**: leído o ejecutado.
  - **[INFERIDO]**: deducción; el razonamiento está a la vista.
  - **[NO ENCONTRADO]**: se buscó y no existe.
- Reproducir todo: `bash docs/auditoria-72/run_all.sh` (~20 s). Salidas en `resultados/` de esta carpeta.

---

## Resumen (conclusión primero)

### 1. Veredicto

**No.** El 72 % no es real, no es reproducible y no es defendible.

- Es un número escrito a mano en el código de un endpoint placeholder, un día antes de que se commiteara cualquier modelo.
- Ningún commit contiene un dataset de peleas ni un test set.
- El único modelo del repo se entrenó con datos aleatorios.
- Se retira porque **nunca se midió**. La prueba con 23 peleas reales de esta auditoría no lo refuta ni lo confirma: su IC 95 % [36.8, 74.4] incluye el 72 %.

### 2. Origen del 72 %

`8256f47:api/main.py:308`, dentro de `GET /analytics/model-performance` (`:302-315`).

- **Commit:** "Initial commit sin venv", 2025-10-06 16:30:04 −0500, autor `AljureS`.
- **Qué es:** el literal `"accuracy": 0.72`, junto a `precision 0.74`, `recall 0.69`, `f1_score 0.71`, `1114/1547` y un `last_updated` del 2025-09-03, anterior al repo.
- **El comentario de la línea 306:** "En producción: calcular desde base de datos de predicciones vs resultados reales".
- **Ciclo de vida:** el primer `.pkl` se commitea al día siguiente (`c8ecd3d`, 2025-10-07). El literal se eliminó en `3daf85e` (2026-09-26).
- **Lo que git no puede probar:** qué había en disco sin commitear. [INFERIDO] Es probable que no existiera ningún modelo: el `.gitignore` de `8256f47` solo excluía `*.pyc`, y `c8ecd3d` añade el script que crea el `.pkl` y el CSV.
- **¿Código o a mano?** Lo escribió alguien en el código; ninguna ejecución lo produjo [VERIFICADO]. Si fue una persona o un generador de código no se puede saber.

### 3. Ficha de la evaluación

| | Lo que hubo detrás del 72 % | Lo que esta auditoría pudo evaluar |
|---|---|---|
| Datos | Ninguno de peleas. El `.pkl` se entrenó con 1,000 vectores `N(0, I₁₆)` y una etiqueta sintética `y = 1[x₀ + x₃ > 0]` (`scripts/setup_dev_data.py:14-15`) | Las peleas entre dos peleadores que están en `data/fighters_complete.csv`, sacadas del `fight_history` scrapeado de UFCStats |
| n total | 1,000 sintéticos, irrecuperables (numpy sin semilla) | 25 peleas únicas → 23 evaluables (2 excluidas: el "Jean Silva" del CSV es un homónimo) |
| n de test | 0 (sin split) | 23, todas fuera de muestra porque el modelo nunca vio una pelea real; último 20 % por fecha: 5 |
| Fechas | no aplica | 2016-02-27 → 2026-09-26; último 20 %: 2025-01-18 → 2026-09-26 |
| Split | ninguno. El `ml_system.py` borrado, que nunca se conectó, hacía 80/20 al azar sobre ruido | cronológico 80/20, por fecha |
| Métrica | ninguna calculada | accuracy (IC 95 % de Wilson), log-loss, Brier, ROC-AUC |
| Semilla | `random_state=42` en XGBoost; numpy sin fijar | bootstrap `seed=20261012`; orientación A/B alfabética |

### 4. Resultados

| Evaluación | n | Accuracy [IC 95 %] | Log-loss | Brier | AUC |
|---|---|---|---|---|---|
| "Original" (el 72 %) | — | **No reproducible:** ningún commit tiene ejecución, datos ni test | — | — | — |
| `.pkl` sobre su propio generador sintético (**no es MMA**) | 100,000 | 96.10 % [95.98, 96.22] | 0.2646 | 0.0587 | 0.9964 |
| `ml_system.train_model` tal cual, etiquetas aleatorias (**no es MMA**) | 200 por corrida, 200 semillas | media 51.93 % (sd 3.01; máx 59.5 %; **0 de 200 corridas ≥ 72 %**) | media 0.6917 | media 0.2493 | media 0.5269 |
| **`.pkl` sobre peleas reales, CSV tal cual** | **23** | **56.52 % (13/23) [36.8, 74.4]** (11/23 con el orden invertido) | 0.8266 | 0.3019 | 0.442 |
| Ídem, récord recalculado a antes de cada pelea | 23 | 56.52 % (13/23) [36.8, 74.4] | 0.8288 | 0.3026 | 0.404 |
| Ídem, último 20 % por fecha | 5 | 60.0 % (3/5) [23.1, 88.2] | 0.8260 | 0.3018 | 0.000 (un solo positivo) |
| Referencia: moneda (p = 0.5) | — | — | 0.6931 | 0.2500 | 0.500 |

Cómo leer esta tabla:
- **No existe una "evaluación limpia" en sentido estricto.** Haría falta un dataset de miles de peleas con features calculadas solo con información previa a cada pelea. Eso exige red y reescribir el pipeline (Fase 3.3).
- **Las 23 peleas son la mejor aproximación offline**, con fuga en el récord, n mínimo y sesgo de selección.
- **El 56.5 % depende del orden de entrada.** Con los peleadores invertidos, el mismo modelo acierta 11/23 (47.8 %); con orden al azar, se esperan 12/23 (52.2 %).
- **El IC [36.8, 74.4] incluye tanto el 50 % como el 72 %.** Con n = 23 no se puede confirmar ni descartar ninguno de los dos. Esta prueba no refuta el 72 %: lo invalida que nunca se midió.

### 5. Líneas base en las mismas 23 peleas

| Línea base | Accuracy [IC 95 % Wilson] | Modelo − base [IC 95 % bootstrap pareado] | McNemar exacto (solo modelo / solo base) |
|---|---|---|---|
| Siempre el peleador A (alfabético; equivale a "siempre el peleador 1") | 8/23 = 34.8 % [18.8, 55.1] | +21.7 pp [−13.0, +56.5] | 11 / 6, p = 0.332 |
| Clase mayoritaria (B, calculada en las mismas peleas: optimista) | 15/23 = 65.2 % [44.9, 81.2] | −8.7 pp [−30.4, +13.0] | 2 / 4, p = 0.688 |
| **Mejor récord antes de la pelea** | **12/23 = 52.2 % [33.0, 70.8]** | **+4.3 pp [−21.7, +30.4]** | **5 / 4, p = 1.000** |
| Mejor récord actual (con fuga; solo como referencia) | 14/23 = 60.9 % [40.8, 77.8] | −4.3 pp [−30.4, +21.7] | 4 / 5, p = 1.000 |
| Favorito de las apuestas | **[NO ENCONTRADO]:** no hay cuotas en el repo | — | no aplicable |

Ninguna diferencia es distinguible de cero. "Siempre A" y la clase mayoritaria dependen de la orientación: que A gane 8/23 es azar (binomial p = 0.21).

En el último 20 % (n = 5) el modelo acierta 3/5. Las bases dan: mejor récord previo 1/5; clase mayoritaria tomada del 80 % inicial 4/5; siempre A 1/5. Con n = 5 nada es interpretable.

### 6. Fugas encontradas

| Fuga | Severidad | Evidencia | Efecto probable en el número |
|---|---|---|---|
| **El número no se midió** (no es una fuga: es ausencia de medición) | crítica | `8256f47:api/main.py:302-315` | el 72 % no informa nada |
| (a) Features con información del futuro: récord y stats de carrera de hoy, no previos a cada pelea | alta para cualquier backtest hecho con el CSV | `api/main.py:547-618` usa la fila actual del CSV. En 23/23 peleas evaluadas al menos un snapshot ya incluye la pelea | En la regla de récord: 14/23 con fuga contra 12/23 sin fuga (+8.7 pp). En este modelo: 0/23 predicciones cambian, porque casi no usa el récord. Las stats de golpeo y derribo no se pueden des-fugar; en 17/23 peleas ambos peleadores tienen los valores por defecto |
| (b) Misma pelea en train y test (A–B y B–A) | no aplica al `.pkl` (sintético). Alta en cualquier dataset armado desde historiales | 22/23 peleas aparecen en los dos historiales; la auditoría deduplica por (par, fecha) | sin deduplicar, un split al azar pone la misma pelea en train y en test |
| (c) Early stopping con el test (`eval_set=[(X_test, y_test)]`) | alta en `ml_system.py` (nunca conectado a la API) | `8256f47:api/ml_system.py:169-174` | medido: +1.96 pp [1.53, 2.39] de inflación con etiquetas aleatorias y n_test = 200 |
| (d) Escalado o imputación antes del split | no hay | los defaults de `safe_get` son constantes (`api/main.py:550-559`) | ninguno |
| (e) Peleas duplicadas | ver (b) | — | — |
| (f) Cuotas entre las features | no | `ml_system.py:52-59` cargaba cuotas inventadas (−150), pero no estaban en `feature_columns` (`:14-20`) | ninguno |
| Extra: features fuera del soporte de entrenamiento | alta | entrenado con `N(0,1)`, usado en cm, conteos y %. Fracción con \|x\|>3: altura 56.5 %, alcance 60.9 %, experiencia 82.6 % | el modelo se reduce a "gana el más alto": coincide 100 % en las 17 peleas con alturas distintas, y el más alto ganó 8/17 |
| Extra: dependencia del orden | media | \|p(A,B)+p(B,A)−1\| llega a 0.267; 4/23 peleas cambian de ganador al invertir A y B | 56.5 % contra 47.8 % según quién se escribe primero |
| Extra: sesgo de selección | media | las 23 peleas salen de los peleadores que se buscaron en la app | no representan a la UFC |

### 7. Lo que no se pudo verificar

- **Quién tecleó el literal** (persona o generador de código). Git solo guarda la identidad del autor.
- **Una evaluación limpia.** No hay dataset de peleas; construirlo exige scrapear UFCStats (red) y calcular features "a la fecha" (reescribir el pipeline). Se describe en la Fase 3.3.
- **La línea base del favorito y su McNemar.** No hay cuotas en ningún commit. Las de `tasks/baselines/predict.json` (−120/+100) son las inventadas del `get_betting_insights()` borrado.
- **El 66–68 % de los favoritos (AgentMMA).** Es la referencia que diste; no la contrasté (sin red).
- **Los resultados scrapeados contra una fuente externa.** Solo comprobé consistencia interna: en 22/23 peleas los dos historiales coinciden con resultados opuestos.
- **Si Claude Sonnet 4.5 respondió alguna vez.** No hay logs. El ID configurado (`claude-sonnet-4-5-20250514`) no figura en el SDK local 0.116.0, que lista `claude-sonnet-4-5-20250929`; el sufijo `-20250514` es el de Sonnet 4 y Opus 4. Que la API lo rechazara exige red.
- **El récord previo reconstruido** supone que UFCStats lista todas las peleas posteriores a cada fecha. Peleas fuera de UFCStats no se restarían.
- **Los 67 tests:** los conté con `--collect-only`; no los ejecuté, para no arriesgar llamadas de red.
- **Una llamada exitosa a OpenAI.** Solo hay un registro escrito: `tasks/todo.md:46` (2026-09-26: HTTP 200, `gpt-6-luna`, 321 + 421 tokens, 5.66 s).
  - El archivo crudo que cita (`/private/tmp/mma-luna-live/attempts.json`) ya no existe.
  - Ese mismo día, el homelab devolvía 401 por la clave revocada (`tasks/deploy/evidence/C4.txt`).
  - El cliente está cubierto por 18 tests con mocks.
- **Qué había en disco sin commitear en octubre de 2025.** Git solo prueba lo que se commiteó.

### 8. Bullet corregido para el CV

Ninguna cifra de accuracy aguanta. Va sin número.

**EN**
> MMA Fight Predictor — FastAPI service that scrapes UFCStats fighter profiles on demand (solving the site's proof-of-work anti-bot challenge, with rate limiting and data-freshness rules), computes 10 fighter-differential features (height, reach, age, win rate, experience, striking and takedown stats) for an XGBoost classifier — currently a placeholder trained on synthetic data, with no accuracy claimed — and generates LLM fight analysis through the OpenAI API with automatic fallback to a local Ollama model (Qwen2.5:7b), exponential-backoff retries and circuit breakers. Redis result cache (1-hour TTL), Docker Compose health checks, 67 unit tests.

**ES**
> MMA Fight Predictor — Servicio FastAPI que scrapea perfiles de UFCStats bajo demanda (resuelve el challenge anti-bot de proof-of-work del sitio, con rate limiting y reglas de frescura de datos) y calcula 10 features diferenciales entre peleadores (altura, alcance, edad, % de victorias, experiencia, golpeo y derribos) para un clasificador XGBoost. El clasificador es hoy un placeholder entrenado con datos sintéticos, sin accuracy declarada. Genera análisis de la pelea con LLM vía la API de OpenAI, con fallback automático a un modelo local de Ollama (Qwen2.5:7b), reintentos con backoff exponencial y circuit breakers. Caché de resultados en Redis (TTL 1 h), health checks en Docker Compose y 67 tests unitarios.

Cada afirmación tiene su evidencia en la tabla de la Fase 5. Se quitaron, por falsas o no verificables:
- 72 %
- 16 features
- style matchup
- Claude Sonnet 4.5
- Sherdog
- reintentos exponenciales en el scraping
- CI/CD
- "to handle concurrent requests"

### 9. Respuesta de 30 segundos a "¿72 % contra qué?"

> "Ese 72 % no se sostiene y lo quité. Auditando el repo vi que era un valor fijo en un endpoint de prueba, escrito antes de commitear ningún modelo. No hay test set en ningún commit, y el modelo se entrenó con datos sintéticos. En 23 peleas reales acierta de 11 a 13 según el orden en que se ingresan los peleadores, con un intervalo de 37 a 74 %: no prueba nada en ningún sentido. Lo que sí construí es el sistema: scraping, API, caché y fallback de LLM. Lo siguiente es evaluarlo bien: features previas a cada pelea, split temporal y comparación con el favorito de las apuestas."

Son unas 95 palabras, unos 35 segundos. Todas las cifras son [VERIFICADO].
- Si preguntan "¿y si el intervalo incluye el 72?", la respuesta es que el 72 % no se descarta por esta prueba: se retira porque nunca se midió.
- Si quieres mencionar que el favorito gana ~2/3 de las peleas, atribúyelo a su fuente; no lo verifiqué.

### 10. Las 3 preguntas más difíciles de un profesor de estadística

**P1. "¿72 % contra qué línea base, en qué test set y con qué intervalo?"**
- No hay test set en ningún commit: el número era un placeholder.
- En las 23 peleas reales reconstruidas: 13/23, IC 95 % de Wilson [36.8 %, 74.4 %]. Con el orden invertido, 11/23.
- Ese IC incluye el 72 %: la prueba no lo refuta ni lo confirma. El motivo para retirarlo es que nunca se midió.
- Contra "mejor récord previo": +4.3 pp con IC [−21.7, +30.4], McNemar p = 1.0. Contra una moneda: el IC incluye el 50 %.
- La base que importa (el favorito de las apuestas en las mismas peleas) no la tengo: no hay cuotas.
- Con n = 23 el IC mide unos ±19 pp. Para distinguir 72 % de 67 % harían falta unas **676 peleas de test** (una proporción, α = 0.05, potencia 0.8) [INFERIDO, `resultados/potencia.txt`]. Contra el favorito en las mismas peleas la prueba es pareada (McNemar), y su n depende de cuánto discrepen modelo y favorito.

**P2. "¿Cómo sabes que tus features no usan información del futuro?"**
- Sí la usan: el sistema toma el récord y las stats de carrera de hoy, que incluyen la pelea predicha.
- Lo medí en la regla de récord: 60.9 % con fuga contra 52.2 % sin fuga, en las mismas 23 peleas.
- El código de entrenamiento viejo, además, hacía early stopping sobre el test. Eso infló +1.96 pp [1.53, 2.39] la accuracy, incluso con etiquetas aleatorias.
- Lo correcto:
  - una fila por pelea, con features calculadas solo con peleas anteriores;
  - split cronológico;
  - deduplicar A–B / B–A;
  - early stopping sobre una partición de validación, nunca sobre el test.

**P3. "¿Qué aprendió realmente tu modelo? ¿Es simétrico? ¿Está calibrado?"**
- **Qué aprendió:** se entrenó con la regla sintética `y = 1[x₀ + x₃ > 0]`. El 98.8 % de la ganancia de sus árboles está en `height_diff` y `win_rate_diff`.
- **Fuera de soporte:** recibe cm y conteos cuando se entrenó con `N(0,1)`, así que en la práctica elige al más alto (100 % de acuerdo en las 17 peleas con alturas distintas; el más alto ganó 8/17).
- **No es simétrico:** al invertir el orden cambia el ganador en 4/23 peleas, y la accuracy va de 56.5 % a 47.8 %. Con alturas iguales elige al que se escribe segundo.
- **Calibración:** log-loss 0.827 y Brier 0.302, peores que la moneda (0.693 y 0.25). Con n = 23 no es significativo: el IC bootstrap de log-loss − ln 2 es [−0.130, +0.393].
- **El arreglo:** entrenar con cada pelea duplicada y las esquinas invertidas, o promediar `p(A,B)` y `1 − p(B,A)`, y evaluar con log-loss y Brier, no solo con accuracy.

---

## Fase 1 — Rastreo del 72 %

### 1.1 El árbol actual no contiene el número [VERIFICADO]

En `HEAD` (`c266997`), sin contar `venv/`, no aparece ninguno de estos términos: `72 %`, `0.72`, `classification_report`, `roc_auc`, `log_loss`, `brier`, `auc`, `train_test_split`, `eval_set`, `early_stopping`.

Los únicos `72` son:
- colores CSS (`#6B7280`);
- una constante hex de SHA-256 en `tests/fixtures/ufcstats_challenge.html`;
- un `base_sha` en `.collab/`;
- valores sueltos del CSV de peleadores.

`accuracy` solo aparece como nombre de stat de peleador (`striking_accuracy`, `takedown_accuracy`). El detalle está en `resultados/fase1_rastreo.txt`, secciones 1, 1b y 1c.

### 1.2 Ningún commit contiene notebooks, logs ni archivos de métricas [VERIFICADO]

`git log --all --name-only` lista todas las rutas que se commitearon alguna vez. Git no ve lo que quedó en disco sin commitear. No hay:
- ningún `.ipynb`;
- ningún log de entrenamiento;
- ningún JSON de métricas;
- ningún dataset de peleas (`training_data.csv`, `fight_history.csv`);
- ninguna base de predicciones;
- ninguna configuración de CI.

Datos y modelos que existieron:
- `data/fighters_complete.csv`;
- `models/mma_prediction_model.pkl`;
- `database_schema.sql`: esquema PostgreSQL con un INSERT de peleadores de prueba. Su tabla `predictions` no tiene filas ni columna de resultado real, así que de ahí no se puede sacar una accuracy;
- `dump.rdb`: 88 bytes, un dump de Redis vacío.

Ver la sección 7 de `resultados/fase1_rastreo.txt`.

### 1.3 Historial [VERIFICADO]

| Comando | Resultado |
|---|---|
| `git log -S "72%" --oneline --all` | vacío |
| `git log -G "72 ?%" --oneline --all` | vacío |
| `git log -S "0.72" --oneline --all` | `8256f47` (lo añade); `3daf85e` / `f04330d` (lo quitan) |
| `git log -S "72" --oneline --all` | 17 commits. Coinciden: el CSV de peleadores, colores CSS `#6B7280` (frontend, skill de UI), fixtures HTML, `base_sha` hex en `.collab/`, `Access-Control-Max-Age 1728000` en `scripts/deployment_setup.sh` y `api/main.py` (el `0.72`) |
| `git log -S "accuracy" --oneline --all` | 12 commits. Todo son nombres de stats de peleador (también en `database_schema.sql` y en un `.pyc`), salvo el `"accuracy": 0.72` de `api/main.py` y `accuracy_score` en `api/ml_system.py` |
| `git log -S "accuracy_score"` / `-S "log_loss"` | solo `api/ml_system.py` (lo añade `8256f47`, lo borra `3daf85e`) |
| `git log -S "roc_auc"` / `-S "classification_report"` | vacío |

Detalle por commit y por archivo en `resultados/fase1_rastreo.txt`, sección 2.

### 1.4 Origen exacto [VERIFICADO]

`8256f47:api/main.py:302-315`.
- Commit `8256f4774d69b97496fd038db6e603c30866fe99`.
- Autor `AljureS <saidsimon2@gmail.com>`.
- Fecha 2025-10-06 16:30:04 −0500, mensaje "Initial commit sin venv".

```python
@app.get("/analytics/model-performance", tags=["Analytics"])
async def get_model_performance():
    """Obtener métricas de rendimiento del modelo"""

    # En producción: calcular desde base de datos de predicciones vs resultados reales
    return {
        "accuracy": 0.72,
        "precision": 0.74,
        "recall": 0.69,
        "f1_score": 0.71,
        "total_predictions": 1547,
        "correct_predictions": 1114,
        "last_updated": "2025-09-03T10:00:00Z"
    }
```

- **Cuánto duró:** siguió igual hasta `cafb8e8:api/main.py:343` (2026-07-01; alcanzable desde `main` y `origin/main`; su gemelo en `backup/pre-secret-strip` es `648e665`).
- **Cuándo se borró:** en `3daf85e` (2026-09-26 13:16:54 −0500, en `main`; gemelo `f04330d`). Hay gemelos porque la historia se reescribió desde 2026-07-01 para sacar `api/.env`.
- **El endpoint de al lado:** `/analytics/betting-roi` también devolvía constantes (ROI 22.9 %, 234 apuestas).
- **La propia documentación ya lo decía.** `cafb8e8:CLAUDE.md:27` (2026-07-01): "`GET /analytics/model-performance` y `GET /analytics/betting-roi`: números hardcodeados". La línea 86 lo clasifica como "Placeholder | Métricas hardcodeadas". La misma sección dice que el `.pkl` es "dummy… sobre datos aleatorios".

### 1.5 ¿Generado por código o escrito a mano?

Es un **literal en el código fuente**; ninguna ejecución lo produjo [VERIFICADO].

| Hecho | Fecha | Evidencia |
|---|---|---|
| Primer commit del repo | 2025-10-06 12:08:50 | `20674c3` |
| Aparece el literal | 2025-10-06 16:30:04 | `8256f47:api/main.py:308` (no existe ningún archivo bajo `models/` en ese commit) |
| Su propio `last_updated` | 2025-09-03 | anterior al primer commit del repo |
| Primer y único `.pkl` commiteado | 2025-10-07 15:59:46 | `c8ecd3d`, blob `5f3fb8a4…`, idéntico al `.pkl` de hoy (sha256 `78e3fac8…`) |
| `.gitignore` de `8256f47` | 2025-10-06 | solo excluye `*.pyc`; `models/` y `data/` no estaban ignorados. [INFERIDO] Es consistente con que todavía no existieran: `c8ecd3d` añade el script que crea ambos |

- **Coherencia aritmética:** las cifras cuadran entre sí (1114/1547 = 0.72010; F1(0.74, 0.69) = 0.7141 ≈ 0.71). Ningún código del repo calcula ninguna de ellas.
- **Autoría:** quién lo tecleó no se puede determinar. [INFERIDO] El mismo commit trae otros placeholders con datos simulados (ROI de apuestas, `ml_system.py` con stats inventadas), lo que es compatible con código de andamiaje.

### 1.6 ¿Qué métrica dice ser?

- **No es accuracy de test** [VERIFICADO]. El endpoint la presenta como accuracy en vivo sobre 1,547 "predicciones" contra "resultados reales". El CV dice "on test data": segundo desajuste.
- **No viene de XGBoost, del LLM ni de una combinación.** Ese commit no contiene modelo ni datos [VERIFICADO], y probablemente no existían [INFERIDO, ver 1.5].
- **No es otra métrica presentada como accuracy** (AUC, F1, train o CV): esas cifras también eran literales.

---

## Fase 2 — Cómo se evaluó (reconstrucción)

**Ningún commit contiene una evaluación.** Lo que el repo sí contiene:

### 2.1 Datos [VERIFICADO]

**Modelo en producción** (`models/mma_prediction_model.pkl`, generado por `scripts/setup_dev_data.py`):
- `X_train = np.random.randn(1000, 16)` (`:14`) y `y_train = (X_train[:, 0] + X_train[:, 3] > 0)` (`:15`).
- La etiqueta es una función determinista de las posiciones 0 (`height_diff`) y 3 (`win_rate_diff`).
- No hay peleas, fechas ni empates. Numpy no tiene semilla (solo `random_state=42` de XGBoost), así que el set exacto es irrecuperable.

**`api/ml_system.py`** (existió de `8256f47` a `3daf85e`, sin cambios; la API nunca lo importó):
- `main()` (`:307-311`) entrena con 1,000 filas `np.random.randn` y `winner = np.random.choice([0, 1])`.
- Sus "stats de peleador" son constantes (`:39-50`).
- La etiqueta dice "1 si ganó fighter_a" (`:153`), pero nunca con datos reales.

**Ningún código maneja empates ni no contests.** En la API, `win_rate` usa `wins / (wins + losses)` e ignora los empates (`api/main.py:585`).

### 2.2 Balance de clases y orden de los peleadores

- **Sintético:** P(y = 1) = 0.5 por simetría [INFERIDO]. Una muestra fresca de 100,000 da 0.5019 [VERIFICADO].
- **Orden:** el entrenamiento no tiene esquinas ni orden de peleadores. En inferencia la API usa `probabilities[1]` como P(gana A) (`api/main.py:208,221,224`).
  - No se aleatorizó el orden ni se duplicaron las peleas invertidas.
  - El modelo no es antisimétrico: en 4/23 peleas reales el ganador cambia al invertir A y B [VERIFICADO].
- **UFCStats:** en el historial de un perfil, el dueño de la página va primero, pase lo que pase. Por eso la auditoría orienta las peleas alfabéticamente.

### 2.3 Split [VERIFICADO]

- `setup_dev_data.py`: **sin split** (`model.fit(X_train, y_train)` con todo, `:23`).
- `ml_system.py`: `train_test_split(X, y, test_size=0.2, random_state=42)` (`:155`).
  - Al azar, sin estratificar, sin orden temporal, sin validación cruzada.
  - n_test = 200.

### 2.4 Fugas, una por una

Están resumidas en el punto 6. En detalle:

**a. Información del futuro.**
- [VERIFICADO] La API arma las features con la fila actual del CSV (`api/main.py:547-618`). El scraper guarda el récord y las stats de carrera del perfil al momento del scrape (`scripts/data_collection.py`).
- Cualquier backtest con ese CSV incluye la pelea predicha y las posteriores.
- En las 23 peleas evaluadas, al menos un peleador tiene un snapshot que ya incluye la pelea (23/23).
- Ejemplo: Grant–Vera 2016 y su revancha de 2021 reciben exactamente las mismas features y la misma predicción (p = 0.367).

**b. Misma pelea en train y test.** No aplica al `.pkl`. Sí aplica a cualquier dataset construido desde los historiales: 22/23 peleas aparecen dos veces, una por cada peleador [VERIFICADO].

**c. Early stopping con el test.**
- [VERIFICADO] `ml_system.py:169-174`: `fit(X_train, y_train, eval_set=[(X_test, y_test)], early_stopping_rounds=50)`.
- xgboost 1.7.6 lo acepta con un aviso de deprecación.
- `predict` usa la mejor iteración elegida sobre el test.
- Medido en la Fase 3.2: +1.96 pp de inflación.

**d. Escalado, imputación o selección antes del split.** No hay escalado ni selección. La imputación son constantes fijas (`safe_get`, `api/main.py:550-559`) [VERIFICADO].

**e. Duplicados.** Ver (b).

**f. Cuotas.** `ml_system.py:52-59` devuelve cuotas inventadas (`current_odds: -150`) y las mezcla en los datos del peleador, pero no están en `feature_columns` (`:14-20`) [VERIFICADO]. El `.pkl` no tiene cuotas.

---

## Fase 3 — Reproducción

### 3.1 Modelo original + test set original

- **El `.pkl` carga** con xgboost 1.7.6 [VERIFICADO]:
  - `XGBClassifier`, 100 árboles, 16 features, `learning_rate=0.01`, `max_depth=6`.
  - El **98.81 %** de la ganancia total está en `f0` (height_diff) y `f3` (win_rate_diff), las dos variables de la etiqueta sintética.
- **El test set original no existe** [NO ENCONTRADO]. El 72 % no tiene ejecución detrás.

### 3.2 Reentrenar "como está definido" (`resultados/fase3_sintetico.txt`)

**Hay dos definiciones y ninguna usa peleas.**

**`setup_dev_data.py`.**
- Se generaron 100,000 muestras nuevas con el mismo generador (seed propia 20261012) y se evaluó el `.pkl`.
- Resultado: accuracy 96.10 % [95.98, 96.22], log-loss 0.2646, Brier 0.0587, AUC 0.9964.
- **Esto mide la tarea `y = 1[x₀ + x₃ > 0]`, no peleas.**
- No hay un "mismo split" que repetir.

**`ml_system.train_model`.**
- Copia literal en `reconstruido/ml_system_8256f47.py` (blob idéntico en `cafb8e8`).
- Se corrió sobre los datos de su propio `main()` con semillas 0–199 (el original no fija semilla). No se ejecutó `main()`.
- Test accuracy (n = 200): media **51.93 %**, sd 3.01, mín 42.0 %, mediana 52.0 %, **máx 59.5 %**. **Ninguna de las 200 corridas llega a 72 %.**
- Sobre ese mismo test (split reproducido y comprobado contra la accuracy que devuelve `train_model`): log-loss media 0.6917 (sd 0.0024), Brier media 0.2493 (sd 0.0012), AUC media 0.5269 (sd 0.0359). Es una moneda, con un leve sesgo optimista.
- Holdout independiente (n = 10,000 por corrida): media 49.97 %.
- La diferencia es el sesgo por early stopping sobre el test: **+1.96 pp** [1.53, 2.39].
- P(acc ≥ 0.72 | n = 200, p = 0.5) = 2.0 × 10⁻¹⁰.

### 3.3 Evaluación limpia

**No es posible con lo que hay en el repo.** Requiere:
1. Un dataset de peleas (miles) con fecha, resultado, empates y no contests: scrapear las páginas de eventos de UFCStats, lo que exige red.
2. Features "a la fecha":
   - récord, edad y stats de golpeo y derribo calculados solo con las peleas anteriores a cada una;
   - stats por pelea (no agregados de carrera) para reconstruir precisión y defensa acumuladas.

   Eso es reescribir el pipeline de features.
3. Split cronológico (último 20 %), deduplicación A–B/B–A y orientación aleatoria o duplicada.

**Lo que sí se pudo hacer** (`resultados/fase3_4_peleas_reales.txt`, tabla por pelea en `resultados/peleas_reales.csv`) es evaluar el `.pkl` tal cual, con la función de features de producción, sobre las únicas peleas reales disponibles offline:

- **Fuente:** 527 entradas de `fight_history` (492 en el formato viejo, mal parseado antes del fix de 2026-09-26; 35 en el nuevo; 0 sin parsear). Las fechas se parsearon con `MMADataCollector._parse_fight_date`.
- **Filtro:** las peleas en que el oponente también está en el CSV: 47 entradas, que deduplicadas por (par, fecha) son **25 peleas únicas**.
- **Excluidas: 2.**
  - Jourdain vs "Jean Silva" (2024-06-29) y Dober vs "Jean Silva" (2024-07-13).
  - El snapshot de Jean Silva (2026-01-24) es posterior a ambas peleas y no las incluye.
  - Es un homónimo [VERIFICADO]: el "Jean Silva" del CSV (19-12-3, 160 lb) tiene una sola pelea listada, una derrota ante Takanori Gomi el 2005-07-17.
  - [INFERIDO] El scraper guardó a otra persona con el mismo nombre, así que la app muestra ese récord cuando se busca al Jean Silva actual.
- **Quedan 23**, sin empates ni no contests. En 22 los dos lados coinciden con resultados opuestos; 1 tiene un solo lado (Topuria–Gaethje 2026-06-14), coherente porque el snapshot de Gaethje es anterior.
- **Features:** `engineer_fight_features` extraída por AST de `api/main.py:547-618` (sin importar `main`, sin `.env`), con `title_fight=False` (default de la API; ponerlo en `True` no cambia ninguna predicción).
- **Variante (b):** wins y losses recalculados a antes de cada pelea. Golpeo y derribos no se pueden recalcular.

**Estimación del impacto de la fuga (a)** [VERIFICADO en estas 23 peleas]:
- En este modelo es nula: 0 predicciones cambian, porque el modelo casi solo mira la altura.
- En una regla basada en récord, la fuga suma +2 aciertos (+8.7 pp).
- [INFERIDO] Un modelo real entrenado con stats de carrera "de hoy" se beneficiaría de esta fuga mucho más que el `.pkl` actual. Las stats de carrera de un peleador incorporan el resultado de la pelea que se predice.

Los resultados están en los puntos 4–5 del resumen.

---

## Fase 4 — Líneas base

En las mismas 23 peleas (y en las 5 últimas), ver el punto 5. Notas:

**"Siempre A"** es la base de "peleador 1 / esquina roja". Con orientación alfabética, que es independiente del resultado, su valor esperado es 50 %. El 8/23 observado es azar (p = 0.21).

**"Mejor récord antes de la pelea"**:
- mayor % de victorias previo;
- si empatan, mayor (W − L);
- si siguen empatados, A (1 empate).

Los récords previos se reconstruyen restando al récord del snapshot los resultados del historial con fecha ≥ la pelea. Coinciden con los de las peleas conocidas del set (p. ej., Jones 27-1 contra Miocic 20-4), pero esa comprobación es [INFERIDO].

**El favorito de las apuestas [NO ENCONTRADO]** no se puede calcular. Haría falta:
1. Cuotas de cierre por pelea, de una fuente histórica (p. ej., BestFightOdds o un dataset público de cuotas UFC).
2. Emparejarlas con cada pelea por evento, fecha y nombres.
3. Pasar las cuotas americanas a probabilidad implícita, quitar el margen de la casa y definir el favorito.
4. Evaluar en las mismas peleas de test, con McNemar exacto contra el modelo.

Por potencia, distinguir 72 % de 67 % exige unas 676 peleas de test [INFERIDO, `resultados/potencia.txt`].

**Diagnóstico extra, que no es una base pedida.** "Gana el más alto" acierta 8/17 en las peleas con alturas distintas. El modelo coincide con esa regla en 17/17. En las 6 de igual altura el modelo acertó 5, pero en 4 de ellas elige al segundo peleador en ambos órdenes: es orientación, no habilidad.

---

## Fase 5 — El resto del bullet

Estado del repo: `HEAD` = `c266997`. Las líneas citadas sin hash son del árbol actual.

| # | Afirmación del CV | Veredicto | Etiqueta | Evidencia |
|---|---|---|---|---|
| 1 | "FastAPI + XGBoost" | **Sí, con matiz:** existen, pero el XGBoost se entrenó con datos sintéticos, no con peleas | [VERIFICADO] | `api/main.py:48`; `scripts/setup_dev_data.py:14-23`; el `.pkl` es el mismo blob desde `c8ecd3d` |
| 2 | "16 engineered features" | **No:** se calculan 10; las posiciones 11–16 son ceros de relleno | [VERIFICADO] | `api/main.py:547-618`; relleno en `:613-614` |
| 3 | "height/reach differential" | **Sí** | [VERIFICADO] | `api/main.py:564-570` |
| 4 | "win rate" | **Sí.** Es el récord de carrera actual, no el previo a cada pelea | [VERIFICADO] | `api/main.py:585-588` |
| 5 | "striking accuracy", "takedown defense" | **Sí en el código.** En los datos, 34 de 43 peleadores tienen los valores por defecto (50/55/40/70) | [VERIFICADO] | `api/main.py:592-607`; `data/fighters_complete.csv` |
| 6 | "style matchup scoring" | **No en el sistema.** Solo existió en `ml_system.py`, con datos inventados; la API nunca lo importó y se borró | [VERIFICADO] | `8256f47:api/ml_system.py:105,133-148` (devuelve −0.1/0/+0.1 sobre stats hardcodeadas en `:39-50`); se borró en `3daf85e` |
| 7 | "LLM analysis layer using Claude Sonnet 4.5" | **No hoy; dudoso antes.** Hoy es OpenAI (`gpt-6-luna`), con un registro escrito de una llamada real exitosa (`tasks/todo.md:46`, 2026-09-26; el archivo crudo ya no existe). Claude estuvo configurado como `claude-sonnet-4-5-20250514` desde 2025-10-06 (`d758184`) hasta la migración a OpenAI documentada el 2026-06-09 (`cafb8e8:IMPLEMENTATION_SUMMARY.md:3`). No hay evidencia de ninguna llamada exitosa a Claude | [VERIFICADO] la configuración y el ID; [INFERIDO] que la API lo rechazaría; [NO ENCONTRADO] evidencia de éxito | Hoy: `api/llm_client.py:90,405`. Antes: `d758184..954aacd:api/llm_client.py:90` y `CLAUDE_MODEL` en el `api/.env` de esos commits. En `c74d7ae` ("Finally, first protoyype is working") la `ANTHROPIC_API_KEY` estaba vacía, y `FIX_LLM_FALLBACK.md` documenta "Claude disabled, using Ollama only". El SDK `anthropic` 0.116.0 de esta Mac lista `claude-sonnet-4-5` y `claude-sonnet-4-5-20250929` para Sonnet 4.5. El sufijo `-20250514` solo aparece en `claude-sonnet-4-20250514` y `claude-opus-4-20250514` (Sonnet 4 y Opus 4). `claude-sonnet-4-5-20250514` no aparece |
| 8 | "automatic fallback to local Ollama (Qwen2.5:7b)" | **Sí** | [VERIFICADO] | `api/llm_client.py:91,406` |
| 9 | "Redis caching (1-hour TTL)" | **Sí** | [VERIFICADO] | `api/main.py:232` (`setex(cache_key, 3600, …)`) |
| 10 | "…to handle concurrent requests" | **No:** es caché de resultados (evita recalcular la misma pelea). La concurrencia la resuelve el threadpool | [VERIFICADO] | `api/main.py:164-166` (`asyncio.gather` + `run_in_threadpool`) |
| 11 | "web scraping pipeline (UFCStats…)" | **Sí** | [VERIFICADO] | `scripts/data_collection.py` (`search_and_scrape_fighter`, solver del challenge) |
| 12 | "…Sherdog" | **No:** la función solo se llamaba desde un `main()` fuera del flujo. Ningún commit tiene una salida de rankings, y la columna `ranking` del CSV está vacía | [VERIFICADO] | `cafb8e8:scripts/data_collection.py:217` (definición), `:478` (único llamador, en `main()`); se borró en `3daf85e`; hoy no aparece en `api/` ni en `scripts/` |
| 13 | "with exponential retry logic" (del scraping) | **No en el scraper:** tiene throttle de 1 s y un reintento tras el challenge. El backoff exponencial está en el cliente LLM | [VERIFICADO] | Scraper: `scripts/data_collection.py:28-36,60-66`. LLM: `api/llm_client.py:286-289,350-352` (`wait_time = 2 ** attempt`) |
| 14 | "achieved 72% prediction accuracy on test data" | **No:** literal hardcodeado | [VERIFICADO] | `8256f47:api/main.py:308` |
| 15 | "automated CI/CD" | **No:** ningún commit tuvo configuración de CI | [VERIFICADO] | `resultados/fase1_rastreo.txt` §7 |
| 16 | "health checks" | **Sí** (endpoints y healthchecks de Docker Compose; no de CI) | [VERIFICADO] | `api/main.py:142` (`GET /`), `:307` (`GET /health/llm`); `compose.yaml:9-11,31-34` |
| 17 | "circuit breakers for service resilience" | **Sí**, solo para los proveedores LLM | [VERIFICADO] | `api/llm_client.py:45`, `:125-126` |
| — | Tests (para el bullet corregido) | 67 recolectados | [VERIFICADO] | `pytest --collect-only -q -p no:cacheprovider tests/` → "67 tests collected" (`resultados/fase1_rastreo.txt` §8) |

---

## Hallazgo fuera de alcance (seguridad)

- `api/.env` con una `ANTHROPIC_API_KEY` no vacía (prefijo `sk-ant-`, 108 caracteres) está en los commits `45e200a` (2025-10-14) y `065e10f` (2025-10-21) [VERIFICADO]. El valor no se imprimió ni se copió a la carpeta de la auditoría.
- Ambos commits son alcanzables desde `origin/main`, el repo público [VERIFICADO].
- La reescritura de 2026-09-26 (`backup/pre-secret-strip`) solo sacó `api/.env` de los commits de 2026 en adelante [VERIFICADO: el `git diff --stat` entre gemelos solo muestra `api/.env`].
- **Recomendación:** revocar o rotar esa clave de Anthropic si no se hizo ya.
- **Resuelto 2026-10-13:** el owner eliminó la clave en la consola de Anthropic. Sigue en el historial público, pero ya no sirve.

## Notas de proceso

- **Durante la auditoría no se tocó nada fuera de su carpeta** [VERIFICADO]. Al terminar, el 2026-10-12, `git status --short` solo mostraba `?? _audit/` (su ubicación original), y `find -newermt 2026-10-12` fuera de esa carpeta, `.git/` y `venv/` no devolvía archivos.
- **No se actualizó `CLAUDE.md`.** Su regla de "sincronizar siempre" cede ante la regla de solo lectura de esta auditoría.
- **`docs/` no está en `.gitignore`** y aparece como no rastreada. El repo es público: commitearla publica esta auditoría.
- **Ningún script usa la red ni levanta servicios.** Python corre con `-I -B` (sin `.pyc` en el repo). La función de features se extrae por AST para no importar `main.py` (que cargaría `api/.env`).

## Archivos de la auditoría

| Archivo | Qué es |
|---|---|
| `run_all.sh` | Re-ejecuta todo (~20 s) |
| `fase1_rastreo.sh` → `resultados/fase1_rastreo.txt` | Greps del árbol, pickaxe del historial, origen, cronología, rutas históricas, conteo de tests |
| `fase3_sintetico.py` → `resultados/fase3_sintetico.{txt,json}` | Inspección del `.pkl`, `.pkl` sobre su generador, `ml_system.train_model` sobre ruido (200 semillas) |
| `fase3_4_peleas_reales.py` → `resultados/fase3_4_peleas_reales.{txt,json}`, `resultados/peleas_reales.csv` | Las 23 peleas reales: modelo, líneas base, IC, bootstrap, McNemar, diagnósticos |
| `potencia.py` → `resultados/potencia.txt` | Tamaño de muestra y anchura de IC [INFERIDO] |
| `metricas.py` | Wilson, log-loss, Brier, AUC, bootstrap pareado, McNemar exacto |
| `reconstruido/ml_system_8256f47.py` | Copia literal de `git show 8256f47:api/ml_system.py` |
