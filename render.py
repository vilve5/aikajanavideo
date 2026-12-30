# -*- coding: utf-8 -*-
"""
render.py — trips.json -> 6 min karttavideo (MP4 1920x1080, 30 fps, H.264)

- Kartta: OpenStreetMap-tiilet (© OpenStreetMap contributors), sama tyyli koko ajan.
- Reitit punaisella, kumulatiivisesti (pysyvät näkyvissä).
- Kamera seuraa kulloistakin pistettä, säde 100–400 km; lopuksi zoom ulos
  koko vuoden alueelle.
- HUD: vasen yläkulma "Kuukausi · Viikko NN · 2026", oikea alakulma km/kulkuväline.
- Kesto 360 s. Musiikki mikataan erikseen ffmpegillä (ks. README).
"""
import json, math, os, subprocess, time, urllib.request, bisect, datetime, logging
from PIL import Image, ImageDraw, ImageFont

logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
log = logging.getLogger('render')

BASE = '/workspace/aikajana'
TILE_DIR = os.path.join(BASE, 'tiles')          # välimuisti (OSM z<=6, OpenTopoMap z>=7)
OUT = os.path.join(BASE, 'timeline_2026_v6_silent.mp4')
W, H, FPS = 1920, 1080, 30
DUR = 360
N_FRAMES = DUR * FPS                             # 10800
Z0 = 8                                            # seurantatukikartan zoom
CW, CH = 3072, 2048                               # seurantakartan koko (px)
RED = (255, 0, 0)
FIN_MONTHS = ['Tammikuu','Helmikuu','Maaliskuu','Huhtikuu','Toukokuu','Kesäkuu',
              'Heinäkuu','Elokuu','Syyskuu','Lokakuu','Marraskuu','Joulukuu']
MODES = ['lentokone','laiva','juna','linja-auto','auto','kävely','muu']
TZ = datetime.timezone(datetime.timedelta(hours=2))

