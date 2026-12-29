# aikajanavideo

Year-in-review map videos generated from Google Timeline exports (Aikajana.json).

- `timeline_2026.mp4` — 4 min (12 x 20 s, one month per segment), 1920x1080, 30 fps recap of all 2026 trips (2,010 trips, 53,862 km)
- One fixed Web-Mercator view in every scene, artistic topographic basemap: OpenTopoMap (free, open data)
- All trips drawn in a single color, with a live km counter and trip counter
- `prep.py` / `render.py` — regenerate the video from an Aikajana.json export

Map data © OpenStreetMap contributors, map style © OpenTopoMap (CC-BY-SA).
