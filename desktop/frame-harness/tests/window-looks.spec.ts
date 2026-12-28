// The keyboard focus ring in both frames, and the classic look with its own
// title bar. How to run: see window-frame.spec.ts.
import { test, expect } from "@playwright/test";
import { openHarness } from "./harness";

test.describe("window looks in a real browser", () => {
  // Measured on the picture itself, so glass, wallpaper and a dimmed parent
  // all count: the strip left of the focused button, with and without focus.
  for (const style of ["islands", "glass"] as const) {
    for (const nth of [0, 1]) {
      const which = nth === 0 ? "window behind" : "window in front";
      test(`the keyboard focus ring stands out by 3:1 (${style}, ${which})`, async ({ page }) => {
        await openHarness(page, style);
        const close = page.locator("[data-testid=window-frame]").nth(nth).getByLabel("Close window");
        // Tab until the ring is there: focus() alone need not show it.
        for (let i = 0; i < 30; i++) {
          await page.keyboard.press("Tab");
          if (await close.evaluate((el) => el === document.activeElement)) break;
        }
        await expect(close).toBeFocused();
        await page.waitForTimeout(300);
        const box = (await close.boundingBox())!;
        const clip = { x: Math.round(box.x) - 5, y: Math.round(box.y + box.height / 2), width: 7, height: 1 };
        const strip = async () => {
          const png = (await page.screenshot({ clip })).toString("base64");
          return page.evaluate(async (data) => {
            const img = new Image();
            img.src = `data:image/png;base64,${data}`;
            await img.decode();
            const ctx = Object.assign(document.createElement("canvas"), { width: img.width, height: 1 }).getContext("2d")!;
            ctx.drawImage(img, 0, 0);
            const d = ctx.getImageData(0, 0, img.width, 1).data;
            return Array.from({ length: img.width }, (_, x) => {
              const [r, g, b] = Array.from(d.slice(x * 4, x * 4 + 3), (v) => v / 255).map((v) =>
                v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4,
              );
              return 0.2126 * r + 0.7152 * g + 0.0722 * b;
            });
          }, png);
        };
        const withRing = await strip();
        await close.evaluate((el) => (el as HTMLElement).blur());
        await page.waitForTimeout(300);
        const without = await strip();
        const ratio = (a: number, b: number) => (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
        // The strongest pixel of the ring against the same spot without it.
        expect(Math.max(...withRing.map((v, x) => ratio(v, without[x])))).toBeGreaterThanOrEqual(3);
      });
    }
  }

  test.describe("classic look", () => {
    test.beforeEach(async ({ page }) => {
      await openHarness(page, "islands", "off", "classic");
    });

    test("keeps the title bar of before: 32px, three round buttons, no glass", async ({ page }) => {
      const bar = page.locator(".window-titlebar").last();
      expect((await bar.boundingBox())!.height).toBe(32);
      const close = bar.getByLabel("Close window");
      expect((await close.boundingBox())!.width).toBe(12);
      await expect(close).toHaveClass(/bg-traffic-close/);
      await expect(page.locator("[data-testid=window-frame]")).toHaveCount(0);
      await expect(page.locator("[data-glass]")).toHaveCount(0);
    });

    test("a window can be dragged by its title bar", async ({ page }) => {
      const bar = page.locator(".window-titlebar").last();
      const before = (await bar.boundingBox())!;
      const cx = before.x + before.width / 2;
      const cy = before.y + before.height / 2;
      await page.mouse.move(cx, cy);
      await page.mouse.down();
      await page.mouse.move(cx + 120, cy + 80, { steps: 12 });
      await page.mouse.up();
      await page.waitForTimeout(300);
      const after = (await bar.boundingBox())!;
      expect(after.x - before.x).toBeGreaterThan(60);
      expect(after.y - before.y).toBeGreaterThan(40);
    });
  });
});
