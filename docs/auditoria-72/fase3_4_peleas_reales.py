"""Fases 3–4 — el modelo en producción sobre las únicas peleas REALES disponibles sin red.

Fuente: la columna `fight_history` de data/fighters_complete.csv (scrapeada de UFCStats por la app).
Solo sirven las peleas en que AMBOS peleadores tienen fila en el CSV; si no, el modelo no tiene features.

Pasos:
  1. Parsear los dos formatos del historial. El viejo (antes del fix de 2026-09-26) trae la fecha al
     final del campo `time` y el oponente pegado al nombre del dueño; el nuevo trae `date` y `opponent`
     limpios. Las fechas se parsean con el parser del repo (MMADataCollector._parse_fight_date).
  2. Deduplicar por (par no ordenado, fecha ISO): una pelea aparece en el historial de cada peleador.
  3. Controles:
     - con los dos lados presentes, los resultados deben ser opuestos;
     - con un solo lado, el snapshot del otro peleador debe ser anterior a la pelea; si es posterior y la
       pelea no figura en su historial → posible homónimo o dato faltante → se excluye.
  4. Excluir empates y no contests. Orientar cada pelea alfabéticamente (A = primer nombre), algo
     independiente del resultado.
  5. Features con la función de producción `engineer_fight_features` (extraída por AST de api/main.py,
     sin importar main, sin .env, sin Redis). Variantes:
       (a) CSV tal cual (con fuga: el récord de carrera incluye la pelea predicha y las posteriores);
       (b) récord previo a la pelea: se restan los resultados del historial con fecha >= la pelea.
           Las stats de golpeo/derribo no se pueden des-fugar (son agregados de carrera); además,
           34 de 43 peleadores tienen los valores por defecto.
  6. Métricas (accuracy + IC de Wilson, log-loss, Brier, AUC) en todas las peleas y en el último ~20 %
     por fecha; líneas base sobre las mismas peleas; diferencias con bootstrap pareado y McNemar exacto.

Uso (desde la raíz del repo):  venv/bin/python -I -B docs/auditoria-72/fase3_4_peleas_reales.py
Solo lectura sobre el repo; escribe en resultados/ de su propia carpeta.
"""
import ast
import hashlib
import importlib.util
import json
import logging
import math
import pickle
import re
import subprocess
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Dict, List

import numpy as np
import pandas as pd

AUDIT = Path(__file__).resolve().parent  # carpeta de la auditoría
ROOT = Path(subprocess.run(['git', '-C', str(AUDIT), 'rev-parse', '--show-toplevel'],
                           check=True, capture_output=True, text=True).stdout.strip())
CSV = ROOT / 'data' / 'fighters_complete.csv'
PKL = ROOT / 'models' / 'mma_prediction_model.pkl'
MAIN = ROOT / 'api' / 'main.py'
SEED = 20261012
DEFAULT_STATS = (50.0, 55.0, 40.0, 70.0)  # striking_acc, striking_def, td_acc, td_def por defecto del scraper


def cargar_por_ruta(nombre, ruta):
    spec = importlib.util.spec_from_file_location(nombre, ruta)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


M = cargar_por_ruta('metricas', AUDIT / 'metricas.py')
dc = cargar_por_ruta('data_collection', ROOT / 'scripts' / 'data_collection.py')


def parse_date(texto):
    return dc.MMADataCollector._parse_fight_date(None, texto)


# --- engineer_fight_features de producción, extraída por AST ---------------------------------------
src_main = MAIN.read_text()
fn = next(n for n in ast.parse(src_main).body if isinstance(n, ast.FunctionDef) and n.name == 'engineer_fight_features')


class FightPredictionRequest:  # sustituto del modelo Pydantic: la función solo lee .title_fight
    def __init__(self, title_fight=False):
        self.title_fight = title_fight


ns = {'Dict': Dict, 'List': List, 'FightPredictionRequest': FightPredictionRequest, 'np': np, 'pd': pd,
      'logger': logging.getLogger('audit')}
exec(compile(ast.get_source_segment(src_main, fn), 'api/main.py:engineer_fight_features', 'exec'), ns)
engineer = ns['engineer_fight_features']

with open(PKL, 'rb') as f:
    modelo = pickle.load(f)

