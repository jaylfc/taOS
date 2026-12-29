import { useState } from "react";
import { Button, Card, CardContent, Input } from "@/components/ui";
import type { ProviderModel } from "./types";

export function ProviderModelsCard({ models }: { models: ProviderModel[] }) {
  const [modelSearch, setModelSearch] = useState("");
  const [showAll, setShowAll] = useState(false);
  const filteredModels = models.filter((m) => {
    const label = String(m.name ?? m.id ?? "");
    return !modelSearch.trim() || label.toLowerCase().includes(modelSearch.trim().toLowerCase());
  });
  return (
    <Card className="p-3">
      <CardContent className="p-0 space-y-2">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[10px] uppercase tracking-wide text-shell-text-tertiary">
            Models ({models.length})
          </span>
          {(models.length > 4 || modelSearch !== "") && (
            <Input
              value={modelSearch}
              onChange={(e) => setModelSearch(e.target.value)}
              placeholder="Filter models..."
              className="h-7 max-w-[180px] text-xs"
              aria-label="Filter provider models"
            />
          )}
        </div>
        {filteredModels.length === 0 ? (
          <p className="text-xs text-shell-text-tertiary italic">No models listed</p>
        ) : (
          <div className="flex flex-wrap gap-1">
            {filteredModels.slice(0, showAll ? undefined : 60).map((m, i) => {
              const label = String(m.name ?? m.id ?? i);
              return (
                <span
                  key={`${label}-${i}`}
                  className="text-[10px] px-2 py-0.5 rounded-full bg-cyan-500/15 text-cyan-200 font-medium"
                >
                  {label}
                </span>
              );
            })}
          </div>
        )}
        {!showAll && filteredModels.length > 60 && (
          <Button size="sm" variant="outline" onClick={() => setShowAll(true)}>
            Show all {filteredModels.length}
          </Button>
        )}
      </CardContent>
    </Card>
  );
}
