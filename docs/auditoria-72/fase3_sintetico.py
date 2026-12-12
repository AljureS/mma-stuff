"""Fase 3 — caracterizaciones sintéticas. NINGUNA de estas cifras es accuracy sobre peleas de MMA.

A) Inspección del modelo en producción (models/mma_prediction_model.pkl) con xgboost 1.7.6.
B) Ese .pkl evaluado con datos nuevos del MISMO generador con que se entrenó
   (scripts/setup_dev_data.py:14-15: X ~ N(0, I_16), y = 1[x0 + x3 > 0]).
   La semilla es nuestra: el script original no fija la de numpy, así que su set de
   entrenamiento exacto no se puede recuperar.
C) MMAPredictor.train_model de api/ml_system.py (8256f47; sin cambios hasta su borrado),
   corrido tal cual sobre los datos de su propio main() (:307-311: features N(0,1) y
   etiquetas al azar), con K semillas. Además se mide la accuracy en un holdout independiente
   para aislar el sesgo del early stopping sobre el test (eval_set=[(X_test, y_test)], :169-174).
   No se ejecuta main() (también llamaría a predict_fight con datos inventados).

Uso (desde la raíz del repo):  venv/bin/python -I -B docs/auditoria-72/fase3_sintetico.py
Solo lectura sobre el repo; escribe en reconstruido/ y resultados/ de su propia carpeta.
"""
import contextlib
import hashlib
import importlib.util
import io
import json
import pickle
import subprocess
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn
from sklearn.model_selection import train_test_split
import xgboost as xgb
from scipy import stats

AUDIT = Path(__file__).resolve().parent  # carpeta de la auditoría
ROOT = Path(subprocess.run(['git', '-C', str(AUDIT), 'rev-parse', '--show-toplevel'],
                           check=True, capture_output=True, text=True).stdout.strip())


def cargar_por_ruta(nombre, ruta):
    spec = importlib.util.spec_from_file_location(nombre, ruta)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


M = cargar_por_ruta('metricas', AUDIT / 'metricas.py')

SEED_B = 20261012          # semilla propia para el holdout sintético de B
N_B = 100_000
K_C = 200                  # semillas para C (np.random.seed(s), s = 0..K_C-1)
N_HOLDOUT_C = 10_000       # holdout independiente por corrida en C


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def git(*args):
    return subprocess.run(['git', '-C', str(ROOT), *args], check=True, capture_output=True, text=True).stdout


resultado = {
    'versiones': {'numpy': np.__version__, 'pandas': pd.__version__, 'scikit-learn': sklearn.__version__,
                  'xgboost': xgb.__version__},
    'head': git('rev-parse', 'HEAD').strip(),
}

# ---------------------------------------------------------------- A) inspección del .pkl
pkl_path = ROOT / 'models' / 'mma_prediction_model.pkl'
with open(pkl_path, 'rb') as f:
    modelo = pickle.load(f)
booster = modelo.get_booster()
gain = booster.get_score(importance_type='total_gain')
total_gain = sum(gain.values())
resultado['A_pkl'] = {
    'ruta': 'models/mma_prediction_model.pkl',
    'sha256': sha256(pkl_path),
    'git_blob': git('hash-object', str(pkl_path)).strip(),
    'clase': type(modelo).__name__,
    'n_arboles': len(booster.get_dump()),
    'n_features': booster.num_features(),
    'params': {k: modelo.get_params()[k] for k in ('n_estimators', 'learning_rate', 'max_depth', 'random_state')},
    'splits_por_feature': booster.get_score(importance_type='weight'),
    'ganancia_total_por_feature': {k: round(v, 3) for k, v in gain.items()},
    'fraccion_ganancia_f0_f3': (gain.get('f0', 0) + gain.get('f3', 0)) / total_gain,
}

