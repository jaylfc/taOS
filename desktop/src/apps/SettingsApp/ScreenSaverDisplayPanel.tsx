import { useState, useEffect, useCallback } from "react";
import { Button, Card, Label, Switch } from "@/components/ui";
import { Monitor, Eye, Loader2 } from "lucide-react";
import { safeFetch } from "./_shared";

interface ScreensaverSettings {
  enabled: boolean;
  saver: string;
  screensaver_after: number;
  dpms_after: number;
  not_while_playing: boolean;
  slideshow_folder: string;
}

const SAVER_OPTIONS = [
  { value: "aurora", label: "Aurora", description: "Slow color shifts from wallpaper palette" },
  { value: "clock", label: "Clock", description: "Floating clock with date" },
  { value: "slideshow", label: "Slideshow", description: "Photos from chosen folder" },
];

const SCREENSAVER_AFTER_OPTIONS = [
  { value: 60, label: "1 minute" },
  { value: 120, label: "2 minutes" },
  { value: 300, label: "5 minutes" },
  { value: 600, label: "10 minutes" },
  { value: 900, label: "15 minutes" },
  { value: 1800, label: "30 minutes" },
  { value: 0, label: "Never" },
];

const DPMS_AFTER_OPTIONS = [
  { value: 300, label: "5 minutes" },
  { value: 600, label: "10 minutes" },
  { value: 900, label: "15 minutes" },
  { value: 1800, label: "30 minutes" },
  { value: 3600, label: "60 minutes" },
  { value: 0, label: "Never" },
];

function NativeSelect({
  value,
  onChange,
  options,
  disabled = false,
  className = "",
  id,
}: {
  value: string | number;
  onChange: (value: string | number) => void;
  options: Array<{ value: string | number; label: string }>;
  disabled?: boolean;
  className?: string;
  id?: string;
}) {
  return (
    <select
      id={id}
      value={value}
      onChange={(e) => onChange(e.target.value)}
      disabled={disabled}
      className={`w-full md:w-64 px-3 py-2 text-sm rounded bg-white/5 border border-white/10 text-shell-text focus:outline-none focus:border-sky-500/50 disabled:opacity-50 ${className}`}
    >
      {options.map((opt) => (
        <option key={String(opt.value)} value={opt.value}>
          {opt.label}
        </option>
      ))}
    </select>
  );
}

