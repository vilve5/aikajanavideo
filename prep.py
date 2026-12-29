import json, datetime, math, colorsys
from collections import defaultdict

SRC = '/tmp/agent-files/session-uploads-87176bb1/01a2c1a6-370f-706e-b787-0ff2b50bb45e/Aikajana.json'
OUT = '/workspace/aikajana/trips.json'

def t2dt(t): return datetime.datetime.fromisoformat(t)
def epoch(t): return t.timestamp()

def parse_ll(s):
    lat, lon = s.replace('°', '').split(',')
    return float(lat), float(lon)

data = json.load(open(SRC))
segs = data['semanticSegments']
y26 = [s for s in segs if s['startTime'].startswith('2026')]

# collect path points per 2026
path_pts = []
for s in y26:
    tp = s.get('timelinePath')
    if not tp: continue
    for p in tp:
        t = p['time']
        if t.startswith('2026'):
            lat, lon = parse_ll(p['point'])
            path_pts.append((epoch(t2dt(t)), lat, lon))
path_pts.sort()
print('path points:', len(path_pts))

trips = []
acts = [s for s in y26 if 'activity' in s]
acts.sort(key=lambda s: s['startTime'])
for i, s in enumerate(acts):
    a = s['activity']
    st, en = t2dt(s['startTime']), t2dt(s['endTime'])
    dist = float(a.get('distanceMeters', 0))
    if en <= st: continue
    s_ll = parse_ll(a['start']['latLng']); e_ll = parse_ll(a['end']['latLng'])
    # path points within window (+/- 3 min)
    w0, w1 = epoch(st) - 180, epoch(en) + 180
    pts = [(lat, lon) for (t, lat, lon) in path_pts if w0 <= t <= w1]
    # dedupe consecutive identical
    ded = []
    for p in pts:
        if not ded or (abs(ded[-1][0]-p[0]) > 1e-7 or abs(ded[-1][1]-p[1]) > 1e-7):
            ded.append(p)
    if len(ded) < 2:
        ded = [s_ll, e_ll]
    hue = (i * 0.6180339887498949) % 1.0
    r, g, b = colorsys.hsv_to_rgb(hue, 0.85, 1.0)
    trips.append({
        'start': epoch(st), 'end': epoch(en),
        'dist': dist, 'type': a['topCandidate']['type'],
        'color': [int(r*255), int(g*255), int(b*255)],
        'pts': [[round(la, 6), round(lo, 6)] for la, lo in ded],
    })

print('trips:', len(trips), 'total km:', round(sum(t['dist'] for t in trips)/1000, 1))

# scenes per month
scenes = defaultdict(list)
for t in trips:
    m = datetime.datetime.fromtimestamp(t['start']).month
    scenes[m].append(t)
summary = {}
for m in sorted(scenes):
    ts = scenes[m]
    lats = [p[0] for t in ts for p in t['pts']]
    lons = [p[1] for t in ts for p in t['pts']]
    km = sum(t['dist'] for t in ts)/1000
    summary[m] = {'n': len(ts), 'km': round(km,1),
                  'bbox': [min(lats), max(lats), min(lons), max(lons)]}
    print(f"month {m:02d}: {len(ts):4d} trips, {km:8.1f} km, bbox lat {min(lats):.2f}..{max(lats):.2f} lon {min(lons):.2f}..{max(lons):.2f}")

json.dump({'trips': trips, 'scenes': summary}, open(OUT, 'w'))
print('saved', OUT)