# --- 1. parsear historiales ---------------------------------------------------------------------------
df = pd.read_csv(CSV)
filas = {r['name']: r for r in df.to_dict('records')}
snapshot = {n: pd.to_datetime(r['last_updated']).date() for n, r in filas.items()}
DATE_TAIL = re.compile(r'([A-Z][a-z]{2}\. \d{2}, \d{4})$')

lados, no_parseables, sin_historial = [], [], []
valores_result = Counter()
for dueno, r in filas.items():
    fh = r.get('fight_history')
    if not isinstance(fh, str):
        sin_historial.append(dueno)
        continue
    for e in ast.literal_eval(fh):
        res = e.get('result')
        valores_result[res] += 1
        if res == 'next':
            continue
        fecha_nueva = parse_date(e.get('date'))
        if fecha_nueva:
            fmt, oponente, fecha, evento = 'nuevo', e.get('opponent', ''), fecha_nueva, e.get('event', '')
        else:
            m = DATE_TAIL.search(e.get('time') or '')
            op = e.get('opponent', '')
            if m and op.startswith(dueno):
                fmt, oponente, fecha, evento = 'viejo', op[len(dueno):], parse_date(m.group(1)), e['time'][:m.start()]
            else:
                no_parseables.append({'dueno': dueno, 'entrada': {k: str(v)[:60] for k, v in e.items()}})
                continue
        lados.append({'dueno': dueno, 'oponente': oponente, 'fecha': fecha, 'result': res, 'evento': evento,
                      'formato': fmt})

historial = defaultdict(list)  # dueño -> [(fecha, result)] para des-fugar el récord
for l in lados:
    historial[l['dueno']].append((l['fecha'], l['result']))

# --- 2–3. deduplicar y controlar consistencia ---------------------------------------------------------
grupos = defaultdict(list)
for l in lados:
    if l['oponente'] in filas:
        grupos[(frozenset((l['dueno'], l['oponente'])), l['fecha'])].append(l)

peleas, excluidas = [], []
for (par, fecha), ls in sorted(grupos.items(), key=lambda kv: (kv[0][1], sorted(kv[0][0]))):
    a, b = sorted(par)
    resultados = {l['dueno']: l['result'] for l in ls}
    if len(ls) != len(resultados):
        excluidas.append({'fecha': fecha, 'A': a, 'B': b, 'motivo': 'entrada duplicada en un mismo historial'})
        continue
    if len(ls) == 2:
        ra, rb = resultados[a], resultados[b]
        if not ({ra, rb} == {'win', 'loss'} or ra == rb in ('draw', 'nc')):
            excluidas.append({'fecha': fecha, 'A': a, 'B': b, 'motivo': f'resultados inconsistentes {ra}/{rb}'})
            continue
    else:
        presente = ls[0]['dueno']
        ausente = b if presente == a else a
        if snapshot[ausente] > date.fromisoformat(fecha):
            hist_ausente = sorted((l['fecha'], l['oponente'], l['result']) for l in lados if l['dueno'] == ausente)
            excluidas.append({
                'fecha': fecha, 'A': a, 'B': b,
                'motivo': (f'solo en el historial de {presente}; el snapshot de {ausente} ({snapshot[ausente]}) '
                           f'es posterior a la pelea y no la incluye -> posible homónimo o dato faltante. '
                           f'{ausente} en el CSV: récord {int(filas[ausente]["wins"])}-{int(filas[ausente]["losses"])}-'
                           f'{int(filas[ausente]["draws"])}, {len(hist_ausente)} pelea(s) listada(s): {hist_ausente}'),
            })
            continue
    res_a = resultados.get(a) or {'win': 'loss', 'loss': 'win'}.get(resultados[b], resultados[b])
    if res_a in ('draw', 'nc'):
        excluidas.append({'fecha': fecha, 'A': a, 'B': b, 'motivo': f'resultado {res_a} (empate/no contest)'})
        continue
    peleas.append({'fecha': fecha, 'evento': ls[0]['evento'], 'A': a, 'B': b, 'y': 1 if res_a == 'win' else 0,
                   'ganador': a if res_a == 'win' else b, 'lados': len(ls),
                   'A_snapshot_incluye_pelea': a in resultados, 'B_snapshot_incluye_pelea': b in resultados})


