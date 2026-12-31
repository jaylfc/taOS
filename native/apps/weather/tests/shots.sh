#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Offscreen renders of the real taos-weather executable.
#   shots.sh <build dir> <out dir> [theme ...]      (default theme: graphite)
# Fixed stand-in data (no internet): a fake weather server serves the answers.
set -euo pipefail
B=$1; OUT=$2; shift 2
THEMES=${*:-graphite}
mkdir -p "$OUT"
R=$(mktemp -d); chmod 700 "$R"
mkdir -m 700 "$R/rt" "$R/config" "$R/data" "$R/cache"
export XDG_RUNTIME_DIR="$R/rt" XDG_CONFIG_HOME="$R/config" XDG_DATA_HOME="$R/data" XDG_CACHE_HOME="$R/cache"
export QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=${QT_QUICK_BACKEND:-software} TAOS_URL=http://127.0.0.1:1
export TAOS_WEATHER_ALLOW_HTTP=1
unset WAYLAND_DISPLAY DISPLAY
SRV_PID=""
trap 'rm -rf "$R"; [ -n "${SRV_PID:-}" ] && kill "$SRV_PID" 2>/dev/null || true' EXIT

python3 - "$R/port" <<'PY' &
import json, sys, time, urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer
port_file = sys.argv[1]
state = {"search": [
    {"name":"Springfield","country":"United States","admin1":"Illinois","latitude":39.7817,"longitude":-89.6501},
    {"name":"Springfield","country":"United States","admin1":"Massachusetts","latitude":42.1015,"longitude":-72.5898}
], "search_status":200, "forecast_status":200, "search_delay":0, "forecast_delay":0,
"forecast":{
  "current":{"temperature_2m":7.4,"apparent_temperature":5.1,"is_day":1,"weather_code":2,"relative_humidity_2m":81,"wind_speed_10m":12.6,"wind_direction_10m":225},
  "daily":{"time":["2026-12-30","2026-12-31","2027-01-01","2027-01-02","2027-01-03","2027-01-04","2027-01-05"],
           "weather_code":[2,61,3,0,45,71,95],
           "temperature_2m_max":[9.2,6.0,5.0,4.0,3.0,2.0,1.0],
           "temperature_2m_min":[1.3,-2.0,-1.0,-2.0,-3.0,-4.0,-5.0],
           "precipitation_sum":[0.0,4.2,0.0,0.0,0.0,1.0,8.0]}
}}
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self): self._h()
    def do_POST(self): self._h()
    def _h(self):
        p = urllib.parse.urlsplit(self.path)
        if p.path == '/__control/set':
            n=int(self.headers.get('Content-Length','0')); body=self.rfile.read(n)
            state.update(json.loads(body.decode())); self._send(200,b'ok'); return
        if p.path == '/v1/search':
            time.sleep(state.get('search_delay',0)); st=state.get('search_status',200)
            if st!=200: self._send(st,b'err'); return
            self._send(200,json.dumps({"results":state.get('search',[])}).encode()); return
        if p.path == '/v1/forecast':
            time.sleep(state.get('forecast_delay',0)); st=state.get('forecast_status',200)
            if st!=200: self._send(st,b'err'); return
            self._send(200,json.dumps(state.get('forecast',{})).encode()); return
        self._send(404,b'no')
    def _send(self, code, body):
        self.send_response(code); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(body))); self.end_headers(); self.wfile.write(body)
srv=HTTPServer(('127.0.0.1',0),H)
open(port_file,'w').write(str(srv.server_port))
srv.serve_forever()
PY
SRV_PID=$!
for i in $(seq 1 50); do [ -s "$R/port" ] && break; sleep 0.1; done
PORT=$(cat "$R/port")
export TAOS_WEATHER_GEO_URL="http://127.0.0.1:${PORT}/v1/search"
export TAOS_WEATHER_FORECAST_URL="http://127.0.0.1:${PORT}/v1/forecast"

