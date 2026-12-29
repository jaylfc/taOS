import { render, screen, fireEvent, waitFor, cleanup } from "@testing-library/react";
import { describe, it, expect, vi, afterEach } from "vitest";
import { EditView } from "./EditView";
import type { GeneratedImage } from "./types";

/* ------------------------------------------------------------------ */
/*  Trust bug regression: the "Quality" edit tier can silently          */
/*  downgrade to the fast, prompt-ignoring iopaint eraser. The backend  */
/*  response carries `degraded`/`backend`; these tests confirm the UI   */
/*  surfaces that instead of dropping it, and hides "Quality" when its   */
/*  own backend isn't healthy.                                          */
/* ------------------------------------------------------------------ */

// jsdom has no real canvas backend installed; EditView's outpaint path
// exports a throwaway canvas via toDataURL, which would otherwise throw.
if (typeof HTMLCanvasElement !== "undefined") {
  HTMLCanvasElement.prototype.toDataURL = () => "data:image/png;base64,AAAA";
}

const mockImage: GeneratedImage = {
  id: "src.png",
  url: "/images/src.png",
  prompt: "a cat on a rug",
  model: "flux",
  size: 512,
  steps: 4,
  seed: 1,
  guidance: 7.5,
  createdAt: new Date().toISOString(),
};

function makeFetchMock(opts: {
  qualityHealthy: boolean;
  outpaintAvailable?: boolean;
  imageEditing?: boolean;
  backgroundRemoval?: boolean;
  upscale?: boolean;
  editResponse: Record<string, unknown>;
}) {
  return vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = (init?.method ?? "GET").toUpperCase();

    if (url === "/api/images/edit/capabilities" && method === "GET") {
      return Promise.resolve({
        ok: true,
        json: () =>
          Promise.resolve({
            image_editing: opts.imageEditing ?? true,
            outpaint: opts.outpaintAvailable ?? true,
            background_removal: opts.backgroundRemoval ?? true,
            upscale: opts.upscale ?? true,
            image_editing_tiers: {
              quality: opts.qualityHealthy,
              fast: true,
            },
          }),
      } as Response);
    }
    if (url === "/api/images/edit" && method === "POST") {
      return Promise.resolve({
        ok: true,
        json: () => Promise.resolve(opts.editResponse),
      } as Response);
    }
    return Promise.resolve({ ok: true, json: () => Promise.resolve({}) } as Response);
  });
}

async function applyOutpaint() {
  // The "Extend" tool posts a throwaway mask itself, so it exercises
  // callEdit without needing to paint on the mask canvas.
  fireEvent.click(screen.getByRole("tab", { name: "Extend" }));
  const applyButton = await screen.findByRole("button", { name: "Apply changes" });
  fireEvent.click(applyButton);
}

afterEach(() => {
  vi.unstubAllGlobals();
  cleanup();
});

describe("EditView — quality tier downgrade honesty", () => {
  it("shows a downgrade notice when the result is degraded", async () => {
    vi.stubGlobal(
      "fetch",
      makeFetchMock({
        qualityHealthy: true,
        editResponse: {
          url: "/images/result.png",
          image_ref: "result.png",
          degraded: true,
          backend: "iopaint",
        },
      }),
    );

    render(<EditView image={mockImage} onApplyAdjust={vi.fn()} onEdited={vi.fn()} />);
    await applyOutpaint();

    expect(
      await screen.findByText(/Served by the fast eraser/i),
    ).toBeInTheDocument();
  });

  it("shows no notice when the result is not degraded", async () => {
    vi.stubGlobal(
      "fetch",
      makeFetchMock({
        qualityHealthy: true,
        editResponse: {
          url: "/images/result.png",
          image_ref: "result.png",
          degraded: false,
          backend: "iopaint",
        },
      }),
    );

    const onEdited = vi.fn();
    render(<EditView image={mockImage} onApplyAdjust={vi.fn()} onEdited={onEdited} />);
    await applyOutpaint();

    await waitFor(() => expect(onEdited).toHaveBeenCalled());
    expect(screen.queryByText(/Served by the fast eraser/i)).not.toBeInTheDocument();
  });

  it("disables the Quality tier option when only the fast backend is healthy", async () => {
    vi.stubGlobal(
      "fetch",
      makeFetchMock({
        qualityHealthy: false,
        editResponse: { url: "/images/result.png", image_ref: "result.png" },
      }),
    );

    render(<EditView image={mockImage} onApplyAdjust={vi.fn()} onEdited={vi.fn()} />);
    fireEvent.click(screen.getByRole("tab", { name: "Extend" }));

    // aria-disabled (not the native disabled attribute) so the option stays
    // hoverable/focusable and its "Quality model not installed" title tooltip
    // actually surfaces to the user.
    const qualityOption = await screen.findByRole("radio", { name: "Quality" });
    await waitFor(() =>
      expect(qualityOption).toHaveAttribute("aria-disabled", "true"),
    );
    expect(qualityOption).toHaveAttribute("title", "Quality model not installed");

    // Clicking the disabled option must not switch the tier.
    fireEvent.click(qualityOption);
    expect(qualityOption).toHaveAttribute("aria-checked", "false");

    const fastOption = screen.getByRole("radio", { name: "Fast" });
    expect(fastOption).not.toHaveAttribute("aria-disabled");
  });

  it("leaves the Quality tier enabled when its backend is healthy", async () => {
    vi.stubGlobal(
      "fetch",
      makeFetchMock({
        qualityHealthy: true,
        editResponse: { url: "/images/result.png", image_ref: "result.png" },
      }),
    );

    render(<EditView image={mockImage} onApplyAdjust={vi.fn()} onEdited={vi.fn()} />);
    fireEvent.click(screen.getByRole("tab", { name: "Extend" }));

    const qualityOption = await screen.findByRole("radio", { name: "Quality" });
    await waitFor(() =>
      expect(qualityOption).not.toHaveAttribute("aria-disabled"),
    );
  });
});


