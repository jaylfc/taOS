# taos-remote-app

An app of another computer in a window of its own: `taos-remote-app <machine> <app>`.
It speaks the Moonlight protocol to the taOS streaming engine there. No pairing page and no
PIN: both sides know the other's certificate beforehand, and only that certificate is accepted.

`~/.config/taos/remote-app/` (or `--config <folder>`):

| File | What |
|---|---|
| `client.pem`, `client.key` | this device's certificate and key, made at the first start (`--make-key` prints the certificate). The key never leaves the device. |
| `host-<machine>.pem` | certificate of the computer |
| `hosts.json` | `{"<machine>": {"address": "...", "port": 30989, "kbps": 20000}}` |
| `apps.json` | `[{"id", "title", "icon", "machine", "pointer": "trackpad" or "touch", "landscape": true or false}]` |
| `state.ini` | touch or trackpad and turned or not, remembered per app |

Touch: tap = click, hold = right click, drag = drag, two fingers = scroll, pinch = Ctrl and wheel.
Trackpad: the whole window moves the pointer, tap = click, two-finger tap = right click, three = middle,
tap and hold = drag, two fingers = scroll, pinch = Ctrl and wheel. The rules are in `gestures/`,
without Qt and without a clock, so another client can use them.

The picture has the window's size in real pixels and follows it. When the network goes away the
app stays open there and the window joins again. The stream also stops while nobody can see the
window (display off, another app in front) and comes back with it. Closing the window ends the
stream; the app stays open on its computer.

Build:

```
./fetch-moonlight.sh /tmp/ml
cmake -S . -B build -DMOONLIGHT_DIR=/tmp/ml
cmake --build build
```

Needs Qt 6.8, FFmpeg, Opus, libpulse-simple, OpenSSL and expat.
