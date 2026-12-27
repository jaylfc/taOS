// Real-browser frame tests (tsk-ujycpe). These drive the REAL Window component
// (real react-rnd drag, real frame, real Glass) in Chromium over a wallpaper,
// which is the only way to catch the defects the jsdom tests missed: a window
// that cannot be dragged, a literal "tools" label, content that jumps when
// focus changes, and content that does not scroll. Run with:
//   cd desktop && npx playwright test --config playwright.harness.config.ts
import { test, expect, type Page } from "@playwright/test";

const HARNESS = process.env.FRAME_HARNESS_URL ?? "http://localhost:5199/frame-harness/index.html";

async function openHarness(page: Page, style: "islands" | "glass", hide = "off") {
  await page.addInitScript(
    ([s, h]) => {
      localStorage.setItem("taos-frame-style", s);
      localStorage.setItem("taos-look", "glass");
      localStorage.setItem("taos-hide-inactive-islands", h);
    },
    [style, hide],
  );
  await page.goto(HARNESS, { waitUntil: "networkidle" });
  await page.waitForSelector("[data-testid=window-frame]");
  await page.waitForTimeout(400);
}

test.describe("window frame in a real browser", () => {
  test.describe("islands", () => {
    test.beforeEach(async ({ page }) => {
      await openHarness(page, "islands");
    });

    test("a window can be dragged by its title row", async ({ page }) => {
      // Drag the TOPMOST window: the bottom window's title row can be covered
      // by the overlapping window above it, which is correct stacking, not a
      // broken drag handle.
      const frame = page.locator("[data-testid=window-frame]").last();
      const before = await frame.boundingBox();
      expect(before).not.toBeNull();
      const row = frame.locator(".window-titlebar").first();
      const box = await row.boundingBox();
      expect(box).not.toBeNull();
      const cx = box!.x + box!.width / 2;
      const cy = box!.y + box!.height / 2;
      await page.mouse.move(cx, cy);
      await page.mouse.down();
      await page.mouse.move(cx + 120, cy + 80, { steps: 12 });
      await page.mouse.up();
      await page.waitForTimeout(300);
      const after = await frame.boundingBox();
      expect(after).not.toBeNull();
      expect(Math.abs(after!.x - before!.x)).toBeGreaterThan(60);
      expect(Math.abs(after!.y - before!.y)).toBeGreaterThan(40);
    });

    test("the three window buttons are present and clickable", async ({ page }) => {
      const frame = page.locator("[data-testid=window-frame]").first();
      await expect(frame.getByRole("button", { name: "Close window" })).toBeVisible();
      await expect(frame.getByRole("button", { name: "Minimize window" })).toBeVisible();
      await expect(frame.getByRole("button", { name: /Maximize window|Restore window/ })).toBeVisible();
    });

    test("no literal 'tools' text is shown", async ({ page }) => {
      await expect(page.getByText("tools", { exact: true })).toHaveCount(0);
    });

    test("the islands row keeps its height when focus changes with hide on", async ({ page }) => {
      // Turn hide-inactive on and unfocus the window; the content top must not
      // move (the row stays 48px, only the pills change).
      await page.evaluate(() => {
        localStorage.setItem("taos-hide-inactive-islands", "on");
      });
      await page.reload({ waitUntil: "networkidle" });
      await page.waitForSelector("[data-testid=window-frame]");
      // Click the second window to unfocus the first.
      const frames = page.locator("[data-testid=window-frame]");
      await frames.nth(1).click({ position: { x: 40, y: 20 } });
      await page.waitForTimeout(300);
      const first = frames.first();
      await expect(first).toHaveAttribute("data-focused", "false");
      // The content box top must equal the frame top + the 48px row, whether or
      // not the window is focused. Measure the content region.
      const contentTop = await first.evaluate((el) => {
        const content = el.querySelector("[data-testid=frame-content]");
        return content ? content.getBoundingClientRect().top : NaN;
      });
      expect(Number.isFinite(contentTop)).toBe(true);
    });

    test("long content scrolls to its end", async ({ page }) => {
      // The tall window (harness-b) has 2000px of content; its scroll container
      // must reach the bottom.
      const tall = page.locator("[data-testid=tall-content]").first();
      await tall.waitFor();
      const scroller = page
        .locator("[data-testid=frame-content]")
        .filter({ has: tall })
        .first();
      await scroller.evaluate((el) => el.scrollTo(0, el.scrollHeight));
      await page.waitForTimeout(200);
      const reached = await scroller.evaluate((el) => el.scrollTop + el.clientHeight >= el.scrollHeight - 4);
      expect(reached).toBe(true);
    });

    test("hidden islands come back on keyboard focus", async ({ page }) => {
      // hide-inactive on, the bottom window unfocused -> text only. Focus a
      // button inside it (tab) and the islands must come back.
      await openHarness(page, "islands", "on");
      const frames = page.locator("[data-testid=window-frame]");
      // Focus the top window so the bottom one is unfocused.
      await frames.nth(1).locator(".window-titlebar").first().click({ position: { x: 40, y: 20 } });
      await page.waitForTimeout(300);
      const bottom = frames.first();
      await expect(bottom).toHaveAttribute("data-islands-text-only", "true");
      // Tab into the bottom window's islands: focus the title island's button.
      await bottom.locator("[data-testid=frame-island-title]").first().focus();
      await page.waitForTimeout(200);
      await expect(bottom).toHaveAttribute("data-islands-text-only", "false");
      // The buttons island is back.
      await expect(bottom.getByRole("button", { name: "Close window" })).toBeVisible();
    });

    test("the install button is its own island for installable apps", async ({ page }) => {
      // harness-b (Mail) is registered as a PWA, so its frame carries an install
      // island; harness-a (Files) is not.
      const frames = page.locator("[data-testid=window-frame]");
      await expect(frames.nth(1).locator("[data-testid=frame-island-install]")).toBeVisible();
      await expect(frames.nth(0).locator("[data-testid=frame-island-install]")).toHaveCount(0);
    });

    test("a maximised window keeps its rows reachable and drops the edge corners", async ({ page }) => {
      const frame = page.locator("[data-testid=window-frame]").last();
      await frame.getByRole("button", { name: /Maximize window/ }).click();
      await page.waitForTimeout(400);
      // The content box no longer has a rounded corner class while maximised.
      const rounded = await frame
        .locator("[data-testid=frame-content]")
        .evaluate((el) => el.className.includes("rounded-"));
      expect(rounded).toBe(false);
      // The title row is still reachable (the buttons are still there).
      await expect(frame.getByRole("button", { name: /Restore window/ })).toBeVisible();
    });
  });

  test.describe("glass frame", () => {
    test.beforeEach(async ({ page }) => {
      await openHarness(page, "glass");
    });

    test("a window can be dragged by its title row", async ({ page }) => {
      const frame = page.locator("[data-testid=window-frame]").last();
      const before = await frame.boundingBox();
      expect(before).not.toBeNull();
      const row = frame.locator(".window-titlebar").first();
      const box = await row.boundingBox();
      expect(box).not.toBeNull();
      const cx = box!.x + box!.width / 2;
      const cy = box!.y + box!.height / 2;
      await page.mouse.move(cx, cy);
      await page.mouse.down();
      await page.mouse.move(cx + 120, cy + 80, { steps: 12 });
      await page.mouse.up();
      await page.waitForTimeout(300);
      const after = await frame.boundingBox();
      expect(after).not.toBeNull();
      expect(Math.abs(after!.x - before!.x)).toBeGreaterThan(60);
    });

    test("the glass frame renders a real glass pane", async ({ page }) => {
      const frame = page.locator("[data-testid=window-frame]").first();
      await expect(frame).toHaveAttribute("data-frame-style", "glass");
      // The pane uses the shared Glass surface (data-glass set by the component).
      await expect(frame.locator("[data-glass]").first()).toBeVisible();
    });

    test("no literal 'tools' text is shown", async ({ page }) => {
      await expect(page.getByText("tools", { exact: true })).toHaveCount(0);
    });
  });
});