# ------------------------------------------------- B) .pkl sobre su propio generador sintético
rs = np.random.RandomState(SEED_B)
Xb = rs.randn(N_B, 16)
yb = (Xb[:, 0] + Xb[:, 3] > 0).astype(int)
pb = modelo.predict_proba(Xb)[:, 1]
predb = modelo.predict(Xb)
resultado['B_pkl_en_generador_sintetico'] = {
    'advertencia': 'Tarea sintética y = 1[x0 + x3 > 0] con X ~ N(0, I). NO es accuracy de MMA.',
    'seed': SEED_B,
    'balance_clase_1': float(yb.mean()),
    **M.resumen_probabilistico(yb, pb, predb),
}

# ------------------------------------- C) ml_system.train_model re-ejecutado sobre su propio ruido
src_8256 = git('show', '8256f47:api/ml_system.py')
blob_8256 = git('rev-parse', '8256f47:api/ml_system.py').strip()
blob_cafb = git('rev-parse', 'cafb8e8:api/ml_system.py').strip()
reconstruido = AUDIT / 'reconstruido' / 'ml_system_8256f47.py'
reconstruido.write_text(src_8256)
ml_system = cargar_por_ruta('ml_system_8256f47', reconstruido)

corridas = []
aviso_xgb = None
t0 = time.time()
for s in range(K_C):
    predictor = ml_system.MMAPredictor()
    np.random.seed(s)  # el main() original no fija semilla; la fijamos para que sea reproducible
    training_data = pd.DataFrame({
        **{col: np.random.randn(1000) for col in predictor.feature_columns},
        'winner': np.random.choice([0, 1], 1000),
    })
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter('always')
        with contextlib.redirect_stdout(io.StringIO()):
            r = predictor.train_model(training_data)
        if aviso_xgb is None and w:
            aviso_xgb = str(w[0].message)[:200]
    # Mismo split que train_model (ml_system.py:155) para sacar log-loss/Brier/AUC del test original
    _, X_test, _, y_test = train_test_split(training_data[predictor.feature_columns], training_data['winner'],
                                            test_size=0.2, random_state=42)
    p_test = predictor.prediction_model.predict_proba(X_test)[:, 1]
    m_test = M.resumen_probabilistico(y_test.values, p_test, predictor.prediction_model.predict(X_test))
    assert abs(m_test['accuracy'] - float(r['test_accuracy'])) < 1e-12, 'el split reproducido no coincide'
    rh = np.random.RandomState(1_000_000 + s)
    Xh = pd.DataFrame(rh.randn(N_HOLDOUT_C, 16), columns=predictor.feature_columns)
    yh = rh.choice([0, 1], N_HOLDOUT_C)
    acc_holdout = float((predictor.prediction_model.predict(Xh) == yh).mean())
    corridas.append({'seed': s, 'train_accuracy': float(r['train_accuracy']), 'test_accuracy': float(r['test_accuracy']),
                     'test_log_loss': m_test['log_loss'], 'test_brier': m_test['brier'], 'test_auc': m_test['roc_auc'],
                     'holdout_independiente_accuracy': acc_holdout,
                     'best_iteration': int(predictor.prediction_model.best_iteration)})
dur = time.time() - t0

tests = np.array([c['test_accuracy'] for c in corridas])
holds = np.array([c['holdout_independiente_accuracy'] for c in corridas])
trains = np.array([c['train_accuracy'] for c in corridas])
n_test = 200  # train_test_split(test_size=0.2) sobre 1000 filas
resultado['C_ml_system_ruido'] = {
    'advertencia': 'Etiquetas aleatorias: el techo teórico es 50 %. NO es accuracy de MMA.',
    'fuente': '8256f47:api/ml_system.py (blob %s; idéntico en cafb8e8: %s)' % (blob_8256, blob_8256 == blob_cafb),
    'copia_reconstruida': str(reconstruido.relative_to(ROOT)),
    'K': K_C, 'n_train': 800, 'n_test': n_test, 'duracion_s': round(dur, 1),
    'aviso_xgboost': aviso_xgb,
    'test_accuracy': {'media': float(tests.mean()), 'sd': float(tests.std(ddof=1)), 'min': float(tests.min()),
                      'p50': float(np.median(tests)), 'max': float(tests.max()),
                      'corridas_con_test_acc_>=_0.72': int((tests >= 0.72).sum())},
    'holdout_independiente_accuracy': {'media': float(holds.mean()), 'sd': float(holds.std(ddof=1))},
    'sesgo_early_stopping_en_test': {'media_test_menos_holdout': float((tests - holds).mean()),
                                     'ic95_t': list(stats.t.interval(0.95, K_C - 1, loc=float((tests - holds).mean()),
                                                                     scale=float((tests - holds).std(ddof=1) / np.sqrt(K_C))))},
    'train_accuracy': {'media': float(trains.mean())},
    'test_log_loss_brier_auc': {k: {'media': float(np.mean([c[k] for c in corridas])),
                                    'sd': float(np.std([c[k] for c in corridas], ddof=1))}
                                for k in ('test_log_loss', 'test_brier', 'test_auc')},
    'P(acc>=0.72 | n=200, p=0.5)': float(stats.binom.sf(143, n_test, 0.5)),
    'corridas': corridas,
}