# --- 5. features, predicciones y reglas ------------------------------------------------------------------
def record_previo(nombre, fecha):
    r = filas[nombre]
    posteriores = Counter(res for f, res in historial[nombre] if f >= fecha)
    return int(r['wins']) - posteriores['win'], int(r['losses']) - posteriores['loss']


def con_record(nombre, wins, losses):
    d = dict(filas[nombre])
    d['wins'], d['losses'] = wins, losses
    return d


def gana_mejor_record(wa, la, wb, lb):
    """1 si A tiene mejor récord: mayor % de victorias; empate → mayor (W−L); empate → A."""
    pa, pb = wa / max(wa + la, 1), wb / max(wb + lb, 1)
    if pa != pb:
        return int(pa > pb), False
    if (wa - la) != (wb - lb):
        return int((wa - la) > (wb - lb)), False
    return 1, True


req = FightPredictionRequest(title_fight=False)  # default de la API (api/main.py:92)
for p in peleas:
    a, b, f = p['A'], p['B'], p['fecha']
    fa = engineer(filas[a], filas[b], req)
    (wa, la), (wb, lb) = record_previo(a, f), record_previo(b, f)
    fb = engineer(con_record(a, wa, la), con_record(b, wb, lb), req)
    fa_titulo = engineer(filas[a], filas[b], FightPredictionRequest(True))
    fa_invertido = engineer(filas[b], filas[a], req)
    p.update({
        'features_a': fa[:10], 'features_b': fb[:10],
        'record_actual_A': f"{int(filas[a]['wins'])}-{int(filas[a]['losses'])}",
        'record_actual_B': f"{int(filas[b]['wins'])}-{int(filas[b]['losses'])}",
        'record_previo_A': f'{wa}-{la}', 'record_previo_B': f'{wb}-{lb}',
        'p_a': float(modelo.predict_proba([fa])[0][1]),
        'p_b': float(modelo.predict_proba([fb])[0][1]),
        'p_a_titulo': float(modelo.predict_proba([fa_titulo])[0][1]),
        'p_invertido_B_gana': float(modelo.predict_proba([fa_invertido])[0][1]),
    })
    p['pred_a'] = int(p['p_a'] > 0.5)  # misma regla que api/main.py:224
    p['pred_b'] = int(p['p_b'] > 0.5)
    p['pred_mejor_record_previo'], p['empate_record_previo'] = gana_mejor_record(wa, la, wb, lb)
    p['pred_mejor_record_actual'], _ = gana_mejor_record(int(filas[a]['wins']), int(filas[a]['losses']),
                                                         int(filas[b]['wins']), int(filas[b]['losses']))
    p['pred_regla_sintetica'] = int(fa[0] + fa[3] > 0)  # la etiqueta con que se entrenó el .pkl
    p['stats_default_ambos'] = all(
        tuple(float(filas[n][k]) for k in ('striking_accuracy', 'striking_defense', 'takedown_accuracy',
                                            'takedown_defense')) == DEFAULT_STATS for n in (a, b))

n = len(peleas)
y = np.array([p['y'] for p in peleas])
pa = np.array([p['p_a'] for p in peleas])
pb = np.array([p['p_b'] for p in peleas])
pred_a = np.array([p['pred_a'] for p in peleas])
pred_b = np.array([p['pred_b'] for p in peleas])
reglas = {
    'siempre_A_alfabetico': np.ones(n, dtype=int),
    'mejor_record_previo': np.array([p['pred_mejor_record_previo'] for p in peleas]),
    'mejor_record_actual_CON_FUGA': np.array([p['pred_mejor_record_actual'] for p in peleas]),
}


