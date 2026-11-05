"""Entrena y evalúa un modelo UFC sin información posterior a cada pelea."""
import argparse
import hashlib
import json
import math
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import scipy
import sklearn
import xgboost
from scipy import stats
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

from fight_features import FEATURE_COLUMNS, build_fight_features, orient

SEED = 20261014
BOOTSTRAP_SEED = 20261012
Z95 = 1.959963984540054
REPORT = Path(__file__).resolve().parent.parent / 'docs/evaluacion-real/REPORTE.md'


# Copia literal de docs/auditoria-72/metricas.py, disponible en el checkout principal.
def wilson(k, n, z=Z95):
    """IC de Wilson para una proporción k/n."""
    if n == 0:
        return [float('nan'), float('nan')]
    p = k / n
    denom = 1 + z ** 2 / n
    center = (p + z ** 2 / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z ** 2 / (4 * n ** 2)) / denom
    return [center - half, center + half]


def accuracy_con_ic(y, pred):
    y = np.asarray(y, dtype=int)
    pred = np.asarray(pred, dtype=int)
    k = int((pred == y).sum())
    n = int(len(y))
    return {'n': n, 'aciertos': k, 'accuracy': k / n if n else float('nan'), 'ic95_wilson': wilson(k, n)}


def resumen_probabilistico(y, p, pred=None):
    """Accuracy (+ IC de Wilson), log-loss, Brier y ROC-AUC para probabilidades p = P(y=1)."""
    y = np.asarray(y, dtype=int)
    p = np.asarray(p, dtype=float)
    if pred is None:
        pred = (p > 0.5).astype(int)
    out = accuracy_con_ic(y, pred)
    out['log_loss'] = float(log_loss(y, np.clip(p, 1e-15, 1 - 1e-15), labels=[0, 1]))
    out['brier'] = float(np.mean((p - y) ** 2))
    out['roc_auc'] = float(roc_auc_score(y, p)) if len(set(y.tolist())) == 2 else None
    return out


def bootstrap_diferencia(acierto_a, acierto_b, B=10000, seed=0):
    """Diferencia de accuracy pareada (a − b) con IC 95 % bootstrap percentil (remuestreo de peleas)."""
    a = np.asarray(acierto_a, dtype=float)
    b = np.asarray(acierto_b, dtype=float)
    n = len(a)
    rng = np.random.RandomState(seed)
    idx = rng.randint(0, n, size=(B, n))
    d = a[idx].mean(axis=1) - b[idx].mean(axis=1)
    return {'diferencia': float(a.mean() - b.mean()),
            'ic95_bootstrap': [float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))],
            'B': B, 'seed': seed}


def mcnemar_exacto(acierto_a, acierto_b):
    """McNemar exacto (binomial sobre los pares discordantes), dos colas."""
    a = np.asarray(acierto_a, dtype=int)
    b = np.asarray(acierto_b, dtype=int)
    solo_a = int(((a == 1) & (b == 0)).sum())
    solo_b = int(((a == 0) & (b == 1)).sum())
    p = stats.binomtest(solo_a, solo_a + solo_b, 0.5).pvalue if solo_a + solo_b > 0 else 1.0
    return {'solo_a_acierta': solo_a, 'solo_b_acierta': solo_b, 'p_valor_exacto': float(p)}


def bootstrap_por_fecha(acierto, fechas, B=10000, seed=BOOTSTRAP_SEED):
    """IC 95 % de la accuracy remuestreando noches de evento completas: las peleas de una misma noche (y los
    peleadores repetidos) no son independientes, supuesto que Wilson y el bootstrap por pelea sí hacen."""
    frame = pd.DataFrame({'c': np.asarray(acierto, dtype=float), 'd': np.asarray(fechas)})
    grupos = [g['c'].to_numpy() for _, g in frame.groupby('d')]
    rng = np.random.RandomState(seed)
    k = len(grupos)
    accs = [np.concatenate([grupos[i] for i in rng.randint(0, k, k)]).mean() for _ in range(B)]
    return {'ic95': [float(np.percentile(accs, 2.5)), float(np.percentile(accs, 97.5))], 'B': B, 'seed': seed,
            'grupos': k}


