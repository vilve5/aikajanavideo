import json, math, os, subprocess, time, urllib.request, colorsys
from PIL import Image, ImageDraw, ImageFont

BASE = '/workspace/aikajana'
TILE_DIR = os.path.join(BASE, 'tiles')
OUT = os.path.join(BASE, 'timeline_2026.mp4')
W, H, FPS, DUR = 1920, 1080, 30, 45
TOTAL = W * 0  # placeholder
N_FRAMES = FPS * DUR  # 1350

TRIPS = json.load(open(os.path.join(BASE, 'trips.json')))['trips']

T0 = 1767225600.0  # 2026-01-01T00:00:00+02:00
import datetime
T0 = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone(datetime.timedelta(hours=2))).timestamp()
T1 = datetime.datetime(2027, 1, 1, tzinfo=datetime.timezone(datetime.timedelta(hours=2))).timestamp()

# ---------- mercator ----------
def world(z): return 256 * (2 ** z)
def lon2x(lon, z): return (lon + 180.0) / 360.0 * world(z)
def lat2y(lat, z):
    return (1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * world(z)

# ---------- tiles ----------
UA = {'User-Agent': 'AikajanaYearRecap/1.0 (personal, non-commercial; contact: local)'}
fetched = [0]
def get_tile(z, x, y):
    n = 2 ** z
    if x < 0 or y < 0 or x >= n or y >= n: return None
    d = os.path.join(TILE_DIR, str(z), str(x))
    os.makedirs(d, exist_ok=True)
    f = os.path.join(d, f'{y}.png')
    if not os.path.exists(f):
        url = f'https://tile.openstreetmap.org/{z}/{x}/{y}.png'
        for attempt in range(3):
            try:
                req = urllib.request.Request(url, headers=UA)
                with urllib.request.urlopen(req, timeout=20) as r:
                    open(f, 'wb').write(r.read())
                fetched[0] += 1
                time.sleep(0.12)
                break
            except Exception as e:
                if attempt == 2: print('tile fail', z, x, y, e)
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
    img = Image.new('RGB', (W, H), (170, 211, 223))
    x0, x1 = int(ox // 256) - 1, int((ox + W) // 256) + 1
    y0, y1 = int(oy // 256) - 1, int((oy + H) // 256) + 1
    for tx in range(x0, x1 + 1):
        for ty in range(y0, y1 + 1):
            t = get_tile(z, tx, ty)
            if t is not None:
                img.paste(t, (int(tx * 256 - ox), int(ty * 256 - oy)))
    return img, z, ox, oy

def mk_ll2px(z, ox, oy):
    def f(lat, lon):
        return (lon2x(lon, z) - ox, lat2y(lat, z) - oy)
    return f

# ---------- counter precompute ----------
trips = sorted(TRIPS, key=lambda t: t['start'])
ends = sorted([t['end'] for t in trips])
starts = [t['start'] for t in trips]
import bisect
prefix = [0.0]
for t in trips: prefix.append(prefix[-1] + t['dist'])
# need prefix aligned with ends sorted; recompute properly
order = sorted(range(len(trips)), key=lambda i: trips[i]['end'])
end_vals = [trips[i]['end'] for i in order]
end_prefix = [0.0]
for i in order: end_prefix.append(end_prefix[-1] + trips[i]['dist'])
start_sorted = sorted([(t['start'], t) for t in trips])

def km_at(T):
    k = bisect.bisect_right(end_vals, T)
    total = end_prefix[k]
    for st, t in start_sorted:
        if st > T: break
        if t['end'] > T:
            frac = (T - t['start']) / (t['end'] - t['start'])
            total += t['dist'] * max(0.0, min(1.0, frac))
    return total / 1000.0

def trips_started(T):
    return bisect.bisect_right(starts, T)

# ---------- fonts ----------
import matplotlib
FDIR = os.path.join(os.path.dirname(matplotlib.__file__), 'mpl-data', 'fonts', 'ttf')
F_TITLE = ImageFont.truetype(os.path.join(FDIR, 'DejaVuSans-Bold.ttf'), 64)
F_MONTH = ImageFont.truetype(os.path.join(FDIR, 'DejaVuSans-Bold.ttf'), 36)
F_KM    = ImageFont.truetype(os.path.join(FDIR, 'DejaVuSans-Bold.ttf'), 76)
F_TRIPS = ImageFont.truetype(os.path.join(FDIR, 'DejaVuSans-Bold.ttf'), 30)
F_ATTR  = ImageFont.truetype(os.path.join(FDIR, 'DejaVuSans.ttf'), 20)
MONTHS = ['January','February','March','April','May','June','July','August','September','October','November','December']

def draw_text_shadow(d, xy, s, font, fill=(255,255,255)):
    d.text((xy[0]+3, xy[1]+3), s, font=font, fill=(0,0,0))
    d.text(xy, s, font=font, fill=fill)

# ---------- scenes ----------
N_SCENES = 12
frames_per = [N_FRAMES // N_SCENES + (1 if i < N_FRAMES % N_SCENES else 0) for i in range(N_SCENES)]
scenes = [[] for _ in range(N_SCENES)]
for t in trips:
    m = datetime.datetime.fromtimestamp(t['start']).month - 1
    scenes[m].append(t)

MIN_DRAW_M = 300.0

import imageio_ffmpeg
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
proc = subprocess.Popen([FFMPEG, '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24',
                         '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-', '-an',
                         '-c:v', 'libx264', '-preset', 'medium', '-crf', '20',
                         '-pix_fmt', 'yuv420p', '-movflags', '+faststart', OUT],
                        stdin=subprocess.PIPE)

prev_frame = None
f_global = 0
t_start = time.time()
for si in range(N_SCENES):
    ts = scenes[si]
    drawable = [t for t in ts if t['dist'] >= MIN_DRAW_M]
    lats = [p[0] for t in ts for p in t['pts']]
    lons = [p[1] for t in ts for p in t['pts']]
    if not lats:
        continue
    base, z, ox, oy = build_base(min(lats), max(lats), min(lons), max(lons))
    ll2px = mk_ll2px(z, ox, oy)
    overlay = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    trip_pix = []
    for t in drawable:
        px = [ll2px(la, lo) for la, lo in t['pts']]
        cum = [0.0]
        for i in range(1, len(px)):
            cum.append(cum[-1] + math.hypot(px[i][0]-px[i-1][0], px[i][1]-px[i-1][1]))
        trip_pix.append({'t': t, 'px': px, 'cum': cum, 'total': cum[-1], 'drawn': 0.0})
    nf = frames_per[si]
    for k in range(nf):
        T = T0 + (T1 - T0) * (f_global + 0.5) / N_FRAMES
        f_global += 1
        for tp in trip_pix:
            t = tp['t']
            prog = max(0.0, min(1.0, (T - t['start']) / (t['end'] - t['start'])))
            target = prog * tp['total']
            if target > tp['drawn'] + 0.4 and tp['total'] > 0:
                c = tp['cum']
                i = 0
                while i < len(c) - 1 and c[i + 1] < tp['drawn']: i += 1
                segs = []
                while i < len(c) - 1 and c[i] < target:
                    segs.append((tp['px'][i], tp['px'][i + 1]))
                    i += 1
                if segs:
                    col = tuple(t['color']) + (235,)
                    flat = [c for s in segs for c in s]
                    od.line(flat, fill=(20, 20, 30, 110), width=7, joint='curve')
                    od.line(flat, fill=col, width=4, joint='curve')
                    tp['drawn'] = target
        img = base.copy()
        img.paste(overlay, (0, 0), overlay)
        d = ImageDraw.Draw(img)
        # marker
        pos = None
        best = -1
        for tp in trip_pix:
            t = tp['t']
            if t['start'] <= T <= t['end'] and tp['total'] > 0:
                prog = (T - t['start']) / (t['end'] - t['start'])
                if prog > best:
                    best = prog
                    dlen = prog * tp['total']
                    c = tp['cum']
                    i = 0
                    while i < len(c) - 1 and c[i + 1] < dlen: i += 1
                    if i >= len(c) - 1: i = len(c) - 2
                    seg = c[i + 1] - c[i]
                    fr = 0 if seg == 0 else (dlen - c[i]) / seg
                    pos = (tp['px'][i][0] + (tp['px'][i+1][0]-tp['px'][i][0]) * fr,
                           tp['px'][i][1] + (tp['px'][i+1][1]-tp['px'][i][1]) * fr)
                    mcol = tuple(t['color'])
        if pos is None and trip_pix:
            done = [tp for tp in trip_pix if tp['t']['end'] <= T]
            if done:
                tp = done[-1]
                pos = tp['px'][-1]
                mcol = tuple(tp['t']['color'])
        if pos is not None:
            pulse = 14 + 3 * math.sin(f_global * 0.25)
            d.ellipse([pos[0]-pulse, pos[1]-pulse, pos[0]+pulse, pos[1]+pulse], fill=mcol + (110,))
            d.ellipse([pos[0]-6, pos[1]-6, pos[0]+6, pos[1]+6], fill=(255, 255, 255), outline=(0, 0, 0), width=2)
        # texts
        km = km_at(T)
        km_s = f'{int(round(km)):,}'.replace(',', ' ') + ' km'
        draw_text_shadow(d, (40, 26), '2026', F_TITLE)
        draw_text_shadow(d, (44, 104), MONTHS[si], F_MONTH)
        draw_text_shadow(d, (W - 40 - d.textlength(f'{trips_started(T)} trips', font=F_TRIPS), 34),
                         f'{trips_started(T)} trips', F_TRIPS)
        tw = d.textlength(km_s, font=F_KM)
        box = (W - 40 - tw - 36, H - 40 - 108, W - 40 + 16, H - 40 + 6)
        d.rounded_rectangle(box, radius=18, fill=(0, 0, 0, 140))
        d.text((W - 40 - tw - 18, H - 40 - 100), km_s, font=F_KM, fill=(255, 255, 255))
        d.text((40, H - 34), 'Map data © OpenStreetMap contributors', font=F_ATTR, fill=(255, 255, 255))
        d.text((41, H - 33), 'Map data © OpenStreetMap contributors', font=F_ATTR, fill=(0, 0, 0, 160))
        frame = img.convert('RGB')
        if prev_frame is not None and k < 5:
            frame = Image.blend(prev_frame, frame, (k + 1) / 5)
        proc.stdin.write(frame.tobytes())
        if f_global % 150 == 0:
            print(f'frame {f_global}/{N_FRAMES} scene {si+1}/12 tiles {fetched[0]} elapsed {time.time()-t_start:.0f}s', flush=True)
    prev_frame = frame

proc.stdin.close()
proc.wait()
print('DONE', OUT, 'tiles fetched:', fetched[0], 'render time %.0fs' % (time.time() - t_start))
