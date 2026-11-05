"""Tests offline de scripts/build_fight_dataset.py (fixtures reales de UFCStats + variantes sintéticas, sin red)."""
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
import build_fight_dataset as b  # noqa: E402

FIXTURES = ROOT / 'tests' / 'fixtures'
EVENT_HTML = (FIXTURES / 'ufcstats_event_allen_duncan.html').read_text()


@pytest.fixture(scope='module')
def event_rows():
    return b.parse_event(EVENT_HTML, '7f98d9d5a10fa25c')


def test_parse_event_header(event_rows):
    assert len(event_rows) == 12
    assert {r['event_name'] for r in event_rows} == {'UFC Fight Night: Allen vs. Duncan'}
    assert {r['event_date'] for r in event_rows} == {'2026-10-10'}
    assert {r['location'] for r in event_rows} == {'Las Vegas, Nevada, USA'}
    assert [r['bout_order'] for r in event_rows] == list(range(12))


def test_parse_event_main_event_row(event_rows):
    r = event_rows[0]
    assert r['fight_id'] == '7db1a3dac7e343e7'
    assert (r['f1_name'], r['f2_name']) == ('Brendan Allen', 'Christian Leroy Duncan')
    assert (r['f1_id'], r['f2_id']) == ('2f181c0467965b98', 'a93f94c923c3a9cb')
    assert r['result'] == 'f1'  # UFCStats lista al ganador primero
    assert (r['method'], r['method_detail']) == ('SUB', 'Rear Naked Choke')
    assert (r['round'], r['time'], r['total_seconds']) == (5, '2:46', 4 * 300 + 2 * 60 + 46)
    assert r['weight_class'] == 'Middleweight' and r['title_fight'] == 0 and r['bonus'] == 'perf.png'
    assert (r['f1_kd'], r['f2_kd'], r['f1_str'], r['f2_str']) == (0, 0, 51, 106)
    assert (r['f1_td'], r['f2_td'], r['f1_sub'], r['f2_sub']) == (4, 0, 2, 0)


def test_parse_event_draw_and_columns(event_rows):
    draws = [r for r in event_rows if r['result'] == 'draw']
    assert len(draws) == 1
    assert draws[0]['f1_name'] and draws[0]['f2_name'] and draws[0]['method']
    assert all(set(r) == set(b.FIGHT_COLUMNS) for r in event_rows)
    assert all(r['result'] in ('f1', 'draw', 'nc', 'pending') for r in event_rows)


def test_parse_event_pending_when_no_result_flag():
    assert EVENT_HTML.count('>win<') >= 11
    rows = b.parse_event(EVENT_HTML.replace('>win<', '><'), 'x')
    assert {r['result'] for r in rows} == {'pending', 'draw'}


def test_parse_event_nc_flag():
    html = EVENT_HTML.replace('>win<', '>nc<', 1)  # solo la estelar pasa a no contest
    rows = b.parse_event(html, 'x')
    assert rows[0]['result'] == 'nc' and rows[0]['f1_name'] == 'Brendan Allen'
    assert [r['result'] for r in rows[1:]].count('f1') == 10


def test_parse_event_row_without_data_link_keeps_order_and_id():
    html = EVENT_HTML.replace(' data-link="http://ufcstats.com/fight-details/7db1a3dac7e343e7"', '', 1)
    assert html != EVENT_HTML
    rows = b.parse_event(html, 'x')
    assert len(rows) == 12 and rows[0]['bout_order'] == 0
    assert rows[0]['fight_id'] == '7db1a3dac7e343e7'  # recuperado del <a href> de la fila
    assert rows[1]['fight_id'] == '295339c08c80a3cf' and rows[1]['bout_order'] == 1


def test_parse_event_title_fight_from_belt_image():
    assert 'belt.png' not in EVENT_HTML
    start = EVENT_HTML.index('fight-details/7db1a3dac7e343e7')  # fila estelar: su bono perf.png pasa a cinturón
    html = EVENT_HTML[:start] + EVENT_HTML[start:].replace('perf.png', 'belt.png', 1)
    rows = b.parse_event(html, 'x')
    assert rows[0]['title_fight'] == 1 and rows[0]['bonus'] == ''
    assert sum(r['title_fight'] for r in rows) == 1