def evaluar(idx, etiqueta, mayoritaria):
    yi = y[idx]
    out = {'subconjunto': etiqueta, 'n': int(len(idx)),
           'fechas': [peleas[idx[0]]['fecha'], peleas[idx[-1]]['fecha']] if len(idx) else None,
           'balance_y(A gana)': float(yi.mean()) if len(idx) else None,
           'modelo_a_csv_tal_cual': M.resumen_probabilistico(yi, pa[idx], pred_a[idx]),
           'modelo_b_record_previo': M.resumen_probabilistico(yi, pb[idx], pred_b[idx]),
           'referencia_p_constante_0.5': {'log_loss': math.log(2), 'brier': 0.25, 'roc_auc': 0.5},
           'lineas_base': {k: M.accuracy_con_ic(yi, v[idx]) for k, v in reglas.items()}}
    out['lineas_base']['clase_mayoritaria'] = {**M.accuracy_con_ic(yi, np.full(len(idx), mayoritaria)),
                                               'clase': int(mayoritaria)}
    comparaciones = {}
    for var, pred in (('modelo_a', pred_a), ('modelo_b', pred_b)):
        acierto_m = (pred[idx] == yi).astype(int)
        for k, v in list(reglas.items()) + [('clase_mayoritaria', np.full(n, mayoritaria))]:
            acierto_r = (v[idx] == yi).astype(int)
            comparaciones[f'{var}_menos_{k}'] = {**M.bootstrap_diferencia(acierto_m, acierto_r, seed=SEED),
                                                 'mcnemar': M.mcnemar_exacto(acierto_m, acierto_r)}
    out['diferencias'] = comparaciones
    return out


def bootstrap_probabilistico(yv, pv, B=10000, seed=SEED):
    """IC 95 % bootstrap (percentil) de log-loss − ln2, Brier − 0.25 y AUC, remuestreando peleas."""
    from sklearn.metrics import roc_auc_score
    rng = np.random.RandomState(seed)
    eps = 1e-15
    ll, br, auc = [], [], []
    for _ in range(B):
        i = rng.randint(0, len(yv), len(yv))
        yi, pi = yv[i], np.clip(pv[i], eps, 1 - eps)
        ll.append(np.mean(-(yi * np.log(pi) + (1 - yi) * np.log(1 - pi))) - math.log(2))
        br.append(np.mean((pi - yi) ** 2) - 0.25)
        if 0 < yi.sum() < len(yi):
            auc.append(roc_auc_score(yi, pi))
    pct = lambda v: [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))]
    return {'log_loss_menos_ln2_ic95': pct(ll), 'brier_menos_0.25_ic95': pct(br), 'auc_ic95': pct(auc),
            'B': B, 'remuestras_validas_auc': len(auc)}


orden = list(range(n))  # `peleas` ya está ordenado por (fecha, nombres)
n_test = max(1, round(0.2 * n))
idx_test, idx_train = np.array(orden[-n_test:]), np.array(orden[:-n_test])
mayoritaria_train = int(y[idx_train].mean() >= 0.5) if len(idx_train) else 1
mayoritaria_todas = int(y.mean() >= 0.5)

fa_mat = np.array([p['features_a'] for p in peleas])
nombres_feat = ['height_diff', 'reach_diff', 'age_diff', 'win_rate_diff', 'experience_diff', 'striking_accuracy_diff',
                'striking_defense_diff', 'takedown_accuracy_diff', 'takedown_defense_diff', 'title_fight']
