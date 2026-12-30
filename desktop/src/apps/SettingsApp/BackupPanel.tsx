import { useRef, useState } from "react";
import { Download, Upload } from "lucide-react";
import { Dialog, PillButton } from "@/components/look";
import { Group, Row } from "./parts";

/* ------------------------------------------------------------------ */
/*  Download helper                                                    */
/* ------------------------------------------------------------------ */

export async function downloadBlob(
  blob: Blob,
  filename: string,
): Promise<{ success: boolean; error?: string }> {
  if (blob.size === 0) {
    return { success: false, error: "Empty response. No file downloaded." };
  }
  try {
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
    return { success: true };
  } catch {
    return { success: false, error: "Download failed." };
  }
}

/* ------------------------------------------------------------------ */
/*  Status state                                                       */
/* ------------------------------------------------------------------ */

interface OpStatus {
  ok: boolean;
  text: string;
}

function Outcome({ status }: { status: OpStatus | null }) {
  if (!status) return null;
  return <span role={status.ok ? "status" : "alert"} className={`mt-1 block font-medium ${status.ok ? "text-shell-ok" : "text-shell-danger"}`}>{status.text}</span>;
}

/* ------------------------------------------------------------------ */
/*  Backup & Restore                                                   */
/* ------------------------------------------------------------------ */

export function BackupSection() {
  const [backupStatus, setBackupStatus] = useState<OpStatus | null>(null);
  const [creating, setCreating] = useState(false);
  const [restoreStatus, setRestoreStatus] = useState<OpStatus | null>(null);
  const [exportStatus, setExportStatus] = useState<OpStatus | null>(null);
  const [exporting, setExporting] = useState(false);
  const [picked, setPicked] = useState<File | null>(null);
  const [restoring, setRestoring] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  const createBackup = async () => {
    setCreating(true);
    setBackupStatus(null);
    try {
      const res = await fetch("/api/backup", { method: "POST" });
      if (res.ok) {
        const blob = await res.blob();
        const filename = `tinyagentos-backup-${Math.floor(Date.now() / 1000)}.tar.gz`;
        const result = await downloadBlob(blob, filename);
        if (result.success) {
          setBackupStatus({ ok: true, text: "Settings backup downloaded." });
        } else {
          setBackupStatus({ ok: false, text: result.error ?? "Download failed." });
        }
      } else {
        setBackupStatus({ ok: false, text: `Backup failed (${res.status}).` });
      }
    } catch {
      setBackupStatus({ ok: false, text: "Could not reach backup endpoint." });
    }
    setCreating(false);
  };

  const exportBundle = async () => {
    setExporting(true);
    setExportStatus(null);
    try {
      const res = await fetch("/api/settings/export");
      if (res.ok) {
        const blob = await res.blob();
        const filename = `taos-export-${Math.floor(Date.now() / 1000)}.json`;
        const result = await downloadBlob(blob, filename);
        if (result.success) {
          setExportStatus({ ok: true, text: "Export downloaded successfully." });
        } else {
          setExportStatus({ ok: false, text: result.error ?? "Download failed." });
        }
      } else {
        setExportStatus({ ok: false, text: `Export failed (${res.status}).` });
      }
    } catch {
      setExportStatus({ ok: false, text: "Could not reach export endpoint." });
    }
    setExporting(false);
  };

  const restore = async (file: File) => {
    setPicked(null);
    setRestoreStatus(null);
    setRestoring(true);
    const formData = new FormData();
    formData.append("file", file);
    try {
      const res = await fetch("/api/restore", { method: "POST", body: formData });
      const data = await res.json();
      if (res.ok) {
        // Names the entries whose key has to be entered again, and why.
        setRestoreStatus({ ok: !data.secrets_to_reenter?.length, text: data.message ?? data.status ?? "Restore completed." });
      } else {
        setRestoreStatus({ ok: false, text: data.error ?? `Restore failed (${res.status}).` });
      }
    } catch {
      setRestoreStatus({ ok: false, text: "Could not reach restore endpoint." });
    }
    setRestoring(false);
  };

  return (
    <section aria-label="Backup and restore">
      <Group label="Back up">
        <Row title="Back up settings" setting="backup.create"
          hint={(
            <>
              Your configuration, the list of installed apps, the hardware profile and the app catalog.
              <details className="mt-1">
                <summary className="cursor-pointer rounded outline-none focus-visible:ring-2 focus-visible:ring-accent">What is not in it</summary>
                Memories, chats, files and the saved Secrets store are not in the archive, and neither are agent
                containers. For a full backup, stop taOS and copy its whole data folder to another drive; agent
                containers need their own backup.
              </details>
              <span className="mt-1 block text-warning-text">
                Keys and passwords are left out: provider keys, tokens, passwords, webhook addresses, environment
                values, and keys inside addresses or commands. Keep your own copy of them. When in doubt taOS leaves
                a value out.
              </span>
              <Outcome status={backupStatus} />
            </>
          )}
        >
          <PillButton icon={Download} variant="primary" onClick={() => void createBackup()} disabled={creating}>
            {creating ? "Creating..." : "Back up settings"}
          </PillButton>
        </Row>
        <Row title="Export configuration bundle" setting="backup.export"
          hint={(
            <>
              A JSON file of configuration, agents, projects and preferences. Keys and passwords are left out, as in a
              backup, and every value left out is listed in its manifest.
              <span className="mt-1 block text-warning-text">
                Warning: this bundle contains every user&rsquo;s data on this install, not just yours. Treat it
                like a full backup and store it somewhere private.
              </span>
              <Outcome status={exportStatus} />
            </>
          )}
        >
          <PillButton icon={Download} accessibleName="Export Bundle (JSON)" onClick={() => void exportBundle()} disabled={exporting}>
            {exporting ? "Exporting..." : "Export"}
          </PillButton>
        </Row>
      </Group>
      <Group label="Restore">
        <Row title="Restore from backup" setting="backup.restore"
          hint={<>From a backup archive you made before (.tar.gz). A key saved on this machine is kept only for an entry whose name and address are unchanged; taOS tells you which keys to enter again.<Outcome status={restoreStatus} /></>}>
          <PillButton icon={Upload} disabled={restoring} onClick={() => fileInput.current?.click()}>{restoring ? "Restoring..." : "Choose a file"}</PillButton>
          <input
            ref={fileInput}
            type="file"
            accept=".tar.gz,.tgz"
            className="hidden"
            aria-label="Upload backup file"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) setPicked(file);
              e.target.value = "";
            }}
          />
        </Row>
      </Group>
      {picked && (
        <Dialog
          title="Restore this backup?"
          onClose={() => setPicked(null)}
          actions={(
            <>
              <PillButton onClick={() => setPicked(null)}>Cancel</PillButton>
              <PillButton danger onClick={() => void restore(picked)}>Restore</PillButton>
            </>
          )}
        >
          <p className="m-0 text-sm [overflow-wrap:anywhere]">{picked.name}</p>
          <p className="m-0 text-sm text-shell-text/70">Restore will overwrite config.yaml and installed data. Continue?</p>
        </Dialog>
      )}
    </section>
  );
}
