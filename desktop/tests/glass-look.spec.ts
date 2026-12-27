import { test, expect } from "@playwright/test";

function firstAlphaFromGradient(bgImage: string): number | null {
  // Matches rgba(r, g, b, a) or rgb(r g b / a) / rgb(r g b / a%)
  const m = bgImage.match(/rgba?\(\s*[\d.]+\s*[,\s]\s*[\d.]+\s*[,\s]\s*[\d.]+\s*[,/]\s*([\d.]+)(%?)\s*\)/);
  if (!m) return null;
  const val = parseFloat(m[1]!);
  return m[2] === "%" ? val / 100 : val;
}

test.describe("glass look desktop dock positioning", () => {
  test.use({
    viewport: { width: 1920, height: 1080 },
    hasTouch: false,
    isMobile: false,
  });

  test("desktop dock runs in live glass mode with computed position: fixed", async ({ page }) => {
    await page.addInitScript(() => {
      localStorage.setItem("taos-look", "glass");
    });
    await page.goto("/desktop/");

    const launchBtn = page.getByRole("button", { name: /launch taos/i });
    if (await launchBtn.isVisible({ timeout: 5000 }).catch(() => false)) {
      await launchBtn.click();
    }

    const dock = page
      .locator('[data-testid="dock-variant-macos-dock"], [data-testid="dock-variant-windows-taskbar"]')
      .first();
    await expect(dock).toBeVisible({ timeout: 10000 });
    await expect(dock).toHaveAttribute("data-glass", "live", { timeout: 10000 });

    const position = await dock.evaluate((el) => getComputedStyle(el).position);
    expect(position).toBe("fixed");
  });
});

test.describe("glass look phone dense tint on animated wallpaper", () => {
  test("phone dock renders dense glass with 0.86 alpha in dark mode on neural-live", async ({ page }) => {
    await page.addInitScript(() => {
      localStorage.setItem("taos-look", "glass");
    });
    await page.route("**/api/desktop/settings", async (route) => {
      if (route.request().method() === "GET") {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({ wallpaper: "neural-live" }),
        });
        return;
      }
      await route.continue();
    });

    await page.goto("/desktop/");

    const dock = page.locator('[role="toolbar"][aria-label="Dock"]').first();
    await expect(dock).toBeVisible({ timeout: 10000 });

    const glassSurface = dock.locator('[data-glass="dense"]').first();
    const isSelfDense = await dock.getAttribute("data-glass").then((v) => v === "dense");
    const target = isSelfDense ? dock : glassSurface;
    await expect(target).toHaveAttribute("data-glass", "dense", { timeout: 10000 });

    const bgImage = await target.evaluate((el) => getComputedStyle(el).backgroundImage);
    const alpha = firstAlphaFromGradient(bgImage);
    expect(alpha, `expected gradient alpha in backgroundImage: ${bgImage}`).not.toBeNull();
    expect(alpha!).toBeCloseTo(0.86, 2);
  });
});
