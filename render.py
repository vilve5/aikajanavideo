# -*- coding: utf-8 -*-
"""
render7.py — trips2.json -> 6 min video, YKSI yhtenäinen katkeamaton reittiviiva.

- Kiinteä koko vuoden karttanäkymä (OSM z4): koko reitti näkyy aina kokonaan.
- Reitti on yksi jatkuva punainen viiva: matkat ketjutetaan aikajärjestyksessä
  (edellisen päätepisteestä seuraavan alkuun), viiva piirtyy ajan mukana
  ja kumuloituu koko videon ajan.
- HUD: vasen yläkulma "Kuukausi · Viikko NN · 2026", oikea alakulma km/kulkuväline.
- 360 s, 1920x1080, 30 fps.
"""
import json, math, os, subprocess, time, bisect, datetime, logging
from PIL import Image, ImageDraw, ImageFont, ImageFilter

logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
log = logging.getLogger('render7')

BASE = '/workspace/aikajana'
OUT = os.path.join(BASE, 'timeline_2026_v8_silent.mp4')
W, H, FPS, DUR = 1920, 1080, 30, 360
N_FRAMES = DUR * FPS
RED = (255, 0, 0)
FIN_MONTHS = ['Tammikuu','Helmikuu','Maaliskuu','Huhtikuu','Toukokuu','Kesäkuu',
              'Heinäkuu','Elokuu','Syyskuu','Lokakuu','Marraskuu','Joulukuu']
MODES = ['lentokone','laiva','juna','linja-auto','auto','kävely','muu']
TZ = datetime.timezone(datetime.timedelta(hours=2))

