import { describe, it, expect, vi } from "vitest";
import {
  applyKvQuantRecommendation,
  type KvQuantRecommendationModel,
} from "./kvQuantRecommendation";

/* ------------------------------------------------------------------ */
/*  applyKvQuantRecommendation  - pure unit tests                      */
/*  (taOS #144: the deploy wizard preselects the manifest's           */
/*  recommended_kv_quant, the user can override)                      */
/* ------------------------------------------------------------------ */

const OPTIONS = { k: ["fp16", "q8", "q4"], v: ["fp16", "q8", "q4"], boundary: true };

function makeSetters() {
  return {
    setK: vi.fn(),
    setV: vi.fn(),
  };
}

describe("applyKvQuantRecommendation", () => {
  it("preselects K and V from a matching recommendation", () => {
    const model: KvQuantRecommendationModel = {
      id: "qwen3-8b",
      recommended_kv_quant: "q8",
    };
    const s = makeSetters();
    applyKvQuantRecommendation(model, OPTIONS, s.setK, s.setV);
    expect(s.setK).toHaveBeenCalledWith("q8");
    expect(s.setV).toHaveBeenCalledWith("q8");
  });

  it("does nothing when there is no recommendation", () => {
    const model: KvQuantRecommendationModel = { id: "qwen3-8b" };
    const s = makeSetters();
    applyKvQuantRecommendation(model, OPTIONS, s.setK, s.setV);
    expect(s.setK).not.toHaveBeenCalled();
    expect(s.setV).not.toHaveBeenCalled();
  });

  it("does nothing when the recommendation is empty string", () => {
    const model: KvQuantRecommendationModel = {
      id: "qwen3-8b",
      recommended_kv_quant: "",
    };
    const s = makeSetters();
    applyKvQuantRecommendation(model, OPTIONS, s.setK, s.setV);
    expect(s.setK).not.toHaveBeenCalled();
    expect(s.setV).not.toHaveBeenCalled();
  });

  it("does NOT preselect a value the cluster does not advertise", () => {
    // The cluster only offers fp16/q8/q4 for K and V; "q2" is unsupported.
    const model: KvQuantRecommendationModel = {
      id: "qwen3-8b",
      recommended_kv_quant: "q2",
    };
    const s = makeSetters();
    applyKvQuantRecommendation(model, OPTIONS, s.setK, s.setV);
    expect(s.setK).not.toHaveBeenCalled();
    expect(s.setV).not.toHaveBeenCalled();
  });

  it("preselects only the axis the cluster supports", () => {
    // K supports q4, V only supports fp16. A q4 recommendation sets K only.
    const opts = { k: ["fp16", "q4"], v: ["fp16"], boundary: false };
    const model: KvQuantRecommendationModel = {
      id: "qwen3-8b",
      recommended_kv_quant: "q4",
    };
    const s = makeSetters();
    applyKvQuantRecommendation(model, opts, s.setK, s.setV);
    expect(s.setK).toHaveBeenCalledWith("q4");
    expect(s.setV).not.toHaveBeenCalled();
  });

  it("is a no-op when setters are absent (defensive)", () => {
    const model: KvQuantRecommendationModel = {
      id: "qwen3-8b",
      recommended_kv_quant: "q8",
    };
    expect(() =>
      applyKvQuantRecommendation(model, OPTIONS, undefined, undefined),
    ).not.toThrow();
  });
});