describe("EditView — outpaint availability", () => {
  it("disables Apply for Extend when no outpaint-capable backend is healthy", async () => {
    vi.stubGlobal(
      "fetch",
      makeFetchMock({
        qualityHealthy: true,
        outpaintAvailable: false,
        editResponse: { url: "/images/result.png", image_ref: "result.png" },
      }),
    );

    render(<EditView image={mockImage} onApplyAdjust={vi.fn()} onEdited={vi.fn()} />);
    fireEvent.click(screen.getByRole("tab", { name: "Extend" }));
    // Wait until the capability answer has been handled before asserting
    // anything about availability: the hint and the disabled Apply button
    // below also render in the initial caps === null state, so asserting
    // them at once would pass even if the response were ignored. Only the
    // loaded response (qualityHealthy: true) enables the Quality tier —
    // before it arrives, the option is aria-disabled.
    const qualityOption = await screen.findByRole("radio", { name: "Quality" });
    await waitFor(() =>
      expect(qualityOption).not.toHaveAttribute("aria-disabled"),
    );
    // the install-a-backend hint shows, and the Apply button is renamed
    // to say why and is disabled — it must not be clickable in this state
    expect(
      await screen.findByText(/Install IOPaint or FLUX Fill from the Store/),
    ).toBeInTheDocument();
    expect(
      await screen.findByRole("button", { name: "Apply (install a backend first)" }),
    ).toBeDisabled();
  });

  it("enables Apply for Extend once the answer says outpaint is available", async () => {
    vi.stubGlobal(
      "fetch",
      makeFetchMock({
        qualityHealthy: true,
        outpaintAvailable: true,
        editResponse: { url: "/images/result.png", image_ref: "result.png" },
      }),
    );

    render(<EditView image={mockImage} onApplyAdjust={vi.fn()} onEdited={vi.fn()} />);
    fireEvent.click(screen.getByRole("tab", { name: "Extend" }));
    // the same load signal as above: these assertions only mean something
    // once the capability answer has been handled
    const qualityOption = await screen.findByRole("radio", { name: "Quality" });
    await waitFor(() =>
      expect(qualityOption).not.toHaveAttribute("aria-disabled"),
    );
    expect(
      await screen.findByRole("button", { name: "Apply changes" }),
    ).not.toBeDisabled();
    expect(
      screen.queryByText(/Install IOPaint or FLUX Fill from the Store/),
    ).not.toBeInTheDocument();
  });
});


describe("EditView — per-tool backend hint", () => {
  /* The install hint must name the backend that can actually serve the
   * tool — the same answers the routes give: Image Edit for erase/inpaint,
   * IOPaint or FLUX Fill for Extend, IOPaint for Remove BG and Upscale. */
  it("names Image Edit for Erase", async () => {
    vi.stubGlobal(
      "fetch",
      makeFetchMock({
        qualityHealthy: true,
        imageEditing: false,
        editResponse: { url: "/images/result.png", image_ref: "result.png" },
      }),
    );
    render(<EditView image={mockImage} onApplyAdjust={vi.fn()} onEdited={vi.fn()} />);
    fireEvent.click(screen.getByRole("tab", { name: "Erase" }));
    expect(
      await screen.findByText(/Install Image Edit from the Store/),
    ).toBeInTheDocument();
  });

  it("names IOPaint for Remove BG", async () => {
    vi.stubGlobal(
      "fetch",
      makeFetchMock({
        qualityHealthy: true,
        backgroundRemoval: false,
        editResponse: { url: "/images/result.png", image_ref: "result.png" },
      }),
    );
    render(<EditView image={mockImage} onApplyAdjust={vi.fn()} onEdited={vi.fn()} />);
    fireEvent.click(screen.getByRole("tab", { name: "Remove BG" }));
    expect(
      await screen.findByText(/Install IOPaint from the Store/),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Install Image Edit/)).not.toBeInTheDocument();
  });

  it("names IOPaint for Upscale", async () => {
    vi.stubGlobal(
      "fetch",
      makeFetchMock({
        qualityHealthy: true,
        upscale: false,
        editResponse: { url: "/images/result.png", image_ref: "result.png" },
      }),
    );
    render(<EditView image={mockImage} onApplyAdjust={vi.fn()} onEdited={vi.fn()} />);
    fireEvent.click(screen.getByRole("tab", { name: "Upscale" }));
    expect(
      await screen.findByText(/Install IOPaint from the Store/),
    ).toBeInTheDocument();
  });
});
