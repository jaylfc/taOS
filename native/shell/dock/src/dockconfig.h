// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QFileSystemWatcher>
#include <QObject>
#include <QStringList>
#include <QTimer>
#include <QVariantMap>

#include "dockvalues.h"
#include "dockzones.h"

// The per person dock setting: ~/.config/taos/dock.json
//   {"position":"bottom|left|right","attached":false,"autohide":false,"size":"small|medium|large" or 20..64,
//    "magnify":false|true or 0..100,   (dockvalues.h)
//    "hideInTiling":true,"pinned":["my.taos.dashboard.desktop-id", ...],"outputs":"primary|all",
//    "zones":[...],"zoneStyle":"theme|pills|dividers|gaps", (zones: see dockzones.h)
//    "sections":[...]}   (one order over all islands: docksections.h)
// `pinned` absent means "the defaults for this machine" (the dock computes them from the installed
// entries); once the person pins or unpins something the list is written and wins.
struct DockConfig {
    QString position = QStringLiteral("bottom");
    bool attached = false;
    bool autohide = false;
    bool minimiseIntoIcon = false;
    QString size = QStringLiteral("small");
    QString magnify = QStringLiteral("false");
    bool hideInTiling = true;   // a tiling workspace auto-hides the dock (desktop.json decides which are tiling)
    QStringList pinned;
    bool pinnedSet = false;
    QString outputs = QStringLiteral("primary");
    bool previews = true;       // window previews when the pointer rests on an app (windowpreviews.h)
    bool previewPictures = true;   // off: the panel shows icons and titles, no window is ever captured
    int previewDelay = 450;     // ms of rest before they open (0..2000)
    int gap = -1;               // px between the strip and the screen edge (0..24); -1: the session default
    QVector<DockZone> zones = DockZones::defaults();   // always the four zones, sanitised
    bool zonesSet = false;      // written only after the person (or an agent) edits a zone
    bool statusMigrated = false; // one-time migration: old stored system zone gets "status" once
    bool appsFirstMigrated = false; // one-time migration: old default order (system pinned open custom) moves apps first
    bool pillMigrated = false; // one-time migration: existing system zone gets "pill" once before "status"
    QStringList hiddenMetrics;  // measuring islands switched off by the person (agents, cpu, memory, limits, disk)
    QStringList sections;       // the person's order over all islands (docksections.h); empty: the zones' order
    QString zoneStyle = QStringLiteral("theme");      // theme | pills | dividers | gaps
    QString limitsStyle = QStringLiteral("rings");    // the AI limits island on a bottom dock: rings | numbers | names
    bool operator==(const DockConfig &o) const {
        return position == o.position && attached == o.attached && autohide == o.autohide && minimiseIntoIcon == o.minimiseIntoIcon && size == o.size
            && magnify == o.magnify && hideInTiling == o.hideInTiling && pinned == o.pinned && pinnedSet == o.pinnedSet && outputs == o.outputs
            && gap == o.gap && zones == o.zones && zonesSet == o.zonesSet && hiddenMetrics == o.hiddenMetrics && sections == o.sections && zoneStyle == o.zoneStyle && limitsStyle == o.limitsStyle
            && previews == o.previews && previewPictures == o.previewPictures && previewDelay == o.previewDelay;
    }
    bool operator!=(const DockConfig &o) const { return !(*this == o); }
};

namespace DockConfigFile {
QString userPath();   // $TAOS_DOCK_CONFIG, else $XDG_CONFIG_HOME/taos/dock.json, else ~/.config/taos/dock.json
bool validPosition(const QString &v);
bool validSize(const QString &v);
bool validOutputs(const QString &v);
// Sanitising read: a bad value becomes the default. False when the file is missing or not a JSON object.
bool read(const QString &path, DockConfig *out, QString *error = nullptr);
// Atomic (temp file in the same folder, then rename); creates the folder.
bool write(const QString &path, const DockConfig &c, QString *error = nullptr);
// "true"/"false"/"on"/"off"/"yes"/"no"/"1"/"0".
bool parseBool(const QString &v, bool *out);
// Applies `set <key> <value>` to a config; false (with `error`) for an unknown key or a bad value.
bool setKey(DockConfig *c, const QString &key, const QString &value, QString *error = nullptr);
QString getKey(const DockConfig &c, const QString &key, bool *ok = nullptr);
}

