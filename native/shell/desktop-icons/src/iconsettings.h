// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QFileSystemWatcher>
#include <QHash>
#include <QObject>
#include <QPoint>
#include <QStringList>
#include <QTimer>
#include <functional>

// The person's desktop icon settings: ~/.config/taos/desktop-icons.json
//   {"enabled":true,"show":true,"iconSize":"small|medium|large","sort":"name|kind|date|none","keepArranged":false,
//    "click":"double|single","start":"top-right|top-left","labels":"shadow|plate","showHome":true,"showTrash":true,
//    "positions":{"<output name>":{"<item key>":[column,row]}}}
// `enabled` false: no desktop surface at all (the Overview desktop owns the desktop; `taos-desktop-icons disable`).
// `show` false: the icons are hidden but the desktop still answers right-click, so the menu can turn them back on.
// Its own file, not desktop.json: the window engine rewrites that one with only its own keys.
struct IconSettings {
    bool enabled = true;
    bool show = true;
    QString iconSize = QStringLiteral("medium");
    QString sort = QStringLiteral("name");
    bool keepArranged = false;
    QString click = QStringLiteral("double");
    QString start = QStringLiteral("top-right");
    QString labels = QStringLiteral("shadow");
    bool showHome = true;
    bool showTrash = true;
    QHash<QString, QHash<QString, QPoint>> positions;   // output -> item key -> cell (column from the start edge, row)
    bool operator==(const IconSettings &o) const {
        return enabled == o.enabled && show == o.show && iconSize == o.iconSize && sort == o.sort && keepArranged == o.keepArranged && click == o.click
            && start == o.start && labels == o.labels && showHome == o.showHome && showTrash == o.showTrash && positions == o.positions;
    }
    bool operator!=(const IconSettings &o) const { return !(*this == o); }
};

namespace IconSettingsFile {
QString path();   // $TAOS_DESKTOP_ICONS_CONFIG, else $XDG_CONFIG_HOME/taos/desktop-icons.json, else ~/.config/taos/...
// Sanitising read: a bad value becomes the default. False when the file is missing or not a JSON object.
bool read(const QString &path, IconSettings *out, QString *error = nullptr);
// Atomic (temp file in the same folder, fsync, rename); creates the folder.
bool write(const QString &path, const IconSettings &s, QString *error = nullptr);
QStringList keys();   // the keys `get` and `set` know
bool setKey(IconSettings *s, const QString &key, const QString &value, QString *error = nullptr);
QString getKey(const IconSettings &s, const QString &key, bool *ok = nullptr);
}

// The live setting: reads the file, watches it (and its folder, because an atomic rename replaces the file) and
// says when it changes. `update` applies a change and writes it; a write error is returned, never swallowed.
class LiveIconSettings : public QObject {
    Q_OBJECT
public:
    explicit LiveIconSettings(const QString &path = QString(), bool watch = true, QObject *parent = nullptr);
    const IconSettings &get() const { return m_s; }
    QString path() const { return m_path; }
    bool update(const std::function<void(IconSettings *)> &change, QString *error = nullptr);
    void reload();
signals:
    void changed();
private:
    void rewatch();
    QString m_path;
    IconSettings m_s;
    QFileSystemWatcher m_watch;
    QTimer m_debounce;
};
