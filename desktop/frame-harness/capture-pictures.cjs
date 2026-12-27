// Capture the tsk-ujycpe delivery picture set: both frame styles (islands,
// glass), dark and light, two overlapping windows with one unfocused, hide-
// inactive on and off, 1440x900, on the real wallpaper. Drives the harness
// (vite --config vite.harness.config.ts --port 5199) with system chromium.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const OUT = process.argv[2] || "../../ujycpe-pictures";
const HARNESS = "http://localhost:5199/frame-harness/index.html";
fs.mkdirSync(OUT, { recursive: true });

async function shot(page, name) {
  await page.waitForTimeout(500);
  const file = path.join(OUT, name + ".png");
  await page.screenshot({ path: file });
  console.log("saved " + name + ".png");
}

async function setup(page, { style, scheme, hide }) {
  await page.addInitScript(
    ([s, sc, h]) => {
      localStorage.setItem("taos-frame-style", s);
      localStorage.setItem("taos-look", "glass");
      localStorage.setItem("taos-hide-inactive-islands", h);
      document.documentElement.dataset.scheme = sc;
    },
    [style, scheme, hide],
  );
  await page.goto(HARNESS, { waitUntil: "networkidle" });
  await page.waitForSelector("[data-testid=window-frame]");
  await page.waitForTimeout(600);
  // Ensure the scheme attribute sticks after load (the app may reset it).
  await page.evaluate((sc) => { document.documentElement.dataset.scheme = sc; }, scheme);
}

(async () => {
  const browser = await chromium.launch({
    executablePath: "/usr/bin/chromium",
    args: ["--no-sandbox", "--disable-gpu", "--force-color-profile=srgb"],
  });

  const combos = [
    { style: "islands", scheme: "dark", hide: "off", name: "islands-dark-hide-off" },
    { style: "islands", scheme: "dark", hide: "on", name: "islands-dark-hide-on" },
    { style: "islands", scheme: "light", hide: "off", name: "islands-light-hide-off" },
    { style: "islands", scheme: "light", hide: "on", name: "islands-light-hide-on" },
    { style: "glass", scheme: "dark", hide: "off", name: "glass-dark" },
    { style: "glass", scheme: "light", hide: "off", name: "glass-light" },
  ];

  for (const c of combos) {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    await setup(page, { style: c.style, scheme: c.scheme, hide: c.hide });
    // Windows open in order, last one focused (top). Rely on that: the top
    // window is focused (buttons + name), the bottom is unfocused (text-only
    // with hide on). Do NOT click the title row: in islands style the buttons
    // island sits on the LEFT, so a click near the left edge would hit a
    // window button and close it.
    await shot(page, c.name);
    await page.close();
  }

  await browser.close();
  console.log("DONE -> " + OUT);
})();