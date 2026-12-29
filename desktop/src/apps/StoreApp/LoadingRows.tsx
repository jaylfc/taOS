const BAR = "rounded-full bg-shell-surface-active";

/** Loading, in the shape of the page. */
export function LoadingRows() {
  return (
    <div role="status" aria-busy="true" aria-label="Loading the Store" className="grid animate-pulse grid-cols-[repeat(auto-fill,minmax(min(100%,300px),1fr))] gap-x-11 motion-reduce:animate-none">
      {Array.from({ length: 8 }, (_, i) => (
        <div key={i} className="flex items-center gap-3.5 border-b border-shell-border py-[11px]">
          <span className="size-[52px] shrink-0 rounded-[13px] bg-shell-surface-active" />
          <span className="flex flex-1 flex-col gap-2">
            <span className={`${BAR} h-3.5 w-1/2`} />
            <span className={`${BAR} h-3 w-4/5`} />
          </span>
        </div>
      ))}
    </div>
  );
}
