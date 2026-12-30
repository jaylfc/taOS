import { useId, useState, type FormEvent, type InputHTMLAttributes, type ReactNode } from "react";
import { ChevronLeft } from "lucide-react";
import { PillButton, RoundButton } from "@/components/look";
import { cn } from "@/lib/utils";
import type { SshHost } from "./types";

function Field({ label, className, ...rest }: { label: ReactNode } & InputHTMLAttributes<HTMLInputElement>) {
  const id = useId();
  return (
    <div className={cn("flex min-w-0 flex-col gap-1.5", className)}>
      <label htmlFor={id} className="text-[13px] font-semibold text-shell-text/70">{label}</label>
      <input id={id} autoCapitalize="none" autoCorrect="off" spellCheck={false} {...rest}
        className="h-10 w-full min-w-0 rounded-xl bg-shell-surface-active px-3 font-mono text-sm text-shell-text outline-none placeholder:text-shell-text/60 focus-visible:ring-2 focus-visible:ring-accent max-md:h-11 max-md:text-base" />
    </div>
  );
}

export function SshForm({ start, onConnect, onBack }: {
  start?: SshHost;
  onConnect: (host: SshHost, password: string) => void;
  onBack: () => void;
}) {
  const [host, setHost] = useState(start?.host ?? "");
  const [port, setPort] = useState(String(start?.port ?? 22));
  const [username, setUsername] = useState(start?.username ?? "");
  const [password, setPassword] = useState("");
  const ready = !!host.trim() && !!username.trim();

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (ready) onConnect({ host: host.trim(), port: parseInt(port, 10) || 22, username: username.trim() }, password);
  };

  return (
    <div className="h-full overflow-y-auto">
      <form onSubmit={submit} className="mx-auto flex w-full max-w-xl flex-col gap-4 p-4 pb-8">
        <div className="flex items-center gap-2.5">
          <RoundButton icon={ChevronLeft} label="Back to connections" onClick={onBack} />
          <h2 className="m-0 text-[17px] font-bold text-shell-text">SSH connection</h2>
        </div>
        <div className="grid grid-cols-[minmax(0,1fr)_6.5rem] gap-3.5 rounded-[20px] bg-shell-surface p-4">
          <Field label="Host" value={host} onChange={(e) => setHost(e.target.value)} placeholder="192.168.1.100" autoFocus={!start} required />
          <Field label="Port" type="number" min={1} max={65535} inputMode="numeric" value={port} onChange={(e) => setPort(e.target.value)} />
          <Field label="Username" className="col-span-2" value={username} onChange={(e) => setUsername(e.target.value)} placeholder="root" required />
          <Field label="Password" className="col-span-2" type="password" autoComplete="off" autoFocus={!!start} value={password} onChange={(e) => setPassword(e.target.value)} />
        </div>
        <p className="m-0 px-1 text-[13px] text-shell-text/70">
          Leave the password empty to use the SSH key of the computer that runs taOS. A password needs the program <code className="font-mono">sshpass</code> there.
        </p>
        <div className="flex justify-end gap-2">
          <PillButton onClick={onBack}>Cancel</PillButton>
          <PillButton variant="primary" type="submit" disabled={!ready}>Connect</PillButton>
        </div>
      </form>
    </div>
  );
}
