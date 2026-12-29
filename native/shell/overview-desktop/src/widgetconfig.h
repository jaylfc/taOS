// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QFileSystemWatcher>
#include <QObject>
#include <QStringList>
#include <QTimer>
#include <QVariantList>

// Which widgets the board shows, in which order: ~/.config/taos/overview.json
// ($TAOS_OVERVIEW_CONFIG overrides), {"version": 1, "widgets": [{"id": "clock", "visible": true}, ...]}.
// Phase 1 honours `visible` (show/hide per widget); order and size are the built-in default. Unknown ids are
// kept on write and ignored on read; a built-in missing from the file is shown.
namespace WidgetConfig {
QString path();
QStringList builtins();                               // the default order
QString title(const QString &id);                     // the human title of a built-in, empty for unknown
// The visible built-ins in default order (a missing or broken file: all of them).
QStringList visible(const QString &path);
bool setVisible(const QString &path, const QString &id, bool on, QString *error = nullptr);
}  // namespace WidgetConfig

class WidgetConfigWatch : public QObject {
    Q_OBJECT
    Q_PROPERTY(QStringList visible READ visible NOTIFY changed)
public:
    explicit WidgetConfigWatch(QObject *parent = nullptr);
    QStringList visible() const { return m_visible; }
    Q_INVOKABLE bool hide(const QString &id) { return WidgetConfig::setVisible(m_path, id, false); }
signals:
    void changed();
private:
    void reload();
    void rewatch();
    QString m_path;
    QStringList m_visible;
    QFileSystemWatcher m_watch;
    QTimer m_debounce;
};
