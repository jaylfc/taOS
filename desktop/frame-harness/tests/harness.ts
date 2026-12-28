// Opens the test page with a chosen look, for all window frame browser tests.
import type { Page } from "@playwright/test";

const HARNESS = process.env.FRAME_HARNESS_URL ?? "http://localhost:5199/frame-harness/index.html";

export async function openHarness(page: Page, style: "islands" | "glass", hide = "off", look = "glass") {
  await page.addInitScript(
    ([s, h, l]) => {
      localStorage.setItem("taos-frame-style", s);
      localStorage.setItem("taos-look", l);
      localStorage.setItem("taos-hide-inactive-islands", h);
    },
    [style, hide, look],
  );
  await page.goto(HARNESS, { waitUntil: "networkidle" });
  await page.waitForSelector(look === "classic" ? ".window-titlebar" : "[data-testid=window-frame]");
  await page.waitForTimeout(400);
}
