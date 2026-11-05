"""Construye el dataset de peleas de UFCStats para entrenar y evaluar el modelo real.

Dos etapas separadas para no repetir red:
  fetch-*   descarga HTML a data/ufcstats_raw/ (1 req/s vía MMADataCollector._get, que resuelve
            el challenge anti-bot y aplica el throttle global); reanudable: lo cacheado no se repite.
            Cada archivo se escribe en un temporal y se renombra de forma atómica; solo se acepta un
            HTML completo (con `</html>`), así un proceso muerto a mitad de escritura no deja basura.
  parse     lee SOLO la cache y escribe data/fights.csv y data/fighters_static.csv.

Uso (desde la raíz del repo, con el venv):
  python scripts/build_fight_dataset.py all            # eventos → peleadores → parse → perfiles → parse
  python scripts/build_fight_dataset.py fetch-events   # eventos de los últimos 10 días se refrescan cada 6 h
  python scripts/build_fight_dataset.py fetch-fighters
  python scripts/build_fight_dataset.py fetch-profiles [--limit N]   # perfiles (DOB), los más recientes primero
  python scripts/build_fight_dataset.py parse

Esquema de data/fights.csv (una fila por pelea TERMINADA; las `pending` se excluyen. Orden de UFCStats: en
peleas terminadas el GANADOR aparece como f1 → cualquier modelo debe aleatorizar/duplicar la orientación):
  event_id, event_name, event_date (ISO), location, fight_id, bout_order (0 = pelea estelar),
  f1_id, f1_name, f2_id, f2_name, result (f1|draw|nc), method, method_detail, round, time,
  total_seconds (solo eventos desde 2001-01-01, reglas unificadas de rounds de 5 min; antes queda vacío),
  weight_class, title_fight (0/1), bonus,
  f1_kd, f2_kd, f1_str, f2_str, f1_td, f2_td, f1_sub, f2_sub   (vacío si UFCStats muestra '--')
Esquema de data/fighters_static.csv:
  fighter_id, name, first, last, nickname, height_cm, weight_lbs, reach_cm, stance,
  wins, losses, draws (récord de carrera HOY, no histórico), belt, dob (ISO, si el perfil está cacheado)
"""
import argparse
import csv
import logging
import os
import re
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
from data_collection import MMADataCollector  # noqa: E402

RAW = ROOT / 'data' / 'ufcstats_raw'
FIGHTS_CSV = ROOT / 'data' / 'fights.csv'
FIGHTERS_CSV = ROOT / 'data' / 'fighters_static.csv'
EVENTS_URL = 'http://ufcstats.com/statistics/events/completed?page=all'
FIGHTERS_URL = 'http://ufcstats.com/statistics/fighters?char={char}&page=all'
EVENT_URL = 'http://ufcstats.com/event-details/{id}'
PROFILE_URL = 'http://ufcstats.com/fighter-details/{id}'
ID_RE = re.compile(r'/([0-9a-f]{16})/?$')
COMPLETE_MARKER = '</html>'           # un HTML sin esto está truncado: no se cachea / se descarta
UNIFIED_RULES_FROM = '2001-01-01'     # desde aquí los rounds previos duran 5 min y total_seconds es fiable
RECENT_DAYS, RECENT_MAX_AGE_S = 10, 6 * 3600  # eventos recientes se refrescan (resultados que llegan tarde)

FIGHT_COLUMNS = ['event_id', 'event_name', 'event_date', 'location', 'fight_id', 'bout_order',
                 'f1_id', 'f1_name', 'f2_id', 'f2_name', 'result', 'method', 'method_detail', 'round', 'time',
                 'total_seconds', 'weight_class', 'title_fight', 'bonus',
                 'f1_kd', 'f2_kd', 'f1_str', 'f2_str', 'f1_td', 'f2_td', 'f1_sub', 'f2_sub']
FIGHTER_COLUMNS = ['fighter_id', 'name', 'first', 'last', 'nickname', 'height_cm', 'weight_lbs', 'reach_cm',
                   'stance', 'wins', 'losses', 'draws', 'belt', 'dob']

logger = logging.getLogger('build_fight_dataset')


