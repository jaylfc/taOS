### Added
- recommended_kv_quant model-manifest field (#144, Phase-3, tsk-fzhtxt): a model
  manifest can now recommend a TurboQuant KV-cache quantization preset to the
  deploy wizard. The field uses the same value vocabulary as kv_cache_quant_k/v
  (fp16, q8, q4, q3, q2; "" = none) and is a RECOMMENDATION only  - runtime
  quantization is the backend's job and the existing kv_cache_quant_* semantics
  are unchanged. `AppManifest` (tinyagentos/registry.py) gains the field as a
  Literal so the published schema (scripts/manifest.schema.json) carries the
  vocabulary and a bad value is rejected at the manifest boundary; `/api/models`
  surfaces it via `_model_to_dict` (tinyagentos/routes/models.py). The deploy
  wizard preselects the recommendation for K/V when the cluster advertises the
  value (new `applyKvQuantRecommendation` helper in
  desktop/src/apps/agents/kvQuantRecommendation.ts, wired into the model picker;
  `AgentModel` carries `recommended_kv_quant`), and the user can override it.
  Tests: tests/test_recommended_kv_quant.py and
  desktop/src/apps/agents/kvQuantRecommendation.test.ts.
