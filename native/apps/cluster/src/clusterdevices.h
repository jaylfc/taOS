// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The engine of the native Cluster app's Devices page. It reads the paired
// devices and, for the one that is open, the rights the controller lists.
// A switch shows that answer: nothing is flipped locally, a late answer for a
// device that is no longer open is dropped, and a failed save leaves the
// previous answer in place.
#include <QJsonArray>
#include <QJsonObject>
#include <QObject>
#include <QPointer>
#include <QVariantList>
#include <QVariantMap>

#include "taosqt/client.h"
#include "taosqt/session.h"

namespace Taos::Apps {

class ClusterDevices : public QObject
{
    Q_OBJECT
    Q_PROPERTY(Taos::Session *session READ session WRITE setSession NOTIFY sessionChanged)
    Q_PROPERTY(bool running READ running WRITE setRunning NOTIFY runningChanged)
    Q_PROPERTY(bool windowActive READ windowActive WRITE setWindowActive NOTIFY windowActiveChanged)
    Q_PROPERTY(bool loaded READ loaded NOTIFY stateChanged)
    Q_PROPERTY(bool loading READ loading NOTIFY stateChanged)
    Q_PROPERTY(QString errorText READ errorText NOTIFY stateChanged)
    Q_PROPERTY(QString errorKind READ errorKind NOTIFY stateChanged)
    Q_PROPERTY(int count READ count NOTIFY devicesChanged)
    Q_PROPERTY(QVariantList devices READ devices NOTIFY devicesChanged)
    Q_PROPERTY(QVariantList groups READ groups NOTIFY devicesChanged)
    Q_PROPERTY(QString selectedId READ selectedId NOTIFY selectionChanged)
    Q_PROPERTY(QVariantList rights READ rights NOTIFY rightsChanged)
    Q_PROPERTY(QString rightsState READ rightsState NOTIFY rightsChanged)
    Q_PROPERTY(QString rightsError READ rightsError NOTIFY rightsChanged)
    Q_PROPERTY(bool busy READ busy NOTIFY busyChanged)
    Q_PROPERTY(QString busyRight READ busyRight NOTIFY busyChanged)

public:
    explicit ClusterDevices(QObject *parent = nullptr);
    void setClientForTest(Taos::Client *c) { m_client = c; }

    /// Words for a unix-seconds last_seen, measured at `nowMs`. 0 or a missing
    /// time is "never". Under a minute, including a clock that is slightly ahead, is "just now".
    static QString seenWordsAt(double unixSeconds, qint64 nowMs);
    /// The platform in words. An unknown platform is returned as the controller sent it.
    /// An empty one is "Unknown platform".
    static QString kindWords(const QString &platform);
    /// A theme hue for the round mark. Red is never one of them: red means blocked.
    static QString kindHue(const QString &platform);
    /// The web DeviceRights label, or empty when that screen has no words for the right.
    static QString rightLabel(const QString &right);
    /// The web explaining line, or empty when there is none.
    static QString rightHint(const QString &right);

    Taos::Session *session() const { return m_session; }
    void setSession(Taos::Session *s);
    bool running() const { return m_running; }
    void setRunning(bool on);
    bool windowActive() const { return m_windowActive; }
    void setWindowActive(bool on);
    bool loaded() const { return m_loaded; }
    bool loading() const { return m_loading; }
    QString errorText() const { return m_errorText; }
    QString errorKind() const { return m_errorKind; }
    int count() const { return m_devices.size(); }
    QVariantList devices() const { return m_devices; }
    QVariantList groups() const;
    QString selectedId() const { return m_selected; }
    QVariantList rights() const { return m_rights; }
    QString rightsState() const { return m_rightsState; }
    QString rightsError() const { return m_rightsError; }
    bool busy() const { return m_busy; }
    QString busyRight() const { return m_busyRight; }

    Q_INVOKABLE QString seenWords(double unixSeconds, double nowMs) const;
    Q_INVOKABLE QVariantMap device(const QString &id) const;
    Q_INVOKABLE bool rightOn(const QString &right) const;
    Q_INVOKABLE void select(const QString &id);
    Q_INVOKABLE void setRight(const QString &right, bool enabled);
    Q_INVOKABLE void refresh();

Q_SIGNALS:
    void sessionChanged();
    void runningChanged();
    void windowActiveChanged();
    void stateChanged();
    void devicesChanged();
    void selectionChanged();
    void rightsChanged();
    void busyChanged();

private:
    Taos::Client *client() const;
    void loadList();
    void failList(const Taos::Error &e);
    void applyList(const QJsonValue &value);
    void loadRights();
    void applyRights(const QJsonObject &view);
    void setRightsProblem(const QString &state, const QString &text);
    static QVariantMap deviceFrom(const QJsonObject &o);
    static QVariantList labelledRights(const QJsonArray &rows, bool *understood);
    void onPersonChanged();

    QPointer<Taos::Client> m_client;
    QPointer<Taos::Session> m_session;
    bool m_running = false;
    bool m_windowActive = false;
    bool m_loaded = false;
    bool m_loading = false;
    bool m_busy = false;
    QString m_errorText, m_errorKind, m_selected, m_rightsState, m_rightsError, m_busyRight;
    QVariantList m_devices, m_rights;
    int m_listGen = 0;
    int m_rightsGen = 0;
    int m_saveGen = 0;
};

void registerClusterQmlTypes();

} // namespace Taos::Apps
