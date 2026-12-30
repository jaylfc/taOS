// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QDBusConnection>
#include <QFileSystemWatcher>
#include <QObject>
#include <QTimer>
#include <QVariant>

namespace TaosSettings {

// The window frame choice, stored in auroraerc ([taos] group, keys `style` and `hideInactive`), exactly as
// native/kwin/decoration/taos reads it. Written atomically (temp file, then rename); every other line stays.
class FrameSettings : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString style READ style NOTIFY changed)
    Q_PROPERTY(bool hideInactive READ hideInactive NOTIFY changed)
    Q_PROPERTY(QString errorText READ errorText NOTIFY changed)
    Q_PROPERTY(bool kwinPresent READ kwinPresent NOTIFY changed)
    Q_PROPERTY(QString noteText READ noteText NOTIFY changed)
public:
    static QString defaultPath();   // $TAOS_FRAME_CONFIG, else $XDG_CONFIG_HOME/auroraerc
    explicit FrameSettings(const QString &path = defaultPath(), const QString &busAddress = QString(), bool watch = true, QObject *parent = nullptr);
    QString style() const { return m_style; }
    bool hideInactive() const { return m_hideInactive; }
    QString errorText() const { return m_error; }
    bool kwinPresent() const { return m_kwinPresent; }
    QString noteText() const { return m_kwinPresent ? QString() : tr("Counts from the next sign-in."); }
    // key: style (islands, glass) or hideInactive. False for a bad key or value, or a write error.
    Q_INVOKABLE bool set(const QString &key, const QVariant &value);
    void reload();
signals:
    void changed();
private:
    void rewatch();
    bool writeFile(const QHash<QString, QString> &updates);
    bool kwinOnBus() const;
    void reconfigureKWin();
    QString m_path, m_busAddress, m_error;
    bool m_watch = true;
    QString m_style = QStringLiteral("islands");
    bool m_hideInactive = false;
    bool m_exists = false;
    bool m_kwinPresent = false;
    QFileSystemWatcher m_watcher;
    QTimer m_debounce;
};

} // namespace TaosSettings
