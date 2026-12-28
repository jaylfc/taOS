import { useEffect, useState } from "react";
import { Button } from "@/components/ui";

/** Puts a container made by hand on a paired machine under taOS. */
export function AddContainer({ onAdded }: { onAdded: () => void }) {
  const [workers, setWorkers] = useState<string[]>([]);
  const [open, setOpen] = useState(false);
  const [worker, setWorker] = useState("");
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetch("/api/cluster/workers")
      .then((res) => (res.ok ? res.json() : []))
      .then(async (body) => {
        const names = Array.isArray(body) ? body.filter((w) => w.kind !== "device" && w.name !== "local").map((w) => w.name) : [];
        // Only an admin may add one; for anyone else there is nothing to offer.
        const may = names.length > 0 &&
          (await fetch(`/api/cluster/workers/${encodeURIComponent(names[0])}/containers`)).ok;
        setWorkers(may ? names : []);
      })
      .catch(() => {});
  }, []);

  async function add(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    try {
      const res = await fetch(
        `/api/cluster/workers/${encodeURIComponent(worker || workers[0] || "")}/containers`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name: name.trim() }),
        },
      );
      if (!res.ok) throw new Error((await res.json().catch(() => ({})))?.error);
      setName("");
      setOpen(false);
      onAdded();
    } catch (e) {
      setError((e as Error).message || "Could not add the container.");
    }
  }

  if (workers.length === 0) return null;
  if (!open) {
    return (
      <Button variant="secondary" size="sm" onClick={() => setOpen(true)}>
        Add a container
      </Button>
    );
  }
  return (
    <form onSubmit={add} className="flex flex-wrap items-end gap-2 text-xs text-shell-text">
      <label className="flex flex-col gap-1">
        On
        <select value={worker || workers[0]} onChange={(e) => setWorker(e.target.value)}
          className="min-h-9 rounded-md bg-shell-surface px-2">
          {workers.map((w) => (
            <option key={w}>{w}</option>
          ))}
        </select>
      </label>
      <label className="flex flex-col gap-1">
        Container name
        <input value={name} onChange={(e) => setName(e.target.value)} required
          className="min-h-9 rounded-md bg-shell-surface px-2" />
      </label>
      <Button type="submit" size="sm">Add</Button>
      {error && (
        <p role="alert" className="w-full text-red-300">
          {error}
        </p>
      )}
    </form>
  );
}