pinv = np.array([p['p_invertido_B_gana'] for p in peleas])
resultado = {
    'fuentes': {'csv': 'data/fighters_complete.csv', 'csv_sha256': sha256(CSV), 'pkl_sha256': sha256(PKL),
                'main_py_sha256': sha256(MAIN),
                'engineer_fight_features': f'api/main.py:{fn.lineno}-{fn.end_lineno}',
                'head': subprocess.run(['git', '-C', str(ROOT), 'rev-parse', 'HEAD'], capture_output=True,
                                       text=True).stdout.strip()},
    'parseo': {'filas_csv': len(filas), 'sin_historial': sin_historial, 'lados_parseados': len(lados),
               'formatos': dict(Counter(l['formato'] for l in lados)), 'valores_result': dict(valores_result),
               'no_parseables': no_parseables,
               'lados_con_oponente_en_csv': sum(len(v) for v in grupos.values()), 'peleas_unicas': len(grupos)},
    'excluidas': excluidas,
    'diagnosticos': {
        'peleas_evaluables': n,
        'peleas_con_ambos_lados': sum(p['lados'] == 2 for p in peleas),
        'peleas_donde_algun_snapshot_incluye_la_pelea(fuga_de_record)': sum(
            p['A_snapshot_incluye_pelea'] or p['B_snapshot_incluye_pelea'] for p in peleas),
        'peleas_con_stats_default_en_ambos': sum(p['stats_default_ambos'] for p in peleas),
        'acuerdo_modelo_a_vs_regla_sintetica_1[x0+x3>0]': float(
            np.mean(pred_a == np.array([p['pred_regla_sintetica'] for p in peleas]))),
        'predicciones_que_cambian_entre_a_y_b': int((pred_a != pred_b).sum()),
        'predicciones_que_cambian_con_title_fight=True': int(
            (pred_a != (np.array([p['p_a_titulo'] for p in peleas]) > 0.5)).sum()),
        'antisimetria_max_|p(A,B)+p(B,A)-1|': float(np.max(np.abs(pa + pinv - 1))),
        'peleas_donde_cambia_el_ganador_al_invertir_el_orden': int(((pa > 0.5) == (pinv > 0.5)).sum()),
        'features_fuera_de_±3_(soporte_de_entrenamiento_N(0,1))': {
            nm: {'min': float(fa_mat[:, i].min()), 'max': float(fa_mat[:, i].max()),
                 'fraccion_|x|>3': float(np.mean(np.abs(fa_mat[:, i]) > 3))} for i, nm in enumerate(nombres_feat)},
        'empates_en_regla_mejor_record_previo': int(sum(p['empate_record_previo'] for p in peleas)),
        'balance_orientacion_alfabetica': {
            'A_gana': int(y.sum()), 'n': n,
            'p_binomial_2colas_vs_0.5': float(M.stats.binomtest(int(y.sum()), n, 0.5).pvalue)},
        'sensibilidad_al_orden_modelo_a': {
            'acc_orden_alfabetico(A primero)': float(np.mean(pred_a == y)),
            'acc_orden_invertido(B primero)': float(np.mean((pinv > 0.5).astype(int) == (1 - y))),
            'acc_esperada_con_orden_al_azar': float(np.mean(((pred_a == y).astype(float)
                                                             + ((pinv > 0.5).astype(int) == (1 - y))) / 2)),
        },
        'regla_gana_el_mas_alto(diagnostico, no es linea base pedida)': {
            'peleas_con_misma_altura': int(np.sum(fa_mat[:, 0] == 0)),
            'acc_en_peleas_con_distinta_altura': float(np.mean(
                ((fa_mat[:, 0] > 0).astype(int) == y)[fa_mat[:, 0] != 0])) if np.any(fa_mat[:, 0] != 0) else None,
            'n_distinta_altura': int(np.sum(fa_mat[:, 0] != 0)),
            'acuerdo_con_modelo_a_en_peleas_con_distinta_altura': float(np.mean(
                ((fa_mat[:, 0] > 0).astype(int) == pred_a)[fa_mat[:, 0] != 0])) if np.any(fa_mat[:, 0] != 0) else None,
        },
        'valores_distintos_de_p_a': sorted({round(float(v), 3) for v in pa}),
        'bootstrap_modelo_a_vs_moneda': bootstrap_probabilistico(y, pa),
    },
    'todas': evaluar(np.array(orden), 'todas las peleas evaluables', mayoritaria_todas),
    'ultimo_20pct_por_fecha': evaluar(idx_test, f'últimas {n_test} por fecha (train = primeras {len(idx_train)})',
                                      mayoritaria_train),
    'nota_clase_mayoritaria': ('En "todas", la clase mayoritaria se calcula sobre las mismas peleas (optimista para '
                               'la línea base). En el split temporal se calcula con las primeras 80 % por fecha.'),
}

out_json = AUDIT / 'resultados' / 'fase3_4_peleas_reales.json'
out_json.write_text(json.dumps(resultado, indent=2, ensure_ascii=False, default=str))
cols = ['fecha', 'evento', 'A', 'B', 'ganador', 'y', 'lados', 'A_snapshot_incluye_pelea', 'B_snapshot_incluye_pelea',
        'record_actual_A', 'record_actual_B', 'record_previo_A', 'record_previo_B', 'p_a', 'pred_a', 'p_b', 'pred_b',
        'p_invertido_B_gana', 'pred_mejor_record_previo', 'pred_mejor_record_actual', 'pred_regla_sintetica',
        'stats_default_ambos']
