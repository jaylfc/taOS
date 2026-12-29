// Capture the tsk-ujycpe delivery picture set: both frame styles (islands,
// glass), dark and light, two overlapping windows with one unfocused, hide-
// inactive on and off, 1440x900, on the real wallpaper. Drives the harness
// (vite --config frame-harness/vite.config.ts --port 5199) with system chromium.
//
// Point 8 of bus 16761: the light pictures must show the REAL taOS Light theme
// applied through the theme store (the harness applies it from ?theme=light),
// not just a data-scheme attribute, and every picture sits on the fjord
// picture wallpaper (?wallpaper=fjord) so the glass has real colour behind it.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");
const { execFileSync } = require("child_process");

const OUT = process.argv[2] || "../../ujycpe-pictures";
const HARNESS = "http://localhost:5199/frame-harness/index.html";
const WP_DIR = path.join(__dirname, "wallpapers");
fs.mkdirSync(OUT, { recursive: true });

// The fjord wallpaper jpgs are owned by the wallpaper card (tsk-eklkjk,
// branch exec/wallpaper-files-web) and are NOT committed into this branch
// (gitignored), so the frame tests stay lean. The picture capture needs real
// colour behind the glass, so extract them on demand from that branch into
// frame-harness/wallpapers/. Best-effort: if the branch is unreachable the
// harness falls back to its gradient wallpaper and the capture still runs.
function ensureWallpapers() {
  // Repo-relative source paths on the wallpaper branch.
  const want = [
    ["fjord-dark-3840x2160.jpg", "static/wallpapers/fjord/dark-3840x2160.jpg"],
    ["fjord-light-3840x2160.jpg", "static/wallpapers/fjord/light-3840x2160.jpg"],
  ];
  if (want.every(([f]) => fs.existsSync(path.join(WP_DIR, f)))) return;
  fs.mkdirSync(WP_DIR, { recursive: true });
  const repo = path.resolve(__dirname, "../..");
  let ref = "origin/exec/wallpaper-files-web";
  try {
    execFileSync("git", ["rev-parse", "--verify", ref], { cwd: repo, stdio: "pipe" });
  } catch {
    try {
      // Map the fetched branch onto a local tracking ref so `git show <ref>:<path>` resolves.
      execFileSync(
        "git",
        ["fetch", "origin", "exec/wallpaper-files-web:refs/remotes/origin/exec/wallpaper-files-web"],
        { cwd: repo, stdio: "pipe" },
      );
    } catch {
      console.log("wallpaper branch unreachable; capture will use the fallback wallpaper");
      return;
    }
  }
  for (const [dest, src] of want) {
    try {
      const bytes = execFileSync("git", ["show", `${ref}:${src}`], {
        cwd: repo,
        maxBuffer: 16 * 1024 * 1024,
      });
      fs.writeFileSync(path.join(WP_DIR, dest), bytes);
      console.log("extracted " + dest);
    } catch (e) {
      console.log("could not extract " + dest + ": " + e.message);
    }
  }
}

async function shot(page, name) {
  await page.waitForTimeout(500);
  const file = path.join(OUT, name + ".png");
  await page.screenshot({ path: file });
  console.log("saved " + name + ".png");
}

async function setup(page, { style, scheme, hide }) {
  const query = new URLSearchParams({ wallpaper: scheme === "light" ? "fjord-light" : "fjord" });
  if (scheme === "light") query.set("theme", "light");
  await page.addInitScript(
    ([s, h]) => {
      localStorage.setItem("taos-frame-style", s);
      localStorage.setItem("taos-look", "glass");
      localStorage.setItem("taos-hide-inactive-islands", h);
    },
    [style, hide],
  );
  await page.goto(`${HARNESS}?${query.toString()}`, { waitUntil: "networkidle" });
  await page.waitForSelector("[data-testid=window-frame]");
  // Wait for the wallpaper image to decode so the glass has colour behind it.
  await page.evaluate(() => {
    const imgs = Array.from(document.images);
    return Promise.all(imgs.map((img) => (img.complete ? 1 : new Promise((r) => { img.onload = img.onerror = r; }))));
  });
  await page.waitForTimeout(600);
}

(async () => {
  ensureWallpapers();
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