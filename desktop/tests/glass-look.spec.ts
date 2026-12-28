import { test, expect } from "@playwright/test";

function firstAlphaFromGradient(bgImage: string): number | null {
  // Inspect only the first colour stop (rgb()/rgba() or color(srgb ...));
  // an omitted alpha counts as 1 so an opaque first stop never slides onto the second.
  const stopMatch = bgImage.match(/rgba?\([^)]*\)|color\([^)]*\)/);
  if (!stopMatch) return null;
  const stop = stopMatch[0];
  if (stop.startsWith("color(")) {
    const alphaMatch = stop.match(/\/\s*([\d.]+)(%?)\s*\)$/);
    if (!alphaMatch) return 1;
    const val = parseFloat(alphaMatch[1]!);
    return alphaMatch[2] === "%" ? val / 100 : val;
  }
  const alphaMatch = stop.match(
    /rgba?\(\s*[\d.]+\s*[,\s]\s*[\d.]+\s*[,\s]\s*[\d.]+\s*(?:[,/]\s*([\d.]+)(%?))?\s*\)/,
  );
  if (!alphaMatch) return null;
  if (alphaMatch[1] === undefined) return 1;
  const val = parseFloat(alphaMatch[1]);
  return alphaMatch[2] === "%" ? val / 100 : val;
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
      localStorage.setItem("taos-reduce-effects", "off");
    });
    await page.goto("/desktop/");

    const launchBtn = page.getByRole("button", { name: /launch taos/i });
    const dock = page
      .locator('[data-testid="dock-variant-macos-dock"], [data-testid="dock-variant-windows-taskbar"]')
      .first();
    await expect(launchBtn.or(dock).first()).toBeVisible({ timeout: 10000 });
    if (await launchBtn.isVisible()) {
      await launchBtn.click();
    }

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
