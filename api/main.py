from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import List, Optional, Dict
import asyncio
import pickle
import pandas as pd
import numpy as np
from datetime import date, datetime, timedelta
import logging
import redis
import json
import os
import threading
from dotenv import load_dotenv
from pathlib import Path
import sys
from starlette.concurrency import run_in_threadpool
from contextlib import asynccontextmanager

# Add scripts directory to path for data_collection
sys.path.append(str(Path(__file__).parent.parent / 'scripts'))

from llm_client import get_llm_client

# Load environment variables
load_dotenv()

# Configurar logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def _float_env(name: str, default: float) -> float:
    value = os.getenv(name)
    if value is None:
        return default
    try:
        return float(value)
    except ValueError:
        logger.warning("Invalid %s=%r; using %s", name, value, default)
        return default


FIGHTER_MAX_AGE_HOURS = _float_env('FIGHTER_MAX_AGE_HOURS', 24.0)
FIGHTER_MIN_RECHECK_MINUTES = _float_env('FIGHTER_MIN_RECHECK_MINUTES', 30.0)

@asynccontextmanager
async def lifespan(_: FastAPI):
    """Cargar modelos y datos antes de aceptar requests"""
    await load_models()
    yield


app = FastAPI(
    title="MMA Fight Prediction API",
    description="API para predicciones de peleas de MMA usando ML + LLM",
    version="1.0.0",
    lifespan=lifespan
)

FRONTEND_DIR = Path(__file__).parent.parent / "frontend"
if FRONTEND_DIR.exists():
    app.mount("/ui", StaticFiles(directory=FRONTEND_DIR, html=True), name="ui")

