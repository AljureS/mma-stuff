> **Copia para Codex (HalJordan) de `CLAUDE.md`, la fuente única de verdad del proyecto.** NO editar este archivo a mano: tras cualquier cambio en `CLAUDE.md`, regenerarlo con `{ head -1 AGENTS.md; echo; cat CLAUDE.md; } > AGENTS.md` (regenerado 2026-11-09 tras actualizar Python y librerías).

# MMA Fight Predictor - Guía del Proyecto

> **⚠️ IMPORTANTE - DOCUMENTACIÓN SINCRONIZADA**
>
> Este archivo `CLAUDE.md` es la fuente única de verdad del proyecto.
> **CUALQUIER CAMBIO a cualquier archivo del proyecto (código, configuración, estructura, dependencias, endpoints, datos) DEBE reflejarse inmediatamente en este archivo.**
>
> Esta documentación describe el estado REAL del código, distinguiendo explícitamente entre lo **implementado** y lo que es **placeholder/simulado**. Al actualizar, mantén esa distinción.

## ¿Qué es este proyecto?

Sistema de predicción de peleas de MMA: una API FastAPI que compara las estadísticas de dos peleadores, predice el ganador con un modelo XGBoost y genera un análisis cualitativo con LLM (OpenAI con fallback a Ollama). Incluye un frontend web estático y un scraper de UFCStats que alimenta la base de datos de peleadores.

## Estado Actual (leer antes de tocar código)

Proyecto en **fase de desarrollo/prototipo**, tras el **refactor de limpieza 2026-07-01** (ver `tasks/todo.md`): se eliminaron ~1,600 LOC de código muerto/placeholder (ml_system.py, deployment_setup.sh, database_schema.sql, endpoints falsos, 8 dependencias sin uso) y se corrigieron los bugs de cache key y del buscador.

**Implementado y funcional:**
- API FastAPI (`api/main.py`, 712 LOC) con cache Redis (key normalizada y versionada por `last_updated`, best-effort) y validación Pydantic — 5 endpoints reales + frontend estático en `/ui`. **Fix de concurrencia 2026-09-26:** el scraping (`requests` síncrono) corre en el threadpool de Starlette y para ambos peleadores en paralelo; antes se ejecutaba dentro de los handlers `async def` y congelaba TODO el servidor (la búsqueda del otro corner incluida) mientras duraba.
- Cliente LLM con fallback OpenAI → Ollama, reintentos, circuit breakers (`api/llm_client.py`) + 18 tests unitarios. Desde 2026-09-26 el default es `gpt-6-luna`, con `reasoning_effort="none"` explícito.
- Scraping automático de UFCStats cuando un peleador no existe en el CSV, sus datos superan `FIGHTER_MAX_AGE_HOURS` (24 h), ya pasó su próxima pelea registrada (`next_fight_date` < hoy) o se pide `refresh=true` (`get_fighter_data` en `main.py` → `MMADataCollector.search_and_scrape_fighter`; reglas de frescura 2026-09-26 noche, antes 7 días fijos y sin forma de refrescar: el récord de Raul Rosas Jr. quedaba congelado aunque UFCStats lo actualizara). **Arreglado 2026-09-26:** el collector resuelve el challenge JS anti-bot de UFCStats (proof-of-work sha256 + `POST /__c`, cookie `_fmc`), busca por apellido ignorando sufijos (Jr./Sr./III), prefiere el match exacto y parsea stats REALES del perfil (Str. Acc./Def., TD Acc./Def., edad desde DOB). Antes devolvía 0 filas y el parser de perfil nunca funcionó (todos los peleadores tenían stats default).
- Frontend HTML/JS/Tailwind que consume la API (rediseño Fight Night 2026-07; autocompletado por corner + fallback "Buscar en UFCStats" + errores inline 2026-09-26; sello "Datos de UFCStats: hace X" + botón "Actualizar" por corner 2026-09-26 noche)

**Modelo real (2026-11-05, ver "Componente 5"):** existe por primera vez un dataset de peleas reales (`data/fights.csv`, 8,974 peleas de UFCStats 1994–2026) y un modelo XGBoost entrenado con features calculadas SOLO con información anterior a cada pelea (`models/real/`), evaluado en un split temporal con intervalo de confianza y baselines. `scripts/predict_fight.py` predice una pelea futura con él. **La API todavía NO lo usa** (ver placeholder abajo); integrarlo en `/predict` es el siguiente paso.

**Placeholder / simulado (lo que queda):**
- **El modelo que sirve la API sigue siendo dummy**: `models/mma_prediction_model.pkl` fue generado por `scripts/setup_dev_data.py` entrenando XGBoost (`n_estimators=100`) sobre **datos aleatorios**. Las probabilidades que devuelve `/predict` no tienen valor predictivo real (auditoría completa en `docs/auditoria-72/AUDITORIA_72.md`: el "72 %" que citaba el CV era un literal hardcodeado, nunca una medición).
- `main.py` calcula solo 10 features reales y rellena con ceros hasta 16 (ver sección Features). **El padding NO es borrable**: el pkl espera exactamente 16 inputs.

**Issues conocidos:**
- Los 37 peleadores sembrados antes del 2026-09-26 tienen stats default (50/55/40/70, edad 30) en el CSV: se reemplazan por stats reales la primera vez que se piden (están stale → re-scrape automático).
- Uvicorn (`0.0.0.0:8000`) sigue hardcodeado en `python main.py` (no lee `API_HOST`/`API_PORT`). Redis ya lee `REDIS_URL` (2026-09-26).
- `docs/auditoria-72/run_all.sh` declara el stack viejo (Python 3.11, xgboost 1.7.6) y registra el sha256 del pkl original: desde la actualización del 2026-11-09 correrlo con `venv/` ya no reproduce ese entorno y reescribe sus resultados.

**Eliminado en el refactor 2026-07-01** (recuperable vía git si algún día se implementa de verdad): `api/ml_system.py`, `database_schema.sql`, `scripts/deployment_setup.sh`, `POST /retrain` (no-op), `GET /events/upcoming` (hardcodeado), `GET /analytics/*` ×2 (hardcodeados), `get_betting_insights()` (odds falsas), `get_recent_form()`/`get_current_ranking()` (valores inventados), deps psycopg2/structlog/python-jose/passlib/selenium/webdriver-manager/lxml/python-multipart, y el JS inline duplicado del frontend.

## Estructura Real del Proyecto