def world(z): return 256 * (2 ** z)
def lon2x(lon, z): return (lon + 180.0) / 360.0 * world(z)
def lat2y(lat, z): return (1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * world(z)
def hav(a, b):
    R = 6371.0
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    x = math.sin((p2-p1)/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(math.radians(b[1]-a[1])/2)**2
    return 2 * R * math.asin(math.sqrt(x))

# ---------- tiilet: OSM standardi (z4, välimuistissa) ----------
UA = {'User-Agent': 'AikajanaVideo/1.0 (personal, non-commercial; contact: local)'}
fetched = [0]
def get_tile(z, x, y):
    n = 2 ** z
    if x < 0 or y < 0 or x >= n or y >= n: return None
    f = os.path.join(BASE, 'tiles', str(z), str(x), f'{y}.png')
    os.makedirs(os.path.dirname(f), exist_ok=True)
    if not os.path.exists(f):
        for att in range(6):
            rc = subprocess.call(['curl', '-s', '-m', '20', '-A', UA['User-Agent'], '-o', f,
                                  f'https://tile.openstreetmap.org/{z}/{x}/{y}.png'])
            if rc == 0 and os.path.getsize(f) > 500:
                fetched[0] += 1; time.sleep(1.2); break
            time.sleep(1.5 + att)
        else:
            log.warning('tiili epäonnistui %s/%s/%s', z, x, y)
    try: return Image.open(f).convert('RGB')
    except Exception: return None

D = json.load(open(os.path.join(BASE, 'trips2.json')))
trips = sorted(D['trips'], key=lambda t: t['start'])
BB = D['bbox']
T0 = datetime.datetime(2026, 1, 1, tzinfo=TZ).timestamp()
T1 = datetime.datetime(2027, 1, 1, tzinfo=TZ).timestamp()

# ---------- kiinteä koko vuoden näkymä (z4) ----------
Z = 4
m_lon, m_lat = 3.0, 2.0
minlon, maxlon = BB[2] - m_lon, BB[3] + m_lon
minlat, maxlat = BB[0] - m_lat, BB[1] + m_lat
cw = int(lon2x(maxlon, Z) - lon2x(minlon, Z))
ch = int(lat2y(minlat, Z) - lat2y(maxlat, Z))
cx = (lon2x(minlon, Z) + lon2x(maxlon, Z)) / 2
cy = (lat2y(minlat, Z) + lat2y(maxlat, Z)) / 2
ox, oy = cx - cw / 2, cy - ch / 2
base = Image.new('RGB', (cw, ch), (170, 211, 223))
for tx in range(int(ox // 256) - 1, int((ox + cw) // 256) + 2):
    for ty in range(int(oy // 256) - 1, int((oy + ch) // 256) + 2):
        t = get_tile(Z, tx, ty)
        if t is not None:
            base.paste(t, (int(tx * 256 - ox), int(ty * 256 - oy)))
log.info('kartta valmis %dx%d, tiilejä %d', cw, ch, fetched[0])
def ll2px(lat, lon): return (lon2x(lon, Z) - ox, lat2y(lat, Z) - oy)

# ---------- yksi jatkuva reittiviiva: ketjutetaan kaikki matkat ----------
chain = []
chain_t = []
for ti, t in enumerate(trips):
    if ti > 0:
        chain.append((trips[ti-1]['pts'][-1][0], trips[ti-1]['pts'][-1][1]))
        chain_t.append(t['start'])
    for i, p in enumerate(t['pts']):
        chain.append((p[0], p[1]))
        chain_t.append(t['start'] + (t['end'] - t['start']) * i / max(1, len(t['pts']) - 1))
chain_px = [ll2px(a, o) for a, o in chain]
cum = [0.0]
for i in range(1, len(chain_px)):
    cum.append(cum[-1] + math.hypot(chain_px[i][0]-chain_px[i-1][0], chain_px[i][1]-chain_px[i-1][1]))
TOTAL_LEN = cum[-1]
# aika -> sijainti viivalla: interpoloi käänteisesti
log.info('yhtenäinen reittiviiva: %d pistettä, %.0f px', len(chain), TOTAL_LEN)

def pos_along(T):
    """Piste viivalla ajanhetkellä T (lineaarinen aikainterpolaatio)."""
    if T <= chain_t[0]: return chain_px[0]
    if T >= chain_t[-1]: return chain_px[-1]
    j = bisect.bisect_right(chain_t, T) - 1
    if j >= len(chain_t) - 1: j = len(chain_t) - 2
    t0, t1 = chain_t[j], chain_t[j+1]
    fr = 0 if t1 == t0 else (T - t0) / (t1 - t0)
    return (chain_px[j][0] + (chain_px[j+1][0]-chain_px[j][0]) * fr,
            chain_px[j][1] + (chain_px[j+1][1]-chain_px[j][1]) * fr)

def drawn_len_at(T):
    """Piirretyn viivan pituus ajanhetkellä T."""
    if T <= chain_t[0]: return 0.0
    if T >= chain_t[-1]: return TOTAL_LEN
    j = bisect.bisect_right(chain_t, T) - 1
    if j >= len(chain_t) - 1: j = len(chain_t) - 2
    t0, t1 = chain_t[j], chain_t[j+1]
    fr = 0 if t1 == t0 else (T - t0) / (t1 - t0)
    return cum[j] + (cum[j+1] - cum[j]) * fr

# ---------- km/kulkuväline ----------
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

# ---------- fontit ----------
import matplotlib
FDIR = os.path.join(os.path.dirname(matplotlib.__file__), 'mpl-data', 'fonts', 'ttf')
F_TOP = ImageFont.truetype(os.path.join(FDIR, 'DejaVuSans-Bold.ttf'), 44)
F_KM  = ImageFont.truetype(os.path.join(FDIR, 'DejaVuSans-Bold.ttf'), 30)
F_KMV = ImageFont.truetype(os.path.join(FDIR, 'DejaVuSans-Bold.ttf'), 28)
F_ATTR= ImageFont.truetype(os.path.join(FDIR, 'DejaVuSans.ttf'), 20)

import imageio_ffmpeg
proc = subprocess.Popen([imageio_ffmpeg.get_ffmpeg_exe(), '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24',
                         '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-', '-an',
                         '-c:v', 'libx264', '-preset', 'fast', '-crf', '21',
                         '-pix_fmt', 'yuv420p', '-movflags', '+faststart', OUT],
                        stdin=subprocess.PIPE)

overlay = Image.new('RGBA', (cw, ch), (0, 0, 0, 0))
# vinjetti (tummat reunat, reel-tyyli)
vig = Image.new('L', (cw, ch), 0)
vd = ImageDraw.Draw(vig)
vw, vh = cw // 2, ch // 2
import math as _m
for yy in range(0, ch, 4):
    for xx in range(0, cw, 4):
        d = _m.hypot((xx - vw) / (cw * 0.62), (yy - vh) / (ch * 0.62))
        a = max(0, min(110, int((d - 0.72) * 320)))
        vd.rectangle([xx, yy, xx + 3, yy + 3], fill=a)
vig = vig.filter(ImageFilter.GaussianBlur(18))
vignette = Image.new('RGBA', (cw, ch), (0, 0, 0, 0))
vignette.putalpha(vig)
drawn_len = 0.0
t_start = time.time()
for f in range(N_FRAMES):
    T = T0 + (T1 - T0) * (f + 0.5) / N_FRAMES
    target = drawn_len_at(T)
    if target > drawn_len + 0.4:
        od = ImageDraw.Draw(overlay)
        i = 0
        while i < len(cum) - 1 and cum[i+1] < drawn_len: i += 1
        segs = []
        while i < len(cum) - 1 and cum[i] < target:
            segs.append((chain_px[i], chain_px[i+1])); i += 1
        if segs:
            flat = [c for s in segs for c in s]
            od.line(flat, fill=(255, 0, 0, 45), width=11, joint='curve')   # hehku
            od.line(flat, fill=(255, 0, 0, 110), width=6, joint='curve')   # puolikas
            od.line(flat, fill=RED + (255,), width=3, joint='curve')       # ydin
            drawn_len = target
    img = base.copy()
    img.paste(overlay, (0, 0), overlay)
    img.paste(vignette, (0, 0), vignette)
    frame = img.resize((W, H), Image.LANCZOS).convert('RGB')
    d = ImageDraw.Draw(frame)
    # merkki
    mx, my = pos_along(T)
    mx, my = mx * W / cw, my * H / ch
    pulse = 12 + 3 * math.sin(f * 0.2)
    d.ellipse([mx-pulse, my-pulse, mx+pulse, my+pulse], fill=RED + (120,))
    d.ellipse([mx-6, my-6, mx+6, my+6], fill=(255,255,255), outline=(0,0,0), width=2)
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
    d.text((36, H - 32), 'Kartta © OpenStreetMap contributors', font=F_ATTR, fill=(255, 255, 255))
    d.text((37, H - 31), 'Kartta © OpenStreetMap contributors', font=F_ATTR, fill=(0, 0, 0, 170))
    proc.stdin.write(frame.tobytes())
    if f % 900 == 0:
        log.info('frame %d/%d (%.0fs video), edistys %.0f%%', f, N_FRAMES, f / FPS, 100 * drawn_len / TOTAL_LEN)

proc.stdin.close(); proc.wait()
log.info('DONE %s, aika %.0f s', OUT, time.time() - t_start)