out = AUDIT / 'resultados' / 'fase3_sintetico.json'
out.write_text(json.dumps(resultado, indent=2, ensure_ascii=False))

# ---------------------------------------------------------------- resumen legible
a, b, c = resultado['A_pkl'], resultado['B_pkl_en_generador_sintetico'], resultado['C_ml_system_ruido']
print('versiones:', resultado['versiones'], '| HEAD', resultado['head'][:7])
print('\n[A] .pkl en producción: sha256 %s  blob %s' % (a['sha256'][:16], a['git_blob'][:7]))
print('    %s, %d árboles, %d features, params %s' % (a['clase'], a['n_arboles'], a['n_features'], a['params']))
print('    fracción de la ganancia total en f0 (height_diff) + f3 (win_rate_diff): %.4f' % a['fraccion_ganancia_f0_f3'])
print('\n[B] .pkl sobre su generador sintético (seed %d, n=%d) — NO es MMA:' % (SEED_B, b['n']))
print('    accuracy %.4f IC95 [%.4f, %.4f] | log-loss %.4f | Brier %.4f | AUC %.4f | balance %.4f'
      % (b['accuracy'], *b['ic95_wilson'], b['log_loss'], b['brier'], b['roc_auc'], b['balance_clase_1']))
print('\n[C] ml_system.train_model sobre etiquetas aleatorias, K=%d semillas, n_test=%d (%.1f s) — NO es MMA:'
      % (c['K'], c['n_test'], c['duracion_s']))
print('    test accuracy: media %.4f, sd %.4f, min %.3f, mediana %.3f, max %.3f; corridas >= 0.72: %d'
      % (c['test_accuracy']['media'], c['test_accuracy']['sd'], c['test_accuracy']['min'], c['test_accuracy']['p50'],
         c['test_accuracy']['max'], c['test_accuracy']['corridas_con_test_acc_>=_0.72']))
print('    holdout independiente: media %.4f, sd %.4f' % (c['holdout_independiente_accuracy']['media'],
                                                       c['holdout_independiente_accuracy']['sd']))
print('    sesgo por early stopping en test (test − holdout): %.4f, IC95 [%.4f, %.4f]'
      % (c['sesgo_early_stopping_en_test']['media_test_menos_holdout'], *c['sesgo_early_stopping_en_test']['ic95_t']))
print('    train accuracy media: %.4f' % c['train_accuracy']['media'])
t = c['test_log_loss_brier_auc']
print('    test log-loss media %.4f (sd %.4f) | Brier media %.4f (sd %.4f) | AUC media %.4f (sd %.4f)'
      % (t['test_log_loss']['media'], t['test_log_loss']['sd'], t['test_brier']['media'], t['test_brier']['sd'],
         t['test_auc']['media'], t['test_auc']['sd']))
print('    P(acc >= 0.72 | n=200, p=0.5) = %.3e' % c['P(acc>=0.72 | n=200, p=0.5)'])
print('    aviso xgboost:', c['aviso_xgboost'])
print('\nJSON completo:', out.relative_to(ROOT))
