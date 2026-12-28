// The keyboard focus ring in both frames, and the classic look with its own
// title bar. How to run: see window-frame.spec.ts.
import { test, expect } from "@playwright/test";
import { openHarness } from "./harness";

test.describe("window looks in a real browser", () => {
  for (const style of ["islands", "glass"] as const) {
    test(`the keyboard focus ring stands out by 3:1 (${style})`, async ({ page }) => {
      await openHarness(page, style);
      await page.keyboard.press("Tab");
      await page.waitForTimeout(200);
      const ratio = await page.evaluate(() => {
        const lum = (c: number[]) => {
          const [r, g, b] = c.map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
          return 0.2126 * r + 0.7152 * g + 0.0722 * b;
        };
        const px = (colour: string, base: string) => {
          const ctx = document.createElement("canvas").getContext("2d")!;
          for (const c of [base, colour]) {
            ctx.fillStyle = c;
            ctx.fillRect(0, 0, 1, 1);
          }
          return Array.from(ctx.getImageData(0, 0, 1, 1).data.slice(0, 3), (v) => v / 255);
        };
        const el = document.activeElement as HTMLElement;
        const shell = getComputedStyle(document.documentElement).getPropertyValue("--color-shell-bg").trim();
        const ring = getComputedStyle(el)
          .boxShadow.split(/,(?![^(]*\))/)
          .find((s) => /\b2px\b/.test(s))!;
        const colour = ring.match(/^\s*((?:rgba?|oklab|oklch|color)\([^)]*\))/)![1];
        const a = lum(px(colour, shell));
        const b = lum(px(shell, shell));
        return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
      });
      expect(ratio).toBeGreaterThanOrEqual(3);
    });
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
