// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The person's toast settings: ~/.config/taos/notifications.json (or $TAOS_TOASTS_CONFIG). taos-toasts owns the
// meaning of the file; Settings > Notifications and `taos-toasts set` change it, and a running taos-toasts follows
// the file live. Keys this class does not know are kept on every write.
//
//   position    top-right | top-left | bottom-right | bottom-left   (default top-right)
//   timeout     seconds a toast stays, 2 to 60                       (default 6)
//   maxVisible  toasts on screen at once, 1 to 8                     (default 4)
//   dnd         Do Not Disturb: nothing pops up (critical ones still do); the history keeps everything
//   muted       app keys whose notifications never pop up (they are still kept in the history)
//   outputs     primary | all                                        (default primary)
//   apps        {app key: name} of every app that has notified, written by taos-toasts, read by Settings
#include <QFileSystemWatcher>
#include <QJsonObject>
#include <QObject>
#include <QStringList>
#include <QTimer>
#include <QVariant>

class ToastSettings : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString position READ position NOTIFY changed)
    Q_PROPERTY(int timeout READ timeout NOTIFY changed)
    Q_PROPERTY(int maxVisible READ maxVisible NOTIFY changed)
    Q_PROPERTY(bool dnd READ dnd NOTIFY changed)
    Q_PROPERTY(QStringList muted READ muted NOTIFY changed)
    Q_PROPERTY(QString outputs READ outputs NOTIFY changed)
    Q_PROPERTY(QVariantList apps READ apps NOTIFY changed)
    Q_PROPERTY(QString errorText READ errorText NOTIFY changed)
public:
    static QString defaultPath();
    static QStringList keys();
    explicit ToastSettings(const QString &path = defaultPath(), bool watch = true, QObject *parent = nullptr);

    QString path() const { return m_path; }
    QString position() const;
    int timeout() const;
    int maxVisible() const;
    bool dnd() const;
    QStringList muted() const;
    bool isMuted(const QString &appKey) const { return muted().contains(appKey); }
    QString outputs() const;
    /// [{key, name, muted}] sorted by name: what Settings lists.
    QVariantList apps() const;
    QString errorText() const { return m_error; }

    /// key: position, timeout, maxVisible, dnd, outputs. False (errorText says why) for an unknown key, a value
    /// out of range, or a write that failed.
    Q_INVOKABLE bool set(const QString &key, const QVariant &value);
    Q_INVOKABLE bool setMuted(const QString &appKey, bool muted);
    /// Remember an app the first time it notifies (no write when it is already known).
    bool noteApp(const QString &appKey, const QString &name);
    /// The value of one key as text (the CLI's `get`).
    QString valueText(const QString &key) const;
    void reload();

Q_SIGNALS:
    void changed();

private:
    bool merge(const QJsonObject &patch);
    void rewatch();
    QString m_path, m_error;
    QJsonObject m_obj;
    QFileSystemWatcher m_watch;
    QTimer m_debounce;
};
