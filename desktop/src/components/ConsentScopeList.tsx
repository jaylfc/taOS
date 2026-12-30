import { ConsentScopeBadge } from "./ConsentScopeBadge";

export function ConsentScopeList({
  scopes,
  granted,
  dropped,
  added,
}: {
  scopes: string[];
  granted: string[];
  dropped: string[];
  added: string[];
}) {
  if (scopes.length === 0) return null;
  const hasScopeDiff = dropped.length > 0 || added.length > 0;
  return (
    <div className="mb-2">
      <div className="flex flex-wrap items-baseline gap-1.5">
        <span className="text-[13px] font-medium text-shell-text-secondary">
          Requested
        </span>
        {scopes.map((s) => (
          <ConsentScopeBadge key={`req-${s}`} scope={s} dropped={dropped.includes(s)} />
        ))}
      </div>
      <div className="mt-1 flex flex-wrap items-baseline gap-1.5">
        <span className="text-[13px] font-medium text-shell-text-secondary">
          Granted
        </span>
        {granted.map((s) => (
          <ConsentScopeBadge key={`grant-${s}`} scope={s} added={added.includes(s)} />
        ))}
      </div>
      {hasScopeDiff && (
        <p role="alert" className="mt-1 text-xs text-shell-danger">
          {dropped.length > 0 && (
            <span>
              Dropping {dropped.length} requested scope(s): {dropped.join(", ")}.
            </span>
          )}
          {added.length > 0 && (
            <span>
              {" "}
              Granting {added.length} scope(s) beyond the request: {added.join(", ")}.
            </span>
          )}
        </p>
      )}
    </div>
  );
}