def _sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def temporal_split(data):
    """Cortes de fecha completos, aproximando 60/20/20 por número de peleas."""
    dates = sorted(data['event_date'].unique())
    if len(dates) < 3:
        raise ValueError('Se requieren al menos tres fechas con peleas válidas')
    n = len(data)
    # Una fecha completa se asigna a una sola partición.
    test_date = data.iloc[max(0, n - math.ceil(n * 0.2))]['event_date']
    before_test = data[data.event_date < test_date]
    if len(before_test) == 0:
        raise ValueError('No queda train/validación antes del corte de test')
    val_date = before_test.iloc[max(0, len(before_test) - math.ceil(n * 0.2))]['event_date']
    train = data[data.event_date < val_date].copy()
    valid = data[(data.event_date >= val_date) & (data.event_date < test_date)].copy()
    test = data[data.event_date >= test_date].copy()
    if min(len(train), len(valid), len(test)) == 0:
        raise ValueError('El split temporal dejó una partición vacía')
    return train, valid, test


def calibration(y, p):
    bins = np.minimum((np.asarray(p) * 10).astype(int), 9)
    return [{'bin': i + 1, 'desde': i / 10, 'hasta': (i + 1) / 10,
             'n': int((bins == i).sum()),
             'p_media': float(np.mean(np.asarray(p)[bins == i])) if (bins == i).any() else None,
             'frecuencia_observada': float(np.mean(np.asarray(y)[bins == i])) if (bins == i).any() else None}
            for i in range(10)]


def _baseline_side(frame, field, prefer='higher'):
    a = pd.to_numeric(frame[f'a_{field}'], errors='coerce').to_numpy(dtype=float)
    b = pd.to_numeric(frame[f'b_{field}'], errors='coerce').to_numpy(dtype=float)
    # Un dato conocido gana frente a uno ausente; empate favorece A.
    if prefer == 'lower':
        return np.where(np.isnan(a), np.isnan(b), np.where(np.isnan(b), True, a <= b)).astype(int)
    return np.where(np.isnan(a), np.isnan(b), np.where(np.isnan(b), True, a >= b)).astype(int)


def baseline_predictions(test, train):
    majority = int(train.label.mean() >= 0.5)
    return {'siempre_f1': np.ones(len(test), dtype=int),
            'clase_mayoritaria': np.full(len(test), majority, dtype=int),
            'mejor_win_rate_smooth': _baseline_side(test, 'win_rate_smooth'),
            'mas_victorias_ufc': _baseline_side(test, 'ufc_wins'),
            'mas_joven': _baseline_side(test, 'age_at_fight', 'lower'),
            'mayor_racha': _baseline_side(test, 'streak'),
            'mayor_alcance': _baseline_side(test, 'reach_cm')}


def _range(frame):
    return {'desde': str(frame.event_date.min()), 'hasta': str(frame.event_date.max()), 'n': len(frame)}


