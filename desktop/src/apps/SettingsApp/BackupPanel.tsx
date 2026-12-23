import { useState } from "react";
import { Download, Upload } from "lucide-react";
import { Button, Card } from "@/components/ui";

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

/* ------------------------------------------------------------------ */
/*  Backup & Restore                                                   */
/* ------------------------------------------------------------------ */

export function BackupSection() {
  const [backupStatus, setBackupStatus] = useState<OpStatus | null>(null);
  const [creating, setCreating] = useState(false);
  const [restoreStatus, setRestoreStatus] = useState<OpStatus | null>(null);
  const [exportStatus, setExportStatus] = useState<OpStatus | null>(null);
  const [exporting, setExporting] = useState(false);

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

  const handleRestore = async (file: File) => {
    const confirmed = window.confirm(
      "Restore will overwrite config.yaml and installed data. Continue?",
    );
    if (!confirmed) {
      return;
    }
    setRestoreStatus(null);
    const formData = new FormData();
    formData.append("file", file);
    try {
      const res = await fetch("/api/restore", { method: "POST", body: formData });
      const data = await res.json();
      if (res.ok) {
        setRestoreStatus({ ok: true, text: data.status ?? "Restore completed." });
      } else {
        setRestoreStatus({ ok: false, text: data.error ?? `Restore failed (${res.status}).` });
      }
    } catch {
      setRestoreStatus({ ok: false, text: "Could not reach restore endpoint." });
    }
  };

  return (
    <section aria-label="Backup and restore">
      <h2 className="text-lg font-semibold mb-5">Back up settings</h2>

      <Card className="p-4 space-y-4">
        <div>
          <h3 className="text-sm font-medium mb-2">Back up settings</h3>
          <p className="text-xs text-shell-text-tertiary mb-3">
            Downloads a backup archive: your configuration file, the installed apps list, the hardware
            profile and the app catalog. Memories, chats, files and the saved Secrets store are not in
            the archive, and neither are agent containers. The configuration file is stored as it is,
            so it can contain provider API keys and other private keys. Keep the download somewhere
            safe. For a full backup, stop taOS and copy its whole data folder to another drive; agent containers
            need their own backup.
          </p>
          <Button size="sm" onClick={createBackup} disabled={creating}>
            <Download size={14} className={creating ? "animate-bounce" : ""} />
            {creating ? "Creating..." : "Back up settings"}
          </Button>
          {backupStatus && (
            <p className={`mt-2 text-xs ${backupStatus.ok ? "text-emerald-400" : "text-amber-400"}`}>
              {backupStatus.text}
            </p>
          )}
        </div>

        <hr className="border-white/5" />

        <div>
          <h3 className="text-sm font-medium mb-2">Export Configuration Bundle</h3>
          <p className="text-xs text-shell-text-tertiary mb-3">
            Download a JSON bundle of configuration, agents, projects and
            preferences. Secret values are never included: secret-bearing
            fields are marked as redacted in the bundle and listed in its
            manifest.
          </p>
          <p className="text-xs text-amber-400 mb-3">
            Warning: this bundle contains every user&rsquo;s data on this
            install, all accounts&rsquo; preferences and settings, not just
            yours. Treat the downloaded file like a full backup of the
            install and store it somewhere private.
          </p>
          <Button size="sm" onClick={exportBundle} disabled={exporting}>
            <Download size={14} className={exporting ? "animate-bounce" : ""} />
            {exporting ? "Exporting..." : "Export Bundle (JSON)"}
          </Button>
          {exportStatus && (
            <p className={`mt-2 text-xs ${exportStatus.ok ? "text-emerald-400" : "text-amber-400"}`}>
              {exportStatus.text}
            </p>
          )}
        </div>

        <hr className="border-white/5" />

        <div>
          <h3 className="text-sm font-medium mb-2">Restore from Backup</h3>
          <p className="text-xs text-shell-text-tertiary mb-3">
            Upload a previously created backup archive to restore.
          </p>
          <label className="flex flex-col items-center gap-2 p-6 rounded-lg border-2 border-dashed border-white/10 hover:border-white/20 transition-colors cursor-pointer">
            <Upload size={24} className="text-shell-text-tertiary" />
            <span className="text-xs text-shell-text-tertiary">Click to select a backup file</span>
            <input
              type="file"
              accept=".tar.gz,.tgz"
              className="hidden"
              aria-label="Upload backup file"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) {
                  handleRestore(file);
                  e.target.value = "";
                }
              }}
            />
          </label>
          {restoreStatus && (
            <p className={`mt-2 text-xs ${restoreStatus.ok ? "text-emerald-400" : "text-amber-400"}`}>
              {restoreStatus.text}
            </p>
          )}
        </div>
      </Card>
    </section>
  );
}