def write_atomic(path, text):
    """Escribe `text` en `path` sin dejar nunca un archivo parcial (temporal + os.replace)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(text)
    os.replace(tmp, path)


def write_csv_atomic(path, columns, rows):
    tmp = path.with_name(path.name + '.tmp')
    with open(tmp, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=columns)
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


def cached_html(path):
    """HTML cacheado completo, o None (y borra el archivo si está truncado)."""
    if not path.exists():
        return None
    text = path.read_text()
    if COMPLETE_MARKER not in text:
        logger.warning('cache truncada, se descarta: %s', path.name)
        path.unlink()
        return None
    return text


# ----------------------------------------------------------------------------- descarga con cache
class Fetcher:
    def __init__(self, request_delay=1.0):
        self.collector = MMADataCollector()
        self.collector.request_delay = request_delay
        self.requests = 0

    def get(self, url, path, max_age_s=None, retries=3):
        """HTML de `url` usando `path` como cache. Solo cachea páginas completas; si la descarga falla y hay
        una copia anterior (aunque esté vencida), la devuelve con un warning en vez de None."""
        old = cached_html(path)
        if old is not None and (max_age_s is None or time.time() - path.stat().st_mtime < max_age_s):
            return old
        for attempt in range(retries):
            try:
                resp = self.collector._get(url, timeout=30)
                text = resp.text
                if resp.status_code == 200 and 'var nonce' not in text and COMPLETE_MARKER in text:
                    write_atomic(path, text)
                    self.requests += 1
                    return text
                logger.warning('respuesta inválida (HTTP %s, %d bytes) en %s (intento %d)',
                               resp.status_code, len(text), url, attempt + 1)
            except Exception as e:  # red caída, timeout: esperar y reintentar
                logger.warning('error en %s (intento %d): %s', url, attempt + 1, e)
            time.sleep(5 * (attempt + 1))
        if old is not None:
            logger.warning('sin respuesta válida para %s; se usa la copia anterior de la cache', url)
            return old
        logger.error('sin respuesta válida para %s; se omite', url)
        return None


# ----------------------------------------------------------------------------- parsers (solo HTML)
def _texts(td):
    return [p.get_text(strip=True) for p in td.select('p')]


def _int_or_blank(text):
    text = (text or '').strip()
    return int(text) if text.isdigit() else ''


def parse_date(text):
    text = (text or '').strip()
    for fmt in ('%B %d, %Y', '%b. %d, %Y', '%b %d, %Y'):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def parse_events_list(html):
    """Lista de eventos completados: [(event_id, name, date ISO)] en el orden de la página (recientes primero)."""
    soup = BeautifulSoup(html, 'html.parser')
    events = []
    for tr in soup.select('tr.b-statistics__table-row'):
        a = tr.select_one('a.b-link[href*="/event-details/"]')
        d = tr.select_one('span.b-statistics__date')
        if not a or not d:
            continue
        m = ID_RE.search(a['href'])
        if m:
            events.append((m.group(1), a.get_text(strip=True), parse_date(d.get_text(strip=True))))
    return events


def parse_event(html, event_id):
    """Peleas de una página de evento, en filas con el esquema de FIGHT_COLUMNS (incluye `pending`)."""
    soup = BeautifulSoup(html, 'html.parser')
    title = soup.select_one('h2.b-content__title')
    event_name = title.get_text(strip=True) if title else ''
    event_date, location = None, ''
    for li in soup.select('li.b-list__box-list-item'):
        text = li.get_text(' ', strip=True)
        if text.startswith('Date:'):
            event_date = parse_date(text[5:])
        elif text.startswith('Location:'):
            location = text[9:].strip()
    rows = []
    for tr in soup.select('tr.b-fight-details__table-row'):
        cells = tr.select('td')
        if len(cells) < 10:
            continue  # cabecera u otra fila sin datos
        fighters = cells[1].select('a[href*="/fighter-details/"]')
        if len(fighters) != 2:
            continue
        link = tr.get('data-link') or next((a['href'] for a in tr.select('a[href*="/fight-details/"]')), '')
        m = ID_RE.search(link)
        fight_id = m.group(1) if m else ''
        flags = [t.lower() for t in _texts(cells[0])]
        if 'win' in flags:
            result = 'f1'
        elif 'draw' in flags:
            result = 'draw'
        elif 'nc' in flags:
            result = 'nc'
        else:
            result = 'pending'
        ids = [(ID_RE.search(a['href']) or [None, ''])[1] for a in fighters]
        names = [a.get_text(strip=True) for a in fighters]
        kd, strikes, td, sub = [(_texts(cells[i]) + ['', ''])[:2] for i in (2, 3, 4, 5)]
        wc_text = cells[6].get_text(' ', strip=True)
        imgs = [img.get('src', '').rsplit('/', 1)[-1] for img in cells[6].select('img')]
        method = (_texts(cells[7]) + ['', ''])[:2]
        rnd = _int_or_blank(cells[8].get_text(strip=True))
        t = cells[9].get_text(strip=True)
        total = ''
        if rnd != '' and re.fullmatch(r'\d+:\d{2}', t) and event_date and event_date >= UNIFIED_RULES_FROM:
            mm, ss = t.split(':')
            total = (rnd - 1) * 300 + int(mm) * 60 + int(ss)
        rows.append({
            'event_id': event_id, 'event_name': event_name, 'event_date': event_date, 'location': location,
            'fight_id': fight_id, 'bout_order': len(rows),
            'f1_id': ids[0], 'f1_name': names[0], 'f2_id': ids[1], 'f2_name': names[1],
            'result': result, 'method': method[0], 'method_detail': method[1], 'round': rnd, 'time': t,
            'total_seconds': total, 'weight_class': wc_text,
            'title_fight': int('belt.png' in imgs), 'bonus': ','.join(i for i in imgs if i != 'belt.png'),
            'f1_kd': _int_or_blank(kd[0]), 'f2_kd': _int_or_blank(kd[1]),
            'f1_str': _int_or_blank(strikes[0]), 'f2_str': _int_or_blank(strikes[1]),
            'f1_td': _int_or_blank(td[0]), 'f2_td': _int_or_blank(td[1]),
            'f1_sub': _int_or_blank(sub[0]), 'f2_sub': _int_or_blank(sub[1]),
        })
    return rows


def parse_fighters_list(html, collector=None):
    """Filas de la lista alfabética de peleadores (altura/peso/alcance/stance/récord actual)."""
    c = collector or MMADataCollector()
    soup = BeautifulSoup(html, 'html.parser')
    out = []
    for tr in soup.select('tr.b-statistics__table-row'):
        cells = tr.select('td')
        if len(cells) < 10:
            continue
        a = cells[0].select_one('a[href*="/fighter-details/"]')
        if not a:
            continue
        m = ID_RE.search(a['href'])
        if not m:
            continue
        vals = [td.get_text(strip=True) for td in cells]
        first, last, nick = vals[0], vals[1], vals[2]
        out.append({
            'fighter_id': m.group(1), 'name': f'{first} {last}'.strip(), 'first': first, 'last': last,
            'nickname': nick, 'height_cm': c._parse_height(vals[3]) or '',
            'weight_lbs': c._parse_weight(vals[4]) or '', 'reach_cm': c._parse_reach(vals[5]) or '',
            'stance': vals[6], 'wins': _int_or_blank(vals[7]), 'losses': _int_or_blank(vals[8]),
            'draws': _int_or_blank(vals[9]), 'belt': int(bool(cells[10].select('img'))) if len(cells) > 10 else 0,
            'dob': '',
        })
    return out


def parse_profile_dob(html):
    """Fecha de nacimiento ISO del perfil (None si '--' o ausente)."""
    soup = BeautifulSoup(html, 'html.parser')
    for li in soup.select('li.b-list__box-list-item'):
        title = li.select_one('i.b-list__box-item-title')
        if title and title.get_text(strip=True).startswith('DOB'):
            text = li.get_text(' ', strip=True)[len(title.get_text(' ', strip=True)):].strip()
            return parse_date(text)
    return None


# ----------------------------------------------------------------------------- etapas
def fetch_events(fetcher, today=None):
    today = today or date.today()
    html = fetcher.get(EVENTS_URL, RAW / 'events_completed_all.html', max_age_s=12 * 3600)
    if html is None:
        raise SystemExit('no hay lista de eventos (ni descargada ni en cache)')
    events = parse_events_list(html)
    if not events:
        raise SystemExit('la lista de eventos no contiene eventos (¿cambió el HTML de UFCStats?)')
    held = [(i, n, d) for i, n, d in events if d and d <= today.isoformat()]
    recent_from = (today - timedelta(days=RECENT_DAYS)).isoformat()
    logger.info('%d eventos listados, %d ya celebrados', len(events), len(held))
    done = 0
    for k, (event_id, name, d) in enumerate(held, 1):
        path = RAW / 'events' / f'{event_id}.html'
        # un evento reciente puede tener resultados aún no publicados: se refresca cada RECENT_MAX_AGE_S
        max_age = RECENT_MAX_AGE_S if d >= recent_from else None
        before = fetcher.requests
        fetcher.get(EVENT_URL.format(id=event_id), path, max_age_s=max_age)
        done += fetcher.requests - before
        if k % 50 == 0:
            logger.info('eventos: %d/%d (descargados en esta corrida: %d)', k, len(held), done)
    logger.info('eventos listos: %d en cache', len(list((RAW / 'events').glob('*.html'))))


def fetch_fighters(fetcher):
    for ch in 'abcdefghijklmnopqrstuvwxyz':
        fetcher.get(FIGHTERS_URL.format(char=ch), RAW / 'fighters' / f'{ch}.html', max_age_s=12 * 3600)
    logger.info('lista de peleadores lista (26 páginas)')


def load_fights_from_cache():
    rows = []
    for path in sorted((RAW / 'events').glob('*.html')):
        html = cached_html(path)
        if html is not None:
            rows.extend(parse_event(html, path.stem))
    return rows


def fetch_profiles(fetcher, limit=None):
    """Perfiles (DOB) de los peleadores con peleas, los de actividad más reciente primero."""
    last_fight = {}
    for r in load_fights_from_cache():
        for fid in (r['f1_id'], r['f2_id']):
            if fid and (r['event_date'] or '') > last_fight.get(fid, ''):
                last_fight[fid] = r['event_date'] or ''
    order = sorted(last_fight, key=lambda f: last_fight[f], reverse=True)
    todo = [f for f in order if cached_html(RAW / 'profiles' / f'{f}.html') is None]
    if limit:
        todo = todo[:limit]
    logger.info('perfiles: %d peleadores con peleas, %d por descargar', len(order), len(todo))
    for k, fid in enumerate(todo, 1):
        fetcher.get(PROFILE_URL.format(id=fid), RAW / 'profiles' / f'{fid}.html')
        if k % 100 == 0:
            logger.info('perfiles: %d/%d', k, len(todo))
    logger.info('perfiles en cache: %d', len(list((RAW / 'profiles').glob('*.html'))))


def parse_all():
    all_rows = load_fights_from_cache()
    fights = [r for r in all_rows if r['result'] != 'pending']
    if not fights:
        raise SystemExit('ninguna pelea terminada en la cache: no se sobrescriben los CSV')
    fights.sort(key=lambda r: (r['event_date'] or '', r['event_id'], r['bout_order']))
    write_csv_atomic(FIGHTS_CSV, FIGHT_COLUMNS, fights)
    results = {}
    for r in fights:
        results[r['result']] = results.get(r['result'], 0) + 1
    logger.info('fights.csv: %d peleas de %d eventos; resultados %s; pendientes excluidas: %d', len(fights),
                len({r['event_id'] for r in fights}), results, len(all_rows) - len(fights))

    collector = MMADataCollector()
    fighters = {}
    for path in sorted((RAW / 'fighters').glob('*.html')):
        html = cached_html(path)
        if html is not None:
            for row in parse_fighters_list(html, collector):
                fighters[row['fighter_id']] = row
    # peleadores que aparecen en peleas pero no en la lista alfabética (raro): fila mínima, ANTES de los DOB
    for r in fights:
        for fid, name in ((r['f1_id'], r['f1_name']), (r['f2_id'], r['f2_name'])):
            if fid and fid not in fighters:
                fighters[fid] = {c: '' for c in FIGHTER_COLUMNS}
                fighters[fid].update({'fighter_id': fid, 'name': name})
    with_dob = 0
    for path in (RAW / 'profiles').glob('*.html'):
        fid = path.stem
        if fid in fighters:
            html = cached_html(path)
            dob = parse_profile_dob(html) if html is not None else None
            if dob:
                fighters[fid]['dob'] = dob
                with_dob += 1
    write_csv_atomic(FIGHTERS_CSV, FIGHTER_COLUMNS, sorted(fighters.values(), key=lambda r: r['name']))
    logger.info('fighters_static.csv: %d peleadores, %d con DOB', len(fighters), with_dob)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('stage', choices=['all', 'fetch-events', 'fetch-fighters', 'fetch-profiles', 'parse'])
    ap.add_argument('--limit', type=int, default=None, help='fetch-profiles: máximo de perfiles a bajar')
    ap.add_argument('--delay', type=float, default=1.0, help='segundos entre requests (mínimo del proyecto: 1.0)')
    args = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s',
                        handlers=[logging.StreamHandler(), logging.FileHandler(RAW / 'scrape.log')])
    fetcher = Fetcher(request_delay=max(args.delay, 1.0))
    t0 = time.time()
    if args.stage in ('all', 'fetch-events'):
        fetch_events(fetcher)
    if args.stage in ('all', 'fetch-fighters'):
        fetch_fighters(fetcher)
    if args.stage in ('all', 'parse'):
        parse_all()
    if args.stage in ('all', 'fetch-profiles'):
        fetch_profiles(fetcher, limit=args.limit)
        parse_all()
    logger.info('fin: %d requests en %.0f s', fetcher.requests, time.time() - t0)


if __name__ == '__main__':
    main()