def test_total_seconds_blank_before_unified_rules():
    html = EVENT_HTML.replace('October 10, 2026', 'May 30, 1997')
    rows = b.parse_event(html, 'x')
    assert {r['event_date'] for r in rows} == {'1997-05-30'}
    assert all(r['total_seconds'] == '' for r in rows)
    assert rows[0]['round'] == 5 and rows[0]['time'] == '2:46'  # los crudos se conservan


def test_parse_fighters_list_fixture():
    rows = b.parse_fighters_list((FIXTURES / 'ufcstats_fighters_R.html').read_text())
    assert len(rows) == 5
    rosas = next(r for r in rows if r['name'] == 'Raul Rosas Jr.')
    assert rosas['fighter_id'] == 'fe2babf95de24fb1'
    assert (rosas['height_cm'], rosas['reach_cm'], rosas['stance']) == (175.26, 170.18, 'Switch')
    assert (rosas['wins'], rosas['losses'], rosas['draws']) == (12, 1, 0)
    assert rosas['dob'] == '' and set(rosas) == set(b.FIGHTER_COLUMNS)
    assert rows[0]['reach_cm'] == ''  # '--' en UFCStats → vacío, nunca 0


def test_parse_profile_dob():
    assert b.parse_profile_dob((FIXTURES / 'ufcstats_fighter_rosas_jr.html').read_text()) == '2004-10-08'
    assert b.parse_profile_dob('<ul><li class="b-list__box-list-item"><i class="b-list__box-item-title">DOB:</i>'
                               '--</li></ul>') is None


def test_parse_events_list_minimal():
    html = '''<table><tr class="b-statistics__table-row"><td></td></tr>
    <tr class="b-statistics__table-row"><td><a class="b-link" href="http://ufcstats.com/event-details/55e94a9b525dcf45">
    UFC Fight Night: Buckley vs. Malott</a><span class="b-statistics__date">October 17, 2026</span></td></tr>
    <tr class="b-statistics__table-row"><td><a class="b-link" href="http://ufcstats.com/event-details/a6a9ab5a824e8f66">
    UFC 2: No Way Out</a><span class="b-statistics__date">March 11, 1994</span></td></tr></table>'''
    assert b.parse_events_list(html) == [('55e94a9b525dcf45', 'UFC Fight Night: Buckley vs. Malott', '2026-10-17'),
                                         ('a6a9ab5a824e8f66', 'UFC 2: No Way Out', '1994-03-11')]


def test_parse_date_formats():
    assert b.parse_date('October 10, 2026') == '2026-10-10'
    assert b.parse_date('Sep. 26, 2026') == '2026-09-26'
    assert b.parse_date('Oct 08, 2004') == '2004-10-08'
    assert b.parse_date('--') is None and b.parse_date(None) is None
    assert b._int_or_blank('--') == '' and b._int_or_blank('7') == 7


# ----------------------------------------------------------------------------- cache y reanudación
class FakeResponse:
    def __init__(self, text, status_code=200):
        self.text, self.status_code = text, status_code


class FakeCollector:
    def __init__(self, responses):
        self.responses, self.calls, self.request_delay = list(responses), 0, 0

    def _get(self, url, timeout):
        self.calls += 1
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def _fetcher(responses, monkeypatch):
    monkeypatch.setattr(b.time, 'sleep', lambda s: None)
    f = b.Fetcher.__new__(b.Fetcher)
    f.collector, f.requests = FakeCollector(responses), 0
    return f


def test_truncated_cache_is_discarded_and_refetched(tmp_path, monkeypatch):
    path = tmp_path / 'e.html'
    path.write_text('<html><body>a medias')  # sin </html>: proceso muerto a mitad de escritura
    f = _fetcher([FakeResponse('<html>ok</html>')], monkeypatch)
    assert f.get('http://x', path) == '<html>ok</html>'
    assert path.read_text() == '<html>ok</html>' and f.collector.calls == 1 and f.requests == 1
    assert not list(tmp_path.glob('*.tmp'))


