"""Métricas compartidas por los scripts de la auditoría.

Solo usa paquetes que ya están en el venv del repo (numpy 1.24.3, scipy, scikit-learn 1.3.0).
Los scripts lo cargan por ruta (corren con `python -I -B`, que no añade su carpeta a sys.path).
"""
import math

import numpy as np
from scipy import stats
from sklearn.metrics import log_loss, roc_auc_score

Z95 = 1.959963984540054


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