seed_home() {
  mkdir -p "$XDG_CONFIG_HOME/taOS"
  cat > "$XDG_CONFIG_HOME/taOS/my.taos.weather.conf" <<'INI'
[weather]
signed-out\tempUnit=C
signed-out\windUnit=kmh
signed-out\home="{\"name\":\"Springfield\",\"country\":\"United States\",\"admin1\":\"Illinois\",\"latitude\":39.7817,\"longitude\":-89.6501}"
signed-out\recent="[{\"name\":\"Springfield\",\"country\":\"United States\",\"admin1\":\"Illinois\",\"latitude\":39.7817,\"longitude\":-89.6501},{\"name\":\"Lyon\",\"country\":\"France\",\"latitude\":45.76,\"longitude\":4.84}]"
INI
}
clear_home() { rm -rf "$XDG_CONFIG_HOME/taOS"; }
seed_cache() {
  local dir="$XDG_CACHE_HOME/taOS/my.taos.weather/weather"
  mkdir -p "$dir"
  cat > "$dir/forecast-$(python3 -c "import hashlib; print(hashlib.sha1(b'39.781700,-89.650100').hexdigest())").json" <<'JSON'
{"location":{"name":"Springfield","country":"United States","admin1":"Illinois","latitude":39.7817,"longitude":-89.6501},"fetched":"2026-12-30T12:00:00Z","forecast":{"current":{"temperature":7.4,"feelsLike":5.1,"humidity":81,"windSpeed":12.6,"windDirection":225,"weatherCode":2,"isDay":true},"daily":[{"date":"2026-12-30","weatherCode":2,"tempMax":9.2,"tempMin":1.3,"precipitation":0.0},{"date":"2026-12-31","weatherCode":61,"tempMax":6.0,"tempMin":-2.0,"precipitation":4.2},{"date":"2027-01-01","weatherCode":3,"tempMax":5.0,"tempMin":-1.0,"precipitation":0.0},{"date":"2027-01-02","weatherCode":0,"tempMax":4.0,"tempMin":-2.0,"precipitation":0.0},{"date":"2027-01-03","weatherCode":45,"tempMax":3.0,"tempMin":-3.0,"precipitation":0.0},{"date":"2027-01-04","weatherCode":71,"tempMax":2.0,"tempMin":-4.0,"precipitation":1.0},{"date":"2027-01-05","weatherCode":95,"tempMax":1.0,"tempMin":-5.0,"precipitation":8.0}]}}
JSON
}
shot() {
  local name=$1 size=$2
  TAOS_SCREENSHOT="$OUT/$name.png" TAOS_SCREENSHOT_SIZE="$size" TAOS_SCREENSHOT_DELAY_MS="${DELAY:-1500}" \
    "$B/weather/taos-weather" >/dev/null 2>"$OUT/$name.log" || echo "shot $name failed ($?)"
}

for theme in $THEMES; do for variant in dark light; do
  export TAOS_THEME=$theme TAOS_THEME_VARIANT=$variant
  p="$theme-$variant"
  clear_home; rm -rf "$XDG_CACHE_HOME/taOS"
  curl -s -X POST "http://127.0.0.1:${PORT}/__control/set" -d '{"forecast_status":200,"search_status":200,"search":[{"name":"Springfield","country":"United States","admin1":"Illinois","latitude":39.7817,"longitude":-89.6501}]}' >/dev/null || true

  shot "list-desktop-$p" 1100x760
  shot "list-narrow-$p" 412x915
  shot "small-320x440-$p" 320x440

  seed_home
  shot "forecast-desktop-$p" 1100x760
  shot "forecast-narrow-$p" 412x915
  shot "forecast-320x440-$p" 320x440

  seed_cache
  curl -s -X POST "http://127.0.0.1:${PORT}/__control/set" -d '{"forecast_status":500}' >/dev/null || true
  shot "offline-from-$p" 412x915

  rm -rf "$XDG_CACHE_HOME/taOS"
  clear_home; seed_home
  shot "forecast-failed-$p" 412x915

  clear_home; rm -rf "$XDG_CACHE_HOME/taOS"
  curl -s -X POST "http://127.0.0.1:${PORT}/__control/set" -d '{"forecast_status":200,"search_status":200,"search":[]}' >/dev/null || true
  shot "empty-start-$p" 412x915
done; done

ls "$OUT"/*.png 2>/dev/null | wc -l
