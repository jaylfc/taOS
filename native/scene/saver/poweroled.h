// SPDX-License-Identifier: AGPL-3.0-or-later
// The `oled` key of ~/.config/taos/power.json (commit 3, tsk-mkyz5b): whether the screen is an OLED one, so the
// clock, date, counts and ring are drawn only for a moment after movement. The saver reads it at start and watches
// it; a missing or unreadable file reads as on. The key is a bool, set with `taos-power set oled on|off`.
#pragma once
#include <QFileSystemWatcher>
#include <QObject>
#include <QString>

namespace saver {

class PowerOled : public QObject {
    Q_OBJECT
public:
    explicit PowerOled(QObject *parent = nullptr);
    // The path of the settings file: $TAOS_POWER_CONFIG, else $XDG_CONFIG_HOME/taos/power.json.
    static QString defaultPath();
    // Read the key now. A missing or unreadable file, or a value that is not a bool, reads as on (true).
    bool read() const;
    // Watch the file and its folder, then read: oled() holds from here on, oledChanged says every change.
    void start();
    bool oled() const { return m_last; }

Q_SIGNALS:
    void oledChanged(bool oled);

private:
    void changed();

    QString m_path;
    QFileSystemWatcher m_watcher;
    bool m_last = true;
};

} // namespace saver