```
mma-stuff/
├── CLAUDE.md                      # Este archivo (fuente de verdad)
├── .claude/
│   ├── agents/                    # Subagentes del refactor: slop-auditor, backend-refactorer,
│   │                              #   mma-ui-builder, stack-verifier (ver "Tooling de Refactor")
│   └── skills/                    # Skills: mma-run-stack, slop-audit, mma-ui-theme,
│                                  #   refactor-verify, sync-claude-md, deploy-homelab
│                                  #   (esta última es symlink a .agents/skills/deploy-homelab,
│                                  #   local y fuera de git vía .git/info/exclude)
├── tasks/
│   ├── todo.md                    # Plan maestro del refactor 2026-07 (checkable) + inventario de slop
│   ├── lessons.md                 # Correcciones del usuario y reglas aprendidas
│   └── baselines/                 # Respuestas de referencia pre-refactor (gitignored)
├── README.md                      # Entry point conciso (reescrito 2026-07-01)
├── Dockerfile                     # Imagen de la API (python:3.15-slim + libgomp1), deploy homelab 2026-09
├── pytest.ini                     # Fija el loop scope de pytest-asyncio (2026-11-09)
├── compose.yaml                   # api (127.0.0.1:8000) + redis interno; data rw / models ro montados
├── .dockerignore                  # Excluye .env, data/, models/, venv/, tasks/, .claude/, .agents/, .codex/, .collab/, tests/, *.md, caches
├── .collab/                       # Briefs y registros de delegación Muad'Dib → HalJordan (Codex)
├── README_LLM.md                  # Doc del sistema LLM
├── test_scraping.py               # Script manual de prueba del scraper
├── docs/
│   ├── auditoria-72/              # Auditoría del "72 %" del CV (2026-10-12): reporte, scripts y resultados reproducibles
│   └── evaluacion-real/           # REPORTE.md generado por train_fight_model.py + check_dataset.py (calidad del dataset)
├── api/
│   ├── main.py                    # Servidor FastAPI (toda la API + feature engineering, 712 LOC)
│   ├── llm_client.py              # Cliente LLM con fallback OpenAI → Ollama
│   ├── requirements.txt           # 21 dependencias Python pinneadas (actualizado 2026-11-09)
│   └── .env                       # Variables de entorno (gitignored, NO commitear)
├── scripts/
│   ├── data_collection.py         # MMADataCollector (scraping UFCStats + solver del challenge JS, 355 LOC)
│   ├── setup_dev_data.py          # Genera modelo dummy + CSV con 20 peleadores seed
│   ├── build_fight_dataset.py     # Dataset de peleas: cache HTML de UFCStats → data/fights.csv + fighters_static.csv (2026-11-05)
│   ├── fight_features.py          # Features point-in-time por pelea (estado ANTES de cada combate) + current_snapshots
│   ├── train_fight_model.py       # Entrena/evalúa el modelo real: split temporal, baselines, métricas, REPORTE.md
│   └── predict_fight.py           # CLI: predice una pelea futura con models/real y el estado actual de ambos
├── data/
│   ├── fighters_complete.csv      # Base de datos de peleadores de la API (~43 filas al 2026-09-26, crece con scraping)
│   ├── fights.csv                 # 8,974 peleas UFC 1994-03-11 → 2026-10-31 (una fila por pelea terminada; ganador listado primero)
│   ├── fighters_static.csv        # 4,628 peleadores: altura, alcance, stance, récord actual, DOB
│   └── ufcstats_raw/              # Cache HTML del scraper del dataset (gitignored, se regenera con red)
├── models/
│   ├── mma_prediction_model.pkl   # Modelo XGBoost que usa la API (dummy)
│   └── real/                      # Modelo real: fight_model.pkl, feature_columns.json, metrics.json, test_predictions.csv
├── frontend/
│   ├── index.html                 # UI Fight Night (Tailwind CDN, Chart.js CDN, Font Awesome CDN)
│   ├── index.js                   # Lógica del cliente, 700 LOC (autocompletado por corner, lookup UFCStats, sello de frescura + refresh, predict)
│   └── styles.css                 # Estilos custom del tema
└── tests/
    ├── __init__.py
    ├── test_llm_client.py         # 18 tests del cliente LLM (pytest + pytest-asyncio)
    ├── test_data_collection.py    # 24 tests del scraper, offline con fixtures (2026-09-26)
    ├── test_main_search.py        # 6 tests de _search_in_database (main.py) sin servidor ni Redis
    ├── test_main_csv.py           # 5 tests de _update_or_add_to_csv/_reload sobre un CSV temporal (CSV_PATH)
    ├── test_main_freshness.py     # 15 tests de _is_data_fresh / get_fighter_data(force_refresh) / _normalize_cache_key (sin servidor ni Redis)
    ├── test_build_fight_dataset.py # 18 tests del scraper del dataset (parsers, cache atómica, reanudación), offline
    ├── test_train_fight_model.py  # 5 tests del modelo real (point-in-time, orientación, split, artefactos, current_snapshots)
    └── fixtures/                  # HTML real de UFCStats: challenge, lista "R" recortada, perfil Rosas Jr., evento Allen vs Duncan; CSV mini
```

Borrados en el refactor 2026-07-01: `ARCHITECTURE.md`, `IMPLEMENTATION_SUMMARY.md`, `database_schema.sql`, `api/ml_system.py`, `scripts/deployment_setup.sh`, `dump.rdb`. No existen `data/fight_history.csv` ni `data/training_data.csv` (mencionados en versiones antiguas de esta doc).

## Componente 1: API Backend (`api/main.py`)

### Endpoints

| Endpoint | Estado | Descripción |
|---|---|---|
| `GET /` | Real | Health check: estado, modelo cargado, conteo de peleadores |
| `POST /predict` | Real (modelo dummy) | Predicción de pelea con cache (versionada por `last_updated` de ambos), features y análisis LLM; `force_refresh: true` re-scrapea a ambos antes de predecir |
| `GET /fighter/{name}` | Real | Stats del CSV (NaN→None); `ranking` sale de la columna `ranking` del CSV (null si falta); ya no existe `recent_form`. Dispara auto-scraping si el peleador falta o está stale según las reglas de frescura (en threadpool); query `?refresh=true` fuerza el re-scrape aunque los datos sean recientes (botón "Actualizar" del frontend). Respuesta con `last_updated`, `next_fight_date` y `data_age_seconds` (edad calculada en el servidor, para no depender de su zona horaria). Desde 2026-09-26 `name` devuelve el nombre canónico del CSV, no el texto tecleado; el frontend lo llama cada vez que resuelve un peleador (el récord bajo el input pasa por las reglas de frescura) y como fallback "Buscar en UFCStats" |
| `GET /search/fighters/{query}` | Real | Búsqueda fuzzy (`str.contains`, case-insensitive, `regex=False`) sobre el CSV en memoria (NO scrapea), `limit` default 10. Fix 2026-07-01: sanitiza NaN (antes devolvía 500). Fix 2026-09-26: query literal + `strip()` (antes `(` → 500 por regex inválido); query vacío → `results: []` |
| `GET /health/llm` | Real | Estado de proveedores LLM y circuit breakers |
| `GET /ui/` | Real (estático) | Sirve `frontend/` con `StaticFiles` (mismo origen que la API; se monta solo si existe el directorio). Añadido 2026-09-26 para el deploy detrás de `tailscale serve` |

Eliminados 2026-07-01 (devuelven 404): `POST /retrain`, `GET /events/upcoming`, `GET /analytics/model-performance`, `GET /analytics/betting-roi`.

### Flujo de `/predict`

1. `get_fighter_data(nombre, request.force_refresh)` para AMBOS peleadores en paralelo: `await asyncio.gather(run_in_threadpool(...), run_in_threadpool(...))` (ver "Datos de peleadores" abajo: aplica las reglas de frescura y puede scrapear). Si alguno no se encuentra ni se puede scrapear → 404 con nombres faltantes.
2. Verificar cache Redis con **key normalizada y versionada** `prediction:{min}:{max}:{stamp_min}:{stamp_max}:title={0|1}:llm={0|1}` (nombres `strip().lower()` ordenados junto con el `last_updated` de cada uno, más `title_fight` —es una feature del modelo— e `include_llm_analysis` —decide si `llm_analysis` viene o es null—; TTL 3600s. Review HalJordan R1: antes dos requests con distinto `title_fight` compartían key y el segundo recibía la predicción del primero). Desde 2026-09-26 (noche) la key incluye los `last_updated`: un re-scrape (por regla o por `force_refresh`) invalida sola la predicción vieja, y el cache solo ahorra modelo + LLM (antes iba ANTES de leer los datos y servía predicciones calculadas con datos ya reemplazados). Hit → si el orden de peleadores del request difiere del cacheado, `_swap_cached_prediction()` intercambia nombres/probabilidades y **niega los `key_factors`** (son diferencias a−b) antes de responder. La llamada a Redis va en el threadpool; si falla (`redis.RedisError`) → warning y se sigue sin cache (antes: 500).
3. `engineer_fight_features()` genera el vector de 16 posiciones.
4. `prediction_model.predict_proba([features])` — **convención: `probabilities[1]` = probabilidad de que gane fighter_a**.
5. Si `include_llm_analysis=true` (default): análisis LLM en español (max_tokens=800, temperature=0.7, prompt limita a ~700 palabras).
6. Respuesta `FightPredictionResponse` (sin `betting_insights` desde 2026-07-01) + cache en Redis por 1 hora (best-effort: si `setex` falla, solo warning).

Helpers de sanitización: `_nan_to_none()` y `_sanitize_csv_record()` (main.py) — aplicar a TODA respuesta construida desde filas del CSV (tiene NaN).

### Datos de peleadores con auto-scraping (`get_fighter_data`)

