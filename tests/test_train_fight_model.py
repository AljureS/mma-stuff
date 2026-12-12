"""Contratos de point-in-time, orientación, split y artefactos offline."""
import json
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
from fight_features import DIFF_COLUMNS, FEATURE_COLUMNS, build_fight_features, orient  # noqa: E402
from train_fight_model import temporal_split, train  # noqa: E402

FIGHTS = ROOT / 'tests/fixtures/fights_mini.csv'
FIGHTERS = ROOT / 'tests/fixtures/fighters_mini.csv'


def mini():
    return build_fight_features(pd.read_csv(FIGHTS), pd.read_csv(FIGHTERS))


def test_point_in_time_and_current_profile_aggregates_ignored():
    frame = mini().set_index('fight_id')
    first, third = frame.loc['b01'], frame.loc['b03']
    assert first.a_ufc_fights == 0
    assert first.a_ufc_wins == 0
    assert first.a_is_debut == 1
    assert np.isnan(first.a_avg_str_landed)
    assert third.a_ufc_fights == 2
    assert third.a_ufc_wins == 1
    assert third.a_ufc_draws_nc == 1
    assert third.a_avg_str_landed == 15
    assert third.a_win_rate_smooth == 0.5
    assert third.a_opp_quality == 0.5
    assert third.a_ufc_wins != 99  # wins actual del CSV estático
    assert frame.loc['b05'].a_ufc_fights == 4  # NC sí acumula
    assert 'b06' not in frame.index  # pending ni siquiera modifica estado
    assert frame.loc['b13'].a_ufc_fights == 5


def test_orientation_is_antisymmetric_and_label_flips():
    original = mini().query("result == 'f1' or result == 'f2'").reset_index(drop=True)
    flipped = orient(original, np.ones(len(original), dtype=bool))
    for col in DIFF_COLUMNS:
        np.testing.assert_allclose(original[col].to_numpy(dtype=float),
                                   -flipped[col].to_numpy(dtype=float), equal_nan=True)
    np.testing.assert_array_equal(flipped.label, 1 - original.label)
    for name in ('age_at_fight', 'height_cm', 'reach_cm'):
        np.testing.assert_allclose(flipped[f'{name}_a'], original[f'{name}_b'], equal_nan=True)
        np.testing.assert_allclose(flipped[f'{name}_b'], original[f'{name}_a'], equal_nan=True)
    np.testing.assert_array_equal(flipped.f1_id, original.f2_id)
    np.testing.assert_array_equal(flipped.f2_id, original.f1_id)


def test_temporal_split_and_exclusions():
    frame = mini()
    valid = frame[frame.result.isin(('f1', 'f2'))].reset_index(drop=True)
    tr, va, te = temporal_split(valid)
    assert tr.event_date.max() < va.event_date.min() <= va.event_date.max() < te.event_date.min()
    assert set(tr.fight_id).isdisjoint(va.fight_id)
    assert set(te.fight_id).isdisjoint(va.fight_id)
    assert 'b02' not in set(valid.fight_id)  # draw
    assert 'b04' not in set(valid.fight_id)  # NC
    assert 'b06' not in set(frame.fight_id)  # pending


def test_train_writes_reproducible_probabilities(tmp_path):
    out = tmp_path / 'real'
    metrics = train(FIGHTS, FIGHTERS, out, report_path=out / 'REPORTE.md')  # nunca pisar el reporte real
    assert metrics['conteos'] == {'filas_total': 14, 'evaluables': 11,
                                  'draw': 1, 'nc': 1, 'pending': 1}
    assert len(metrics['test']['siempre_f1']['ic95_wilson']) == 2
    assert metrics['test']['xgboost']['n'] == len(pd.read_csv(out / 'test_predictions.csv'))
    assert metrics['test']['mas_joven']['diff_vs_baseline']['B'] == 10000
    assert (out / 'metrics.json').exists()
    assert (out / 'feature_columns.json').exists()
    assert (out / 'fight_model.pkl').exists()
    assert (out / 'REPORTE.md').exists() and 'Sensibilidad al orden' in (out / 'REPORTE.md').read_text()
    assert metrics['test']['xgboost']['ic95_bootstrap_por_fecha']['B'] == 10000
    assert len(metrics['fuentes']['fights_sha256']) == 64 and metrics['fuentes']['versiones']['xgboost']
    columns = json.loads((out / 'feature_columns.json').read_text())
    assert columns == FEATURE_COLUMNS
    with (out / 'fight_model.pkl').open('rb') as fh:
        model = pickle.load(fh)
    predictions = pd.read_csv(out / 'test_predictions.csv')
    np.testing.assert_allclose(model.predict_proba(predictions[columns])[:, 1],
                               predictions.p_xgboost, rtol=0, atol=1e-6)


def test_current_snapshots_match_pre_fight_state():
    from fight_features import current_snapshots, feature_row, STATE_FIELDS
    fights, fighters = pd.read_csv(FIGHTS), pd.read_csv(FIGHTERS)
    frame = mini().set_index('fight_id')
    row = frame.loc['b03']
    snaps = current_snapshots(fights, fighters, [row.f1_id, row.f2_id, 'nadie'], day=row.event_date)
    for name in STATE_FIELDS:  # el estado "al día de la pelea" es exactamente el snapshot previo de esa pelea
        np.testing.assert_allclose(snaps[row.f1_id][name], row[f'a_{name}'], equal_nan=True)
        np.testing.assert_allclose(snaps[row.f2_id][name], row[f'b_{name}'], equal_nan=True)
    assert snaps['nadie']['ufc_fights'] == 0 and snaps['nadie']['is_debut'] == 1  # desconocido = debut
    vector = feature_row(snaps[row.f1_id], snaps[row.f2_id], 0, 'Lightweight')
    assert list(vector) == FEATURE_COLUMNS and vector['weight_lbs'] == 155 and vector['is_womens'] == 0
    assert vector['win_rate_smooth_diff'] == row['win_rate_smooth_diff']
