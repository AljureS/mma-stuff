"""Features de peleas UFC calculadas con el estado anterior a cada combate."""
from collections import defaultdict, deque

import numpy as np
import pandas as pd


STATE_FIELDS = [
    'ufc_fights', 'ufc_wins', 'ufc_losses', 'ufc_draws_nc', 'win_rate_smooth',
    'streak', 'last3_wins', 'finish_wins', 'finish_rate', 'finished_losses',
    'avg_kd_landed', 'avg_kd_absorbed', 'avg_str_landed', 'avg_str_absorbed',
    'avg_td_landed', 'avg_td_absorbed', 'avg_sub_att', 'avg_fight_seconds',
    'days_since_last_fight', 'is_debut', 'age_at_fight', 'height_cm', 'reach_cm',
    'stance_orthodox', 'stance_southpaw', 'stance_switch', 'stance_other',
    'opp_quality',
]
DIFF_COLUMNS = [f'{name}_diff' for name in STATE_FIELDS]
RAW_COLUMNS = [f'{name}_{side}' for name in ('age_at_fight', 'height_cm', 'reach_cm')
               for side in ('a', 'b')]
FIGHT_COLUMNS = ['title_fight', 'is_womens', 'weight_lbs']
FEATURE_COLUMNS = DIFF_COLUMNS + RAW_COLUMNS + FIGHT_COLUMNS
WEIGHTS = {'strawweight': 115, 'flyweight': 125, 'bantamweight': 135,
           'featherweight': 145, 'lightweight': 155, 'welterweight': 170,
           'middleweight': 185, 'light heavyweight': 205, 'heavyweight': 265}
COUNTS = ('kd_landed', 'kd_absorbed', 'str_landed', 'str_absorbed',
          'td_landed', 'td_absorbed', 'sub_att', 'fight_seconds')


def _number(value):
    value = pd.to_numeric(value, errors='coerce')
    return float(value) if pd.notna(value) else np.nan


def _state():
    return {'fights': 0, 'wins': 0, 'losses': 0, 'draws_nc': 0,
            'streak': 0, 'recent': deque(maxlen=3), 'finish_wins': 0,
            'finished_losses': 0, 'totals': defaultdict(float),
            'observed': defaultdict(int), 'last_date': None,
            'opponent_rates': []}


def _snapshot(state, static, day):
    n, wins = state['fights'], state['wins']
    dob = pd.to_datetime(static.get('dob'), errors='coerce')
    age = ((day - dob).days / 365.2425) if pd.notna(dob) and dob <= day else np.nan
    stance = str(static.get('stance', '')).strip().lower()
    if stance not in ('orthodox', 'southpaw', 'switch'):
        stance = 'other'
    out = {'ufc_fights': n, 'ufc_wins': wins, 'ufc_losses': state['losses'],
           'ufc_draws_nc': state['draws_nc'], 'win_rate_smooth': (wins + 1) / (n + 2),
           'streak': state['streak'], 'last3_wins': sum(state['recent']),
           'finish_wins': state['finish_wins'],
           'finish_rate': state['finish_wins'] / wins if wins else np.nan,
           'finished_losses': state['finished_losses'],
           'days_since_last_fight': (day - state['last_date']).days if state['last_date'] is not None else np.nan,
           'is_debut': int(n == 0), 'age_at_fight': age,
           'height_cm': _number(static.get('height_cm')),
           'reach_cm': _number(static.get('reach_cm')),
           'opp_quality': float(np.mean(state['opponent_rates'])) if state['opponent_rates'] else np.nan}
    for name in ('orthodox', 'southpaw', 'switch', 'other'):
        out[f'stance_{name}'] = int(stance == name)
    for name in COUNTS:
        seen = state['observed'][name]
        out[f'avg_{name}'] = state['totals'][name] / seen if seen else np.nan
    return out


def _add(state, result, method, day, opponent_rate, values):
    state['fights'] += 1
    state['opponent_rates'].append(opponent_rate)
    state['last_date'] = day
    finish = method.startswith('KO/TKO') or method.startswith('SUB')
    if result == 'win':
        state['wins'] += 1
        state['streak'] = max(0, state['streak']) + 1
        state['recent'].append(1)
        if finish:
            state['finish_wins'] += 1
    elif result == 'loss':
        state['losses'] += 1
        state['streak'] = min(0, state['streak']) - 1
        state['recent'].append(0)
        if finish:
            state['finished_losses'] += 1
    else:
        state['draws_nc'] += 1
        state['streak'] = 0
        state['recent'].append(0)
    for name, value in values.items():
        if pd.notna(value):
            state['totals'][name] += value
            state['observed'][name] += 1


def _weight(weight_class):
    name = str(weight_class).lower().replace("women's", '').replace('women', '').strip()
    return float(WEIGHTS.get(name, np.nan))


def feature_row(a, b, title_fight, weight_class):
    """Vector del modelo para A vs B a partir de dos snapshots previos y el contexto de la pelea."""
    row = {}
    for name in STATE_FIELDS:
        row[f'{name}_diff'] = a[name] - b[name]
    for name in ('age_at_fight', 'height_cm', 'reach_cm'):
        row[f'{name}_a'], row[f'{name}_b'] = a[name], b[name]
    row['title_fight'] = _number(title_fight)
    row['is_womens'] = int('women' in str(weight_class).lower())
    row['weight_lbs'] = _weight(weight_class)
    return row


