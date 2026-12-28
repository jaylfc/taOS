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
import { openHarness } from "./harness";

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
      await openHarness(page, "islands", "on");
      const first = page.locator("[data-testid=window-frame]").first();
      await expect(first).toHaveAttribute("data-hide-inactive", "true");
      const rowHeight = () =>
        first.evaluate(
          (el) =>
            el.querySelector("[data-testid=frame-content]")!.getBoundingClientRect().top -
            el.getBoundingClientRect().top,
        );
      await expect(first).toHaveAttribute("data-islands-text-only", "true");
      expect(await rowHeight()).toBeCloseTo(48, 0);
      // The click goes to the content: one on the title row could hit a button.
      await first.locator("[data-testid=frame-content]").click({ position: { x: 8, y: 200 } });
      await expect(first).toHaveAttribute("data-focused", "true");
      await expect(first).toHaveAttribute("data-islands-text-only", "false");
      expect(await rowHeight()).toBeCloseTo(48, 0);
    });

    test("a click in the gap of the islands row reaches the window below", async ({ page }) => {
      const frames = page.locator("[data-testid=window-frame]");
      const upper = frames.nth(1);
      await expect(upper).toHaveAttribute("data-focused", "true");
      const lowerContent = (await frames.first().locator("[data-testid=frame-content]").boundingBox())!;
      const box = (await upper.boundingBox())!;
      // Right of the pills, in the lower part of the row, over the lower window.
      const x = box.x + box.width - 60;
      const y = box.y + 44;
      expect(y).toBeGreaterThan(lowerContent.y);
      expect(x).toBeLessThan(lowerContent.x + lowerContent.width);
      await page.mouse.click(x, y);
      await expect(frames.first()).toHaveAttribute("data-focused", "true");
      await expect(upper).toHaveAttribute("data-focused", "false");
    });

    test("a window can still be resized by its edge", async ({ page }) => {
      const frame = page.locator("[data-testid=window-frame]").last();
      const before = (await frame.boundingBox())!;
      const y = before.y + before.height / 2;
      await page.mouse.move(before.x + before.width + 1, y);
      await page.mouse.down();
      await page.mouse.move(before.x + before.width + 81, y, { steps: 8 });
      await page.mouse.up();
      const after = (await frame.boundingBox())!;
      expect(after.width - before.width).toBeGreaterThan(60);
    });

    test("a minimised window takes no clicks and no focus", async ({ page }) => {
      const frame = page.locator("[data-testid=window-frame]").last();
      const spot = (await frame.boundingBox())!;
      await frame.getByRole("button", { name: "Minimize window" }).click();
      await page.waitForTimeout(500);
      const hits = await frame.evaluate((el, was) => {
        const own = el.closest(".react-draggable")!;
        const points = Array.from(el.querySelectorAll("button, [data-testid=frame-content]")).map((n) => {
          const r = n.getBoundingClientRect();
          return [r.left + r.width / 2, r.top + r.height / 2];
        });
        points.push([was.x + was.width / 2, was.y + was.height / 2], [was.x + was.width, was.y + 100]);
        const close = el.querySelector("button") as HTMLElement;
        close.focus();
        return {
          count: points.length,
          hit: points.filter(([x, y]) => own.contains(document.elementFromPoint(x, y))),
          focused: document.activeElement === close,
        };
      }, spot);
      expect(hits.count).toBeGreaterThan(4);
      expect(hits.hit).toEqual([]);
      expect(hits.focused).toBe(false);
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

    test("hovering an empty part of the row brings the hidden islands back", async ({ page }) => {
      await openHarness(page, "islands", "on");
      const frames = page.locator("[data-testid=window-frame]");
      const bottom = frames.first();
      await expect(bottom).toHaveAttribute("data-islands-text-only", "true");
      const box = (await bottom.boundingBox())!;
      await page.mouse.move(box.x + box.width - 60, box.y + 8);
      await expect(bottom).toHaveAttribute("data-islands-text-only", "false");
      // Along the row, across the gaps, they stay.
      await page.mouse.move(box.x + 60, box.y + 8, { steps: 10 });
      await expect(bottom).toHaveAttribute("data-islands-text-only", "false");
      await page.mouse.move(box.x + 8, box.y + 200);
      await expect(bottom).toHaveAttribute("data-islands-text-only", "true");
      // A window on top of the row keeps its own pointer.
      const pill = (await frames.nth(1).locator("[data-testid=frame-island-buttons]").boundingBox())!;
      expect(pill.y).toBeLessThan(box.y + 46);
      await page.mouse.move(pill.x + 30, box.y + 46);
      await page.waitForTimeout(250);
      await expect(bottom).toHaveAttribute("data-islands-text-only", "true");
    });

    test("a pointer that already rests on the row keeps the islands when the window loses focus", async ({ page }) => {
      await openHarness(page, "islands", "on");
      const frames = page.locator("[data-testid=window-frame]");
      const top = frames.nth(1);
      await expect(top).toHaveAttribute("data-focused", "true");
      const box = (await top.boundingBox())!;
      await page.mouse.move(box.x + box.width - 10, box.y + 8);
      // The other window takes the focus without the pointer moving.
      await frames.first().locator("[data-testid=frame-content]").dispatchEvent("mousedown");
      await expect(top).toHaveAttribute("data-focused", "false");
      await page.waitForTimeout(250);
      await expect(top).toHaveAttribute("data-islands-text-only", "false");
      await page.mouse.move(box.x + box.width - 10, box.y + 200);
      await expect(top).toHaveAttribute("data-islands-text-only", "true");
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

    test("hide-inactive leaves the title text flush at the window's left edge", async ({ page }) => {
      // Round 4 point 2 (bus 16801): with hide on and the window unfocused the
      // buttons island is absolute, but .taos-glass { position: relative } in
      // tokens.css beat the absolute class, so the island stayed in the flow and
      // the name "Files" stood ~120 px in from the edge. The title text's left
      // edge must be within 16 px of the window's left edge.
      await openHarness(page, "islands", "on");
      const frames = page.locator("[data-testid=window-frame]");
      await frames.nth(1).locator("[data-testid=frame-content]").click();
      await page.waitForTimeout(300);
      const bottom = frames.first();
      await expect(bottom).toHaveAttribute("data-islands-text-only", "true");
      const gap = await bottom.evaluate((el) => {
        const frame = el.getBoundingClientRect();
        const title = el.querySelector("[data-testid=frame-island-title]");
        const text = title ? title.querySelector("span.text-xs") : null;
        return text ? text.getBoundingClientRect().left - frame.left : NaN;
      });
      expect(Number.isFinite(gap)).toBe(true);
      expect(gap).toBeLessThanOrEqual(16);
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

    test("long content scrolls to its end with the wheel", async ({ page }) => {
      const tall = page.locator("[data-testid=tall-content]").first();
      const scroller = page.locator("[data-testid=frame-content]").filter({ has: tall }).first();
      const box = (await scroller.boundingBox())!;
      await page.mouse.move(box.x + box.width - 40, box.y + box.height - 20);
      await page.mouse.wheel(0, 5000);
      await page.waitForTimeout(300);
      const left = await scroller.evaluate((el) => el.scrollHeight - el.clientHeight - el.scrollTop);
      expect(left).toBeLessThanOrEqual(4);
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

    test("the ring symbols are hidden at rest and revealed on hover", async ({ page }) => {
      // Round 4 (bus 16801) regression guard: the symbol moved inside the inner
      // ring span, so it is a grandchild of the button. The hide/reveal must use
      // a descendant selector ([&_svg]) or the symbol stays visible at rest,
      // which contradicts the approved picture C (empty rings at rest) and round
      // 3 point 7 (symbols shown only on pointer-over or keyboard focus).
      const frame = page.locator("[data-testid=window-frame]").last();
      const symbol = frame.locator("[data-testid=frame-ring] svg").first();
      await expect(symbol).toBeVisible();
      const restingOpacity = await symbol.evaluate((el) => getComputedStyle(el).opacity);
      expect(restingOpacity, "ring symbol is visible at rest").toBe("0");
      // Hover the button group: the symbol fades in. (The last frame is the top
      // window; the first sits behind it and its group would not take a hover.)
      await frame.locator("[data-testid=frame-buttons]").first().hover();
      await page.waitForTimeout(250);
      const hoverOpacity = await symbol.evaluate((el) => getComputedStyle(el).opacity);
      expect(hoverOpacity, "ring symbol does not reveal on hover").toBe("1");
    });

    test("the ring buttons are a 15px ring in a 24px button, 24px apart", async ({ page }) => {
      // Round 4 point 1 (bus 16801): measured in glass-dark.png the ring was
      // 24px wide with centres 33px apart, because ringStyle sat on the 24px
      // button and gap-[9px] came on top. The ring must be on an inner 15x15
      // span (the button 24x24 with no gap), so the inner ring's bounding box
      // is 15x15 and two neighbours' centres are 24px apart.
      const frame = page.locator("[data-testid=window-frame]").first();
      const ring = frame.locator("[data-testid=frame-ring]").first();
      await expect(ring).toBeVisible();
      const ringBox = await ring.boundingBox();
      expect(ringBox).not.toBeNull();
      expect(Math.round(ringBox!.width)).toBe(15);
      expect(Math.round(ringBox!.height)).toBe(15);
      // Two neighbouring ring buttons: their centres are 24px apart.
      const centres = await frame.evaluate((el) => {
        const btns = Array.from(el.querySelectorAll("[data-testid=frame-buttons] button"));
        return btns.slice(0, 2).map((b) => {
          const r = b.getBoundingClientRect();
          return r.left + r.width / 2;
        });
      });
      expect(centres.length).toBe(2);
      expect(Math.round(Math.abs(centres[1] - centres[0]))).toBe(24);
    });

    test("a focused ring button shows a visible focus ring", async ({ page }) => {
      // Round 4 point 3 (bus 16801): the glass frame's ring buttons carry
      // focus:outline-none with no ring of its own, so keyboard focus is
      // invisible. The islands variant has focus-visible:ring-2; the glass
      // buttons need the same. Test (the lead's): computed style differs
      // between the focused button and its neighbour. Min and max are
      // identical at rest (ringStyle on the inner span, no box-shadow on the
      // button), so the comparison cannot pass vacuously.
      const frame = page.locator("[data-testid=window-frame]").first();
      const min = frame.getByRole("button", { name: "Minimize window" });
      const max = frame.getByRole("button", { name: "Maximize window" });
      const resting = await min.evaluate((el) => getComputedStyle(el).boxShadow);
      // Real keyboard focus so :focus-visible applies: Tab lands on close then
      // minimize (verified by the isActive assertion below).
      await frame.focus();
      await page.keyboard.press("Tab");
      await page.keyboard.press("Tab");
      await page.waitForTimeout(200);
      const focusedMin = await min.evaluate((el) => ({
        shadow: getComputedStyle(el).boxShadow,
        isActive: el === document.activeElement,
      }));
      expect(focusedMin.isActive, "Tab did not land on the minimize button").toBe(true);
      expect(focusedMin.shadow, "keyboard focus shows no visible ring").not.toBe(resting);
      // And it differs from the neighbour, per the lead's test wording.
      const maxShadow = await max.evaluate((el) => getComputedStyle(el).boxShadow);
      expect(focusedMin.shadow).not.toBe(maxShadow);
    });
  });
});