export function ScreenSaverDisplayPanel() {
  const [settings, setSettings] = useState<ScreensaverSettings | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState<string | null>(null);
  const [previewing, setPreviewing] = useState<string | null>(null);
  const [outputs, setOutputs] = useState<Array<{ name: string; active: boolean }>>([]);
  const [error, setError] = useState<string | null>(null);

  const loadSettings = useCallback(async () => {
    try {
      const data = await safeFetch<{ idle?: ScreensaverSettings } | null>("/api/settings/idle", null);
      if (data?.idle) {
        setSettings(data.idle);
      } else {
        setSettings({
          enabled: true,
          saver: "aurora",
          screensaver_after: 300,
          dpms_after: 600,
          not_while_playing: true,
          slideshow_folder: "/home/Pictures",
        });
      }
    } catch (e) {
      setError("Failed to load settings");
    } finally {
      setLoading(false);
    }
  }, []);

  const loadOutputs = useCallback(async () => {
    try {
      const data = await safeFetch<{ outputs?: Array<{ name: string; active: boolean }> } | null>("/api/settings/outputs", null);
      if (data?.outputs) {
        setOutputs(data.outputs);
      }
    } catch {
      // Ignore, outputs are optional
    }
  }, []);

  useEffect(() => {
    loadSettings();
    loadOutputs();
  }, [loadSettings, loadOutputs]);

  const saveSetting = async (key: keyof ScreensaverSettings, value: boolean | number | string) => {
    if (!settings) return;
    setSaving(key as string);
    setError(null);
    try {
      const res = await fetch("/api/settings/idle", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ [key]: value }),
      });
      if (res.ok) {
        setSettings({ ...settings, [key]: value });
      } else {
        const data = await res.json();
        setError(data.error || `Failed to save ${key}`);
      }
    } catch {
      setError("Could not reach backend");
    } finally {
      setSaving(null);
    }
  };

  const handlePreview = async (saver: string) => {
    setPreviewing(saver);
    try {
      await fetch("/api/settings/idle/preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ saver }),
      });
    } catch {
      // Ignore preview errors
    }
    setTimeout(() => setPreviewing(null), 5000);
  };

  const handleOutputPreview = async (outputName: string) => {
    if (!settings) return;
    try {
      await fetch("/api/settings/idle/preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ saver: settings.saver, output: outputName }),
      });
    } catch {
      // Ignore
    }
  };

  if (loading) {
    return (
      <section aria-label="Screen saver and display settings">
        <h2 className="text-lg font-semibold mb-5">Screen Saver & Display</h2>
        <div className="flex items-center justify-center py-12">
          <Loader2 className="h-8 w-8 animate-spin text-sky-400" />
        </div>
      </section>
    );
  }

  if (!settings) {
    return (
      <section aria-label="Screen saver and display settings">
        <h2 className="text-lg font-semibold mb-5">Screen Saver & Display</h2>
        <p className="text-sm text-shell-text-tertiary">Settings unavailable</p>
      </section>
    );
  }

  const currentSaver = SAVER_OPTIONS.find(s => s.value === settings.saver);
  const saverLabel = currentSaver?.label ?? "Aurora";
  const saverDescription = currentSaver?.description ?? "Slow color shifts from wallpaper palette";

  return (
    <section aria-label="Screen saver and display settings">
      <h2 className="text-lg font-semibold mb-5">Screen Saver & Display</h2>

      {error && (
        <div className="mb-5 p-3 rounded-lg bg-amber-900/30 border border-amber-500/30 text-amber-300 text-sm">
          {error}
        </div>
      )}

      <div className="space-y-5">
        {/* Enable Toggle */}
        <Card className="p-4 flex items-center justify-between gap-3">
          <div className="flex-1 min-w-0">
            <Label htmlFor="idle-enabled" className="text-sm font-medium text-shell-text">
              Enable screen saver and display sleep
            </Label>
            <p className="text-xs text-shell-text-tertiary mt-0.5">
              When enabled, the screen saver activates after idle time, followed by display power off.
            </p>
          </div>
          <Switch
            id="idle-enabled"
            checked={settings.enabled}
            onCheckedChange={(v) => saveSetting("enabled", v)}
            aria-label="Enable screen saver and display sleep"
            disabled={saving === "enabled"}
          />
        </Card>

        {/* Saver Selection with Preview */}
        <Card className="p-4">
          <div className="flex items-center justify-between mb-3">
            <Label className="text-sm font-medium text-shell-text">Screen Saver</Label>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => handlePreview(settings.saver)}
              disabled={previewing !== null || saving !== null}
              aria-label={`Preview ${saverLabel}`}
            >
              {previewing === settings.saver ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Eye className="h-4 w-4" />
              )}
            </Button>
          </div>
          <p className="text-xs text-shell-text-tertiary mb-3">{saverDescription}</p>
          <NativeSelect
            id="saver-select"
            value={settings.saver}
            onChange={(v) => saveSetting("saver", v)}
            options={SAVER_OPTIONS.map(o => ({ value: o.value, label: o.label }))}
            disabled={saving === "saver"}
          />
        </Card>

        {/* Slideshow Folder (only for slideshow saver) */}
        {settings.saver === "slideshow" && (
          <Card className="p-4">
            <Label className="text-sm font-medium text-shell-text mb-2 block">Slideshow Folder</Label>
            <input
              type="text"
              value={settings.slideshow_folder}
              onChange={(e) => saveSetting("slideshow_folder", e.target.value)}
              className="w-full px-3 py-2 text-sm rounded bg-white/5 border border-white/10 text-shell-text focus:outline-none focus:border-sky-500/50"
              placeholder="/home/Pictures"
              disabled={saving === "slideshow_folder"}
            />
            <p className="text-xs text-shell-text-tertiary mt-1">Folder containing photos for the slideshow saver</p>
          </Card>
        )}

        {/* Timing Options */}
        <Card className="p-4">
          <h3 className="text-sm font-medium mb-3">Timing</h3>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <Label htmlFor="screensaver-after" className="text-sm font-medium text-shell-text block mb-1">
                Start screen saver after
              </Label>
              <NativeSelect
                id="screensaver-after"
                value={settings.screensaver_after}
                onChange={(v) => saveSetting("screensaver_after", Number(v))}
                options={SCREENSAVER_AFTER_OPTIONS}
                disabled={saving === "screensaver_after"}
              />
            </div>
            <div>
              <Label htmlFor="dpms-after" className="text-sm font-medium text-shell-text block mb-1">
                Turn displays off after
              </Label>
              <NativeSelect
                id="dpms-after"
                value={settings.dpms_after}
                onChange={(v) => saveSetting("dpms_after", Number(v))}
                options={DPMS_AFTER_OPTIONS}
                disabled={saving === "dpms_after"}
              />
            </div>
          </div>
          <p className="text-xs text-shell-text-tertiary mt-2">
            Display sleep activates after the screen saver delay. Both use DPMS for real power off.
          </p>
        </Card>

        {/* Not While Playing Media */}
        <Card className="p-4 flex items-center justify-between gap-3">
          <div className="flex-1 min-w-0">
            <Label htmlFor="not-while-playing" className="text-sm font-medium text-shell-text">
              Not while playing media
            </Label>
            <p className="text-xs text-shell-text-tertiary mt-0.5">
              Prevent screen saver and display sleep when media is playing or a window is fullscreen.
            </p>
          </div>
          <Switch
            id="not-while-playing"
            checked={settings.not_while_playing}
            onCheckedChange={(v) => saveSetting("not_while_playing", v)}
            aria-label="Not while playing media"
            disabled={saving === "not_while_playing"}
          />
        </Card>

        {/* Per-Output Preview */}
        {outputs.length > 0 && (
          <Card className="p-4">
            <h3 className="text-sm font-medium mb-3 flex items-center gap-2">
              <Monitor className="h-4 w-4" /> Per-Output Preview
            </h3>
            <p className="text-xs text-shell-text-tertiary mb-3">
              Preview the selected screen saver on a specific display.
            </p>
            <div className="flex flex-wrap gap-2">
              {outputs.map((out) => (
                <Button
                  key={out.name}
                  variant="outline"
                  size="sm"
                  onClick={() => handleOutputPreview(out.name)}
                  disabled={previewing !== null || saving !== null}
                  className={out.active ? "border-sky-500/50 text-sky-400" : ""}
                >
                  {out.name} {out.active && <span className="ml-1 text-emerald-400">●</span>}
                </Button>
              ))}
            </div>
          </Card>
        )}
      </div>
    </section>
  );
}
