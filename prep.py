# -*- coding: utf-8 -*-
"""
prep.py — Aikajana.json (Google Maps Timeline -vienti) -> trips.json

Tukee kahta skeemaa:
  1) semanticSegments[] (suomenkielinen / uudempi vienti): activity- ja
     timelinePath-merkinnät, koordinaatit muodossa "lat°, lon°".
  2) semanticTimeMap.timelineObjects[] (englanninkielinen vienti):
     activitySegment.waypointPath (latitudeE7 / longitudeE7, timestamp).

Vaiheet: poimi pisteet, muunna E7 -> desimaali, järjestä aikaan,
poista virheelliset/päällekkäiset, ryhmittele matkoiksi
(katko: aikaväli > 30 min TAI etäisyys > 50 km), liitä kulkuväline,
laske km (Haversine), tallenna trips.json + koko vuoden karttarajaus.
"""
import json, math, sys, datetime, logging

logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
log = logging.getLogger('prep')

SRC = sys.argv[1] if len(sys.argv) > 1 else '/tmp/agent-files/session-uploads-87176bb1/01a2c1a6-370f-706e-b787-0ff2b50bb45e/Aikajana.json'
OUT = sys.argv[2] if len(sys.argv) > 2 else '/workspace/aikajana/trips2.json'

E7 = 1e7
MODE_MAP = {
    'FLYING': 'lentokone', 'IN_FERRY': 'laiva', 'IN_TRAIN': 'juna',
    'IN_BUS': 'linja-auto', 'IN_PASSENGER_VEHICLE': 'auto', 'IN_CAR': 'auto',
    'ON_FOOT': 'kävely', 'WALKING': 'kävely',
}
def mode_of(t): return MODE_MAP.get((t or '').upper(), 'muu')

def haversine_km(lat1, lon1, lat2, lon2):
    R = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))

def parse_latlng_str(s):
    try:
        lat, lon = s.replace('°', '').split(',')
        return float(lat), float(lon)
    except Exception:
        return None

def t2epoch(t):
    try:
        return datetime.datetime.fromisoformat(t).timestamp()
    except Exception:
        try:
            return datetime.datetime.strptime(t, '%Y-%m-%dT%H:%M:%S.%fZ').replace(tzinfo=datetime.timezone.utc).timestamp()
        except Exception:
            return None

def from_semantic_segments(data):
    """Nykyisen Aikajana.json:n skeema: activity + timelinePath."""
    pts = []  # (epoch, lat, lon)
    for seg in data.get('semanticSegments', []):
        for p in seg.get('timelinePath', []) or []:
            ll = parse_latlng_str(p.get('point', ''))
            t = t2epoch(p.get('time', ''))
            if ll and t: pts.append((t, ll[0], ll[1]))
    pts.sort()
    trips = []
    for seg in sorted(data.get('semanticSegments', []), key=lambda s: s.get('startTime', '')):
        act = seg.get('activity')
        if not act: continue
        st, en = t2epoch(seg.get('startTime', '')), t2epoch(seg.get('endTime', ''))
        if not st or not en or en <= st: continue
        s_ll = parse_latlng_str(act.get('start', {}).get('latLng', ''))
        e_ll = parse_latlng_str(act.get('end', {}).get('latLng', ''))
        if not s_ll or not e_ll:
            log.warning('ohitetaan activity ilman koordinaatteja: %s', seg.get('startTime'))
            continue
        w = [(la, lo) for (t, la, lo) in pts if st - 180 <= t <= en + 180]
        # poista peräkkäiset päällekkäiset pisteet
        ded = []
        for p in w:
            if not ded or haversine_km(ded[-1][0], ded[-1][1], p[0], p[1]) > 1e-6:
                ded.append(p)
        geom = ded if len(ded) >= 2 else [s_ll, e_ll]
        dist = act.get('distanceMeters')
        if dist is None:
            dist = sum(haversine_km(geom[i][0], geom[i][1], geom[i+1][0], geom[i+1][1]) for i in range(len(geom)-1)) * 1000.0
        trips.append({'start': st, 'end': en, 'mode': mode_of(act.get('topCandidate', {}).get('type')),
                      'dist_km': dist / 1000.0, 'pts': [[round(a, 6), round(o, 6)] for a, o in geom]})
    return trips

def from_timeline_objects(data):
    """Englanninkielinen skeema: semanticTimeMap.timelineObjects[].activitySegment."""
    objs = data.get('semanticTimeMap', {}).get('timelineObjects', [])
    pts = []
    for o in objs:
        seg = o.get('activitySegment')
        if not seg: continue
        wp = seg.get('waypointPath', {})
        path = wp.get('simplePath') or wp.get('points') or []
        for p in path:
            try:
                lat = float(p['latitudeE7']) / E7
                lon = float(p['longitudeE7']) / E7
            except Exception:
                continue
            t = t2epoch(p.get('timestamp', '')) or t2epoch(seg.get('timestamp', ''))
            if t: pts.append((t, lat, lon, mode_of(seg.get('activityType'))))
    pts.sort()
    # ryhmittele matkoiksi: katko kun dt > 30 min tai etäisyys > 50 km
    trips = []
    cur = []
    for p in pts:
        if cur:
            dt = p[0] - cur[-1][0]
            d = haversine_km(cur[-1][1], cur[-1][2], p[1], p[2])
            if dt > 1800 or d > 50:
                trips.append(cur); cur = []
        cur.append(p)
    if cur: trips.append(cur)
    out = []
    for tr in trips:
        if len(tr) < 2: continue
        geom = [[round(p[1], 6), round(p[2], 6)] for p in tr]
        km = sum(haversine_km(geom[i][0], geom[i][1], geom[i+1][0], geom[i+1][1]) for i in range(len(geom)-1))
        modes = [p[3] for p in tr]
        mode = max(set(modes), key=modes.count)
        out.append({'start': tr[0][0], 'end': tr[-1][0], 'mode': mode, 'dist_km': km, 'pts': geom})
    return out

def main():
    log.info('luetaan %s', SRC)
    data = json.load(open(SRC))
    if 'semanticSegments' in data:
        log.info('skeema: semanticSegments')
        trips = from_semantic_segments(data)
    elif 'semanticTimeMap' in data:
        log.info('skeema: semanticTimeMap.timelineObjects')
        trips = from_timeline_objects(data)
    else:
        log.error('tuntematon skeema'); sys.exit(1)
    trips.sort(key=lambda t: t['start'])
    # vain vuoden 2026 matkat (voi muuttaa)
    trips = [t for t in trips if datetime.datetime.fromtimestamp(t['start']).year == 2026]
    log.info('matkoja 2026: %d', len(trips))
    lats = [p[0] for t in trips for p in t['pts']]
    lons = [p[1] for t in trips for p in t['pts']]
    bbox = [min(lats), max(lats), min(lons), max(lons)] if lats else None
    per_mode = {}
    for t in trips:
        per_mode[t['mode']] = per_mode.get(t['mode'], 0.0) + t['dist_km']
    for m, km in sorted(per_mode.items(), key=lambda kv: -kv[1]):
        log.info('  %-12s %10.1f km', m, km)
    log.info('kokonaismatka: %.1f km, karttarajaus: %s', sum(t['dist_km'] for t in trips), bbox)
    json.dump({'trips': trips, 'bbox': bbox}, open(OUT, 'w'))
    log.info('kirjoitettu %s', OUT)

if __name__ == '__main__':
    main()
