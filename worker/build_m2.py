#!/usr/bin/env python3
"""Извлича линия М2 от Sofia Traffic GTFS и строи компактен m2.json.
Употреба: python3 build_m2.py gtfs-static.zip m2.json

Ако изграждането или проверките се провалят, скриптът излиза с код 1
и НЕ записва изходния файл (старият m2.json остава непокътнат).
"""
import csv, io, sys, os, json, zipfile, collections, datetime

STATIONS = 13
MIN_DEPARTURES = 50      # минимум тръгвания на посока във всеки от шаблоните weekday/weekend
MIN_DAYS_AHEAD = 14      # разписанието трябва да покрива поне толкова дни напред


def sec(s):
    h, m, x = map(int, s.strip().split(':'))
    return h * 3600 + m * 60 + x


def rows(z, name):
    with z.open(name) as f:
        yield from csv.DictReader(io.TextIOWrapper(f, encoding='utf-8-sig'))


def build(zip_path):
    z = zipfile.ZipFile(zip_path)
    trips = {t['trip_id']: t for t in rows(z, 'trips.txt') if t['route_id'] == 'M2'}
    if not trips:
        raise ValueError('във feed-а няма курсове за route_id M2')
    stops = {}
    for r in rows(z, 'stop_times.txt'):
        if r['trip_id'] in trips:
            stops.setdefault(r['trip_id'], []).append(r)

    info = {}                      # service_id -> (dir, departure, offsets)
    skipped = 0
    for tid, rs in stops.items():
        rs.sort(key=lambda r: int(r['stop_sequence']))
        if len(rs) != STATIONS:    # непълни/съкратени курсове чупят проследяването
            skipped += 1
            continue
        t = trips[tid]
        d = 'V' if t['trip_headsign'].upper().startswith('ВИТОША') else 'O'   # към Витоша / към Обеля
        a = [sec(r['arrival_time'] or r['departure_time']) for r in rs]
        info[t['service_id']] = (d, a[0], [x - a[0] for x in a])
    if skipped:
        print('Пропуснати курсове с != %d спирки: %d' % (STATIONS, skipped), file=sys.stderr)
    if not info:
        raise ValueError('няма използваеми курсове за M2')

    # най-честият профил на пътуване по посока (при равенство - детерминиран избор)
    prof = {}
    for d in ('V', 'O'):
        c = collections.Counter(tuple(i[2]) for i in info.values() if i[0] == d)
        if not c:
            raise ValueError('няма курсове в посока ' + d)
        prof[d] = list(max(sorted(c.items()), key=lambda kv: kv[1])[0])

    by_date = collections.defaultdict(list)
    svc = set(info)
    for r in rows(z, 'calendar_dates.txt'):
        if r['service_id'] in svc and r['exception_type'] == '1':
            by_date[r['date']].append(info[r['service_id']])
    if not by_date:
        raise ValueError('няма дати за M2 в calendar_dates.txt')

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

    # weekday = шаблонът, най-често използван в пон-пет; weekend = най-често в съб-нед;
    # всички останали (празнични/специални) получават собствено име и не се презаписват.
    wd_cnt, we_cnt = collections.Counter(), collections.Counter()
    for date, pid in date_map.items():
        wd = datetime.date(int(date[:4]), int(date[4:6]), int(date[6:8])).weekday()
        (we_cnt if wd >= 5 else wd_cnt)[pid] += 1
    names = {}
    if wd_cnt:
        names[max(sorted(wd_cnt.items()), key=lambda kv: kv[1])[0]] = 'weekday'
    for pid, _ in sorted(we_cnt.items(), key=lambda kv: (-kv[1], kv[0])):
        if pid not in names:
            names[pid] = 'weekend'
            break
    n = 1
    for pid in sorted(out_patterns):
        if pid not in names:
            names[pid] = 'special%d' % n
            n += 1

    return {
        'route': 'M2',
        'stations': STATIONS,
        'travel': prof,                       # секунди от тръгване до всяка станция
        'patterns': {names[p]: out_patterns[p] for p in sorted(out_patterns, key=lambda p: names[p])},
        'dates': {d: names[p] for d, p in sorted(date_map.items())},
    }


def validate(data, today=None):
    """Връща списък с грешки (празен = всичко е наред)."""
    today = today or datetime.date.today()
    errs = []
    for d in ('V', 'O'):
        t = data['travel'].get(d, [])
        if len(t) != STATIONS:
            errs.append('travel[%s] има %d стойности вместо %d' % (d, len(t), STATIONS))
        elif any(b <= a for a, b in zip(t, t[1:])):
            errs.append('travel[%s] не е строго нарастващо' % d)
    for name in ('weekday', 'weekend'):
        p = data['patterns'].get(name)
        if not p:
            errs.append('липсва шаблон ' + name)
            continue
        for d in ('V', 'O'):
            if len(p[d]) < MIN_DEPARTURES:
                errs.append('шаблон %s/%s има само %d тръгвания' % (name, d, len(p[d])))
    for k in range(MIN_DAYS_AHEAD):
        key = (today + datetime.timedelta(days=k)).strftime('%Y%m%d')
        if key not in data['dates']:
            errs.append('разписанието не покрива %s' % key)
            break
    return errs


if __name__ == '__main__':
    if len(sys.argv) != 3:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    try:
        data = build(sys.argv[1])
    except Exception as e:
        print('ГРЕШКА при изграждане:', e, file=sys.stderr)
        sys.exit(1)
    errs = validate(data)
    if errs:
        print('ГРЕШКА - проверките не минаха:', *errs, sep='\n  - ', file=sys.stderr)
        sys.exit(1)
    tmp = sys.argv[2] + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, separators=(',', ':'), ensure_ascii=False)
    os.replace(tmp, sys.argv[2])
    print('OK', sys.argv[2], {k: len(v['V']) + len(v['O']) for k, v in data['patterns'].items()},
          'dates:', len(data['dates']))