def _prepare(fights, fighters):
    """Valida y ordena cronológicamente (preliminares antes que la estelar dentro de una noche)."""
    required = {'fight_id', 'event_id', 'event_date', 'bout_order', 'f1_id', 'f2_id', 'result'}
    missing = required - set(fights.columns)
    if missing:
        raise ValueError(f'Columnas faltantes en fights: {sorted(missing)}')
    if 'fighter_id' not in fighters:
        raise ValueError('Columna fighter_id faltante en fighters')
    fights = fights.copy()
    fights['event_date'] = pd.to_datetime(fights['event_date'], errors='coerce')
    if fights['event_date'].isna().any():
        raise ValueError('Hay peleas sin event_date válido')
    if fights['fight_id'].duplicated().any():
        raise ValueError('fight_id duplicado')
    fights['bout_order'] = pd.to_numeric(fights['bout_order'], errors='coerce')
    fights = fights.sort_values(['event_date', 'event_id', 'bout_order'],
                                ascending=[True, True, False], kind='stable')
    static = fighters.drop_duplicates('fighter_id').set_index('fighter_id').to_dict('index')
    return fights, static


def _iter_fights(fights, static, states):
    """Recorre las peleas terminadas; para cada una entrega (fight, result, ids, day, a, b) con los snapshots
    ANTERIORES al combate, y después de que el consumidor los use actualiza el estado de ambos peleadores."""
    for fight in fights.to_dict('records'):
        result = str(fight['result']).lower().strip()
        if result == 'pending':
            continue
        if result not in ('f1', 'f2', 'draw', 'nc'):
            raise ValueError(f"Resultado desconocido en {fight['fight_id']}: {result}")
        ids = (fight['f1_id'], fight['f2_id'])
        if pd.isna(ids[0]) or pd.isna(ids[1]) or ids[0] == ids[1]:
            raise ValueError(f"IDs inválidos en {fight['fight_id']}")
        day = fight['event_date']
        a, b = (_snapshot(states[ids[0]], static.get(ids[0], {}), day),
                _snapshot(states[ids[1]], static.get(ids[1], {}), day))
        yield fight, result, ids, day, a, b
        method = str(fight.get('method', '')).upper().strip()
        for side, own_result, opponent_rate in ((0, 'win' if result == 'f1' else 'loss' if result == 'f2' else result, b['win_rate_smooth']),
                                                (1, 'win' if result == 'f2' else 'loss' if result == 'f1' else result, a['win_rate_smooth'])):
            own, other = ('f1', 'f2') if side == 0 else ('f2', 'f1')
            vals = {'kd_landed': fight.get(f'{own}_kd'), 'kd_absorbed': fight.get(f'{other}_kd'),
                    'str_landed': fight.get(f'{own}_str'), 'str_absorbed': fight.get(f'{other}_str'),
                    'td_landed': fight.get(f'{own}_td'), 'td_absorbed': fight.get(f'{other}_td'),
                    'sub_att': fight.get(f'{own}_sub'), 'fight_seconds': fight.get('total_seconds')}
            _add(states[ids[side]], own_result, method, day, opponent_rate,
                 {k: _number(v) for k, v in vals.items()})


def build_fight_features(fights, fighters):
    """Devuelve una fila por pelea terminada, con snapshots anteriores al combate.

    `pending` no se juega ni actualiza estado. Draw/NC actualizan estado sin etiqueta.
    Las columnas `a_*`/`b_*` contienen snapshots para baselines y pruebas.
    """
    fights, static = _prepare(fights, fighters)
    states = defaultdict(_state)
    rows = []
    for fight, result, ids, day, a, b in _iter_fights(fights, static, states):
        row = {'fight_id': fight['fight_id'], 'event_date': day.date().isoformat(),
               'result': result, 'label': int(result == 'f1') if result in ('f1', 'f2') else np.nan,
               'f1_id': ids[0], 'f2_id': ids[1]}
        row.update({f'a_{k}': v for k, v in a.items()})
        row.update({f'b_{k}': v for k, v in b.items()})
        row.update(feature_row(a, b, fight.get('title_fight'), fight.get('weight_class', '')))
        rows.append(row)
    return pd.DataFrame(rows)


def current_snapshots(fights, fighters, fighter_ids, day=None):
    """Snapshot de cada `fighter_id` al día `day` (hoy por defecto) tras TODAS sus peleas terminadas anteriores
    a ese día: la entrada correcta para predecir una pelea futura. Un peleador sin peleas recibe estado de debut."""
    day = pd.Timestamp(day).normalize() if day is not None else pd.Timestamp.today().normalize()
    fights, static = _prepare(fights, fighters)
    fights = fights[fights['event_date'] < day]
    states = defaultdict(_state)
    for _ in _iter_fights(fights, static, states):
        pass
    return {fid: _snapshot(states[fid] if fid in states else _state(), static.get(fid, {}), day)
            for fid in fighter_ids}


def orient(features, swap):
    """Invierte A/B y etiqueta en las filas indicadas; conserva las features simétricas."""
    out = features.copy()
    swap = np.asarray(swap, dtype=bool)
    for col in DIFF_COLUMNS:
        out.loc[swap, col] = -out.loc[swap, col]
    # copy=True: con la máscara toda True, pandas 3 devuelve una vista y el swap sobrescribe su propia fuente.
    for name in ('age_at_fight', 'height_cm', 'reach_cm'):
        ca, cb = f'{name}_a', f'{name}_b'
        out.loc[swap, [ca, cb]] = out.loc[swap, [cb, ca]].to_numpy(copy=True)
    for name in STATE_FIELDS:
        ca, cb = f'a_{name}', f'b_{name}'
        out.loc[swap, [ca, cb]] = out.loc[swap, [cb, ca]].to_numpy(copy=True)
    out.loc[swap, 'label'] = 1 - out.loc[swap, 'label']
    out.loc[swap, ['f1_id', 'f2_id']] = out.loc[swap, ['f2_id', 'f1_id']].to_numpy(copy=True)
    return out
