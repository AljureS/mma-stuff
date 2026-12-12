#!/usr/bin/env bash
# Fase 1 — rastreo del 72 %. Solo lectura: no modifica nada del repo.
# Uso (desde la raíz del repo):  bash docs/auditoria-72/fase1_rastreo.sh > docs/auditoria-72/resultados/fase1_rastreo.txt 2>&1
set -u
AUDIT_DIR="$(cd "$(dirname "$0")" && pwd)"                      # carpeta de la auditoría
cd "$(git -C "$AUDIT_DIR" rev-parse --show-toplevel)" || exit 1  # raíz del repo

# La carpeta de la auditoría se excluye para que su propio reporte no aparezca en los greps.
EXCL=(--exclude-dir=venv --exclude-dir=.git --exclude-dir=.pytest_cache --exclude-dir="$(basename "$AUDIT_DIR")" --exclude=.env --exclude="*.env")  # nunca imprimir secretos

echo "# Fase 1 — rastreo del 72 %"
echo "HEAD: $(git rev-parse HEAD)  ($(git log -1 --format=%ad --date=iso))"
echo "git status --short (vacío = limpio):"; git status --short; echo

echo "## 1. Árbol de trabajo (sin venv/.git/.pytest_cache ni $(basename "$AUDIT_DIR")/): archivos y conteo por patrón"
for pat in '72' '0\.72' '72 ?%' 'accuracy' 'classification_report' 'roc_auc' 'log_loss' '\bf1' 'score' 'brier' '\bauc\b' 'train_test_split' 'eval_set' 'early_stopping'; do
  echo "=== /$pat/ ==="
  grep -rlIiE "${EXCL[@]}" "$pat" . | sort | while read -r f; do echo "  $f: $(grep -cIiE "$pat" "$f")"; done
done
echo
echo "## 1b. Contexto de los '72' fuera del CSV y fixtures"
grep -rnIE "${EXCL[@]}" '(^|[^0-9.])72([^0-9]|$)|0\.72' . | grep -vE '^\./(data/fighters_complete\.csv|tests/fixtures/)' | cut -c1-200
echo
echo "## 1c. 'accuracy' en el árbol que NO es nombre de stat de peleador"
grep -rnIiE "${EXCL[@]}" 'accuracy' . | grep -viE 'striking_acc|takedown_acc|sig_str_acc|Str\. ?Acc|TD ?Acc|Striking Accuracy|Takedown Accuracy|accuracy_diff' | grep -vE '^\./data/fighters_complete\.csv' | cut -c1-200
echo "(fin 1c)"
echo

echo "## 2. Historial: pickaxe con archivos coincidentes por commit"
for s in '72%' '0.72' '72' 'accuracy' 'accuracy_score' 'roc_auc' 'log_loss' 'classification_report'; do
  echo "=== git log -S \"$s\" --all (commit fecha | archivos donde cambia el número de ocurrencias) ==="
  git log -S "$s" --all --format='--- %h %ad %s' --date=short --name-only
done
echo "=== git log -G '72 ?%' --all ==="
git log -G '72 ?%' --all --format='--- %h %ad %s' --date=short --name-only
echo "(fin -G)"
echo

echo "## 3. Detalle: dónde está '0.72' en cada commit relevante"
for c in 8256f47 c8ecd3d 665ad68 954aacd cafb8e8 648e665 3daf85e f04330d c266997; do
  echo "--- $c ($(git log -1 --format=%ad --date=iso "$c")):"
  git grep -n -I '0\.72' "$c" -- . ':!*.csv' ':!*.html' || echo "    (no aparece)"
done
echo
echo "## 4. El literal en su origen (8256f47:api/main.py:302-315)"
git show -s --format='commit %H%nautor  %an <%ae>%nfecha  %ad%nmsg    %s' --date=iso 8256f47
git show "8256f47:api/main.py" | nl -ba | sed -n '302,331p'
echo
echo "## 5. Último commit en main que lo contiene y commit que lo elimina"
for c in cafb8e8 648e665 3daf85e f04330d; do
  printf '%s main=%s origin/main=%s backup=%s fecha=%s\n' "$c" \
    "$(git merge-base --is-ancestor "$c" main && echo si || echo no)" \
    "$(git merge-base --is-ancestor "$c" origin/main && echo si || echo no)" \
    "$(git merge-base --is-ancestor "$c" backup/pre-secret-strip && echo si || echo no)" \
    "$(git log -1 --format=%ad --date=iso "$c")"
done
git show 3daf85e -- api/main.py | grep -n -B2 -A9 '"accuracy": 0.72'
echo
echo "## 6. Cronología"
echo "primer commit: $(git log --all --reverse --format='%h %ad %s' --date=iso | head -1)"
echo "versiones del .pkl:"; git log --all --format='  %h %ad %s' --date=iso -- models/mma_prediction_model.pkl
for c in $(git log --all --format='%h' -- models/mma_prediction_model.pkl); do echo "  blob en $c: $(git rev-parse "${c}:models/mma_prediction_model.pkl")"; done
echo "  blob en el árbol actual: $(git hash-object models/mma_prediction_model.pkl)"
echo "  ¿existía models/ en 8256f47?: $(git ls-tree -r --name-only 8256f47 | grep -c '^models/') archivos"
echo "aritmética del literal: 1114/1547 = $(python3 -c 'print(round(1114/1547,5))'); F1(0.74,0.69) = $(python3 -c 'print(round(2*.74*.69/(.74+.69),4))')"
echo
echo "## 7. Todas las rutas que existieron en la historia (git log --all --name-only)"
paths=$(git log --all --name-only --format='' | sort -u)
echo "total rutas distintas: $(echo "$paths" | wc -l | tr -d ' ')"
echo "notebooks/logs/métricas/datasets/CI:"
echo "$paths" | grep -iE '\.ipynb$|\.log$|metric|result|train|fight_hist|\.parquet$|\.joblib$|\.ubj$|^\.github/|gitlab-ci|jenkins|circleci|azure-pipelines|\.travis|bitbucket-pipelines|\.buildkite' || echo "  (ninguna)"
echo "datos y modelos:"; echo "$paths" | grep -iE '\.csv$|\.pkl$|\.rdb$|\.sql$' | sed 's/^/  /'
echo
echo "## 8. Test count (recolección, sin ejecutar tests)"
PYTHONDONTWRITEBYTECODE=1 venv/bin/python -m pytest --collect-only -q -p no:cacheprovider tests/ 2>/dev/null | tail -1