def test_complete_cache_is_reused_without_network(tmp_path, monkeypatch):
    path = tmp_path / 'e.html'
    path.write_text('<html>viejo</html>')
    f = _fetcher([], monkeypatch)
    assert f.get('http://x', path) == '<html>viejo</html>' and f.collector.calls == 0


def test_incomplete_or_challenge_response_is_not_cached(tmp_path, monkeypatch):
    path = tmp_path / 'e.html'
    f = _fetcher([FakeResponse('<html>var nonce="abc"</html>'), FakeResponse('<html>cortado'),
                  FakeResponse('<html>bien</html>')], monkeypatch)
    assert f.get('http://x', path) == '<html>bien</html>' and f.collector.calls == 3
    assert path.read_text() == '<html>bien</html>'


def test_stale_copy_is_used_when_download_fails(tmp_path, monkeypatch):
    path = tmp_path / 'lista.html'
    path.write_text('<html>copia anterior</html>')
    f = _fetcher([ConnectionError('down')] * 3, monkeypatch)
    assert f.get('http://x', path, max_age_s=0) == '<html>copia anterior</html>'
    assert f.collector.calls == 3


def test_empty_inputs_never_overwrite_outputs(tmp_path, monkeypatch):
    raw = tmp_path / 'raw'
    for sub in ('events', 'fighters', 'profiles'):
        (raw / sub).mkdir(parents=True)
    pending = EVENT_HTML.replace('>win<', '><').replace('>draw<', '><')  # todas las peleas pendientes
    assert {r['result'] for r in b.parse_event(pending, 'x')} == {'pending'}
    (raw / 'events' / 'ev1.html').write_text(pending)
    monkeypatch.setattr(b, 'RAW', raw)
    monkeypatch.setattr(b, 'FIGHTS_CSV', tmp_path / 'fights.csv')
    monkeypatch.setattr(b, 'FIGHTERS_CSV', tmp_path / 'fighters.csv')
    (tmp_path / 'fights.csv').write_text('previo')
    with pytest.raises(SystemExit):
        b.parse_all()
    assert (tmp_path / 'fights.csv').read_text() == 'previo'
    (raw / 'events_completed_all.html').write_text('<html><body>sin filas</body></html>')
    with pytest.raises(SystemExit):
        b.fetch_events(_fetcher([], monkeypatch))


def test_parse_all_excludes_pending_and_merges_dob(tmp_path, monkeypatch):
    raw = tmp_path / 'raw'
    (raw / 'events').mkdir(parents=True)
    (raw / 'fighters').mkdir()
    (raw / 'profiles').mkdir()
    (raw / 'events' / 'ev1.html').write_text(EVENT_HTML.replace('>win<', '><', 1))  # estelar pendiente
    (raw / 'fighters' / 'r.html').write_text((FIXTURES / 'ufcstats_fighters_R.html').read_text())
    # perfil de un peleador con pelea terminada (Jai Herbert) que NO está en la lista alfabética cacheada
    (raw / 'profiles' / '4c88a1db5a46c6a4.html').write_text((FIXTURES / 'ufcstats_fighter_rosas_jr.html').read_text())
    # y el de Brendan Allen, cuya única pelea queda pendiente: no debe generar fila
    (raw / 'profiles' / '2f181c0467965b98.html').write_text((FIXTURES / 'ufcstats_fighter_rosas_jr.html').read_text())
    monkeypatch.setattr(b, 'RAW', raw)
    monkeypatch.setattr(b, 'FIGHTS_CSV', tmp_path / 'fights.csv')
    monkeypatch.setattr(b, 'FIGHTERS_CSV', tmp_path / 'fighters.csv')
    b.parse_all()
    fights = (tmp_path / 'fights.csv').read_text().splitlines()
    assert len(fights) == 1 + 11 and 'pending' not in (tmp_path / 'fights.csv').read_text()
    assert 'Brendan Allen' not in (tmp_path / 'fights.csv').read_text()  # su pelea quedó pendiente
    fighters = (tmp_path / 'fighters.csv').read_text()
    assert re.search(r'^4c88a1db5a46c6a4,Jai Herbert,.*,2004-10-08$', fighters, re.M)  # fila mínima + DOB
    assert '2f181c0467965b98' not in fighters
    assert not list(tmp_path.glob('*.tmp'))
