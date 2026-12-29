# aikajanavideo

Google Timeline -pohjainen year-in-review -karttavideo (Python-putki).

## Käyttö
```bash
pip install -r requirements.txt
python prep.py Aikajana.json        # -> trips.json (matkat, kulkuvälineet, km, karttarajaus)
python render.py                   # -> timeline_2026_v6_silent.mp4 (6 min, 1920x1080, 30 fps)
# musiikin miksaus (vapaa CC-BY -lähde, ks. alla):
ffmpeg -i timeline_2026_v6_silent.mp4 -stream_loop -1 -i music.mp3 \
  -filter_complex "[1:a]volume=0.25[a]" -map 0:v -map "[a]" \
  -c:v copy -c:a aac -b:a 128k -shortest timeline_2026.mp4
```

## Video
- `timeline_2026.mp4`: 6:00 (360 s), 1920x1080, 30 fps, H.264 + AAC
- Kaikki vuoden 2026 reitit kertyvät samaan karttanäkymään punaisella; kamera seuraa
  oleskelupaikkoja ja pitää näkyvissä 100–400 km säteen; lopuksi zoom ulos koko vuoden alueelle
- HUD: vasen yläkulma "Kuukausi · Viikko NN · 2026" (ISO 8601), oikea alakulma km kulkuvälineittäin

## Kartan lähde
OpenStreetMap -tiilet / OpenTopoMap (z>=7), data © OpenStreetMap contributors,
tyyli © OpenTopoMap (CC-BY-SA). Vain avoimia ja ilmaisia lähteitä.

## Musiikin lisenssi
"Night on the Docks - Sax", Kevin MacLeod (incompetech.com),
Creative Commons Attribution 4.0 (CC-BY 4.0).
