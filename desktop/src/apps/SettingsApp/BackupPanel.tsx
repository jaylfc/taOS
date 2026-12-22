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
    return { success: false, error: "Empty response — no file downloaded." };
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
/*  Backup Panel                                                       */
/* ------------------------------------------------------------------ */

export function BackupPanel() {
  const [backupStatus, setBackupStatus] = useState<{ ok: boolean; message: string } | null>(null);
  const [creating, setCreating] = useState(false);
  const [restoreStatus, setRestoreStatus] = useState<{ ok: boolean; message: string } | null>(null);
  const [exportStatus, setExportStatus] = useState<{ ok: boolean; message: string } | null>(null);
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
          setBackupStatus({ ok: true, message: "Settings backup downloaded." });
        } else {
          setBackupStatus({ ok: false, message: result.error ?? "Download failed." });
        }
      } else {
        setBackupStatus({ ok: false, message: `Backup failed (${res.status}).` });
      }
    } catch {
      setBackupStatus({ ok: false, message: "Could not reach backup endpoint." });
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
          setExportStatus({ ok: true, message: "Export downloaded successfully." });
        } else {
          setExportStatus({ ok: false, message: result.error ?? "Download failed." });
        }
      } else {
        setExportStatus({ ok: false, message: `Export failed (${res.status}).` });
      }
    } catch {
      setExportStatus({ ok: false, message: "Could not reach export endpoint." });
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
        setRestoreStatus({ ok: true, message: data.status ?? "Restore completed." });
      } else {
        setRestoreStatus({ ok: false, message: data.error ?? `Restore failed (${res.status}).` });
      }
    } catch {
      setRestoreStatus({ ok: false, message: "Could not reach restore endpoint." });
    }
  };

  return (
    <section aria-label="Backup and restore">
      <h2 className="text-lg font-semibold mb-5">Back up settings</h2>

      <Card className="p-4 space-y-4">
        <div>
          <h3 className="text-sm font-medium mb-2">Back up settings</h3>
          <p className="text-xs text-shell-text-tertiary mb-3">
            Downloads your taOS configuration file, the list of installed apps, the hardware profile,
            and the app catalog. Saved secrets (the secrets store) are left out, but the
            configuration file can contain private keys, so keep the download somewhere safe. Files
            inside agent containers live in the container storage pool, outside the data folder, so
            they are not included. To back up everything, stop taOS and copy its data folder to
            another drive — this still does not capture container filesystems.
          </p>
          <Button size="sm" onClick={createBackup} disabled={creating}>
            <Download size={14} className={creating ? "animate-bounce" : ""} />
            {creating ? "Creating..." : "Back up settings"}
          </Button>
          {backupStatus && (
            <p className={`mt-2 text-xs ${backupStatus.ok ? "text-emerald-400" : "text-amber-400"}`}>
              {backupStatus.message}
            </p>
          )}
        </div>

        <hr className="border-white/5" />

        <div>
          <h3 className="text-sm font-medium mb-2">Export Configuration Bundle</h3>
          <p className="text-xs text-shell-text-tertiary mb-3">
            Download a JSON bundle of configuration, agents, projects and
            preferences. Secret values are never included — secret-bearing
            fields are marked as redacted in the bundle and listed in its
            manifest.
          </p>
          <p className="text-xs text-amber-400 mb-3">
            Warning: this bundle contains every user&rsquo;s data on this
            install — all accounts&rsquo; preferences and settings, not just
            yours. Treat the downloaded file like a full backup of the
            install and store it somewhere private.
          </p>
          <Button size="sm" onClick={exportBundle} disabled={exporting}>
            <Download size={14} className={exporting ? "animate-bounce" : ""} />
            {exporting ? "Exporting..." : "Export Bundle (JSON)"}
          </Button>
          {exportStatus && (
            <p className={`mt-2 text-xs ${exportStatus.ok ? "text-emerald-400" : "text-amber-400"}`}>
              {exportStatus.message}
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
              {restoreStatus.message}
            </p>
          )}
        </div>
      </Card>
    </section>
  );
}
