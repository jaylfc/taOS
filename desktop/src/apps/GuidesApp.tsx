import { useState, useEffect, useCallback, useRef } from "react";
import { BookOpen, Cpu, ChevronLeft, RefreshCw, Sparkles } from "lucide-react";
import { PillButton, RoundButton, SideList, GroupCard, useCompact } from "@/components/look";
import { Label } from "@/components/ui";
import { GuidelineBanner, RecRow, StyledSelect, TierEntry, type Tier, type UseCase, type Recommendation, type RecommendationsResponse } from "./guides/parts";

/* ------------------------------------------------------------------ */
/*  Main component                                                     */
/* ------------------------------------------------------------------ */

export function GuidesApp({ windowId: _windowId }: { windowId: string }) {
  const [tiers, setTiers] = useState<Record<string, Tier>>({});
  const [useCases, setUseCases] = useState<Record<string, UseCase>>({});
  const [selectedTier, setSelectedTier] = useState("");
  const [selectedCase, setSelectedCase] = useState("");
  const [recommendations, setRecommendations] = useState<Recommendation[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [metaError, setMetaError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [showDetail, setShowDetail] = useState(false);

  const root = useRef<HTMLDivElement>(null);
  const compact = useCompact(root);

  const loadMeta = useCallback(async () => {
    setMetaError(null);
    try {
      const [tiersRes, casesRes] = await Promise.all([
        fetch("/api/guides/tiers"),
        fetch("/api/guides/use-cases"),
      ]);
      if (tiersRes.ok) {
        const data = await tiersRes.json();
        setTiers(data.tiers || {});
      } else {
        setMetaError("The guides could not be read.");
      }
      if (casesRes.ok) {
        const data = await casesRes.json();
        setUseCases(data.use_cases || {});
      } else {
        setMetaError("The guides could not be read.");
      }
    } catch (e) {
      setMetaError(
        e instanceof TypeError
          ? "You appear to be offline. Check your connection and try again."
          : "The guides could not be read.",
      );
    }
  }, []);

  // Load tiers and use cases on mount
  useEffect(() => {
    void loadMeta();
  }, [loadMeta]);

  // Fetch recommendations when both selectors have values
  const fetchRecs = useCallback(async () => {
    if (!selectedTier || !selectedCase) return;
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(
        `/api/guides/recommendations?hardware=${encodeURIComponent(selectedTier)}&use_case=${encodeURIComponent(selectedCase)}`,
      );
      if (!res.ok) {
        const body = await res.json();
        setError(body.detail || "Failed to load recommendations");
        setRecommendations(null);
        return;
      }
      const data: RecommendationsResponse = await res.json();
      setRecommendations(data.recommendations);
     } catch (e) {
       setError(
         e instanceof TypeError
           ? "You appear to be offline. Check your connection and try again."
           : "Could not reach the server",
       );
       setRecommendations(null);
     } finally {
      setLoading(false);
    }
  }, [selectedTier, selectedCase]);

  useEffect(() => {
    fetchRecs();
  }, [fetchRecs]);

  // Build option lists
  const tierOptions = Object.entries(tiers).map(([key, t]) => ({
    key,
    label: t.label,
    description: t.description,
  }));
  const caseOptions = Object.entries(useCases).map(([key, c]) => ({
    key,
    label: c.label,
    description: c.description,
  }));

  const q = query.trim().toLowerCase();
  const shownTiers = q
    ? tierOptions.filter((t) => `${t.label} ${t.description}`.toLowerCase().includes(q))
    : tierOptions;

  const side = (
    <SideList
      title="Guides"
      actionIcon={RefreshCw}
      actionLabel="Refresh guides"
      onAction={() => void loadMeta()}
      query={query}
      onQueryChange={setQuery}
      searchLabel="Search guides"
      searchPlaceholder="Search"
    >
      <nav aria-label="Hardware tiers" className="flex flex-col gap-0.5">
        {metaError && (
          <div role="alert" className="flex flex-col gap-2 px-2.5 py-3">
            <p className="m-0 text-sm text-shell-danger">{metaError}</p>
            <PillButton onClick={() => void loadMeta()}>Try again</PillButton>
          </div>
        )}
        {!metaError && tierOptions.length === 0 && (
          <p className="m-0 px-2.5 py-3 text-sm text-shell-text/70">Loading guides...</p>
        )}
        {shownTiers.map((t) => (
          <TierEntry
            key={t.key}
            tierKey={t.key}
            tier={t}
            selected={selectedTier === t.key}
            onSelect={(key) => {
              setSelectedTier(key);
              setShowDetail(true);
            }}
          />
        ))}
        {!metaError && q && shownTiers.length === 0 && (
          <p className="m-0 px-2.5 py-3 text-sm text-shell-text/70">No guide matches.</p>
        )}
      </nav>
    </SideList>
  );

  const main = (
    <main className="min-h-0 min-w-0 flex-1 overflow-y-auto">
      <div className="mx-auto flex max-w-[1200px] flex-col gap-4 px-6 py-6 max-md:px-4">
        {/* Header */}
        <div className="flex items-center gap-2">
          <h1 className="text-xl font-semibold text-shell-text">Model Guides</h1>
        </div>

        {/* Guideline banner */}
        <GuidelineBanner />

        {/* Selectors */}
        <div className="flex flex-col gap-4 md:flex-row md:flex-wrap md:items-end">
          <div className="flex flex-col gap-1.5">
            <Label className="flex items-center gap-1 text-xs font-medium text-shell-text/70">
              <Cpu size={12} /> Hardware
            </Label>
            <StyledSelect
              value={selectedTier}
              onChange={(v) => {
                setSelectedTier(v);
                setShowDetail(true);
              }}
              options={tierOptions}
              placeholder="Select hardware…"
            />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label className="flex items-center gap-1 text-xs font-medium text-shell-text/70">
              <Sparkles size={12} /> Use Case
            </Label>
            <StyledSelect
              value={selectedCase}
              onChange={setSelectedCase}
              options={caseOptions}
              placeholder="Select use case…"
            />
          </div>

          <PillButton
            variant="primary"
            onClick={() => void fetchRecs()}
            disabled={!selectedTier || !selectedCase || loading}
          >
            {loading ? "Loading…" : "Get Recommendations"}
          </PillButton>
        </div>

        {/* Error */}
        {error && (
          <div role="alert" className="flex flex-wrap items-center gap-3 rounded-[20px] bg-shell-surface px-4 py-3 text-sm text-shell-danger">
            {error}
            <PillButton onClick={() => void fetchRecs()}>Try again</PillButton>
          </div>
        )}

        {/* Results */}
        {recommendations && recommendations.length > 0 && (
          <div className="mt-2 flex flex-col gap-3">
            <h2 className="text-sm font-medium text-shell-text/70">
              Recommended for {tiers[selectedTier]?.label ?? selectedTier} —{" "}
              {useCases[selectedCase]?.label ?? selectedCase}
            </h2>
            <GroupCard label="Recommendations">
              {recommendations.map((rec, i) => (
                <RecRow key={i} rec={rec} />
              ))}
            </GroupCard>
          </div>
        )}

        {/* Empty state */}
        {recommendations && recommendations.length === 0 && !error && (
          <p className="text-sm text-shell-text/70">
            No recommendations yet for this combination. Check back soon!
          </p>
        )}

        {/* Initial prompt */}
        {!recommendations && !loading && !error && !metaError && (
          <div className="flex flex-col items-center gap-3 py-12 text-center">
            <BookOpen size={48} className="text-shell-text/30" />
            <p className="text-sm text-shell-text/70">
              Select your hardware tier and use case above to see curated model
              recommendations.
            </p>
          </div>
        )}
      </div>
    </main>
  );

  const paneOpen = compact && showDetail;

  return (
    <div ref={root} className="relative flex h-full min-h-0 overflow-hidden bg-shell-bg text-shell-text max-md:[&_button:not([role=switch])]:min-h-11 max-md:[&_select]:min-h-11">
      {(!compact || !paneOpen) && side}
      {compact ? (
        paneOpen && (
          <div className="flex min-h-0 min-w-0 flex-1 flex-col">
            <div className="flex shrink-0 items-center px-3 pt-3">
              <RoundButton icon={ChevronLeft} label="Back to guides" onClick={() => setShowDetail(false)} />
            </div>
            <div className="flex min-h-0 flex-1 flex-col">{main}</div>
          </div>
        )
      ) : (
        main
      )}
    </div>
  );
}
