#!/usr/bin/env bash
# Re-ejecuta toda la auditoría. Sin red, sin API ni Redis, sin escribir fuera de esta carpeta.
# Uso (desde cualquier lugar):  bash docs/auditoria-72/run_all.sh
# Requisitos: el venv del repo (numpy 1.24.3, pandas 2.0.3, scikit-learn 1.3.0, xgboost 1.7.6, scipy).
set -euo pipefail
A="$(cd "$(dirname "$0")" && pwd)"            # carpeta de la auditoría
cd "$(git -C "$A" rev-parse --show-toplevel)"  # raíz del repo (venv/, git)
PY="venv/bin/python -I -B"   # -I: no lee PYTHON*/site del usuario; -B: no escribe .pyc en el repo

bash "$A/fase1_rastreo.sh"            > "$A/resultados/fase1_rastreo.txt" 2>&1
$PY "$A/fase3_sintetico.py"           > "$A/resultados/fase3_sintetico.txt" 2>&1
$PY "$A/fase3_4_peleas_reales.py"     > "$A/resultados/fase3_4_peleas_reales.txt" 2>&1
$PY "$A/potencia.py"                  > "$A/resultados/potencia.txt" 2>&1

echo "OK. Resultados en ${A#"$PWD/"}/resultados/. Fuera de esa carpeta el repo no debe cambiar:"
git status --short