- Corre SIEMPRE en un thread del pool (`run_in_threadpool`), nunca directamente en el event loop: usa `requests` síncrono y puede tardar 2–25 s.
- Busca en el CSV en memoria (query `strip()`eado): primero match exacto por `name`, luego exacto case-insensitive, luego fuzzy (`str.contains(..., regex=False)`) SOLO si el substring identifica a un único peleador — "Silva" con Natalia Silva y Jean Silva en el CSV → `None` (→ intento de scraping → 404 y la UI pide el nombre completo). Antes tomaba la primera fila en silencio (fix ronda 2 de review, 2026-09-26). Tras un scrape exitoso, la relectura usa el nombre canónico devuelto por UFCStats (`fresh_data['name']`), no el texto tecleado.
- **Frescura por reglas** (`_is_data_fresh`, 2026-09-26 noche; antes 7 días fijos y sin refresh manual): sin `last_updated` parseable (o NaN) → stale; edad negativa (CSV escrito por otro host/zona horaria, p. ej. el homelab en UTC leído en hora local) → stale; un ISO con zona se normaliza a hora local naive en `_parse_last_updated` (todo se compara contra `datetime.now()` naive; antes rompía `GET /fighter` con 500). Edad < `FIGHTER_MIN_RECHECK_MINUTES` (30) → fresco siempre (piso: no re-scrapear a cada request mientras UFCStats no publica el resultado). Si `next_fight_date` (fecha ISO de la fila `next` del perfil, guardada en el CSV) es **anterior a hoy** → stale (ya peleó desde la última lectura; el día de la pelea NO cuenta porque el resultado sale horas después — para eso está el refresh manual). Si no, fresco mientras la edad sea < `FIGHTER_MAX_AGE_HOURS` (24). `force_refresh=True` (query `refresh=true` en `/fighter`, campo `force_refresh` en `/predict`) salta el check y scrapea siempre; el motivo (`not found` / `stale` / `forced refresh`) va al log.
- Si no existe, está stale o se fuerza el refresh → scrapea UFCStats vía `MMADataCollector.search_and_scrape_fighter()` y, bajo `_csv_lock` (`threading.Lock`, dos scrapes concurrentes no se pisan), actualiza/agrega la fila al CSV con `last_updated` (ISO) y `next_fight_date` (la columna se agrega al CSV si falta) — filas nuevas limitadas a las columnas existentes, listas/dicts (`fight_history`) serializados con `str()` al actualizar una fila existente (antes `df.loc[...] = lista` lanzaba "Must have equal len keys and value" y el peleador stale NUNCA se refrescaba: bug detectado y corregido 2026-09-26), lectura con `dtype=object` (2026-11-09: pandas 3 no hace upcast y un string en una columna toda vacía, como `next_fight_date`, lanzaba `TypeError`), escritura atómica (`fighters_complete.csv.tmp` + `os.replace`) — y recarga `fighter_database` en memoria. La ruta vive en la constante `CSV_PATH` (`main.py`), usada por startup, escritura y recarga.
- Si el scraping falla → fallback a los datos viejos (si existían).

### Features del modelo (las que se calculan DE VERDAD)

`engineer_fight_features()` en `main.py` produce, en este orden:

1. `height_diff` (default por valor faltante: 180 cm)
2. `reach_diff` (default 180 cm)
3. `age_diff` (default 30)
4. `win_rate_diff` (wins / max(total_fights, 1))
5. `experience_diff` (total de peleas)
6. `striking_accuracy_diff` (default 50)
7. `striking_defense_diff` (default 50)
8. `takedown_accuracy_diff` (default 30)
9. `takedown_defense_diff` (default 70)
10. `title_fight` (1.0 / 0.0)
11–16. **Relleno con ceros** hasta completar 16 posiciones

`safe_get()` maneja None/NaN/no-convertibles con los defaults indicados. Las 16 features "completas" (con scores compuestos, forma reciente, calidad de oponentes, style matchup) están documentadas al final de "Componente 3" — implementarlas en la API es trabajo pendiente (junto con entrenar el modelo real).

`get_key_factors()` reporta los 5 factores con |valor| > 0.1 de las primeras 10 features.

### Infraestructura del servidor

- Redis: `redis.Redis.from_url(REDIS_URL, socket_connect_timeout=2, socket_timeout=2)` con default `redis://localhost:6379/0` (desde 2026-09-26). En Docker, `compose.yaml` lo pisa con `redis://redis:6379/0`. Las llamadas `get`/`setex` de `/predict` corren en el threadpool (`await run_in_threadpool(...)`, para que un Redis que acepta la conexión pero no responde no congele el loop hasta 2 s) y están envueltas en `try/except redis.RedisError`: con Redis caído la API responde 200 sin cache (verificado 2026-09-26 con `REDIS_URL` apuntando a un puerto cerrado). `GET /` no depende de Redis.
- Uvicorn: **hardcodeado** `0.0.0.0:8000` en `python main.py` (las variables `API_HOST`/`API_PORT` no se leen). Reload activo si se pasa `--reload` o existe env `DEBUG`. En Docker el `CMD` llama a `uvicorn main:app --app-dir /app/api` directo (sin reload aunque el .env tenga `DEBUG=true`).
- CORS: `allow_origins` desde `CORS_ORIGINS` (lista por comas, default `http://localhost:3000,http://127.0.0.1:3000`) — restringido 2026-09-26 (antes `*`: cualquier web abierta podía gastar la key de OpenAI vía `/predict`). Servido desde `/ui/` es mismo origen y no necesita CORS; abrir `index.html` con `file://` ya no funciona (usar :3000).
- Startup (`lifespan` de FastAPI desde 2026-11-09, antes `on_event`): carga `models/mma_prediction_model.pkl` y `data/fighters_complete.csv` (constante `CSV_PATH`) con rutas relativas a la raíz del proyecto (`Path(__file__).parent.parent`).
- `main.py` agrega `scripts/` al `sys.path` para importar `data_collection`.

## Componente 2: Cliente LLM (`api/llm_client.py`)

Fallback OpenAI → Ollama con reintentos y circuit breakers.

```
FastAPI → LLMClient (singleton, get_llm_client())
              ├── 1° OpenAI (AsyncOpenAI, chat.completions, default gpt-6-luna, effort none)
              └── 2° Ollama local (default qwen2.5:7b, POST {OLLAMA_URL}/api/generate)
```

**Flujo de decisión:**
1. OpenAI primero (si hay `OPENAI_API_KEY` y su circuit breaker está cerrado):
   - `RateLimitError` / `APITimeoutError` → **sin reintento**, fallback inmediato a Ollama
   - `APIError` → hasta 3 reintentos con backoff exponencial (1s, 2s, 4s), luego fallback
   - Cualquier otra excepción → fallback
2. Ollama: hasta 3 reintentos con el mismo backoff. `fallback_used=True` si OpenAI estaba disponible.
3. Ambos fallan → `LLMResponse` con mensaje de error genérico (nunca lanza excepción al caller).
4. Ambos circuit breakers abiertos → mensaje "servicio no disponible".

**Detalles de la llamada OpenAI:** el system prompt va como primer mensaje (`{"role": "system", ...}`, se omite si está vacío), se usa `max_completion_tokens` (no el deprecado `max_tokens`), y el timeout se pasa explícito al cliente (el default del SDK es 600s y rompería el fast-fallback). `tokens_used` viene de `usage.total_tokens`.

**Selección de modelo (2026-09-26):** tanto el constructor como `get_llm_client()` usan `gpt-6-luna` por defecto; `OPENAI_MODEL` permite sobrescribirlo. Para Luna, la llamada incluye `reasoning_effort="none"` (el default remoto es `medium`) y conserva `temperature`. Para otros modelos se omite ese parámetro, manteniendo compatibilidad con `gpt-4o-mini`; no se configura automáticamente el razonamiento de otros modelos. El prompt y el límite de 800 tokens de `/predict` se mantienen. Tras cambiar modelo hay que reiniciar la API e invalidar la caché `prediction:*` o esperar su TTL de una hora: la key actual no incluye el modelo LLM.

**Circuit breakers:** OpenAI abre tras 5 fallas consecutivas (timeout 60s); Ollama tras 3 (timeout 30s). Pasado el timeout entran en `half_open` para probar recuperación.

