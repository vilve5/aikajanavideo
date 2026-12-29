# aikajanavideo

Year-in-review map videos generated from Google Timeline exports (Aikajana.json).

- `timeline_2026.mp4` — 4 min (12 x 20 s, exactly 20 seconds per month), 1920x1080, 30 fps recap of all 2026 trips (2,010 trips, 53,862 km)
- Camera reframes every month: each scene is auto-fitted to that month's trips (zoom/center per month), with crossfade transitions
- Artistic topographic basemap from a free open source: OpenTopoMap tiles (© OpenStreetMap contributors, © OpenTopoMap CC-BY-SA, attribution in-frame)
- All trips drawn in one single color, with a live km counter and trip counter
- `prep.py` / `render.py` — regenerate the video from an Aikajana.json export

Map data © OpenStreetMap contributors, map style © OpenTopoMap (CC-BY-SA).
