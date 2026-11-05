"""Predice una pelea futura con el modelo real (models/real) y el estado ACTUAL de cada peleador.

Uso (desde la raíz del repo):
  python scripts/predict_fight.py "Ilia Topuria" "Justin Gaethje"
  python scripts/predict_fight.py "Merab Dvalishvili" "Sean O'Malley" --title --weight-class Bantamweight
  python scripts/predict_fight.py A B --date 2026-12-31 --model models/real

El estado de cada peleador se reconstruye solo con sus peleas de la UFC anteriores a --date (hoy por defecto)
en data/fights.csv, igual que en el entrenamiento (sin información posterior). Se imprimen las dos orientaciones
y su promedio simetrizado p = (p(A,B) + 1 − p(B,A)) / 2, que es la cifra a usar.
"""
import argparse
import json
import pickle
from pathlib import Path

import pandas as pd

from fight_features import current_snapshots, feature_row

ROOT = Path(__file__).resolve().parent.parent


def resolve(fighters, name):
    """fighter_id por nombre: exacto (sin mayúsculas) o substring único; si no, error con candidatos."""
    q = name.strip().lower()
    names = fighters['name'].fillna('').str.lower()
    exact = fighters[names == q]
    if len(exact) == 1:
        return exact.iloc[0]
    partial = fighters[names.str.contains(q, regex=False)]
    if len(partial) == 1:
        return partial.iloc[0]
    if len(partial) == 0:
        raise SystemExit(f'No encuentro a "{name}" en data/fighters_static.csv')
    raise SystemExit(f'"{name}" es ambiguo: ' + ', '.join(partial['name'].head(10)))


def last_weight_class(fights, fighter_id):
    own = fights[(fights.f1_id == fighter_id) | (fights.f2_id == fighter_id)].sort_values('event_date')
    return own.iloc[-1]['weight_class'] if len(own) else ''


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('fighter_a')
    ap.add_argument('fighter_b')
    ap.add_argument('--date', default=None, help='fecha de la pelea (ISO); por defecto hoy')
    ap.add_argument('--title', action='store_true', help='pelea de campeonato')
    ap.add_argument('--weight-class', default=None, help='por defecto, la última categoría del peleador A')
    ap.add_argument('--model', default='models/real', help='carpeta con fight_model.pkl y feature_columns.json')
    args = ap.parse_args()

    fights = pd.read_csv(ROOT / 'data' / 'fights.csv', dtype={'f1_id': str, 'f2_id': str})
    fighters = pd.read_csv(ROOT / 'data' / 'fighters_static.csv', dtype={'fighter_id': str})
    model_dir = ROOT / args.model
    with open(model_dir / 'fight_model.pkl', 'rb') as f:
        model = pickle.load(f)
    columns = json.loads((model_dir / 'feature_columns.json').read_text())

    fa, fb = resolve(fighters, args.fighter_a), resolve(fighters, args.fighter_b)
    if fa['fighter_id'] == fb['fighter_id']:
        raise SystemExit('Son el mismo peleador')
    weight_class = args.weight_class or last_weight_class(fights, fa['fighter_id']) or last_weight_class(fights, fb['fighter_id'])
    snaps = current_snapshots(fights, fighters, [fa['fighter_id'], fb['fighter_id']], day=args.date)
    a, b = snaps[fa['fighter_id']], snaps[fb['fighter_id']]
    p_ab = float(model.predict_proba(pd.DataFrame([feature_row(a, b, int(args.title), weight_class)])[columns])[0, 1])
    p_ba = float(model.predict_proba(pd.DataFrame([feature_row(b, a, int(args.title), weight_class)])[columns])[0, 1])
    p_sym = (p_ab + 1 - p_ba) / 2

    def ficha(name, s):
        record = f"{int(s['ufc_wins'])}-{int(s['ufc_losses'])}"
        if s['ufc_draws_nc']:
            record += f"-{int(s['ufc_draws_nc'])}"
        partes = [f"UFC {record} ({int(s['ufc_fights'])} peleas)", f"racha {int(s['streak']):+d}"]
        if not pd.isna(s['age_at_fight']):
            partes.append(f"{s['age_at_fight']:.1f} años")
        if not pd.isna(s['height_cm']):
            partes.append(f"{s['height_cm']:.0f} cm")
        if not pd.isna(s['reach_cm']):
            partes.append(f"alcance {s['reach_cm']:.0f} cm")
        return f"{name}: " + ', '.join(partes)

    print(f"Pelea: {fa['name']} vs {fb['name']} | {weight_class or 'categoría desconocida'}"
          f"{' | título' if args.title else ''} | fecha {args.date or 'hoy'}")
    print(ficha(fa['name'], a))
    print(ficha(fb['name'], b))
    print(f"\nP({fa['name']} gana) = {p_sym:.1%}   [A-B {p_ab:.1%}, B-A invertido {1 - p_ba:.1%}]")
    print(f"P({fb['name']} gana) = {1 - p_sym:.1%}")
    metrics = model_dir / 'metrics.json'
    if metrics.exists():
        m = json.loads(metrics.read_text())['test']['xgboost']
        lo, hi = m['ic95_wilson']
        print(f"\nReferencia: este modelo acertó {m['aciertos']}/{m['n']} = {m['accuracy']:.1%} (IC 95 % {lo:.1%}–{hi:.1%}) "
              f"en peleas de test posteriores a su entrenamiento. No usar para apostar.")


if __name__ == '__main__':
    main()
