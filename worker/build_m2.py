#!/usr/bin/env python3
"""Извлича линия М2 от Sofia Traffic GTFS и строи компактен m2.json.
Употреба: python3 build_m2.py gtfs-static.zip m2.json
"""
import csv, io, sys, json, zipfile, collections

def sec(s):
    h, m, x = map(int, s.split(':'))
    return h * 3600 + m * 60 + x

def rows(z, name):
    with z.open(name) as f:
        yield from csv.DictReader(io.TextIOWrapper(f, encoding='utf-8-sig'))

def build(zip_path):
    z = zipfile.ZipFile(zip_path)
    trips = {t['trip_id']: t for t in rows(z, 'trips.txt') if t['route_id'] == 'M2'}
    stops = {}
    for r in rows(z, 'stop_times.txt'):
        if r['trip_id'] in trips:
            stops.setdefault(r['trip_id'], []).append(r)

    info = {}                      # service_id -> (dir, departure, offsets)
    for tid, rs in stops.items():
        rs.sort(key=lambda r: int(r['stop_sequence']))
        t = trips[tid]
        d = 'V' if t['trip_headsign'].upper().startswith('ВИТОША') else 'O'   # към Витоша / към Обеля
        a = [sec(r['arrival_time']) for r in rs]
        info[t['service_id']] = (d, a[0], [x - a[0] for x in a])

    # най-честият профил на пътуване по посока
    prof = {}
    for d in ('V', 'O'):
        c = collections.Counter(tuple(i[2]) for i in info.values() if i[0] == d)
        prof[d] = list(c.most_common(1)[0][0])

    by_date = collections.defaultdict(list)
    svc = set(info)
    for r in rows(z, 'calendar_dates.txt'):
        if r['service_id'] in svc and r['exception_type'] == '1':
            by_date[r['date']].append(info[r['service_id']])

    patterns, date_map = {}, {}
    for date, lst in by_date.items():
        key = tuple(sorted((d, dep) for d, dep, _ in lst))
        pid = patterns.setdefault(key, 'p%d' % len(patterns))
        date_map[date] = pid
    out_patterns = {}
    for key, pid in patterns.items():
        out_patterns[pid] = {
            'V': [dep for d, dep in key if d == 'V'],
            'O': [dep for d, dep in key if d == 'O'],
        }
    # най-големият шаблон = делник
    names = {}
    order = sorted(out_patterns, key=lambda p: -(len(out_patterns[p]['V']) + len(out_patterns[p]['O'])))
    for i, p in enumerate(order):
        names[p] = 'weekday' if i == 0 else 'weekend'
    return {
        'route': 'M2',
        'stations': 13,
        'travel': prof,                       # секунди от тръгване до всяка станция
        'patterns': {names[p]: v for p, v in out_patterns.items()},
        'dates': {d: names[p] for d, p in sorted(date_map.items())},
    }

if __name__ == '__main__':
    data = build(sys.argv[1])
    json.dump(data, open(sys.argv[2], 'w'), separators=(',', ':'), ensure_ascii=False)
    print('OK', sys.argv[2], {k: len(v) for k, v in data['patterns'].items()},
          'dates:', len(data['dates']))
