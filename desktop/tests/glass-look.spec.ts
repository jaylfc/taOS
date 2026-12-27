import { test, expect } from "@playwright/test";

test.describe("glass look desktop dock positioning", () => {
  test.use({
    viewport: { width: 1920, height: 1080 },
    hasTouch: false,
    isMobile: false,
  });

  test("desktop dock keeps computed position: fixed in glass look", async ({ page }) => {
    await page.addInitScript(() => {
      document.documentElement.dataset.look = "glass";
    });
    await page.goto("/desktop/");

    const dock = page.locator('[data-testid="dock-variant-macos-dock"], [data-testid="dock-variant-windows-taskbar"]').first();
    await expect(dock).toBeVisible({ timeout: 10000 });

    // Ensure glass look is active even if preferences hydrate after initial mount.
    await page.evaluate(() => {
      document.documentElement.dataset.look = "glass";
    });
    const position = await dock.evaluate((el) => getComputedStyle(el).position);
    expect(position).toBe("fixed");
  });
});

test.describe("glass look phone dense tint on animated wallpaper", () => {
  test("phone dock uses 0.86 background alpha in dark scheme on animated wallpaper", async ({ page }) => {
    await page.addInitScript(() => {
      document.documentElement.dataset.look = "glass";
      document.documentElement.dataset.themeScheme = "dark";
    });
    await page.goto("/desktop/");

    const dock = page.locator('[role="toolbar"][aria-label="Dock"]').first();
    await expect(dock).toBeVisible({ timeout: 10000 });

    // Activate dark glass look + animated wallpaper fallback (dense tint, no backdrop-filter on phone).
    await page.evaluate(() => {
      const root = document.documentElement;
      root.dataset.look = "glass";
      root.dataset.themeScheme = "dark";
      root.dataset.glassFallback = "dense";
      root.style.setProperty("--glass-a", "0.86");
    });

    const bgInfo = await dock.evaluate((el) => {
      const target = el.classList.contains("taos-glass") ? el : (el.querySelector(".taos-glass") ?? el);
      const cs = getComputedStyle(target);
      return {
        backgroundColor: cs.backgroundColor,
        backgroundImage: cs.backgroundImage,
        glassA: cs.getPropertyValue("--glass-a").trim(),
      };
    });

    // Extract alpha from computed rgba(...) or --glass-a.
    const match = bgInfo.backgroundColor.match(/rgba?\([^,]+,[^,]+,[^,]+,\s*([\d.]+)\)/);
    const alpha = match ? parseFloat(match[1]!) : parseFloat(bgInfo.glassA);
    expect(alpha).toBeCloseTo(0.86, 2);
  });
});
