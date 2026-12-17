// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QFileSystemWatcher>
#include <QObject>
#include <QString>
#include <QTimer>

// The desktop view: which desktop layer is shown, the icons layer or the overview board.
// Stored as the top-level key "mode" of ~/.config/taos/desktop.json ($TAOS_DESKTOP_CONFIG, else
// $XDG_CONFIG_HOME/taos/desktop.json). The same file holds the window engine's "default"/"workspaces"
// (desktop or tiling window style); this code never touches those keys.
//   - a missing file, a missing key or any other value reads as "icons";
//   - writing is an atomic read-modify-write that keeps every other key.
namespace DesktopViewFile {
QString path();
QString read(const QString &path);                       // "icons" or "overview"
bool write(const QString &path, const QString &mode, QString *error = nullptr);
bool valid(const QString &mode);                         // "icons" or "overview"
QString other(const QString &mode);
}  // namespace DesktopViewFile

// Watches the file and exposes the mode to C++ and QML (the bar item, the overview board, the icons layer).
class DesktopView : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString mode READ mode WRITE setMode NOTIFY modeChanged)
    Q_PROPERTY(bool overview READ overview NOTIFY modeChanged)
public:
    explicit DesktopView(const QString &path = QString(), bool watch = true, QObject *parent = nullptr);
    QString mode() const { return m_mode; }
    bool overview() const { return m_mode == QLatin1String("overview"); }
    QString path() const { return m_path; }
    // Writes the file; the change arrives back through the watcher (and is applied at once here too).
    Q_INVOKABLE bool setMode(const QString &mode);
    Q_INVOKABLE bool toggle() { return setMode(DesktopViewFile::other(m_mode)); }
    void reload();
signals:
    void modeChanged();
    void writeFailed(const QString &error);
private:
    void rewatch();
    QString m_path;
    QString m_mode;
    QFileSystemWatcher m_watch;
    QTimer m_debounce;
    bool m_watching;
};