# CORS para permitir requests desde frontend
app.add_middleware(
    CORSMiddleware,
    # Solo el frontend de dev en :3000 necesita CORS; servido desde /ui es mismo origen
    allow_origins=[o.strip() for o in os.getenv(
        "CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
    ).split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Redis para cache
redis_client = redis.Redis.from_url(
    os.getenv("REDIS_URL", "redis://localhost:6379/0"),
    decode_responses=True,
    socket_connect_timeout=2,
    socket_timeout=2,
)

# Ruta única del CSV de peleadores (la API lo lee al arrancar y lo reescribe en runtime)
CSV_PATH = Path(__file__).parent.parent / 'data' / 'fighters_complete.csv'

# Modelos globales (cargar al inicio)
prediction_model = None
fighter_database = None
llm_client = None
_csv_lock = threading.Lock()

class FightPredictionRequest(BaseModel):
    fighter_a: str
    fighter_b: str
    event_name: Optional[str] = None
    weight_class: Optional[str] = None
    title_fight: bool = False
    include_llm_analysis: bool = True
    force_refresh: bool = False

class FightPredictionResponse(BaseModel):
    fighter_a: str
    fighter_b: str
    probability_a_wins: float
    probability_b_wins: float
    confidence: float
    predicted_winner: str
    key_factors: List[Dict]
    llm_analysis: Optional[str] = None
    timestamp: str

class FighterStatsResponse(BaseModel):
    name: str
    record: str
    stats: Dict
    ranking: Optional[int] = None
    last_updated: Optional[str] = None
    next_fight_date: Optional[str] = None
    data_age_seconds: Optional[float] = None

async def load_models():
    """Cargar modelos y datos al iniciar la aplicación"""
    global prediction_model, fighter_database, llm_client

    try:
        # Get base path (project root directory)
        base_path = Path(__file__).parent.parent

        # Cargar modelo entrenado
        model_path = base_path / 'models' / 'mma_prediction_model.pkl'
        with open(model_path, 'rb') as f:
            prediction_model = pickle.load(f)

        # Cargar base de datos de luchadores
        fighter_database = pd.read_csv(CSV_PATH)

        # Inicializar LLM client
        llm_client = get_llm_client()

        logger.info("Models and data loaded successfully")

    except Exception as e:
        logger.error(f"Error loading models: {e}")
        # En producción: cargar modelos por defecto o desde S3/cloud storage

@app.get("/", tags=["Health"])
async def root():
    """Health check endpoint"""
    return {
        "message": "MMA Prediction API is running",
        "status": "healthy",
        "timestamp": datetime.now().isoformat(),
        "models_loaded": prediction_model is not None,
        "fighters_count": len(fighter_database) if fighter_database is not None else 0
    }

@app.post("/predict", response_model=FightPredictionResponse, tags=["Predictions"])
async def predict_fight(request: FightPredictionRequest):
    """Predecir el resultado de una pelea"""
    
    if prediction_model is None:
        raise HTTPException(status_code=503, detail="Prediction model not loaded")
    
    try:
        # Validar que los luchadores existen
        logger.info(f"Searching for fighter_a: '{request.fighter_a}'")
        logger.info(f"Searching for fighter_b: '{request.fighter_b}'")
        fighter_a_data, fighter_b_data = await asyncio.gather(
            run_in_threadpool(get_fighter_data, request.fighter_a, request.force_refresh),
            run_in_threadpool(get_fighter_data, request.fighter_b, request.force_refresh),
        )

        # Validación detallada
        missing_fighters = []
        if not fighter_a_data:
            missing_fighters.append(request.fighter_a)
            logger.warning(f"Fighter not found in database: '{request.fighter_a}'")
        if not fighter_b_data:
            missing_fighters.append(request.fighter_b)
            logger.warning(f"Fighter not found in database: '{request.fighter_b}'")

        if missing_fighters:
            raise HTTPException(
                status_code=404,
                detail=f"Fighter(s) not found in database: {', '.join(missing_fighters)}. Please check spelling or add fighter to database."
            )

        stamp_a = str(_nan_to_none(fighter_a_data.get('last_updated')) or '')
        stamp_b = str(_nan_to_none(fighter_b_data.get('last_updated')) or '')
        cache_key = _normalize_cache_key(request.fighter_a, request.fighter_b, stamp_a, stamp_b,
                                         request.title_fight, request.include_llm_analysis)
        try:
            # Cliente Redis síncrono: fuera del event loop para que un Redis colgado no congele /search
            cached_result = await run_in_threadpool(redis_client.get, cache_key)
        except redis.RedisError as e:
            logger.warning("Redis cache read failed: %s", e)
            cached_result = None

        if cached_result:
            cached = json.loads(cached_result)
            # El payload cacheado depende del orden a/b del request original;
            # si este request viene con el orden invertido, transformar antes de responder
            if cached['fighter_a'].strip().lower() != request.fighter_a.strip().lower():
                cached = _swap_cached_prediction(cached)
            logger.info(f"Returning cached prediction for {request.fighter_a} vs {request.fighter_b}")
            return FightPredictionResponse(**cached)
        
        # Engineer features
        features = engineer_fight_features(fighter_a_data, fighter_b_data, request)
        
        # Hacer predicción
        probabilities = prediction_model.predict_proba([features])[0]
        
        # Generar análisis LLM si se solicita
        llm_analysis = None
        if request.include_llm_analysis:
            llm_analysis = await generate_llm_analysis(
                fighter_a_data, fighter_b_data, probabilities
            )
        
        # Crear respuesta
        response = FightPredictionResponse(
            fighter_a=request.fighter_a,
            fighter_b=request.fighter_b,
            probability_a_wins=float(probabilities[1]),
            probability_b_wins=float(probabilities[0]),
            confidence=float(max(probabilities)),
            predicted_winner=request.fighter_a if probabilities[1] > 0.5 else request.fighter_b,
            key_factors=get_key_factors(features, fighter_a_data, fighter_b_data),
            llm_analysis=llm_analysis,
            timestamp=datetime.now().isoformat()
        )
        
        # Cache result for 1 hour
        try:
            await run_in_threadpool(redis_client.setex, cache_key, 3600, response.model_dump_json())
        except redis.RedisError as e:
            logger.warning("Redis cache write failed: %s", e)
        
        logger.info(f"Generated prediction for {request.fighter_a} vs {request.fighter_b}")
        return response
        
    except HTTPException:
        # Re-raise HTTP exceptions (404, etc.) sin modificar
        raise
    except Exception as e:
        logger.error(f"Error making prediction: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error making prediction: {str(e)}")

@app.get("/fighter/{fighter_name}", response_model=FighterStatsResponse, tags=["Fighters"])
async def get_fighter_stats(fighter_name: str, refresh: bool = False):
    """Obtener estadísticas completas de un luchador"""
    
    fighter_data = await run_in_threadpool(get_fighter_data, fighter_name, refresh)
    
    if not fighter_data:
        raise HTTPException(status_code=404, detail=f"Fighter '{fighter_name}' not found")
    
    # Calcular record
    record = f"{fighter_data.get('wins', 0)}-{fighter_data.get('losses', 0)}-{fighter_data.get('draws', 0)}"

    # Ranking desde el CSV (columna puede venir NaN)
    ranking_value = _nan_to_none(fighter_data.get('ranking'))
    ranking = int(ranking_value) if ranking_value is not None else None

    last_updated = _nan_to_none(fighter_data.get('last_updated'))
    updated_at = _parse_last_updated(last_updated)
    data_age_seconds = (datetime.now() - updated_at).total_seconds() if updated_at else None

    return FighterStatsResponse(
        name=fighter_data['name'],
        record=record,
        stats=_sanitize_csv_record(fighter_data),
        ranking=ranking,
        last_updated=last_updated,
        next_fight_date=_nan_to_none(fighter_data.get('next_fight_date')),
        data_age_seconds=data_age_seconds,
    )

@app.get("/search/fighters/{query}", tags=["Search"])
async def search_fighters(query: str, limit: int = 10):
    """Buscar luchadores por nombre"""
    
    if fighter_database is None:
        raise HTTPException(status_code=503, detail="Fighter database not loaded")

    q = query.strip()
    if not q:
        return {'query': query, 'results': [], 'count': 0}
    
    # Búsqueda fuzzy por nombre
    matches = fighter_database[
        fighter_database['name'].str.contains(q, case=False, na=False, regex=False)
    ].head(limit)
    
    results = []
    for _, fighter in matches.iterrows():
        results.append(_sanitize_csv_record({
            'name': fighter['name'],
            'record': f"{fighter.get('wins', 0)}-{fighter.get('losses', 0)}-{fighter.get('draws', 0)}",
            'weight_class': fighter.get('weight_class', 'Unknown'),
            'ranking': fighter.get('ranking', None)
        }))
    
    return {
        'query': query,
        'results': results,
        'count': len(results)
    }

@app.get("/health/llm", tags=["Health"])
async def llm_health_check():
    """Verificar estado de los proveedores LLM"""

    if llm_client is None:
        raise HTTPException(status_code=503, detail="LLM client not initialized")

    health_status = await llm_client.health_check()

    return {
        "status": "healthy" if health_status else "degraded",
        "providers": health_status,
        "timestamp": datetime.now().isoformat()
    }

# Funciones auxiliares

def _normalize_cache_key(fighter_a: str, fighter_b: str, stamp_a: str = '', stamp_b: str = '',
                         title_fight: bool = False, include_llm_analysis: bool = True) -> str:
    """Cache key independiente del orden a/b, ligada a la versión de ambos datos (last_updated)
    y a las opciones del request que cambian la respuesta (title_fight es una feature del modelo;
    include_llm_analysis decide si llm_analysis viene o es null)."""
    pairs = sorted([(fighter_a.strip().lower(), stamp_a), (fighter_b.strip().lower(), stamp_b)])
    return (f"prediction:{pairs[0][0]}:{pairs[1][0]}:{pairs[0][1]}:{pairs[1][1]}"
            f":title={int(bool(title_fight))}:llm={int(bool(include_llm_analysis))}")


def _swap_cached_prediction(cached: Dict) -> Dict:
    """Invertir la perspectiva a/b de una predicción cacheada.

    El payload cacheado guarda probability_a_wins relativa al fighter_a del
    request original; si el request actual trae los peleadores en orden
    inverso, hay que intercambiar nombres y probabilidades, y negar los
    key_factors (son diferencias a-b). predicted_winner y confidence no
    dependen del orden.
    """
    swapped = dict(cached)
    swapped['fighter_a'], swapped['fighter_b'] = cached['fighter_b'], cached['fighter_a']
    swapped['probability_a_wins'], swapped['probability_b_wins'] = (
        cached['probability_b_wins'], cached['probability_a_wins']
    )
    swapped['key_factors'] = [
        {**factor, 'value': -factor['value']} for factor in cached.get('key_factors', [])
    ]
    return swapped


def _nan_to_none(value):
    """NaN de pandas -> None (JSON no admite NaN)"""
    if isinstance(value, float) and np.isnan(value):
        return None
    return value


def _sanitize_csv_record(record: Dict) -> Dict:
    """Sanitizar un dict construido desde una fila del CSV: NaN -> None"""
    return {key: _nan_to_none(value) for key, value in record.items()}


def get_fighter_data(fighter_name: str, force_refresh: bool = False) -> Optional[Dict]:
    """Obtener datos de un luchador, reconsultando UFCStats cuando haga falta."""
    global fighter_database

    if fighter_database is None:
        return None

    # 1. Buscar en CSV (cache local)
    fighter = _search_in_database(fighter_name)

    reason = ('not found' if not fighter else
              'forced refresh' if force_refresh else
              'stale' if not _is_data_fresh(fighter) else None)
    if reason is None:
        logger.info("Using cached data for '%s' (fresh)", fighter_name)
        return fighter

    logger.info("Fighter '%s' %s, attempting web scraping...", fighter_name, reason)
    try:
        from data_collection import MMADataCollector

        collector = MMADataCollector()
        fresh_data = collector.search_and_scrape_fighter(fighter_name)

        if fresh_data:
            logger.info(f"Successfully scraped data for '{fighter_name}'")
            with _csv_lock:
                # 4. Actualizar/agregar al CSV
                _update_or_add_to_csv(fresh_data)
                # 5. Recargar fighter_database en memoria
                _reload_fighter_database()
            # 6. Retornar datos frescos por el nombre canónico de UFCStats (match exacto garantizado)
            return _search_in_database(fresh_data['name'])
        else:
            logger.warning(f"Web scraping failed for '{fighter_name}'")

    except Exception as e:
        logger.error(f"Error during web scraping: {e}", exc_info=True)

    # 7. Fallback: retornar datos viejos si scraping falla
    if fighter:
        logger.warning(f"Using stale data for '{fighter_name}' (scraping failed)")

    return fighter


def _search_in_database(fighter_name: str) -> Optional[Dict]:
    """Búsqueda exacta y fuzzy en fighter_database"""
    if fighter_database is None:
        return None

    q = fighter_name.strip()
    if not q:
        return None

    # Búsqueda exacta primero
    exact_match = fighter_database[fighter_database['name'] == q]

    if not exact_match.empty:
        return exact_match.iloc[0].to_dict()

    exact_match = fighter_database[
        fighter_database['name'].str.strip().str.lower() == q.lower()
    ]

    if not exact_match.empty:
        return exact_match.iloc[0].to_dict()

    # Búsqueda fuzzy: solo si el substring identifica a UN peleador
    # ("Silva" con Natalia Silva y Jean Silva en el CSV -> None, nunca la primera fila en silencio)
    fuzzy_match = fighter_database[
        fighter_database['name'].str.contains(q, case=False, na=False, regex=False)
    ]

    if len(fuzzy_match) == 1:
        return fuzzy_match.iloc[0].to_dict()
    if len(fuzzy_match) > 1:
        logger.warning("Ambiguous fighter query '%s': %d matches in CSV (%s)", q, len(fuzzy_match),
                       ', '.join(fuzzy_match['name'].head(5)))
    return None


def _parse_last_updated(value) -> Optional[datetime]:
    """last_updated del CSV -> datetime naive en hora local del servidor (o None).
    Todo el sistema compara contra datetime.now() (naive): un ISO con zona se convierte
    a hora local y se le quita el tzinfo en vez de romper la resta con TypeError."""
    value = _nan_to_none(value)
    try:
        if isinstance(value, str):
            value = datetime.fromisoformat(value)
        if isinstance(value, datetime):
            if value.tzinfo is not None:
                value = value.astimezone().replace(tzinfo=None)
            return value
    except ValueError:
        pass
    return None


def _is_data_fresh(fighter: Dict) -> bool:
    """Verificar antigüedad y si ya pasó la próxima pelea registrada."""
    last_updated = _parse_last_updated(fighter.get('last_updated'))
    if last_updated is None:
        return False

    try:
        age = datetime.now() - last_updated
    except TypeError:
        logger.warning("Could not compare last_updated for %s", fighter.get('name'))
        return False

    if age < timedelta(0):
        # CSV escrito por otro host/zona horaria (p. ej. homelab en UTC leído en hora local):
        # no se puede razonar sobre su edad, mejor re-leer UFCStats que fiarse del piso.
        logger.info("%s has last_updated in the future (%s): treating as stale", fighter.get('name'), last_updated)
        return False

    if age < timedelta(minutes=FIGHTER_MIN_RECHECK_MINUTES):
        return True

    next_fight_date = _nan_to_none(fighter.get('next_fight_date'))
    if isinstance(next_fight_date, str):
        try:
            fight_date = date.fromisoformat(next_fight_date)
        except ValueError:
            fight_date = None
        if fight_date is not None and fight_date < date.today():
            logger.info("%s fought on %s after last update: stale", fighter.get('name'), fight_date)
            return False

    return age < timedelta(hours=FIGHTER_MAX_AGE_HOURS)


def _update_or_add_to_csv(fighter_data: Dict):
    """Actualizar o agregar peleador al CSV con timestamp"""
    global fighter_database

    csv_path = CSV_PATH

    # Agregar timestamp
    fighter_data['last_updated'] = datetime.now().isoformat()

    # Leer CSV actual. Todo como object: pandas 3 no hace upcast y un string en una columna
    # toda vacía (float64 inferido, p. ej. next_fight_date) lanzaría TypeError.
    df = pd.read_csv(csv_path, dtype=object)
    if 'next_fight_date' not in df.columns:
        df['next_fight_date'] = None

    # Verificar si ya existe
    existing_index = df[df['name'] == fighter_data['name']].index

    if not existing_index.empty:
        # Actualizar fila existente. Listas/dicts (fight_history) van como str: asignar una lista
        # con df.loc lanza "Must have equal len keys and value" y dejaba al peleador stale para siempre.
        for key, value in fighter_data.items():
            if key in df.columns:
                if isinstance(value, (list, dict)):
                    value = str(value)
                df.at[existing_index[0], key] = value
        logger.info(f"Updated existing fighter: {fighter_data['name']}")
    else:
        # Agregar nueva fila
        new_row = pd.DataFrame([{k: v for k, v in fighter_data.items() if k in df.columns}])
        df = pd.concat([df, new_row], ignore_index=True)
        logger.info(f"Added new fighter: {fighter_data['name']}")

    # Guardar CSV
    tmp = csv_path.with_name(csv_path.name + '.tmp')
    df.to_csv(tmp, index=False)
    os.replace(tmp, csv_path)


def _reload_fighter_database():
    """Recargar fighter_database en memoria desde CSV"""
    global fighter_database

    try:
        fighter_database = pd.read_csv(CSV_PATH)
        logger.info(f"Reloaded fighter_database: {len(fighter_database)} fighters")
    except Exception as e:
        logger.error(f"Failed to reload fighter_database: {e}", exc_info=True)

def engineer_fight_features(fighter_a_data: Dict, fighter_b_data: Dict, request: FightPredictionRequest) -> List[float]:
    """Generar features para el modelo ML con manejo robusto de valores None/NaN"""

    def safe_get(data: Dict, key: str, default: float) -> float:
        """Obtener valor con manejo de None/NaN"""
        value = data.get(key, default)
        if value is None or (isinstance(value, float) and np.isnan(value)):
            return default
        try:
            return float(value)
        except (ValueError, TypeError):
            logger.warning(f"Could not convert {key}={value} to float, using default {default}")
            return default

    features = []

    # Diferencias físicas
    height_a = safe_get(fighter_a_data, 'height', 180)
    height_b = safe_get(fighter_b_data, 'height', 180)
    features.append(height_a - height_b)

    reach_a = safe_get(fighter_a_data, 'reach', 180)
    reach_b = safe_get(fighter_b_data, 'reach', 180)
    features.append(reach_a - reach_b)

    age_a = safe_get(fighter_a_data, 'age', 30)
    age_b = safe_get(fighter_b_data, 'age', 30)
    features.append(age_a - age_b)

    # Diferencias de record
    wins_a = safe_get(fighter_a_data, 'wins', 0)
    losses_a = safe_get(fighter_a_data, 'losses', 0)
    wins_b = safe_get(fighter_b_data, 'wins', 0)
    losses_b = safe_get(fighter_b_data, 'losses', 0)

    total_fights_a = wins_a + losses_a
    total_fights_b = wins_b + losses_b

    win_rate_a = wins_a / max(total_fights_a, 1)
    win_rate_b = wins_b / max(total_fights_b, 1)

    features.append(win_rate_a - win_rate_b)
    features.append(total_fights_a - total_fights_b)

    # Estadísticas de striking
    striking_acc_a = safe_get(fighter_a_data, 'striking_accuracy', 50)
    striking_acc_b = safe_get(fighter_b_data, 'striking_accuracy', 50)
    features.append(striking_acc_a - striking_acc_b)

    striking_def_a = safe_get(fighter_a_data, 'striking_defense', 50)
    striking_def_b = safe_get(fighter_b_data, 'striking_defense', 50)
    features.append(striking_def_a - striking_def_b)

    # Estadísticas de grappling
    td_acc_a = safe_get(fighter_a_data, 'takedown_accuracy', 30)
    td_acc_b = safe_get(fighter_b_data, 'takedown_accuracy', 30)
    features.append(td_acc_a - td_acc_b)

    td_def_a = safe_get(fighter_a_data, 'takedown_defense', 70)
    td_def_b = safe_get(fighter_b_data, 'takedown_defense', 70)
    features.append(td_def_a - td_def_b)

    # Contexto de la pelea
    features.append(1.0 if request.title_fight else 0.0)

    # Asegurar que tenemos el número correcto de features
    while len(features) < 16:  # Ajustar según modelo
        features.append(0.0)

    logger.debug(f"Engineered {len(features)} features: {features[:3]}... (showing first 3)")

    return features[:16]

async def generate_llm_analysis(fighter_a_data: Dict, fighter_b_data: Dict, probabilities: np.ndarray) -> str:
    """Generar análisis usando LLM con fallback OpenAI -> Ollama"""

    try:
        # Construir prompt detallado
        prompt = f"""Analiza esta pelea de MMA basándote en los datos y predicción del modelo ML:

**{fighter_a_data['name']}**
- Record: {fighter_a_data.get('wins', 0)}-{fighter_a_data.get('losses', 0)}-{fighter_a_data.get('draws', 0)}
- Altura: {fighter_a_data.get('height', 'N/A')}cm, Alcance: {fighter_a_data.get('reach', 'N/A')}cm
- Edad: {fighter_a_data.get('age', 'N/A')} años

**{fighter_b_data['name']}**
- Record: {fighter_b_data.get('wins', 0)}-{fighter_b_data.get('losses', 0)}-{fighter_b_data.get('draws', 0)}
- Altura: {fighter_b_data.get('height', 'N/A')}cm, Alcance: {fighter_b_data.get('reach', 'N/A')}cm
- Edad: {fighter_b_data.get('age', 'N/A')} años

**Predicción del modelo ML:** {probabilities[1]:.1%} para {fighter_a_data['name']} vs {probabilities[0]:.1%} para {fighter_b_data['name']}

IMPORTANTE: Escribe un análisis de MÁXIMO 700 palabras, asegurándote de completar todos tus párrafos y pensamientos de forma coherente. No dejes frases a la mitad.

El análisis debe incluir 2-3 párrafos bien estructurados que cubran:
1. Ventajas/desventajas clave de cada peleador
2. Factores críticos del matchup (físicos, técnicos, estilos)
3. Escenarios de victoria más probables
4. Tu evaluación de la predicción del modelo

Sé específico y técnico usando tu conocimiento de MMA. IMPORTANTE: Termina el análisis con una conclusión completa, no cortes a la mitad de una frase."""

        system_prompt = "Eres un analista experto en MMA con profundo conocimiento técnico de striking, grappling, y estrategias de combate. Siempre completas tus análisis de forma coherente sin dejar frases incompletas."

        # Usar LLM client con fallback automático
        response = await llm_client.generate(
            prompt=prompt,
            system_prompt=system_prompt,
            max_tokens=800,
            temperature=0.7
        )

        # Log metadata
        logger.info(
            f"LLM analysis generated using {response.provider.value} "
            f"({response.model}) in {response.latency_ms}ms "
            f"(fallback: {response.fallback_used})"
        )

        return response.content

    except Exception as e:
        logger.error(f"Error generating LLM analysis: {e}", exc_info=True)
        return "Análisis LLM no disponible temporalmente debido a un error técnico."

def get_key_factors(features: List[float], fighter_a_data: Dict, fighter_b_data: Dict) -> List[Dict]:
    """Identificar factores clave de la predicción"""
    
    feature_names = [
        "height_difference", "reach_difference", "age_difference", 
        "win_rate_difference", "experience_difference", "striking_accuracy_diff",
        "striking_defense_diff", "takedown_accuracy_diff", "takedown_defense_diff",
        "title_fight_factor"
    ]
    
    key_factors = []
    
    for i, (name, value) in enumerate(zip(feature_names, features)):
        if abs(value) > 0.1:  # Solo factores significativos
            key_factors.append({
                "factor": name.replace("_", " ").title(),
                "value": round(float(value), 3),
                "impact": "high" if abs(value) > 1.0 else "medium"
            })
    
    return sorted(key_factors, key=lambda x: abs(x["value"]), reverse=True)[:5]

if __name__ == "__main__":
    import uvicorn
    import os
    
    # En desarrollo con reload
    if "--reload" in sys.argv or os.getenv("DEBUG"):
        uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
    else:
        # En producción sin reload
        uvicorn.run(app, host="0.0.0.0", port=8000, reload=False)
