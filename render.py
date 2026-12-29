import json, math, os, subprocess, time, urllib.request, bisect, datetime
from PIL import Image, ImageDraw, ImageFont

BASE = '/workspace/aikajana'
TILE_DIR = os.path.join(BASE, 'tiles_opentopo')
OUT = os.path.join(BASE, 'timeline_2026_v5.mp4')
W, H, FPS = 1920, 1080, 30
FRAMES_PER = 20 * FPS          # 600 per month
N_SCENES = 12
N_FRAMES = N_SCENES * FRAMES_PER
TRIP_COLOR = (255, 46, 99)     # one single color for all trips

TRIPS = json.load(open(os.path.join(BASE, 'trips.json')))['trips']
TZ = datetime.timezone(datetime.timedelta(hours=2))

def world(z): return 256 * (2 ** z)
def lon2x(lon, z): return (lon + 180.0) / 360.0 * world(z)
def lat2y(lat, z):
    return (1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * world(z)

# ---------- tiles (OpenTopoMap, free/open; rotate subdomains) ----------
UA = {'User-Agent': 'AikajanaYearRecap/1.0 (personal, non-commercial; contact: local)'}
fetched = [0]
SUB = ['a', 'b', 'c']
def get_tile(z, x, y):
    n = 2 ** z
    if x < 0 or y < 0 or x >= n or y >= n: return None
    d = os.path.join(TILE_DIR, str(z), str(x))
    os.makedirs(d, exist_ok=True)
    f = os.path.join(d, f'{y}.png')
    if not os.path.exists(f):
        for attempt in range(3):
            try:
                s = SUB[fetched[0] % 3]
                req = urllib.request.Request(f'https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png', headers=UA)
                with urllib.request.urlopen(req, timeout=20) as r:
                    open(f, 'wb').write(r.read())
                fetched[0] += 1
                time.sleep(0.12)
                break
            except Exception as e:
                if attempt == 2: print('tile fail', z, x, y, e, flush=True)
                time.sleep(1.0)
    try:
        return Image.open(f).convert('RGB')
    except Exception:
        return None

def build_base(lat0, lat1, lon0, lon1):
    z = 3
    for zz in range(15, 2, -1):
        dx = lon2x(lon1, zz) - lon2x(lon0, zz)
        dy = lat2y(lat0, zz) - lat2y(lat1, zz)
        if dx <= W * 0.88 and dy <= H * 0.88:
            z = zz
            break
    clat, clon = (lat0 + lat1) / 2, (lon0 + lon1) / 2
    cx, cy = lon2x(clon, z), lat2y(clat, z)
    ox, oy = cx - W / 2, cy - H / 2
    img = Image.new('RGB', (W, H), (168, 198, 226))
    x0, x1 = int(ox // 256) - 1, int((ox + W) // 256) + 1
    y0, y1 = int(oy // 256) - 1, int((oy + H) // 256) + 1
    for tx in range(x0, x1 + 1):
        for ty in range(y0, y1 + 1):
            t = get_tile(z, tx, ty)
            if t is not None:
                img.paste(t, (int(tx * 256 - ox), int(ty * 256 - oy)))
    return img, z, ox, oy

# ---------- km counter ----------
trips = sorted(TRIPS, key=lambda t: t['start'])
starts = [t['start'] for t in trips]
order = sorted(range(len(trips)), key=lambda i: trips[i]['end'])
end_vals = [trips[i]['end'] for i in order]
end_prefix = [0.0]
for i in order: end_prefix.append(end_prefix[-1] + trips[i]['dist'])
start_sorted = sorted([(t['start'], t) for t in trips])
def km_at(T):
    total = end_prefix[bisect.bisect_right(end_vals, T)]
    for st, t in start_sorted:
        if st > T: break
        if t['end'] > T:
            total += t['dist'] * max(0.0, min(1.0, (T - t['start']) / (t['end'] - t['start'])))
    return total / 1000.0
def trips_started(T): return bisect.bisect_right(starts, T)

# ---------- fonts ----------
import matplotlib
FDIR = os.path.join(os.path.dirname(matplotlib.__file__), 'mpl-data', 'fonts', 'ttf')
F_TITLE = ImageFont.truetype(os.path.join(FDIR, 'DejaVuSans-Bold.ttf'), 64)
F_MONTH = ImageFont.truetype(os.path.join(FDIR, 'DejaVuSans-Bold.ttf'), 40)
F_KM    = ImageFont.truetype(os.path.join(FDIR, 'DejaVuSans-Bold.ttf'), 76)
F_TRIPS = ImageFont.truetype(os.path.join(FDIR, 'DejaVuSans-Bold.ttf'), 30)
F_ATTR  = ImageFont.truetype(os.path.join(FDIR, 'DejaVuSans.ttf'), 20)
MONTHS = ['January','February','March','April','May','June','July','August','September','October','November','December']
def draw_text_shadow(d, xy, s, font, fill=(255,255,255)):
    d.text((xy[0]+3, xy[1]+3), s, font=font, fill=(0,0,0))
    d.text(xy, s, font=font, fill=fill)

# ---------- scenes ----------
scenes = [[] for _ in range(N_SCENES)]
for t in trips:
    scenes[datetime.datetime.fromtimestamp(t['start']).month - 1].append(t)
MIN_DRAW_M = 300.0

import imageio_ffmpeg
proc = subprocess.Popen([imageio_ffmpeg.get_ffmpeg_exe(), '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24',
                         '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-', '-an',
                         '-c:v', 'libx264', '-preset', 'fast', '-crf', '21',
                         '-pix_fmt', 'yuv420p', '-movflags', '+faststart', OUT],
                        stdin=subprocess.PIPE)

prev_frame = None
t_start = time.time()
f_global = 0
for si in range(N_SCENES):
    ts = scenes[si]
    lats = [p[0] for t in ts for p in t['pts']]
    lons = [p[1] for t in ts for p in t['pts']]
    base, z, ox, oy = build_base(min(lats), max(lats), min(lons), max(lons))
    def ll2px(lat, lon, z=z, ox=ox, oy=oy):
        return (lon2x(lon, z) - ox, lat2y(lat, z) - oy)
    overlay = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    trip_pix = []
    for t in ts:
        if t['dist'] < MIN_DRAW_M: continue
        px = [ll2px(la, lo) for la, lo in t['pts']]
        cum = [0.0]
        for i in range(1, len(px)):
            cum.append(cum[-1] + math.hypot(px[i][0]-px[i-1][0], px[i][1]-px[i-1][1]))
        trip_pix.append({'t': t, 'px': px, 'cum': cum, 'total': cum[-1], 'drawn': 0.0})
    m = si + 1
    m_start = datetime.datetime(2026, m, 1, tzinfo=TZ).timestamp()
    m_end = (datetime.datetime(2026, m % 12 + 1, 1, tzinfo=TZ) if m < 12 else datetime.datetime(2027, 1, 1, tzinfo=TZ)).timestamp()
    print(f'scene {m}: zoom {z}, {len(trip_pix)} drawn trips, tiles {fetched[0]}', flush=True)
    for k in range(FRAMES_PER):
        T = m_start + (m_end - m_start) * (k + 0.5) / FRAMES_PER
        f_global += 1
        for tp in trip_pix:
            t = tp['t']
            prog = max(0.0, min(1.0, (T - t['start']) / (t['end'] - t['start'])))
            target = prog * tp['total']
            if target > tp['drawn'] + 0.4 and tp['total'] > 0:
                c = tp['cum']; i = 0
                while i < len(c) - 1 and c[i + 1] < tp['drawn']: i += 1
                segs = []
                while i < len(c) - 1 and c[i] < target:
                    segs.append((tp['px'][i], tp['px'][i + 1])); i += 1
                if segs:
                    flat = [c2 for s in segs for c2 in s]
                    od.line(flat, fill=(20, 20, 30, 110), width=6, joint='curve')
                    od.line(flat, fill=TRIP_COLOR + (235,), width=3, joint='curve')
                    tp['drawn'] = target
        img = base.copy()
        img.paste(overlay, (0, 0), overlay)
        d = ImageDraw.Draw(img)
        pos = None; best = -1
        for tp in trip_pix:
            t = tp['t']
            if t['start'] <= T <= t['end'] and tp['total'] > 0:
                prog = (T - t['start']) / (t['end'] - t['start'])
                if prog > best:
                    best = prog
                    dlen = prog * tp['total']; c = tp['cum']; i = 0
                    while i < len(c) - 1 and c[i + 1] < dlen: i += 1
                    if i >= len(c) - 1: i = len(c) - 2
                    seg = c[i + 1] - c[i]
                    fr = 0 if seg == 0 else (dlen - c[i]) / seg
                    pos = (tp['px'][i][0] + (tp['px'][i+1][0]-tp['px'][i][0]) * fr,
                           tp['px'][i][1] + (tp['px'][i+1][1]-tp['px'][i][1]) * fr)
        if pos is None:
            done = [tp for tp in trip_pix if tp['t']['end'] <= T]
            if done: pos = done[-1]['px'][-1]
        if pos is not None:
            pulse = 13 + 3 * math.sin(f_global * 0.2)
            d.ellipse([pos[0]-pulse, pos[1]-pulse, pos[0]+pulse, pos[1]+pulse], fill=TRIP_COLOR + (120,))
            d.ellipse([pos[0]-6, pos[1]-6, pos[0]+6, pos[1]+6], fill=(255,255,255), outline=(0,0,0), width=2)
        km = km_at(T)
        km_s = f'{int(round(km)):,}'.replace(',', ' ') + ' km'
        draw_text_shadow(d, (40, 26), '2026', F_TITLE)
        draw_text_shadow(d, (44, 106), MONTHS[si], F_MONTH)
        ntr = trips_started(T)
        draw_text_shadow(d, (W - 40 - d.textlength(f'{ntr} trips', font=F_TRIPS), 34), f'{ntr} trips', F_TRIPS)
        tw = d.textlength(km_s, font=F_KM)
        d.rounded_rectangle((W - 40 - tw - 36, H - 40 - 108, W - 40 + 16, H - 40 + 6), radius=18, fill=(0,0,0,140))
        d.text((W - 40 - tw - 18, H - 40 - 100), km_s, font=F_KM, fill=(255,255,255))
        d.text((40, H - 34), 'Map data © OpenStreetMap contributors, © OpenTopoMap (CC-BY-SA)', font=F_ATTR, fill=(255,255,255))
        d.text((41, H - 33), 'Map data © OpenStreetMap contributors, © OpenTopoMap (CC-BY-SA)', font=F_ATTR, fill=(0,0,0,160))
        frame = img.convert('RGB')
        if prev_frame is not None and k < 5:
            frame = Image.blend(prev_frame, frame, (k + 1) / 5)
        proc.stdin.write(frame.tobytes())
        if f_global % 600 == 0:
            print(f'frame {f_global}/{N_FRAMES} month {si+1}/12 elapsed {time.time()-t_start:.0f}s', flush=True)
    prev_frame = frame

proc.stdin.close(); proc.wait()
print('DONE', OUT, 'frames', N_FRAMES, 'tiles', fetched[0], 'time %.0fs' % (time.time()-t_start), flush=True)