// The live setting: reads dock.json, watches it (the file and its folder, because an atomic
// rename replaces the file) and tells everyone when it changes. Same behaviour as appearance.json.
class DockSettings : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString position READ position NOTIFY changed)
    Q_PROPERTY(bool attached READ attached NOTIFY changed)
    Q_PROPERTY(bool autohide READ autohide NOTIFY changed)
    Q_PROPERTY(bool minimiseIntoIcon READ minimiseIntoIcon NOTIFY changed)
    Q_PROPERTY(QString size READ size NOTIFY changed)
    Q_PROPERTY(bool magnify READ magnify NOTIFY changed)
    Q_PROPERTY(int sizePx READ sizePx NOTIFY changed)
    Q_PROPERTY(int magnifyLevel READ magnifyLevel NOTIFY changed)
    Q_PROPERTY(bool hideInTiling READ hideInTiling NOTIFY changed)
    Q_PROPERTY(QString outputs READ outputs NOTIFY changed)
    Q_PROPERTY(bool previews READ previews NOTIFY changed)
    Q_PROPERTY(bool previewPictures READ previewPictures NOTIFY changed)
    Q_PROPERTY(int previewDelay READ previewDelay NOTIFY changed)
    Q_PROPERTY(QString zoneStyle READ zoneStyle NOTIFY changed)
    Q_PROPERTY(QString limitsStyle READ limitsStyle NOTIFY changed)
    Q_PROPERTY(QVariantMap zonesShown READ zonesShown NOTIFY changed)
    Q_PROPERTY(QVariantMap metricsShown READ metricsShown NOTIFY changed)
public:
    explicit DockSettings(const QString &path = QString(), bool watch = true, QObject *parent = nullptr);
    QString path() const { return m_path; }
    const DockConfig &config() const { return m_c; }
    QString position() const { return m_c.position; }
    bool attached() const { return m_c.attached; }
    bool autohide() const { return m_c.autohide; }
    bool minimiseIntoIcon() const { return m_c.minimiseIntoIcon; }
    QString size() const { return m_c.size; }
    bool magnify() const { return magnifyLevel() > 0; }
    // What the dock shows: the file's value, or the one being dragged.
    int sizePx() const { return m_previewSize >= 0 ? m_previewSize : DockValues::sizePx(m_c.size); }
    int magnifyLevel() const { return m_previewMagnify >= 0 ? m_previewMagnify : DockValues::magnifyLevel(m_c.magnify); }
    // Shows a size or a magnification without writing it (while a slider moves). False for another key or a value out of
    // range. It ends with endPreview(), with set() of that key, or by itself when nothing more is heard.
    bool preview(const QString &key, int value);
    void endPreview();   // reads the file again first, so a value written on release does not flash the old one
    int gap() const { return m_c.gap; }
    bool previews() const { return m_c.previews; }
    bool previewPictures() const { return m_c.previewPictures; }
    int previewDelay() const { return m_c.previewDelay; }
    bool hideInTiling() const { return m_c.hideInTiling; }
    QString outputs() const { return m_c.outputs; }
    QString zoneStyle() const { return m_c.zoneStyle; }
    QString limitsStyle() const { return m_c.limitsStyle; }
    QVariantMap zonesShown() const;   // {system: true, pinned: true, ...} for the settings popover
    QVariantMap metricsShown() const; // {agents: true, cpu: true, memory: true, limits: true, disk: true}

    // Writes the file first, then applies; false (and lastError) when the value is bad or the file cannot be written.
    Q_INVOKABLE bool set(const QString &key, const QString &value);
    bool setPinned(const QStringList &ids);
    // Shows a whole config without writing it (a section being dragged); ends with endPreview() or replace().
    void previewConfig(const DockConfig &c);
    // A whole edited config (the dock's own menus); same write-then-apply rule as set().
    bool replace(const DockConfig &c) { return commit(c); }
    Q_INVOKABLE bool setZoneShown(const QString &zone, bool show);
    Q_INVOKABLE bool setMetricShown(const QString &id, bool show);
    void reload();
    QString lastError() const { return m_err; }

signals:
    void changed();
    void pinnedChanged();

private:
    void rewatch();
    bool commit(const DockConfig &c);
    int m_previewSize = -1, m_previewMagnify = -1;
    QTimer m_previewTimeout;
    QString m_path, m_err;
    DockConfig m_c;
    QFileSystemWatcher m_watch;
    QTimer m_debounce;
    bool m_watching;
};