**Timeouts (ojo, no es simétrico):** en `get_llm_client()` el timeout de OpenAI está fijo en 30s; `LLM_TIMEOUT` del .env aplica **solo a Ollama** (los modelos locales son más lentos). Si se construye `LLMClient` a mano sin `ollama_timeout_seconds`, Ollama usa 3× el timeout de OpenAI.

**Otros detalles:** sin `OPENAI_API_KEY` el cliente opera en modo solo-Ollama (warning en logs). `health_check()` reporta estado de breakers (keys `openai` y `ollama`) y prueba `GET {OLLAMA_URL}/api/tags` con timeout de 5s. `force_provider=LLMProvider.OLLAMA` salta OpenAI. `LLMResponse` incluye provider, model, latency_ms, tokens_used y fallback_used (se loguea en cada análisis).

**Costo (tarifa estándar verificada 2026-09-26):** [GPT-6 Luna](https://developers.openai.com/api/docs/models/gpt-6-luna) cuesta $0.10/1M tokens de entrada y $0.50/1M de salida. Con 320 de entrada + 800 de salida, sin caché ni razonamiento, la estimación es $0.000432 por análisis ($0.432 por 1,000); el costo real depende de los tokens consumidos. Cambiar de modelo requiere revisar compatibilidad de parámetros además de editar `OPENAI_MODEL`.

## Componente 3: Recolección de Datos (`scripts/data_collection.py`)

Clase `MMADataCollector` (requests + BeautifulSoup, 355 LOC; reescrita 2026-09-26 para volver a funcionar). Cadena de producción:

- `search_and_scrape_fighter(name)` — **el método que usa la API** (vía `get_fighter_data` en main.py, importado con hack de `sys.path`). Elige la letra con `_search_letter(name)`: última palabra del nombre ignorando sufijos `Jr./Sr./II/III/IV` ("Raul Rosas Jr." → `R`), pide `?char=X&page=all` vía `_get`, recorre TODAS las filas de datos (≥10 `td`) y prefiere el match **exacto** normalizado (lower, sin puntos, guiones → espacio); sin exacto, acepta un match por substring SOLO si es único (con 2+ candidatos — p. ej. "Rosas" → Jessie Rosas y Raul Rosas Jr., o "Rodriguez" — loguea warning y devuelve `None`; la UI pide el nombre completo). Parsea altura/peso/alcance/stance/récord de la fila y llama a `get_fighter_detailed_stats`. Infiere `weight_class` por peso en libras. Defaults si faltan stats: striking_accuracy 50, striking_defense 55, takedown_accuracy 40, takedown_defense 70, age 30. Devuelve `None` si no encuentra y nunca lanza.
- `_throttle()` — rate limit GLOBAL del módulo (lock + `time.monotonic()`): garantiza ≥ `request_delay` (1.0 s; los tests lo ponen en 0) entre requests consecutivos a UFCStats, incluyendo el GET → POST `/__c` → GET del challenge y los scrapes paralelos que la API lanza en threads distintos (comparten `_last_request_at`).
- `_get(url, timeout)` — TODOS los GET pasan por aquí (cada uno y el POST del challenge llaman antes a `_throttle()`). UFCStats sirve desde ~2026-07 un interstitial anti-bot ("Checking your browser…", 3 KB) con un proof-of-work en JS: hallar `n` tal que `sha256(f"{nonce}:{n}")` en hex empiece con N ceros (hoy N=2, ~150 iteraciones) y hacer `POST /__c` con `nonce` y `n`; el servidor responde 204 y setea la cookie `_fmc` en la `requests.Session`, tras lo cual el mismo GET devuelve la página real. `_get` detecta el challenge por `var nonce="..."`, lo resuelve (tope 2M iteraciones) y repite el GET UNA sola vez; queda resuelto para toda la sesión. Esto es lo que hacía que el scraper "devolviera 0 filas" desde julio.
- `get_fighter_detailed_stats(profile_url)` — stats del perfil + fight history. **Es producción, NO borrar**. Parser corregido 2026-09-26: en los `li.b-list__box-list-item` el título está en `<i class="b-list__box-item-title">` y el valor es el texto restante del `li` (nunca existió `b-list__box-item-value`, por eso todos los peleadores del CSV quedaron con stats default). Devuelve SOLO `striking_accuracy`, `striking_defense`, `takedown_accuracy`, `takedown_defense` (float sin `%`; un valor `--`, o las CUATRO métricas presentes y en `0%` — así muestra UFCStats a un peleador sin peleas UFC registradas, p. ej. los finalistas de TUF — se OMITEN para que apliquen los defaults, nunca se guardan como 0.0; un `0%` legítimo acompañado de otras métricas (o de `--`) sí se guarda), `age` (años cumplidos desde `DOB:`; omitido si `--`), `fight_history` y `next_fight_date` — nada más (`main.py` filtra las filas nuevas a las columnas del CSV). **Historial corregido 2026-09-26 (noche):** la tabla del perfil tiene columnas `W/L, Fighter, Kd, Str, Td, Sub, Event, Method, Round, Time` (cada `td` con uno o dos `<p>`: en Fighter [peleador, oponente], en Event [nombre, fecha]); antes se leían `cells[2..6]` como evento/fecha/método → basura en el CSV (`'event': '00', 'date': '810'`). Ahora cada pelea es `{result, opponent, event, date, method, round, time}` con valores reales, y la fila `next` (3 celdas: `W/L, Fighter, Event` con `Matchup Preview`, nombre, fecha) aporta `next_fight_date` (ISO `YYYY-MM-DD` vía `_parse_fight_date`, formato origen `Sep. 26, 2026`; `None` si no hay pelea programada — la clave va siempre para que el CSV borre la fecha vieja).
- Parsers: `_parse_height`, `_parse_weight`, `_parse_reach`, `_infer_weight_class`, `_normalize_stat_name` (acepta `Str. Def` sin punto final), `_parse_stat_value`, `_normalized_name`.
- Logging con `logging.getLogger(__name__)`; ya no hay `print`.

Eliminados 2026-07-01 (solo eran alcanzables desde un `main()` que nunca corría, o desde nadie): `scrape_ufc_stats`, `scrape_sherdog_rankings`, `scrape_tapology_events`, `get_betting_odds_historical`, `get_social_sentiment` + helpers Reddit/Twitter, `save_data`, `main()`, imports de selenium/pandas/time/json.

Tests offline: `tests/test_data_collection.py` (24 tests) con una `FakeSession` y las fixtures reales de `tests/fixtures/` (`ufcstats_challenge.html` con nonce `5ced8977889ef36c`, `ufcstats_fighters_R.html` recortada a 5 peleadores, `ufcstats_fighter_rosas_jr.html`). Cubren: challenge resuelto una vez con POST correcto, parser de lista (Rosas Jr. 12-1-0, 175.26 cm, 170.18 cm), parser de perfil (42/52/54/25 + edad), sufijos, exacto-antes-que-substring, substring único aceptado / ambiguo → `None`, stats `--`/todas-en-`0%` omitidas y defaults aplicados (un solo `0%` se conserva), not found sin GET de perfil, rate limit (lista→perfil y el round-trip del challenge), historial con columnas reales (`next` → Raoni Barcelos; `win` vs Rob Font, U-DEC, R3 5:00) y `next_fight_date` `2026-09-26` / `None` sin fila `next`.

Prueba manual del scraper (red real): `python test_scraping.py` (busca a Mateusz Gamrot). Verificado en vivo 2026-09-26: Raul Rosas Jr. 12-1-0 en 2.3 s, Raoni Barcelos 22-5-0, "Topuria" → Ilia Topuria; nombre inexistente → `None` en 0.4 s. Si UFCStats endurece el challenge o cambia `/__c`, `_get` devuelve el interstitial tal cual (0 filas) y la API degrada a datos del CSV.

**Las 16 features objetivo del modelo real** (heredadas del borrado `ml_system.py`, para cuando se entrene en serio): `height_diff`, `reach_diff`, `age_diff`, `experience_diff`, `win_rate_diff`, `finish_rate_diff`, `takedown_acc_diff`, `takedown_def_diff`, `sig_str_acc_diff`, `sig_str_def_diff`, `cardio_score_diff`, `power_score_diff`, `grappling_score_diff`, `recent_form_diff`, `opponent_quality_diff`, `style_matchup_score`. Hiperparámetros de referencia: XGBClassifier `n_estimators=1000`, `learning_rate=0.01`, `max_depth=6`, `subsample=0.8`, `colsample_bytree=0.8`, split 80/20, early stopping 50.

## Componente 4: Frontend (`frontend/`)

UI rediseñada 2026-07-01 con el design system **Fight Night** (ver skill `mma-ui-theme`: tokens arena/corner/gold/canvas, Barlow Condensed + Inter por Google Fonts, corners rojo/azul, oro solo para title fight).

- `index.html` (300 LOC): header cartelera, matchup con corner rojo | VS | corner azul, opciones (peso/evento/checkbox title fight con badge dorado), `resultsSection` (banner de ganador con glow de corner, chart, key factors, análisis de esquina), `loadingModal` con octágono girando. Config de Tailwind inline con los tokens. **El bloque JS inline duplicado fue eliminado** — `index.js` es la única fuente. Añadido 2026-09-26: cada input de peleador (`autocomplete="off"`, `role="combobox"`) tiene debajo una `<ul id="fighter{A,B}Suggestions" class="suggestions suggestions-{red,blue}">` y un bloque `#fighter{A,B}Lookup` (texto `.lookup-message` + botón `.lookup-btn[data-input]` "Buscar en UFCStats"); sobre el botón de predecir hay un `#errorBanner` con `#errorMessage` que reemplaza a los `alert()`. Desde 2026-09-26 (noche) cada bloque `#fighter{A,B}Stats` termina en `#fighter{A,B}Freshness` (`.freshness-row`: icono + `.freshness-message` "Datos de UFCStats: hace X" + botón `.refresh-btn.refresh-btn-{red,blue}[data-input]` "Actualizar").
- `index.js` (700 LOC): `API_BASE_URL` = `window.location.origin`, salvo `file:` o puerto 3000 (dev local) → `'http://localhost:8000'`. Consume `GET /search/fighters/{q}?limit=8` (debounce 300 ms), `GET /fighter/{name}` y `POST /predict` (siempre `include_llm_analysis: true`; no envía `force_refresh`: la cache versionada del backend ya recalcula tras un refresh). **Frescura por corner (2026-09-26 noche):** al resolver un peleador (match exacto, único o seleccionado de la lista) `verifyFighterFreshness` llama a `GET /fighter/{name}` para que el récord pase por las reglas de frescura del backend (puede tardar unos segundos si re-scrapea) y pinta el sello "Datos de UFCStats: hace X" con `data_age_seconds` (fallback `last_updated`), más "pelea hoy (actualiza al terminar)" / "próxima pelea D mmm" / "peleó el D mmm" según `next_fight_date`; `searchState.verifiedName` (verificación completada) evita repetir la llamada en cada tecla, y `verifyingName`/`verifySeq` (en vuelo) hacen que volver al mismo nombre antes de la respuesta adopte la llamada en curso en vez de saltarla o duplicarla (review HalJordan R1); `verifiedName` se invalida al empezar a verificar OTRO peleador y al iniciar un refresh, así volver a un nombre ya verificado mientras otra llamada está en vuelo vuelve a consultarlo en vez de quedarse en "Verificando…"/"Actualizando…" (review R2 + autorevisión); toda respuesta exitosa de `/fighter` cierra el estado de carga aunque no traiga sello de edad. El botón "Actualizar" (`refreshFighter`) llama con `?refresh=true`: re-scrape forzado, spinner, récord y sello nuevos, input rellenado con el nombre canónico `data.name`, 404/errores inline en la propia fila. El fallback "Buscar en UFCStats" usa la misma respuesta (`applyFighterResponse`). **Búsqueda por corner (fix 2026-09-26):** `searchState[fighterA|fighterB]` guarda timer de debounce, número de secuencia y sugerencias por input — antes un único timer compartido hacía que escribir en el corner azul cancelara la búsqueda del rojo, una respuesta lenta podía pisar a una más nueva, y con 0 resultados el récord anterior quedaba visible (el peleador "aparecía" pero era otro → 404 al predecir). Ahora cada tecla incrementa `seq` (invalida al instante búsquedas y lookups en vuelo, revalidado tras cada `await`), con 0 resultados o error se vacían sugerencias y récord (y el error se avisa inline), la lista de sugerencias es clickeable (mousedown con `preventDefault` para no perder el foco) y navegable con ↑/↓/Enter/Esc, el récord se muestra solo si el match es exacto o único, y con 0 resultados se ocultan récord y lista y aparece el fallback. Doughnut con colores de corner, key factors con iconos y color según a quién favorecen (signo del diff, ver skill), banner de ganador (`winnerBanner`/`titleBeltNote` — title fight se toma del request). Patrón destroy-antes-de-recrear del chart. Errores → `showError()` inline; el 404 de `/predict` se traduce a español con el nombre faltante. Los key factors se construyen con `createElement`/`textContent` (sin `innerHTML`: los nombres vienen del input del usuario).
- `styles.css` (365 LOC): componentes custom del tema — spinner octágono (clip-path + conic-gradient), glows de ganador por corner/oro, clases dinámicas que el JS aplica (`.winner-*`, `.factor-*`, y desde 2026-09-26 `.suggestions`/`.suggestion-item`/`.is-active`, `.lookup-row`/`.lookup-btn`/`.is-loading|.is-notfound|.is-error`, `.error-banner`, y desde 2026-09-26 (noche) `.freshness-row` (+ `.is-loading|.is-error`) y `.refresh-btn` (comparte reglas con `.lookup-btn`); van aquí y no como utilidades Tailwind por el CDN).

Los IDs del DOM son contrato con `index.js` — la lista completa vive en la skill `mma-ui-theme` (reglas de compatibilidad).

## Componente 5: Dataset y modelo real (2026-11-05)

Construido en una noche de trabajo Muad'Dib ↔ HalJordan (plan y registro de rondas en `tasks/todo.md`, briefs en `.collab/briefs/real-fight-*.md`) tras la auditoría que demostró que el "72 %" era un literal. Objetivo: un porcentaje real, con intervalo y baselines, sin fugas de información.

**Dataset (`scripts/build_fight_dataset.py`):**
- Dos etapas: `fetch-*` descarga HTML a `data/ufcstats_raw/` (vía `MMADataCollector._get`: challenge + throttle global de 1 req/s; escritura atómica, solo páginas con `</html>`, reanudable) y `parse` lee SOLO la cache. `python scripts/build_fight_dataset.py all` = lista de eventos → ~795 páginas de evento → 26 páginas de peleadores → parse → ~2,800 perfiles (DOB, los de actividad más reciente primero) → parse. Una corrida completa son ~3,600 requests (~1 h); los eventos de los últimos 10 días se refrescan cada 6 h.
- `data/fights.csv`: una fila por pelea TERMINADA (`result` ∈ `f1|draw|nc`; las `pending` se excluyen). **En UFCStats el ganador va listado primero (`f1`)**: cualquier modelo debe aleatorizar o duplicar la orientación. Columnas: evento (id, nombre, fecha ISO, lugar), `fight_id`, `bout_order` (0 = estelar), ids/nombres, `result`, `method`/`method_detail`, `round`, `time`, `total_seconds` (solo desde 2001-01-01, rounds de 5 min), `weight_class`, `title_fight`, `bonus`, y por peleador KD, golpes significativos, derribos e intentos de sumisión de ESA pelea.
- `data/fighters_static.csv`: altura, peso, alcance, stance, récord de carrera ACTUAL (no histórico: no usarlo como feature) y `dob`.
- Chequeo de calidad: `python docs/evaluacion-real/check_dataset.py` (duplicados, cobertura, DOB por año). Tests offline: `tests/test_build_fight_dataset.py` (18).

**Features (`scripts/fight_features.py`):** `build_fight_features(fights, fighters)` recorre las peleas en orden cronológico (dentro de una noche, `bout_order` descendente: los torneos de los 90 quedan bien) y, para cada una, toma el snapshot de ambos peleadores ANTES de actualizar su estado: `ufc_fights/wins/losses/draws_nc`, `win_rate_smooth` = (wins+1)/(fights+2), `streak`, `last3_wins`, `finish_wins`, `finish_rate`, `finished_losses`, promedios por pelea de KD/golpes/derribos/sumisiones conectados y recibidos, `avg_fight_seconds`, `days_since_last_fight`, `is_debut`, `age_at_fight` (de `dob`), `height_cm`, `reach_cm`, stance one-hot, `opp_quality` (media del `win_rate_smooth` previo de sus rivales). Vector del modelo (37 columnas, `models/real/feature_columns.json`): diferencias A−B de todo eso + edad/altura/alcance crudas de ambos + `title_fight`, `is_womens`, `weight_lbs` (categoría). De `fighters_static.csv` solo se usan altura, alcance, stance y DOB. Draw/NC cuentan como pelea disputada sin W/L; solo cuentan peleas UFC del dataset (la primera observada se trata como debut). `current_snapshots(fights, fighters, ids, day)` da el estado al día `day` para predecir peleas futuras; `feature_row(a, b, title, weight_class)` arma el vector.

**Entrenamiento y evaluación (`scripts/train_fight_model.py --fights data/fights.csv --fighters data/fighters_static.csv --out models/real`):** split por fecha con fechas completas en una sola partición: train ≈ 60 % (desde 1994), validación ≈ 20 % (solo para early stopping) y **test = último ~20 % de las peleas**; train duplicado con los lados invertidos, validación/test con orientación aleatoria 50/50 (seed 20261014); `XGBClassifier(n_estimators=2000, learning_rate=0.02, max_depth=4, min_child_weight=5, subsample=0.8, colsample_bytree=0.8, early_stopping_rounds=100)` + regresión logística de referencia (imputación por mediana y escalado ajustados solo en train) + 7 baselines en las MISMAS peleas (`siempre_f1`, clase mayoritaria de train, mejor `win_rate_smooth`, más victorias UFC, más joven, mayor racha, mayor alcance). Métricas: accuracy con IC 95 % de Wilson, log-loss, Brier, AUC, diferencia vs cada baseline con bootstrap pareado (B=10,000, seed 20261012) y McNemar exacto, calibración en 10 bins, importancias (`total_gain`), predicción simetrizada (p(A,B)+1−p(B,A))/2 y subconjunto "era moderna" (test ≥ 2024-01-01). Escribe `models/real/{fight_model.pkl, feature_columns.json, metrics.json, test_predictions.csv}` y `docs/evaluacion-real/REPORTE.md`. Tests: `tests/test_train_fight_model.py` (5).

**Resultado (corrida final 2026-11-05 12:23, `models/real/metrics.json`):** 8,974 peleas, 8,817 evaluables (66 draws y 91 NC excluidos del entrenamiento/test). Train 5,283 (1994-03-11 → 2019-10-18), validación 1,766 (2019-10-26 → 2023-06-17), **test 1,768 (2023-06-24 → 2026-10-31): 64.0 % (1,132/1,768), IC 95 % de Wilson [61.8 %, 66.2 %]**, log-loss 0.645, Brier 0.227, AUC 0.683 (predicción simetrizada 64.6 %; era moderna ≥ 2024, n = 1,500: 63.9 %). Baselines en el MISMO test: `siempre_f1` 50.0 % (la orientación aleatoria funciona), mejor `win_rate_smooth` 60.5 %, más joven 60.0 %, mayor racha 57.7 %, mayor alcance 50.7 %, más victorias UFC 48.1 %; regresión logística 62.6 %. Diferencia del XGBoost (bootstrap pareado, McNemar exacto): +14.0 pp [+10.7, +17.2] sobre el azar (p < 0.0001); +3.5 pp [+1.1, +6.0] sobre mejor récord UFC (p = 0.006); +4.1 pp [+1.6, +6.5] sobre el más joven (p = 0.001); +1.5 pp [−0.5, +3.4] sobre la logística (p = 0.15, no significativo). Features con más ganancia: alcance (diff y crudos), edad, `win_rate_smooth`, golpes recibidos/conectados, derribos, calidad de rivales. DOB faltante en 1/1,768 peleas de test. **Lectura honesta:** mejor que el azar y mejor que las heurísticas simples de récord/edad/racha, con significancia; indistinguible de una logística con las mismas features; sin cuotas de apuestas en el repo no se puede comparar con el favorito del mercado (~66–68 % según la literatura). Sin DOB (corrida preliminar de las 11:35) daba 62.2 % [59.9, 64.4]: la edad aporta ~2 pp. Reporte completo en `docs/evaluacion-real/REPORTE.md`; calidad del dataset en `docs/evaluacion-real/check_dataset_final.txt`.

**Actualización de stack (2026-11-09):** `models/mma_prediction_model.pkl` y `models/real/fight_model.pkl` se re-serializaron a XGBoost 3.4.1 desde el JSON exportado con el 1.7.6 que los creó, sin reentrenar: mismas probabilidades (≤ 3e-8 contra `test_predictions.csv`, 1,132/1,768), así que `metrics.json` y `REPORTE.md` siguen describiendo ese modelo. Un pickle de XGBoost no es portable entre majors: al subir de versión hay que exportar con la vieja y re-serializar. Reentrenar con el stack nuevo da 63.7 % (1,127/1,768, IC [61.5 %, 66.0 %], `best_iteration` 387; artefactos NO instalados), dentro del IC publicado. `orient()` usa `.to_numpy(copy=True)`: con la máscara toda True, pandas 3 devuelve una vista, el swap se pisaba a sí mismo y corrompía en silencio las columnas `_b` del train (el reentreno caía a 55.7 %).

**Predicción (`scripts/predict_fight.py "A" "B" [--date] [--title] [--weight-class] [--model models/real]`):** resuelve nombres en `fighters_static.csv` (exacto o substring único), reconstruye el estado de ambos con las peleas anteriores a `--date` (hoy por defecto) e imprime P(A gana) simetrizada con las dos orientaciones y la accuracy de test como referencia. No usar para apostar.

## Datos

**`data/fighters_complete.csv`** — única fuente de datos de la API. Columnas:
`name, wins, losses, draws, height, reach, age, weight_class, ranking, striking_accuracy, striking_defense, takedown_accuracy, takedown_defense, last_updated, weight, stance, fight_history, next_fight_date`

Las últimas 5 columnas las agrega el scraper (`next_fight_date` desde 2026-09-26 noche: fecha ISO de la próxima pelea programada según UFCStats, vacío si no hay; la API crea la columna al primer scrape si el CSV no la tiene). Alturas/alcances en cm, peso en lbs. Se siembra con 20 peleadores vía `setup_dev_data.py` y crece automáticamente con el auto-scraping (~41 filas al 2026-09-26). **La API escribe en este archivo en runtime** (por eso aparece modificado en git). Los 37 peleadores previos al 2026-09-26 tienen stats default (50/55/40/70, edad 30) porque el parser de perfil nunca funcionó; al estar stale se re-scrapean con stats reales la primera vez que participan en un `/predict` o `/fighter/{name}`.

**`models/mma_prediction_model.pkl`** — XGBoost serializado con pickle. El actual es dummy (ver Estado Actual). Para regenerarlo: `python scripts/setup_dev_data.py` desde la raíz del proyecto (OJO: también sobrescribe `data/fighters_complete.csv` con los 20 seed y su modelo no tiene datos fijos). OJO: cargar el pkl requiere `scikit-learn` instalado (es un XGBClassifier con wrapper sklearn) — esa dependencia NO es borrable aunque nada la importe directamente.

**`tasks/baselines/`** — respuestas de referencia capturadas antes del refactor (predict = 0.7760478854179382 para Jon Jones vs Stipe Miocic sin LLM). Gitignored; usadas por la skill `refactor-verify` para checks de paridad.

## Variables de Entorno (`api/.env`, gitignored)

Leídas realmente por el código:

```bash
OPENAI_API_KEY=sk-proj-...                    # Sin ella: modo solo-Ollama
OPENAI_BASE_URL=                              # Opcional, base URL custom (comentada en el .env actual)
OPENAI_MODEL=gpt-6-luna                       # Default; el cliente envía reasoning_effort="none"
OLLAMA_URL=http://localhost:11434
OLLAMA_MODEL=qwen2.5:7b
LLM_MAX_RETRIES=3
LLM_TIMEOUT=180                               # Aplica SOLO a Ollama (OpenAI fijo en 30s)
DEBUG=                                        # Si existe, uvicorn corre con reload
REDIS_URL=redis://localhost:6379             # Leída desde 2026-09-26 (default redis://localhost:6379/0)
CORS_ORIGINS=                                 # Opcional; default http://localhost:3000,http://127.0.0.1:3000
FIGHTER_MAX_AGE_HOURS=24                      # Techo de frescura de un peleador (antes 7 días fijos)
FIGHTER_MIN_RECHECK_MINUTES=30                # Piso: no re-scrapear antes de esto aunque la pelea programada ya haya pasado
```

Presentes en `.env` pero **no leídas por el código** (reservadas para producción): `DATABASE_URL`, `API_HOST`, `API_PORT`, `SECRET_KEY`, `LOG_LEVEL`, `ENVIRONMENT`. No existe `.env.example` (está gitignored); para reproducir el .env usa la lista de arriba.

## Cómo Ejecutar

```bash
# 1. Dependencias (venv/ en la raíz, Python 3.15; crearlo solo si no existe)
/opt/homebrew/opt/python@3.15/bin/python3.15 -m venv venv
venv/bin/python -m pip install --only-binary=:all: -r api/requirements.txt

# 2. Servicios
redis-server                      # obligatorio (la API asume localhost:6379)
ollama serve                      # opcional (fallback LLM)
ollama pull qwen2.5:7b

# 3. Datos de desarrollo (si faltan modelo o CSV)
python scripts/setup_dev_data.py  # desde la raíz del proyecto

# 4. API
cd api && python main.py          # http://localhost:8000 (docs en /docs)

# 5. Verificar
curl http://localhost:8000/            # health general
curl http://localhost:8000/health/llm  # estado LLM

# 6. Frontend: servir frontend/ con cualquier servidor estático
#    p. ej.: python -m http.server 3000 --directory frontend
```

(El script de deployment Linux `deployment_setup.sh` se eliminó 2026-07-01: configuraba PostgreSQL/Nginx/Systemd que el código no usa.)

## Deploy en el Home Lab (Tailscale, 2026-09-26)

Copia (no movimiento) del proyecto al homelab (`simon@homelab`, Debian 13, 6 GB RAM) accesible SOLO dentro del tailnet. Plan, checklist con evidencia y verificador en `tasks/todo.md` y `tasks/deploy/`.

```
MacBook ──HTTPS (tailnet)──> tailscale serve (homelab:443) ──> 127.0.0.1:8000 api (docker)
                                                               ├─ /     health
                                                               ├─ /ui/  frontend
                                                               └─ redis (red interna, sin puerto publicado)
```

- Ubicación en el server: `~/apps/mma-stuff/` (sin venv/.git; `api/.env` copiado aparte con `chmod 600`).
- Levantar/actualizar: `rsync` desde la Mac (sin `--delete`) + `docker compose up -d --build` en el server. Desde 2026-11-09 la imagen (Python 3.15 + XGBoost 3.4) y los `models/` convertidos deben desplegarse juntos. Sin Ollama (qwen2.5:7b no cabe): LLM solo OpenAI.
- Exposición: `tailscale serve --bg 8000` (NUNCA `funnel`, nunca puertos en `0.0.0.0`). URL: `https://homelab.<tailnet>.ts.net/ui/`.
- Quién entra: policy del tailnet en `tasks/deploy/tailnet-policy.hujson` (grant por device: solo el MacBook → homelab tcp:443/22). Agregar un device = sumarlo a `hosts` y al `src` del grant. **El repo es público:** la policy y la evidencia llevan placeholders (`<MACBOOK_TAILSCALE_IP>`, `<HOMELAB_TAILSCALE_IP>`, `<tailnet>`), nunca IPs 100.x ni el nombre real del tailnet (2026-09-26); las IPs reales se completan solo en la consola de Tailscale. `verify_plan.sh` acepta cualquier listener en el rango CGNAT de Tailscale (100.64.0.0/10) en vez de la IP fija.
- Prerrequisitos del server (sudo, los corre el owner): `tasks/deploy/mma_prereqs.sh` (Docker oficial, rsync, grupo docker, `tailscale set --operator=simon`, tapa sin suspender).
- Healthchecks: redis con `redis-cli ping`; api sana solo si `models_loaded`, `fighters_count>0` y Redis responde (`depends_on: service_healthy`).
- **Incidente 2026-09-26:** `api/.env` estaba trackeado en git y pusheado a `origin/main` (repo público). Se des-trackeó (`git rm --cached`, el archivo sigue en disco). Las credenciales de ese archivo deben rotarse; purgar el historial remoto es decisión del owner.
- Verificador del plan: `tasks/deploy/verify_plan.sh` (lo corre un /loop durante la ejecución): Mac intacta vs manifest, diff en scope, nada en 0.0.0.0 en el server, funnel apagado, items marcados solo con evidencia en `tasks/deploy/evidence/`.

## Tests

```bash
pytest tests/ -v                     # 91 tests: 18 del cliente LLM + 24 del scraper (offline, con fixtures) + 26 de main.py (búsqueda local, escritura del CSV, frescura/refresh/cache key) + 18 del scraper del dataset + 5 del modelo real
python test_scraping.py              # prueba manual del scraper contra UFCStats (red real)
```

Los tests del LLM mockean OpenAI y aiohttp (pytest-asyncio + pytest-mock), incluyendo el contrato de Luna con esfuerzo `none`, los defaults del constructor/factory y el override a `gpt-4o-mini` sin el parámetro de razonamiento; los del scraper inyectan una `FakeSession` con HTML real guardado en `tests/fixtures/`; `test_main_search.py`, `test_main_csv.py` y `test_main_freshness.py` importan `main` (sin levantar uvicorn ni conectar a Redis) y monkeypatchean `fighter_database` / `CSV_PATH` / los umbrales de frescura para probar `_search_in_database`, `_update_or_add_to_csv`, `_reload_fighter_database`, `_is_data_fresh`, `get_fighter_data(force_refresh=True)` (collector mockeado) y `_normalize_cache_key` sobre un CSV temporal. El resto de `main.py` (endpoints, threadpool, cache) solo se verifica por ejecución real (ver skill `refactor-verify`).

## Stack Tecnológico

- **Backend:** Python 3.15.2, FastAPI 0.162, Starlette 1.10, uvicorn 0.54, Pydantic 2.14, pandas 3.1, numpy 2.5, XGBoost 3.4, scikit-learn 1.9 (requerida para deserializar el pkl), SciPy 1.18, redis-py 8.1, aiohttp 3.14, requests 2.34 + BeautifulSoup4 4.15, openai 3.48, python-dotenv 1.2 — 21 deps directas pinneadas (actualizadas 2026-11-09). `uvicorn[standard]` se desglosó en httptools/uvloop/watchfiles/websockets porque PyYAML (solo para `--log-config` en YAML, sin uso aquí) no publica wheel para 3.15; `scipy` se declaró porque `train_fight_model.py` la importa directo
- **Frontend:** HTML/JS vanilla + TailwindCSS (Play CDN, hoy 3.4.17; v4 exige reescribir el `tailwind.config` inline), Chart.js por CDN sin versión fija (hoy 4.6.1) y Font Awesome 6.7.2 por CDN (v7 existe, pero hace los iconos de ancho fijo por defecto)
- **Infra activa:** Redis (cache). Toda la infra declarada-pero-no-conectada (PostgreSQL, Nginx, Docker, Supervisor) se eliminó en el refactor 2026-07-01.
- **LLM:** OpenAI gpt-6-luna, `reasoning_effort="none"` (primario) + Ollama Qwen2.5:7b (fallback local)

## Trabajo Pendiente Prioritario

1. **Integrar el modelo real en la API**: `/predict` sigue usando el pkl dummy de 16 features. Hay que reemplazar `engineer_fight_features` por `fight_features.current_snapshots` + `feature_row` (37 columnas, estado al día desde `data/fights.csv`) y cargar `models/real/fight_model.pkl`; el frontend (key factors, chart) consume el mismo contrato de respuesta. El dataset se refresca con `python scripts/build_fight_dataset.py all`.
2. **Comparar contra el favorito de las apuestas**: conseguir cuotas de cierre históricas (p. ej. un dataset público), emparejarlas por evento/fecha/nombres y evaluar en las mismas peleas de test con McNemar. Sin eso no se puede afirmar nada frente al mercado.
3. Parametrizar uvicorn por variables de entorno en `python main.py` (hoy hardcodeado; Redis ya lee `REDIS_URL`).

Resuelto 2026-11-05: dataset real de peleas + modelo evaluado honestamente (Componente 5); las "16 features objetivo" heredadas de `ml_system.py` quedan superadas por las 37 de `fight_features.py`.

Resuelto 2026-09-26 (plan y evidencia en `tasks/todo.md`): scraper de UFCStats (challenge JS + parser de perfil + apellidos con sufijo), bloqueo del event loop por scraping síncrono dentro de `async def` (ahora threadpool + lock del CSV), `/search` con caracteres regex (500) y Redis caído (500), y búsqueda/carga de peleadores en la UI. Resuelto 2026-09-26 (noche): frescura de datos — el récord quedaba congelado 7 días aunque UFCStats actualizara (caso Raul Rosas Jr. la noche de su pelea vs Raoni Barcelos); ahora hay reglas de frescura, refresh forzado y cache versionada (plan y evidencia en `tasks/todo.md`).

## Workflow Orchestration (cómo trabajar en este proyecto)

### 1. Plan Mode por defecto
- Entra en plan mode para CUALQUIER tarea no trivial (3+ pasos o decisiones de arquitectura).
- Si algo se desvía, DETENTE y re-planea de inmediato — no sigas empujando.
- Usa plan mode también para pasos de verificación, no solo para construir.
- Escribe specs detalladas por adelantado para reducir ambigüedad.

### 2. Estrategia de subagentes
- Usa subagentes liberalmente para mantener limpio el contexto principal.
- Delega investigación, exploración y análisis paralelo a subagentes.
- Para problemas complejos, escala con más cómputo vía subagentes.
- Un enfoque por subagente para ejecución concentrada.

### 3. Ciclo de auto-mejora
- Tras CUALQUIER corrección del usuario: registra el patrón en `tasks/lessons.md`.
- Escribe reglas para ti mismo que prevengan el mismo error.
- Itera sin piedad sobre esas lecciones hasta que la tasa de errores baje.
- Revisa las lecciones al inicio de cada sesión de este proyecto.

### 4. Verificación antes de dar por terminado
- Nunca marques una tarea como completa sin demostrar que funciona.
- Compara el comportamiento entre `main` y tus cambios cuando aplique.
- Pregúntate: "¿Un staff engineer aprobaría esto?"
- Corre los tests (`pytest tests/test_llm_client.py -v`), revisa logs, demuestra correctitud. Para cambios en la API, verifica contra el servidor corriendo (`curl http://localhost:8000/`).

### 5. Exigir elegancia (con balance)
- Para cambios no triviales: pausa y pregunta "¿hay una forma más elegante?"
- Si un fix se siente hacky: "Sabiendo todo lo que sé ahora, implementa la solución elegante."
- Sáltate esto para fixes simples y obvios — no sobre-ingenierices.
- Desafía tu propio trabajo antes de presentarlo.

### 6. Corrección autónoma de bugs
- Ante un reporte de bug: simplemente arréglalo. No pidas que te lleven de la mano.
- Apunta a logs, errores, tests fallidos — y resuélvelos.
- Cero cambios de contexto requeridos del usuario.
- Arregla tests de CI fallidos sin que te digan cómo.

### Gestión de tareas
- **Planear primero:** escribe el plan en `tasks/todo.md` con items checkeables.
- **Verificar el plan:** valida con el usuario antes de empezar la implementación.
- **Rastrear progreso:** marca items como completos sobre la marcha.
- **Explicar cambios:** resumen de alto nivel en cada paso.
- **Documentar resultados:** agrega una sección de review a `tasks/todo.md`.
- **Capturar lecciones:** actualiza `tasks/lessons.md` después de correcciones.

El directorio `tasks/` existe desde 2026-07-01: `todo.md` contiene el plan maestro del refactor (con el inventario de slop auditado) y `lessons.md` las reglas aprendidas. Revisar ambos al inicio de cada sesión.

### Principios fundamentales
- **Simplicidad primero:** cada cambio tan simple como sea posible; impactar el mínimo de código.
- **Cero pereza:** encuentra causas raíz. Nada de fixes temporales. Estándar de desarrollador senior.
- **Impacto mínimo:** los cambios solo tocan lo necesario; evita introducir bugs.
- Y el que ya rige este repo: **cualquier cambio al proyecto debe reflejarse en este `CLAUDE.md`** (ver aviso al inicio).
- **Autoría de commits:** los commits (y PRs) llevan únicamente la identidad del owner (git user del repo). Nunca añadir trailers de atribución a agentes (`Co-Authored-By: Claude…`, `Generated with…`) — regla fijada por el owner el 2026-09-26.

## Tooling de Refactor: Subagentes y Skills (creado 2026-07-01)

Infraestructura para el refactor completo (mantener funcionalidad + UI temática MMA + borrar slop). El plan maestro con el inventario de slop auditado está en `tasks/todo.md`.

**Subagentes (`.claude/agents/`)** — workers con un solo trabajo cada uno:

| Agente | Rol | Herramientas |
|---|---|---|
| `slop-auditor` | Veredicto BORRABLE/NO BORRABLE con evidencia repo-wide antes de cualquier eliminación. Solo lee. | Read, Grep, Glob, Bash |
| `backend-refactorer` | Ejecuta cambios en api/, scripts/, tests/, requirements. Conoce los contratos frágiles (16 features, `probabilities[1]`, CSV en runtime, sys.path). | Todas de archivos + Bash |
| `mma-ui-builder` | Trabajo en frontend/ aplicando el design system Fight Night. Preserva IDs del DOM y contrato de API. | Todas de archivos + Bash |
| `stack-verifier` | Levanta el stack real, corre tests, compara contra baseline; reporta PASS/FAIL. Nunca modifica. | Read, Grep, Glob, Bash |

**Skills (`.claude/skills/`)** — procedimientos/conocimiento reutilizable:

| Skill | Contenido |
|---|---|
| `mma-run-stack` | Cómo levantar y verificar Redis + API + frontend + Ollama; troubleshooting |
| `slop-audit` | Estándar de evidencia (4 checks) para borrar código + trampas conocidas del repo |
| `mma-ui-theme` | Design system Fight Night: tokens de corners rojo/azul, oro de campeonato, tipografía, componentes (tale of the tape, fight meter, octágono), reglas de compatibilidad |
| `refactor-verify` | Definición de "terminado": baseline, pytest, paridad de /predict, smoke de frontend, docs |
| `sync-claude-md` | Procedimiento para mantener este archivo como fuente de verdad tras cada cambio |

Patrón de uso: las skills guardan el CÓMO (atemporal), `tasks/todo.md` guarda el QUÉ (inventario puntual), los agentes son QUIÉN ejecuta. Los agentes leen las skills relevantes al arrancar (está en sus prompts).

## Consideraciones

- **Uso responsable:** las predicciones son para análisis/entretenimiento; el modelo actual es dummy y NO debe usarse para apuestas.
- **Odds de apuestas:** nunca son input del modelo ML; solo comparación post-predicción para detectar value bets y validar contra el mercado.
- **Scraping:** mantener rate limiting (`_throttle()`: ≥ 1 s entre requests consecutivos, global entre threads), scraping solo bajo demanda con frescura por reglas (piso 30 min, techo 24 h, re-scrape tras la pelea programada, refresh manual), y manejo de errores tolerante a cambios de HTML. UFCStats exige resolver un challenge JS (proof-of-work) que `_get` resuelve como lo haría un navegador; es uso personal de bajo volumen — no convertirlo en crawler masivo. La construcción del dataset (`build_fight_dataset.py`, ~3,600 requests una sola vez, con cache reanudable) la autorizó el owner el 2026-11-05; no repetirla sin motivo (lo cacheado no se vuelve a pedir).
- Siempre que cambien los archivos, actualiza este `CLAUDE.md`.
