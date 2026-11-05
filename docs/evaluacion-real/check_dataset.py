"""Chequeo de calidad de data/fights.csv y data/fighters_static.csv (offline). Imprime las cifras que van en la
sección "Datos" del reporte y detecta errores del scraper antes de entrenar.

Uso (desde la raíz del repo):  venv/bin/python -B docs/evaluacion-real/check_dataset.py
"""
import subprocess
from collections import Counter
from pathlib import Path

import pandas as pd

ROOT = Path(subprocess.run(['git', 'rev-parse', '--show-toplevel'], capture_output=True, text=True,
                           cwd=Path(__file__).resolve().parent).stdout.strip())
fights = pd.read_csv(ROOT / 'data' / 'fights.csv', dtype={'event_id': str, 'fight_id': str, 'f1_id': str, 'f2_id': str})
fighters = pd.read_csv(ROOT / 'data' / 'fighters_static.csv', dtype={'fighter_id': str})

print(f'peleas: {len(fights)} | eventos: {fights.event_id.nunique()} | fechas: {fights.event_date.min()} → {fights.event_date.max()}')
print('resultados:', dict(Counter(fights.result)))
print('fight_id duplicados:', int(fights.fight_id.duplicated().sum()), '| sin fight_id:', int(fights.fight_id.isna().sum()),
      '| sin fecha:', int(fights.event_date.isna().sum()))
print('mismo peleador dos veces en una pelea:', int((fights.f1_id == fights.f2_id).sum()))
same_night = fights.melt(id_vars=['event_id'], value_vars=['f1_id', 'f2_id'], value_name='fid')
print('peleador con 2+ peleas en un mismo evento:', int((same_night.groupby(['event_id', 'fid']).size() > 1).sum()))
print('métodos:', Counter(fights.method).most_common(12))
print('title fights:', int(fights.title_fight.sum()), '| bonos:', Counter(b for s in fights.bonus.dropna() for b in s.split(',')))
print('women fights:', int(fights.weight_class.str.contains('Women', na=False).sum()))
print('round NaN:', int(fights['round'].isna().sum()), '| total_seconds NaN:', int(fights.total_seconds.isna().sum()),
      '| total_seconds máx:', fights.total_seconds.max())
for col in ('f1_str', 'f2_str', 'f1_td', 'f2_td', 'f1_kd', 'f1_sub'):
    print(f'  {col}: NaN {int(fights[col].isna().sum())}, media {fights[col].mean():.2f}')
fights['year'] = fights.event_date.str[:4]
print('peleas por año:', dict(fights.groupby('year').size()))

ids = pd.unique(pd.concat([fights.f1_id, fights.f2_id]))
print(f'\npeleadores en peleas: {len(ids)} | con fila estática: {int(pd.Series(ids).isin(fighters.fighter_id).sum())}')
st = fighters.set_index('fighter_id').reindex(ids)
print('sin altura:', int(st.height_cm.isna().sum()), '| sin alcance:', int(st.reach_cm.isna().sum()),
      '| sin stance:', int(st.stance.isna().sum()), '| sin DOB:', int(st.dob.isna().sum()))
print('stances:', dict(Counter(st.stance.fillna('(vacío)'))))
# cobertura de DOB por año de pelea (lo que importa para age_at_fight)
dob = fighters.set_index('fighter_id').dob
cov = fights.assign(f1_dob=fights.f1_id.map(dob).notna(), f2_dob=fights.f2_id.map(dob).notna())
cov['both'] = cov.f1_dob & cov.f2_dob
print('cobertura DOB (ambos peleadores) por año:', {y: f'{v:.0%}' for y, v in cov.groupby('year').both.mean().items()})
print(f'cobertura DOB global (ambos): {cov.both.mean():.1%}')
nf = pd.concat([fights.f1_id, fights.f2_id]).value_counts()
print('peleas por peleador: mediana', nf.median(), '| máx', nf.max(), '| con 1 sola pelea:', int((nf == 1).sum()))
