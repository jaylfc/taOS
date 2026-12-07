# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pipeline check with Playwright WebKit and the iPhone 13 device profile.

This is a Safari-equivalent engine on Linux, NOT iOS. It proves the pipeline
(capture, H.264, Opus, WebRTC, signalling over the paired channel) produces
media a WebKit client decodes; it says nothing about iOS Safari itself.
"""
import json, os, subprocess, sys, time
from playwright.sync_api import sync_playwright

url, binary = sys.argv[1], sys.argv[2]
results = {}
fails = []


def check(name, ok, detail=""):
    results[name] = {"ok": bool(ok), "detail": detail}
    print(("PASS " if ok else "FAIL ") + name + (": " + str(detail) if detail != "" else ""), flush=True)
    if not ok:
        fails.append(name)


def wait_for(page, expr, timeout):
    """Poll an expression from outside the page (wait_for_function evals inside it,
    which the page's own Content-Security-Policy forbids)."""
    end = time.time() + timeout
    while time.time() < end:
        v = page.evaluate(expr)
        if v:
            return v
        time.sleep(0.2)
    raise TimeoutError(expr)


def peak(page, key, seconds):
    """Highest value of a page statistic over a window (sampled every 100 ms)."""
    best, end = 0.0, time.time() + seconds
    while time.time() < end:
        best = max(best, page.evaluate(f"window.__stream.{key}") or 0)
        time.sleep(0.1)
    return best


def pair_code():
    o = subprocess.run([binary, "--json", "pair"], capture_output=True, text=True)
    return json.loads(o.stdout.strip().splitlines()[-1])["code"]


with sync_playwright() as p:
    b = p.webkit.launch()
    ctx = b.new_context(**p.devices["iPhone 13"])
    page = ctx.new_page()
    page.on("console", lambda m: print("console:", m.text, flush=True))
    page.goto(url)
    page.wait_for_selector("#pair-form", state="attached")

    # An unpaired page must not get media: a wrong code is refused and nothing plays.
    page.fill("#code", "000000" if pair_code() != "000000" else "000001")
    page.click("#pair-go")
    wait_for(page, "document.getElementById('pair-error').textContent.length > 0", 10)
    check("wrong code refused", page.evaluate("window.__stream.hello") is None, page.inner_text("#pair-error"))

    page.fill("#code", pair_code())
    page.fill("#name", "iPhone 13 (WebKit)")
    page.click("#pair-go")
    wait_for(page, "window.__stream.hello !== null", 20)
    hello = page.evaluate("window.__stream.hello")
    check("paired and authenticated", hello["t"] == "hello", hello)
    check("virtual output is phone sized", hello["size"] == "390x844", hello["size"])
    vp = page.evaluate("[window.innerWidth, window.innerHeight]")
    print("viewport:", vp, flush=True)

    # Wait for media.
    try:
        wait_for(page, "window.__stream.videoFrames > 0", 30)
    except Exception as e:
        print("no frames:", page.evaluate("JSON.stringify(window.__stream)"), flush=True)
        check("video starts", False, str(e)[:200])
        b.close()
        sys.exit(1)

    offer = page.evaluate("window.__stream.sdp")
    fmtp = [l for l in offer.splitlines() if l.startswith("a=fmtp:") and "packetization-mode" in l]
    check("offer is H.264 packetization-mode=1", any("packetization-mode=1" in l for l in fmtp), fmtp)
    check("offer carries Opus", "opus/48000" in offer.lower())

    f0 = page.evaluate("window.__stream.videoFrames")
    d0 = page.evaluate("window.__stream.decoded")
    time.sleep(5)
    f1 = page.evaluate("window.__stream.videoFrames")
    d1 = page.evaluate("window.__stream.decoded")
    check("frames decoded in 5 s > 30", f1 - f0 > 30, f"video element frames {f1 - f0}, framesDecoded {d1 - d0}")

    # Verify the pixels, not the counters: the picture is not flat.
    stat = page.evaluate("""() => {
      const v = document.getElementById('video'); const c = document.createElement('canvas');
      c.width = v.videoWidth; c.height = v.videoHeight; const x = c.getContext('2d'); x.drawImage(v, 0, 0);
      const d = x.getImageData(0, 0, c.width, c.height).data; let s = 0, s2 = 0, n = d.length / 4;
      for (let i = 0; i < d.length; i += 4) { const l = (d[i] + d[i+1] + d[i+2]) / 3; s += l; s2 += l * l; }
      const m = s / n; return {w: v.videoWidth, h: v.videoHeight, mean: m, std: Math.sqrt(Math.max(0, s2 / n - m * m))};
    }""")
    check("video is 390x844", (stat["w"], stat["h"]) == (390, 844), stat)
    check("picture is not flat (stddev > 5)", stat["std"] > 5, stat)
    page.screenshot(path=os.environ.get("TSTREAM_SHOT", "/tmp/tstream-shot.png"))

    # Audio: a gesture first (autoplay policy), then RMS with the tone on and off.
    def series(label, secs):
        out = []
        for _ in range(secs * 4):
            out.append((round(page.evaluate("window.__stream.audioRms") or 0, 3), round(page.evaluate("window.__stream.audioEnergy") or 0, 3)))
            time.sleep(0.25)
        print(label, "(rms, totalAudioEnergy) every 250 ms:", out, flush=True)
        print(label, "audio rtp:", page.evaluate("window.__stream.audioRtp"), flush=True)
    page.click("#sound")
    time.sleep(1.0)
    series("tone on", 3)
    on = peak(page, "audioRms", 4)
    e_on = page.evaluate("window.__stream.audioEnergy")
    check("audio: test tone RMS > 0.05", on > 0.05, f"max RMS {on:.4f} (a 0.5 amplitude sine is about 0.354), totalAudioEnergy {e_on}")
    subprocess.run(["kill", open(os.environ["TONE_PID_FILE"]).read().strip()])
    time.sleep(2.0)
    series("tone off", 3)
    off = peak(page, "audioRms", 3)
    check("audio: silent control RMS < 0.005", off < 0.005, f"max RMS {off:.5f}")

    b.close()

print(json.dumps(results))
sys.exit(1 if fails else 0)