def _balanced_swaps(n, rng):
    """Invierte una mitad aleatoria exacta (±1 cuando n es impar)."""
    mask = np.zeros(n, dtype=bool)
    mask[rng.permutation(n)[:n // 2]] = True
    return mask


def _pct(x):
    return '—' if x is None else f'{100 * x:.2f} %'


def _num(x):
    return '—' if x is None else f'{x:.4f}'


def _report(metrics, report_path=REPORT):
    x = metrics['test']['xgboost']
    total = metrics['conteos']
    lines = [
        '# Evaluación real del modelo UFC', '',
        f"**Conclusión:** Con {metrics['fuentes']['fights']}, XGBoost acertó {x['aciertos']}/{x['n']} peleas de test ({_pct(x['accuracy'])}; IC 95 % de Wilson {_pct(x['ic95_wilson'][0])}–{_pct(x['ic95_wilson'][1])}). Es una medición temporal sobre peleas UFC; el modelo anterior no se evaluó aquí.", '',
        '## Datos y cortes', '',
        f"- Fuente de peleas: `{metrics['fuentes']['fights']}`; datos estáticos: `{metrics['fuentes']['fighters']}`. Estas cifras corresponden solo a esos archivos.",
        f"- Filas totales: {total['filas_total']}; evaluables: {total['evaluables']}; excluidas draw: {total['draw']}, NC: {total['nc']}, pending: {total['pending']}.",
        f"- Rango de peleas disputadas: {metrics['rango_fechas']['desde']} a {metrics['rango_fechas']['hasta']}.",
        f"- Train: {metrics['particiones']['train']['desde']} a {metrics['particiones']['train']['hasta']} (n={metrics['particiones']['train']['n']}); validación: {metrics['particiones']['validacion']['desde']} a {metrics['particiones']['validacion']['hasta']} (n={metrics['particiones']['validacion']['n']}); test: {metrics['particiones']['test']['desde']} a {metrics['particiones']['test']['hasta']} (n={metrics['particiones']['test']['n']}).",
        f"- Cortes: validación desde {metrics['cortes']['validacion_desde']}; test desde {metrics['cortes']['test_desde']}. Fechas completas, sin solapamiento.",
        '- Train duplicado en ambos órdenes; validación y test con orientación aleatoria 50/50, semilla 20261014. Early stopping solo con validación.', '',
        '## Resultados en el mismo test', '',
        '| Modelo | n | Accuracy [IC 95 %] | Log-loss | Brier | AUC | Δ accuracy XGB − fila [IC bootstrap] | McNemar p |',
        '|---|---:|---:|---:|---:|---:|---:|---:|']
    for name, item in metrics['test'].items():
        ci = item['ic95_wilson']
        diff = item.get('diff_vs_baseline')
        dtext = '—' if diff is None else f"{_pct(diff['diferencia'])} [{_pct(diff['ic95_bootstrap'][0])}, {_pct(diff['ic95_bootstrap'][1])}]"
        pval = item.get('mcnemar_exacto', {}).get('p_valor_exacto')
        lines.append(f"| {name} | {item['n']} | {_pct(item['accuracy'])} [{_pct(ci[0])}, {_pct(ci[1])}] | {_num(item['log_loss'])} | {_num(item['brier'])} | {_num(item['roc_auc'])} | {dtext} | {_num(pval)} |")
    lines += ['', 'Bootstrap pareado: 10 000 remuestreos de peleas, semilla 20261012. McNemar exacto de dos colas.', '',
              '## Era moderna y simetría', '']
    for name in ('era_moderna_2024', 'simetrizada'):
        item = metrics[name]
        lines.append(f"- {name}: n={item['n']}, accuracy={_pct(item['accuracy'])} [IC {_pct(item['ic95_wilson'][0])}, {_pct(item['ic95_wilson'][1])}], log-loss={_num(item['log_loss'])}, Brier={_num(item['brier'])}, AUC={_num(item['roc_auc'])}.")
    lines += ['', 'La predicción simetrizada es (p(A,B) + 1 − p(B,A))/2; es una métrica secundaria.', '',
              '## Calibración (10 bins)', '']
    for name in ('xgboost', 'logistica'):
        lines += [f'### {name}', '', '| Bin de p | n | p media | Frecuencia observada |', '|---|---:|---:|---:|']
        for b in metrics['calibracion'][name]:
            lines.append(f"| {b['desde']:.1f}–{b['hasta']:.1f} | {b['n']} | {_num(b['p_media'])} | {_num(b['frecuencia_observada'])} |")
        lines.append('')
    lines += ['## Importancia XGBoost (total_gain)', '', '| Feature | Total gain |', '|---|---:|']
    for name, gain in list(metrics['importancia_total_gain'].items())[:15]:
        lines.append(f'| {name} | {gain:.4f} |')
    so = metrics['sensibilidad_orden']
    bf = x['ic95_bootstrap_por_fecha']
    lines += ['', '## Límites', '',
              '- Sin cuotas históricas: no se puede comparar contra favoritos de apuestas.',
              f"- Sensibilidad al orden A/B: con los lados invertidos el ganador cambia en {so['ganador_cambia_n']}/{x['n']} peleas y la accuracy pasa de {_pct(x['accuracy'])} a {_pct(so['accuracy_orden_invertido'])}; para inferencia usar la predicción simetrizada ({_pct(metrics['simetrizada']['accuracy'])} aquí), que es lo que hace `scripts/predict_fight.py`.",
              f"- Wilson y el bootstrap pareado suponen peleas independientes; las peleas de una misma noche y los peleadores repetidos no lo son. Bootstrap remuestreando noches completas ({bf['grupos']} fechas, B={bf['B']}): IC 95 % {_pct(bf['ic95'][0])}–{_pct(bf['ic95'][1])}. El supuesto sobre peleadores repetidos sigue sin cubrirse.",
              '- `siempre_f1` y `clase_mayoritaria` son el mismo control de orientación: en train el ganador siempre va listado primero, así que la clase mayoritaria es f1, y con orientación 50/50 exacta en test ambas dan 50 % por construcción.',
              '- Si este mismo test se evaluó en más de una corrida (p. ej. con distintos insumos), hay que declararlo: ya no es un holdout intacto y la confirmación final requiere un periodo nuevo.',
              f"- Insumos fijados: SHA-256 de peleas `{metrics['fuentes']['fights_sha256'][:16]}…` y de peleadores `{metrics['fuentes']['fighters_sha256'][:16]}…`; versiones en `metrics.json`.",
              '- El estado usa solo peleas UFC presentes en este dataset; peleas de otras promociones no cuentan. La primera pelea observada se trata como debut UFC.',
              f"- DOB faltante en {metrics['faltantes']['dob_test_n']}/{metrics['particiones']['test']['n']} peleas de test (al menos un lado; {_pct(metrics['faltantes']['dob_test_fraccion'])}). XGBoost recibe NaN; la logística imputa con mediana de train.",
              f"- Columnas sin ningún dato en train, excluidas solo de la logística porque no existe mediana de train: {', '.join(metrics['logistica_columnas_sin_datos_train']) if metrics['logistica_columnas_sin_datos_train'] else 'ninguna'}.",
              '- Altura, alcance, stance y DOB salen del perfil ACTUAL de UFCStats y se tratan como constantes. DOB lo es; no hay evidencia de cuándo se midieron altura/alcance/stance para peleas antiguas (sensibilidad sin esas columnas: pendiente). Los demás agregados del perfil se excluyeron.',
              '- Las estadísticas de cada combate se incorporan al estado solo después de crear sus features. Draw/NC cuentan como peleas disputadas, pero no como victorias o derrotas.',
              '- La muestra incompleta de eventos puede subestimar experiencia y calidad de rivales; el reporte depende de la cobertura del CSV.', '']
    report_path = Path(report_path)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text('\n'.join(lines), encoding='utf-8')


def train(fights_path, fighters_path, out_dir, report_path=REPORT):
    fights = pd.read_csv(fights_path)
    fighters = pd.read_csv(fighters_path)
    all_features = build_fight_features(fights, fighters)
    valid = all_features[all_features.result.isin(['f1', 'f2'])].reset_index(drop=True)
    if len(valid) < 10:
        raise ValueError('Se requieren al menos 10 peleas válidas para entrenar y evaluar')
    train_raw, val_raw, test_raw = temporal_split(valid)
    # Dos vistas por pelea, sin compartir fight_id entre particiones.
    train_both = pd.concat([train_raw, orient(train_raw, np.ones(len(train_raw), dtype=bool))], ignore_index=True)
    rng = np.random.RandomState(SEED)
    val = orient(val_raw, _balanced_swaps(len(val_raw), rng))
    test = orient(test_raw, _balanced_swaps(len(test_raw), rng))
    xtrain, ytrain = train_both[FEATURE_COLUMNS], train_both.label.astype(int).to_numpy()
    xval, yval = val[FEATURE_COLUMNS], val.label.astype(int).to_numpy()
    xtest, ytest = test[FEATURE_COLUMNS], test.label.astype(int).to_numpy()
    model = XGBClassifier(n_estimators=2000, learning_rate=0.02, max_depth=4,
                          min_child_weight=5, subsample=0.8, colsample_bytree=0.8,
                          reg_lambda=1.0, random_state=42, eval_metric='logloss',
                          early_stopping_rounds=100, tree_method='hist', n_jobs=4)
    model.fit(xtrain, ytrain, eval_set=[(xval, yval)], verbose=False)
    logistic_columns = [col for col in FEATURE_COLUMNS if not xtrain[col].isna().all()]
    absent_logistic_columns = [col for col in FEATURE_COLUMNS if col not in logistic_columns]
    logistic = make_pipeline(SimpleImputer(strategy='median'),
                             StandardScaler(), LogisticRegression(max_iter=1000, random_state=42))
    logistic.fit(xtrain[logistic_columns], ytrain)
    px = model.predict_proba(xtest)[:, 1]
    pl = logistic.predict_proba(xtest[logistic_columns])[:, 1]
    xcorrect = (px > 0.5).astype(int) == ytest
    results = {'xgboost': resumen_probabilistico(ytest, px),
               'logistica': resumen_probabilistico(ytest, pl)}
    for name, pred in baseline_predictions(test, train_raw).items():
        # las baselines predicen 0/1, no probabilidades: log-loss/Brier/AUC no tienen sentido para ellas
        results[name] = {**accuracy_con_ic(ytest, pred), 'log_loss': None, 'brier': None, 'roc_auc': None}
    for name, item in results.items():
        if name == 'xgboost':
            continue
        pred = (pl > 0.5).astype(int) if name == 'logistica' else baseline_predictions(test, train_raw)[name]
        correct = pred == ytest
        item['diff_vs_baseline'] = bootstrap_diferencia(xcorrect, correct, B=10000, seed=BOOTSTRAP_SEED)
        item['mcnemar_exacto'] = mcnemar_exacto(xcorrect, correct)
    reversed_test = orient(test, np.ones(len(test), dtype=bool))
    p_rev = model.predict_proba(reversed_test[FEATURE_COLUMNS])[:, 1]
    psym = (px + 1 - p_rev) / 2
    # sensibilidad al orden A/B: mismo test con los lados invertidos
    pred_rev = ((1 - p_rev) > 0.5).astype(int)
    sensibilidad_orden = {'ganador_cambia_n': int(((px > 0.5).astype(int) != pred_rev).sum()),
                          'accuracy_orden_invertido': float((pred_rev == ytest).mean())}
    results['xgboost']['ic95_bootstrap_por_fecha'] = bootstrap_por_fecha(xcorrect, test.event_date)
    modern = np.asarray(test.event_date >= '2024-01-01')
    modern_metrics = (resumen_probabilistico(ytest[modern], px[modern]) if modern.any()
                      else {'n': 0, 'aciertos': 0, 'accuracy': None,
                            'ic95_wilson': [None, None], 'log_loss': None,
                            'brier': None, 'roc_auc': None})
    gain = model.get_booster().get_score(importance_type='total_gain')
    gain = dict(sorted(((name, float(gain.get(name, 0.0))) for name in FEATURE_COLUMNS),
                       key=lambda x: x[1], reverse=True))
    no_dob = test['age_at_fight_a'].isna() | test['age_at_fight_b'].isna()
    metrics = {
        'fuentes': {'fights': str(fights_path), 'fighters': str(fighters_path),
                    'fights_sha256': _sha256(fights_path), 'fighters_sha256': _sha256(fighters_path),
                    'comando': ' '.join(sys.argv),
                    'versiones': {'python': sys.version.split()[0], 'numpy': np.__version__, 'pandas': pd.__version__,
                                  'scikit-learn': sklearn.__version__, 'xgboost': xgboost.__version__,
                                  'scipy': scipy.__version__}},
        'sensibilidad_orden': sensibilidad_orden,
        'conteos': {'filas_total': len(fights), 'evaluables': len(valid),
                    'draw': int((fights.result == 'draw').sum()),
                    'nc': int((fights.result == 'nc').sum()),
                    'pending': int((fights.result == 'pending').sum())},
        'rango_fechas': {'desde': str(all_features.event_date.min()), 'hasta': str(all_features.event_date.max())},
        'particiones': {'train': _range(train_raw), 'validacion': _range(val_raw), 'test': _range(test_raw)},
        'cortes': {'validacion_desde': str(val_raw.event_date.min()), 'test_desde': str(test_raw.event_date.min())},
        'semillas': {'orientacion': SEED, 'bootstrap': BOOTSTRAP_SEED, 'modelo': 42},
        'best_iteration': int(model.best_iteration), 'test': results,
        'logistica_columnas_sin_datos_train': absent_logistic_columns,
        'era_moderna_2024': modern_metrics, 'simetrizada': resumen_probabilistico(ytest, psym),
        'calibracion': {'xgboost': calibration(ytest, px), 'logistica': calibration(ytest, pl)},
        'importancia_total_gain': gain,
        'faltantes': {'dob_test_n': int(no_dob.sum()), 'dob_test_fraccion': float(no_dob.mean())},
    }
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    with (out / 'fight_model.pkl').open('wb') as fh:
        pickle.dump(model, fh)
    (out / 'feature_columns.json').write_text(json.dumps(FEATURE_COLUMNS, indent=2), encoding='utf-8')
    predictions = test[['fight_id', 'event_date', 'f1_id', 'f2_id', 'label'] + FEATURE_COLUMNS].copy()
    predictions['p_xgboost'] = px
    predictions['p_logistica'] = pl
    predictions['p_xgboost_simetrizada'] = psym
    predictions.to_csv(out / 'test_predictions.csv', index=False)
    (out / 'metrics.json').write_text(json.dumps(metrics, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
    _report(metrics, report_path)
    return metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fights', required=True)
    parser.add_argument('--fighters', required=True)
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    metrics = train(args.fights, args.fighters, args.out)
    print(json.dumps({'test': metrics['test']['xgboost'], 'particiones': metrics['particiones'],
                      'artefactos': str(args.out)}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
