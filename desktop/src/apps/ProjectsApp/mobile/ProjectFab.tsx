interface Props {
  onClick: () => void;
}

export function ProjectFab({ onClick }: Props) {
  return (
    <button
      type="button"
      aria-label="Create task"
      onClick={onClick}
      className="fixed right-4 z-40 flex h-14 w-14 items-center justify-center
                 rounded-full bg-accent text-2xl font-light text-on-accent shadow-lg
                 outline-none transition-transform focus-visible:ring-2 focus-visible:ring-shell-text active:scale-95 motion-reduce:transition-none"
      style={{ bottom: "calc(env(safe-area-inset-bottom, 0px) + 1rem)" }}
    >
      +
    </button>
  );
}
