"""Tamaño de muestra y anchura de IC: cálculos de apoyo para la Fase 4 (etiqueta [INFERIDO]: son fórmulas,
no mediciones). La referencia p0 = 0.67 del favorito de apuestas la aportó el usuario (66–68 %, AgentMMA);
la auditoría no la verificó (sin red).

Uso (desde la raíz del repo):  venv/bin/python -I -B docs/auditoria-72/potencia.py
"""
import importlib.util
import math
from pathlib import Path

from scipy import stats

AUDIT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('metricas', AUDIT / 'metricas.py')
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)

alpha, power = 0.05, 0.80
za, zb = stats.norm.ppf(1 - alpha / 2), stats.norm.ppf(power)


def n_una_proporcion(p0, p1):
    """n para distinguir p1 de p0 con un test de una proporción (dos colas)."""
    return math.ceil((za * math.sqrt(p0 * (1 - p0)) + zb * math.sqrt(p1 * (1 - p1))) ** 2 / (p1 - p0) ** 2)


print('alpha=%.2f (dos colas), potencia=%.2f' % (alpha, power))
for p0, p1 in [(0.67, 0.72), (0.66, 0.72), (0.68, 0.72), (0.50, 0.72), (0.50, 0.5652)]:
    print('  distinguir %.4f de %.2f: n >= %d peleas de test' % (p1, p0, n_una_proporcion(p0, p1)))
print('\nAnchura del IC 95 % de Wilson con accuracy ~0.72:')
for n in (23, 100, 200, 500, 1000, 2000):
    lo, hi = M.wilson(round(0.72 * n), n)
    print('  n=%5d: [%.3f, %.3f]  (±%.1f pp)' % (n, lo, hi, 100 * (hi - lo) / 2))
print('\nNota: contra el favorito EN LAS MISMAS peleas la prueba correcta es pareada (McNemar); su n depende de la')
print('fracción de peleas en que modelo y favorito discrepan, que sin cuotas no se puede estimar.')