tabla = pd.DataFrame(peleas)
for i, nm in enumerate(nombres_feat):
    tabla[f'a_{nm}'] = [p['features_a'][i] for p in peleas]
tabla[cols + [f'a_{nm}' for nm in nombres_feat]].to_csv(AUDIT / 'resultados' / 'peleas_reales.csv', index=False)


# --- resumen legible ------------------------------------------------------------------------------------
def fmt_prob(d):
    auc = 'NA' if d['roc_auc'] is None else '%.3f' % d['roc_auc']
    return ('acc %d/%d = %.4f IC95 [%.3f, %.3f] | log-loss %.4f | Brier %.4f | AUC %s'
            % (d['aciertos'], d['n'], d['accuracy'], *d['ic95_wilson'], d['log_loss'], d['brier'], auc))


def fmt_acc(d):
    return 'acc %d/%d = %.4f IC95 [%.3f, %.3f]' % (d['aciertos'], d['n'], d['accuracy'], *d['ic95_wilson'])


pr = resultado['parseo']
print('HEAD %s | csv sha256 %s | pkl sha256 %s' % (resultado['fuentes']['head'][:7],
                                                  resultado['fuentes']['csv_sha256'][:12],
                                                  resultado['fuentes']['pkl_sha256'][:12]))
print('engineer_fight_features extraída de', resultado['fuentes']['engineer_fight_features'])
print('\n[parseo] filas CSV %d | sin historial %s | lados parseados %d %s | no parseables %d'
      % (pr['filas_csv'], pr['sin_historial'], pr['lados_parseados'], pr['formatos'], len(pr['no_parseables'])))
print('         valores de result:', pr['valores_result'])
print('         lados con oponente en CSV %d -> peleas únicas %d' % (pr['lados_con_oponente_en_csv'],
                                                                    pr['peleas_unicas']))
print('\n[excluidas] %d' % len(excluidas))
for e in excluidas:
    print('   %s  %s vs %s: %s' % (e['fecha'], e['A'], e['B'], e['motivo']))
print('\n[peleas evaluables] n = %d  (%s → %s)' % (n, peleas[0]['fecha'], peleas[-1]['fecha']))
for p in peleas:
    print('   %s  %-22s vs %-22s gana %-22s lados=%d  p_a=%.3f p_b=%.3f  rec.prev %s / %s'
          % (p['fecha'], p['A'], p['B'], p['ganador'], p['lados'], p['p_a'], p['p_b'],
             p['record_previo_A'], p['record_previo_B']))
for clave in ('todas', 'ultimo_20pct_por_fecha'):
    r = resultado[clave]
    print('\n== %s: n=%d, fechas %s, balance P(A gana)=%.3f ==' % (r['subconjunto'], r['n'], r['fechas'],
                                                                 r['balance_y(A gana)']))
    print('   modelo (a) CSV tal cual (con fuga):  ', fmt_prob(r['modelo_a_csv_tal_cual']))
    print('   modelo (b) récord previo:            ', fmt_prob(r['modelo_b_record_previo']))
    print('   referencia p=0.5 constante:          log-loss %.4f | Brier 0.2500 | AUC 0.500' % math.log(2))
    for k, v in r['lineas_base'].items():
        print('   base %-30s %s' % (k, fmt_acc(v)))
    for k, v in r['diferencias'].items():
        if k.startswith('modelo_a') or 'record_previo' in k:
            print('   dif %-50s %+.4f IC95 boot [%+.3f, %+.3f] | McNemar %d vs %d, p=%.3f'
                  % (k, v['diferencia'], *v['ic95_bootstrap'], v['mcnemar']['solo_a_acierta'],
                     v['mcnemar']['solo_b_acierta'], v['mcnemar']['p_valor_exacto']))
print('\n[diagnósticos]')
for k, v in resultado['diagnosticos'].items():
    if k.startswith('features_fuera'):
        print('   %s:' % k)
        for nm, s in v.items():
            print('      %-24s min %9.3f  max %9.3f  frac |x|>3 = %.3f' % (nm, s['min'], s['max'], s['fraccion_|x|>3']))
    else:
        print('   %s: %s' % (k, v))
print('\nJSON:', out_json.relative_to(ROOT), '| tabla:', (AUDIT / 'resultados' / 'peleas_reales.csv').relative_to(ROOT))