def world(z): return 256 * (2 ** z)
def lon2x(lon, z): return (lon + 180.0) / 360.0 * world(z)
def lat2y(lat, z): return (1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * world(z)
def hav(a, b):  # haversine km, (lat,lon)
    R = 6371.0
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dp, dl = p2 - p1, math.radians(b[1] - a[1])
    x = math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2 * R * math.asin(math.sqrt(x))

# ---------------- tiilet (OSM standard) ----------------
UA = {'User-Agent': 'AikajanaVideo/1.0 (personal, non-commercial; contact: local)'}
fetched = [0]
SUBS = ['a', 'b', 'c']
def get_tile(z, x, y):
    n = 2 ** z
    if x < 0 or y < 0 or x >= n or y >= n: return None
    # OSM standardi zoomeille <=6, OpenTopoMap (sama OSM-data) tarkoille zoomeille
    if z <= 6:
        host, root = 'tile.openstreetmap.org', os.path.join(BASE, 'tiles')
    else:
        host, root = 'tile.opentopomap.org', os.path.join(BASE, 'tiles_otm')
    d = os.path.join(root, str(z), str(x)); os.makedirs(d, exist_ok=True)
    f = os.path.join(d, f'{y}.png')
    if not os.path.exists(f):
        url = f'https://{SUBS[fetched[0] % 3]}.{host}/{z}/{x}/{y}.png'
        for att in range(6):
            rc = subprocess.call(['curl', '-s', '-m', '20', '-A', UA['User-Agent'], '-o', f, url])
            if rc == 0 and os.path.exists(f) and os.path.getsize(f) > 500:
                fetched[0] += 1; time.sleep(0.6); break
            time.sleep(1.0 + att * 0.5)
        else:
            log.warning('tiili epäonnistui %s/%s/%s', z, x, y)
    try: return Image.open(f).convert('RGB')
    except Exception: return None

def build_canvas(z, cx, cy, cw, ch):
    """Rakennetaan karttacanvas (cw x ch px) zoom-tasolla z keskipisteen (cx,cy) ympärille."""
    ox, oy = cx - cw / 2, cy - ch / 2
    img = Image.new('RGB', (int(cw), int(ch)), (170, 211, 223))
    for tx in range(int(ox // 256) - 1, int((ox + cw) // 256) + 2):
        for ty in range(int(oy // 256) - 1, int((oy + ch) // 256) + 2):
            t = get_tile(z, tx, ty)
            if t is not None: img.paste(t, (int(tx * 256 - ox), int(ty * 256 - oy)))
    return img, ox, oy

# ---------------- data ----------------
D = json.load(open(os.path.join(BASE, 'trips2.json')))
trips = sorted(D['trips'], key=lambda t: t['start'])
BB = D['bbox']
T0 = datetime.datetime(2026, 1, 1, tzinfo=TZ).timestamp()
T1 = datetime.datetime(2027, 1, 1, tzinfo=TZ).timestamp()

# esilasketaan per-kulkuväline km ajan funktiona (end-järjestys + etuliite)
end_order = sorted(range(len(trips)), key=lambda i: trips[i]['end'])
end_vals = [trips[i]['end'] for i in end_order]
mode_prefix = {m: [0.0] for m in MODES}
for i in end_order:
    for m in MODES:
        mode_prefix[m].append(mode_prefix[m][-1] + (trips[i]['dist_km'] if trips[i]['mode'] == m else 0.0))
start_sorted = sorted([(t['start'], t) for t in trips])

def mode_km_at(T):
    k = bisect.bisect_right(end_vals, T)
    res = {m: mode_prefix[m][k] for m in MODES}
    for st, t in start_sorted:
        if st > T: break
        if t['end'] > T and t['mode'] in res:
            res[t['mode']] += t['dist_km'] * max(0.0, min(1.0, (T - st) / (t['end'] - st)))
    return res

def pos_at(T):
    """Kulloinen sijainti (lat,lon) ja aktiivinen matka."""
    for t in trips:
        if t['start'] <= T <= t['end']:
            prog = (T - t['start']) / (t['end'] - t['start'])
            return interp(t, prog), t
        if t['start'] > T: break
    done = None
    for t in trips:
        if t['end'] <= T: done = t
        else: break
    if done: return done['pts'][-1], None
    return trips[0]['pts'][0], None

def interp(t, prog):
    pts = t['pts']
    if len(pts) < 2: return pts[0]
    cum = [0.0]
    for i in range(1, len(pts)):
        cum.append(cum[-1] + hav(pts[i-1], pts[i]))
    total = cum[-1]
    if total <= 0: return pts[-1]
    d = prog * total
    i = 0
    while i < len(cum) - 1 and cum[i+1] < d: i += 1
    if i >= len(cum) - 1: i = len(cum) - 2
    seg = cum[i+1] - cum[i]
    fr = 0 if seg == 0 else (d - cum[i]) / seg
    return [pts[i][0] + (pts[i+1][0]-pts[i][0]) * fr, pts[i][1] + (pts[i+1][1]-pts[i][1]) * fr]

# ---------------- fontit ----------------
import matplotlib
FDIR = os.path.join(os.path.dirname(matplotlib.__file__), 'mpl-data', 'fonts', 'ttf')
F_TOP = ImageFont.truetype(os.path.join(FDIR, 'DejaVuSans-Bold.ttf'), 44)
F_KM  = ImageFont.truetype(os.path.join(FDIR, 'DejaVuSans-Bold.ttf'), 30)
F_KMV = ImageFont.truetype(os.path.join(FDIR, 'DejaVuSans-Bold.ttf'), 28)
F_ATTR= ImageFont.truetype(os.path.join(FDIR, 'DejaVuSans.ttf'), 20)

# ---------------- videoputki ----------------
import imageio_ffmpeg
proc = subprocess.Popen([imageio_ffmpeg.get_ffmpeg_exe(), '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24',
                         '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-', '-an',
                         '-c:v', 'libx264', '-preset', 'fast', '-crf', '21',
                         '-pix_fmt', 'yuv420p', '-movflags', '+faststart', OUT],
                        stdin=subprocess.PIPE)

# seurantakantta: pikseli koordinaatit (lat,lon) -> (x,y) tukikartalla
def make_ll2px(z, ox, oy):
    return lambda lat, lon: (lon2x(lon, z) - ox, lat2y(lat, z) - oy)

base = None; overlay = None; ll2px = None; drawn = {}
cur_T = [T0]
base_z = Z0
cam_lat, cam_lon = trips[0]['pts'][0] if trips else (61.0, 24.0)
stay = [cam_lat, cam_lon]
r_smooth = 250.0
px_cache = {}

def ensure_base(lat, lon, fast=False):
    """Rakennetaan seurantakanta. Nopeassa liikkeessä (lennot) käytetään
    karkeampaa zoomia, jotta kantaa ei tarvitse rakentaa joka pisteelle."""
    global base, overlay, ll2px, drawn, base_z, px_cache
    z0 = 6 if fast else Z0
    if base is not None and z0 == base_z:
        px, py = ll2px(lat, lon)
        if 768 < px < CW - 768 and 768 < py < CH - 768:
            return
    log.info('rakennetaan seurantakantaa z%d kohteelle %.2f,%.2f (tiilejä %d)', z0, lat, lon, fetched[0])
    cx, cy = lon2x(lon, z0), lat2y(lat, z0)
    base, ox, oy = build_canvas(z0, cx, cy, CW, CH)
    overlay = Image.new('RGBA', (CW, CH), (0, 0, 0, 0))
    ll2px = make_ll2px(z0, ox, oy)
    base_z = z0
    px_cache = {}
    # drawn säilyy osuutena (0..1); kannan vaihduttua piirretään valmiit reitit uudelleen
    od2 = ImageDraw.Draw(overlay)
    for ti2, t2 in enumerate(trips):
        if t2['end'] <= cur_T[0]:
            draw_trip_segments(od2, ti2, 1.0, px_cache)
        elif t2['start'] <= cur_T[0]:
            draw_trip_segments(od2, ti2, (cur_T[0] - t2['start']) / (t2['end'] - t2['start']), px_cache)

def draw_trip_segments(od, ti, target_frac, px_cache):
    """Piirtää matkan osuuden [drawn[ti]..target_frac] punaisena. drawn on 0..1."""
    t = trips[ti]
    if ti not in px_cache:
        raw = ([trips[ti-1]['pts'][-1]] if ti > 0 else []) + t['pts']  # yhdistävä jana: reitti ei katkea
        px = [ll2px(p[0], p[1]) for p in raw]
        cum = [0.0]
        for i in range(1, len(px)):
            cum.append(cum[-1] + math.hypot(px[i][0]-px[i-1][0], px[i][1]-px[i-1][1]))
        px_cache[ti] = (px, cum)
    px, cum = px_cache[ti]
    total = cum[-1]
    if total <= 0: return
    tgt = target_frac * total
    d0 = drawn.get(ti, 0.0) * total
    if tgt <= d0 + 0.4: return
    i = 0
    while i < len(cum) - 1 and cum[i+1] < d0: i += 1
    segs = []
    while i < len(cum) - 1 and cum[i] < tgt:
        segs.append((px[i], px[i+1])); i += 1
    if segs:
        flat = [c for s in segs for c in s]
        od.line(flat, fill=(120, 0, 0, 130), width=7, joint='curve')
        od.line(flat, fill=RED + (240,), width=4, joint='curve')
        drawn[ti] = target_frac

# ---------------- globaali loppunäkymä ----------------
log.info('rakennetaan globaali loppunäkymä z4')
gcx = lon2x((BB[2]+BB[3])/2, 4); gcy = lat2y((BB[0]+BB[1])/2, 4)
gw = int((lon2x(BB[3]+3, 4) - lon2x(BB[2]-3, 4)))
gh = int((lat2y(BB[0]-2, 4) - lat2y(BB[1]+2, 4)))
gw = max(gw, 320); gh = max(gh, 240)
gbase, gox, goy = build_canvas(4, gx := lon2x((BB[2]+BB[3])/2, 4), lat2y((BB[0]+BB[1])/2, 4), gw, gh)
goverlay = Image.new('RGBA', (gw, gh), (0, 0, 0, 0))
god = ImageDraw.Draw(goverlay)
gll2px = make_ll2px(4, gox, goy)
prev_end = None
for t in trips:
    raw = ([prev_end] if prev_end else []) + t['pts']
    px = [gll2px(p[0], p[1]) for p in raw]
    if len(px) >= 2:
        god.line(px, fill=RED + (220,), width=2, joint='curve')
    prev_end = t['pts'][-1]
gcomposite = gbase.copy(); gcomposite.paste(goverlay, (0, 0), goverlay)
log.info('globaali näkymä valmis %dx%d, tiilejä yhteensä %d', gw, gh, fetched[0])

# ---------------- pääsilmukka ----------------
t_start = time.time()
prev_frame = None
prev_pos = None
FOLLOW_END = N_FRAMES - 600   # viimeiset 20 s globaali zoom-out
for f in range(N_FRAMES):
    frac = (f + 0.5) / N_FRAMES
    T = T0 + (T1 - T0) * frac
    cur_T[0] = T
    if f < FOLLOW_END:
        pos, act = pos_at(T)
        # Kamera seuraa oleskelupaikkoja: kun liike on hidasta (<=2 km/frame),
        # päivitetään "oleskelupistettä". Lennon tms. aikana kamera pysyy paikallaan.
        speed = hav(pos, prev_pos) if prev_pos is not None else 0.0
        if speed <= 2.0:
            stay[0], stay[1] = pos[0], pos[1]
        if hav([cam_lat, cam_lon], stay) > 300.0:
            cam_lat, cam_lon = stay[0], stay[1]      # hypätään uuteen kohteeseen
        else:
            cam_lat += (stay[0] - cam_lat) * 0.05
            cam_lon += (stay[1] - cam_lon) * 0.05
        ensure_base(cam_lat, cam_lon, fast=False)
        # säde: etäisyys pisteeseen 30 videon sekuntia aiemmin, clamp 100..400 km
        T_prev = T0 + (T1 - T0) * max(0.0, (f - 900 + 0.5) / N_FRAMES)
        pos_prev, _ = pos_at(T_prev)
        r = max(100.0, min(400.0, 1.5 * hav(pos, pos_prev)))
        r_smooth += (r - r_smooth) * 0.05
        z = math.log2(84530.0 * math.cos(math.radians(pos[0])) / r_smooth)
        z = max(5.5, min(base_z + 2.5, z))
        s = 2 ** (z - base_z)
        prev_pos = pos
        ww, hh = W / s, H / s
        ww = min(ww, CW); hh = min(hh, CH)
        cxp, cyp = ll2px(cam_lat, cam_lon)
        x0 = max(0, min(CW - ww, cxp - ww / 2)); y0 = max(0, min(CH - hh, cyp - hh / 2))
        # piirrä näkyviin kertyvät reitit
        od = ImageDraw.Draw(overlay)
        for ti, t in enumerate(trips):
            if t['end'] <= T + 1e-9:
                draw_trip_segments(od, ti, 1.0, px_cache)
            elif t['start'] <= T:
                draw_trip_segments(od, ti, (T - t['start']) / (t['end'] - t['start']), px_cache)
        crop_base = base.crop((int(x0), int(y0), int(x0 + ww), int(y0 + hh)))
        crop_ov = overlay.crop((int(x0), int(y0), int(x0 + ww), int(y0 + hh)))
        crop_base.paste(crop_ov, (0, 0), crop_ov)
        frame = crop_base.resize((W, H), Image.LANCZOS).convert('RGB')
        d = ImageDraw.Draw(frame)
        # merkki
        mx, my = ll2px(pos[0], pos[1])
        mx, my = (mx - x0) * W / ww, (my - y0) * H / hh
        mx = max(24, min(W - 24, mx)); my = max(24, min(H - 24, my))
        pulse = 12 + 3 * math.sin(f * 0.2)
        d.ellipse([mx-pulse, my-pulse, mx+pulse, my+pulse], fill=RED + (120,))
        d.ellipse([mx-6, my-6, mx+6, my+6], fill=(255, 255, 255), outline=(0, 0, 0), width=2)
    else:
        # loppu: zoom ulos globaaliin näkymään
        k = f - FOLLOW_END
        if k < 30 and prev_frame is not None:
            sc = 1.15 - 0.15 * (k / 29)
            img = gcomposite
            w2, h2 = int(gw * sc * (W / gw)), int(gh * sc * (W / gw))
            frame = img.resize((max(W, w2), max(H, h2)), Image.LANCZOS).convert('RGB')
            frame = frame.crop(((frame.width - W)//2, (frame.height - H)//2, (frame.width + W)//2, (frame.height + H)//2))
            frame = Image.blend(prev_frame, frame, (k + 1) / 30)
        else:
            sc = 1.15 - 0.15 * min(1.0, k / 300)
            w2, h2 = int(gw * sc * (W / gw)), int(gh * sc * (W / gw))
            frame = gcomposite.resize((max(W, w2), max(H, h2)), Image.LANCZOS).convert('RGB')
            frame = frame.crop(((frame.width - W)//2, (frame.height - H)//2, (frame.width + W)//2, (frame.height + H)//2))
        d = ImageDraw.Draw(frame)
    # HUD
    dt = datetime.datetime.fromtimestamp(T, tz=TZ)
    iso = dt.isocalendar()
    top = f'{FIN_MONTHS[dt.month-1]} · Viikko {iso.week} · {dt.year}'
    d.text((36, 30), top, font=F_TOP, fill=(0, 0, 0))
    d.text((38, 32), top, font=F_TOP, fill=(255, 255, 255))
    mk = mode_km_at(T)
    lines = [(m, mk[m]) for m in MODES if mk[m] > 0.05] or [('muu', 0.0)]
    total = sum(mk.values())
    box_h = 46 + len(lines) * 36 + 44
    d.rounded_rectangle((W - 470, H - 30 - box_h, W - 30, H - 30), radius=14, fill=(0, 0, 0, 150))
    d.text((W - 450, H - 30 - box_h + 12), 'Matkaa yhteensä', font=F_KM, fill=(255, 255, 255))
    d.text((W - 450, H - 30 - box_h + 44), f'{total:,.0f}'.replace(',', ' ') + ' km', font=F_KMV, fill=(255, 220, 80))
    yy = H - 30 - box_h + 84
    for m, km in lines:
        km_s = f'{km:,.0f}'.replace(',', ' ') + ' km'
        d.text((W - 450, yy), m, font=F_KM, fill=(255, 255, 255))
        d.text((W - 60 - d.textlength(km_s, font=F_KM), yy), km_s, font=F_KM, fill=(255, 160, 160))
        yy += 36
    d.text((36, H - 32), 'Kartta © OpenStreetMap contributors (OpenTopoMap-tyyli)', font=F_ATTR, fill=(255, 255, 255))
    d.text((37, H - 31), 'Kartta © OpenStreetMap contributors (OpenTopoMap-tyyli)', font=F_ATTR, fill=(0, 0, 0, 170))
    proc.stdin.write(frame.tobytes())
    prev_frame = frame
    if f % 900 == 0:
        log.info('frame %d/%d (%.0fs video), aikaa jäljellä arviolta %.0f min', f, N_FRAMES, f / FPS, (time.time() - t_start) / (f + 1) * (N_FRAMES - f) / 60)

proc.stdin.close(); proc.wait()
log.info('DONE %s, tiilejä haettu %d, kokonaisaika %.0f s', OUT, fetched[0], time.time() - t_start)
