// SPDX-License-Identifier: AGPL-3.0-or-later
// The `oled` key of ~/.config/taos/power.json: whether the screen is an OLED one, so the
// clock, date, counts and the words at the beams are drawn only for a moment after movement. The saver reads it at start and watches
// it; a missing or unreadable file reads as on. The key is a bool, set with `taos-power set oled on|off`.
// Also the `beam_*` keys of the same file: which orbs with beams are drawn. A key that is missing or not understood is
// not in beams(), so the scene keeps its own default for it.
#pragma once
#include <QFileSystemWatcher>
#include <QObject>
#include <QString>
#include <QVariantMap>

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
    // As options.beams of scenes/neurons/beams.mjs: { cpu: "one", "cores" or "off", gpu, ram, disk, net, core: bool }.
    QVariantMap beams() const { return m_beams; }

Q_SIGNALS:
    void oledChanged(bool oled);
    void beamsChanged(const QVariantMap &beams);

private:
    void changed();
    QVariantMap readBeams() const;

    QString m_path;
    QFileSystemWatcher m_watcher;
    bool m_last = true;
    QVariantMap m_beams;
};

} // namespace saver
