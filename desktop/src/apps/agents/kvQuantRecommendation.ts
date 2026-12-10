/**
 * KV-cache quantization recommendation (taOS #144, Phase-3 slice).
 *
 * A model manifest may carry `recommended_kv_quant` (a TurboQuant preset such
 * as fp16 / q8 / q4 / q3 / q2). When the deploy wizard picks such a model, the
 * wizard preselects the recommended KV quantization for the K and V caches  - 
 * the user can still override it. This is a RECOMMENDATION only: runtime
 * quantization is the backend's job, and the existing kv_cache_quant_* semantics
 * are unchanged.
 *
 * The recommendation is only applied when the cluster actually advertises the
 * value for that axis (the wizard fetches the supported options from
 * /api/cluster/kv-quant-options); an unsupported value is a no-op so the wizard
 * never sets a KV mode the workers cannot run.
 */

/** The subset of a model the recommendation reads. */
export interface KvQuantRecommendationModel {
  id: string;
  recommended_kv_quant?: string;
}

/** The cluster-advertised KV quantization options (K/V lists + boundary flag). */
export interface KvQuantRecommendationOptions {
  k: string[];
  v: string[];
  boundary?: boolean;
}

/**
 * Apply a model's `recommended_kv_quant` to the wizard's K/V cache state.
 *
 * Sets K and V to the recommended preset, but only for the axes the cluster
 * advertises. A missing/empty recommendation, or a value the cluster does not
 * support on an axis, leaves that axis untouched. Setters are optional so the
 * helper is a safe no-op when the controls are not mounted.
 */
export function applyKvQuantRecommendation(
  model: KvQuantRecommendationModel | null | undefined,
  options: KvQuantRecommendationOptions | null | undefined,
  setK?: (value: string) => void,
  setV?: (value: string) => void,
): void {
  const rec = model?.recommended_kv_quant;
  if (!rec) return; // no recommendation (undefined or "")
  if (!options) return; // options not loaded yet; nothing to validate against
  if (Array.isArray(options.k) && options.k.includes(rec) && setK) {
    setK(rec);
  }
  if (Array.isArray(options.v) && options.v.includes(rec) && setV) {
    setV(rec);
  }
}
