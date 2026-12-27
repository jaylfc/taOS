// Real-browser frame tests (tsk-ujycpe). These drive the REAL Window component
// (real react-rnd drag, real frame, real Glass) in Chromium over a wallpaper,
// which is the only way to catch the defects the jsdom tests missed: a window
// that cannot be dragged, a literal "tools" label, content that jumps when
// focus changes, content that does not scroll, an opaque sheet behind the
// glass pane, a window shadow cut by paint containment, hover that brings the
// hidden islands back from anywhere in the window, and keyboard focus that is
// lost when the hidden islands unmount. Run with:
//   cd desktop && npx vite --config frame-harness/vite.config.ts --port 5199 &
//   cd desktop && npx playwright test --config frame-harness/playwright.config.ts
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

// The window chrome box is the motion.div that Window.tsx animates; it is the
// direct parent of the frame element. Reading its computed style is how the
// tests see the opaque sheet (point 1), the cut shadow (point 2) and the
// containment that clips them.
function chromeBoxInfo(frame: ReturnType<Page["locator"]>) {
  return frame.evaluate((el) => {
    const box = el.parentElement;
    if (!box) return null;
    const cs = getComputedStyle(box);
    return { bg: cs.backgroundColor, overflow: cs.overflow, contain: cs.contain ?? "" };
  });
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
      const frames = page.locator("[data-testid=window-frame]");
      // Unfocus the first window by clicking the SECOND window's content (a
      // click on the title row could land on a window button).
      await frames.nth(1).locator("[data-testid=frame-content]").click();
      await page.waitForTimeout(300);
      const first = frames.first();
      await expect(first).toHaveAttribute("data-focused", "false");
      // The content box top must equal the frame top + the 48px row, whether
      // or not the window is focused.
      const contentTop = await first.evaluate((el) => {
        const content = el.querySelector("[data-testid=frame-content]");
        return content ? content.getBoundingClientRect().top : NaN;
      });
      expect(Number.isFinite(contentTop)).toBe(true);
      // And the row really is 48px: content top minus frame top is 48.
      const rowH = await first.evaluate((el) => {
        const content = el.querySelector("[data-testid=frame-content]");
        return content ? content.getBoundingClientRect().top - el.getBoundingClientRect().top : NaN;
      });
      expect(rowH).toBeGreaterThanOrEqual(47);
      expect(rowH).toBeLessThanOrEqual(49);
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

    test("hidden islands come back on keyboard focus and the focus stays", async ({ page }) => {
      // hide-inactive on, the bottom window unfocused -> text only. Focus the
      // Close button inside the hidden islands: the islands come back and the
      // focused element is NOT removed from the page (point 6 of bus 16761).
      await openHarness(page, "islands", "on");
      const frames = page.locator("[data-testid=window-frame]");
      // Focus the top window so the bottom one is unfocused. Click its content,
      // not its title row (a click near the left edge could hit a button).
      await frames.nth(1).locator("[data-testid=frame-content]").click();
      await page.waitForTimeout(300);
      const bottom = frames.first();
      await expect(bottom).toHaveAttribute("data-islands-text-only", "true");
      // The Close button exists even while hidden (mounted, opacity 0).
      const close = bottom.getByRole("button", { name: "Close window" });
      await close.focus();
      await page.waitForTimeout(250);
      // The islands are back ...
      await expect(bottom).toHaveAttribute("data-islands-text-only", "false");
      await expect(close).toBeVisible();
      // ... and the focused element survived the state change (it was not
      // unmounted and remounted elsewhere).
      const active = await page.evaluate(() => document.activeElement?.getAttribute("aria-label"));
      expect(active).toBe("Close window");
    });

    test("the window shadow is not cut by paint containment", async ({ page }) => {
      // Point 2 of bus 16761: `contain: layout paint` on the window chrome box
      // cuts everything its children draw outside the box, so the window
      // shadow was gone. The chrome box must not carry paint containment, and
      // the content box must carry a real shadow.
      const frame = page.locator("[data-testid=window-frame]").first();
      const info = await chromeBoxInfo(frame);
      expect(info).not.toBeNull();
      expect(info!.contain).not.toContain("paint");
      const shadow = await frame
        .locator("[data-testid=frame-content]")
        .evaluate((el) => getComputedStyle(el).boxShadow);
      expect(shadow).not.toBe("none");
    });

    test("hovering the content does not bring the hidden islands back", async ({ page }) => {
      // Point 5 of bus 16761: only the 48px row may bring the hidden islands
      // back, not the whole window. hide-inactive on, the bottom window
      // unfocused -> text only. Hover a point of its CONTENT that is not
      // covered by the top window (the cascade leaves a strip on the left),
      // then hover the title island in the row: only the row brings them back.
      await openHarness(page, "islands", "on");
      const frames = page.locator("[data-testid=window-frame]");
      await frames.nth(1).locator("[data-testid=frame-content]").click();
      await page.waitForTimeout(300);
      const bottom = frames.first();
      await expect(bottom).toHaveAttribute("data-islands-text-only", "true");
      const content = bottom.locator("[data-testid=frame-content]");
      const cb = await content.boundingBox();
      expect(cb).not.toBeNull();
      // Near the left edge of the content: inside the bottom window, clear of
      // the top window which cascades down-right.
      await page.mouse.move(cb!.x + 8, cb!.y + cb!.height * 0.6);
      await page.waitForTimeout(350);
      await expect(bottom).toHaveAttribute("data-islands-text-only", "true");
      // Now point at the title island (in the 48px row): the islands return.
      const titleIsland = bottom.locator("[data-testid=frame-island-title]");
      const tb = await titleIsland.boundingBox();
      expect(tb).not.toBeNull();
      await page.mouse.move(tb!.x + tb!.width / 2, tb!.y + 6);
      await page.waitForTimeout(350);
      await expect(bottom).toHaveAttribute("data-islands-text-only", "false");
    });

    test("Tab from outside into a hidden window lands on Close and stays", async ({ page }) => {
      // Point 6 of bus 16761: the pills carry no tabIndex; the buttons are
      // focusable themselves. Tabbing in from outside a hidden window must land
      // on its Close button (the first focusable element in the DOM) and the
      // focus must stay there when the islands come back.
      await openHarness(page, "islands", "on");
      const frames = page.locator("[data-testid=window-frame]");
      await expect(frames.first()).toHaveAttribute("data-islands-text-only", "true");
      // Focus starts outside the windows (body). One Tab reaches the first
      // focusable element: the hidden window's Close button.
      await page.keyboard.press("Tab");
      await page.waitForTimeout(250);
      const active = await page.evaluate(() => {
        const el = document.activeElement;
        return el ? el.getAttribute("aria-label") : null;
      });
      expect(active).toBe("Close window");
      // The islands came back (focus-within) and the element was not removed.
      await expect(frames.first()).toHaveAttribute("data-islands-text-only", "false");
      await page.waitForTimeout(300);
      const still = await page.evaluate(() => document.activeElement?.getAttribute("aria-label"));
      expect(still).toBe("Close window");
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
      // The content box has no rounded corner while maximised (computed, not
      // a class-name substring: "rounded-none" contains "rounded-").
      const radius = await frame
        .locator("[data-testid=frame-content]")
        .evaluate((el) => getComputedStyle(el).borderTopLeftRadius);
      expect(radius).toBe("0px");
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

    test("the window chrome box is transparent and unclipped behind the pane", async ({ page }) => {
      // Point 1 of bus 16761: the motion.div painted an opaque sheet behind the
      // glass pane (square corners sticking out behind the 24 px rounds). It
      // must be transparent in both styles, with no overflow-hidden clipping
      // the pane or its shadow.
      const frame = page.locator("[data-testid=window-frame]").first();
      const info = await chromeBoxInfo(frame);
      expect(info).not.toBeNull();
      expect(info!.bg).toBe("rgba(0, 0, 0, 0)");
      expect(info!.overflow).toBe("visible");
    });

    test("no literal 'tools' text is shown", async ({ page }) => {
      await expect(page.getByText("tools", { exact: true })).toHaveCount(0);
    });
  });
});