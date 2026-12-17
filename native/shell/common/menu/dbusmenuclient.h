// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QDBusConnection>
#include <QDBusMessage>
#include <QDBusPendingCallWatcher>
#include <QObject>
#include <QTimer>
#include <QVariant>

#include "menumodel.h"

class DBusMenuClient : public QObject {
    Q_OBJECT
public:
    explicit DBusMenuClient(const QDBusConnection &bus, const QString &service = QString(),
                            const QString &path = QString(), QObject *parent = nullptr);
    ~DBusMenuClient() override;

    QDBusConnection connection() const { return m_bus; }
    QString service() const { return m_service; }
    QString path() const { return m_path; }
    MenuModel *model() const { return m_model; }

    void getLayout(int parentId = 0, int recursionDepth = 1, const QStringList &propertyNames = QStringList());
    void GetLayout(int parentId = 0, int recursionDepth = 1, const QStringList &propertyNames = QStringList()) { getLayout(parentId, recursionDepth, propertyNames); }
    void requestLayout(int parentId = 0, int recursionDepth = 1, const QStringList &propertyNames = QStringList()) { getLayout(parentId, recursionDepth, propertyNames); }
    void refresh() { getLayout(0, 1, QStringList()); }

    void getGroupProperties(const QList<int> &ids, const QStringList &propertyNames = QStringList());
    void GetGroupProperties(const QList<int> &ids, const QStringList &propertyNames = QStringList()) { getGroupProperties(ids, propertyNames); }

    void aboutToShow(int parentId = 0);
    void AboutToShow(int parentId = 0) { aboutToShow(parentId); }

    void sendEvent(int id, const QString &eventId, const QVariant &data = QVariant(), uint timestamp = 0);
    void Event(int id, const QString &eventId, const QVariant &data = QVariant(), uint timestamp = 0) { sendEvent(id, eventId, data, timestamp); }
    void event(int id, const QString &eventId, const QVariant &data = QVariant(), uint timestamp = 0) { sendEvent(id, eventId, data, timestamp); }

signals:
    void layoutUpdated(uint revision, int parent);
    void itemsPropertiesUpdated();
    void modelChanged();
    void aboutToShowFinished(int parentId, bool needUpdate);
    void staleLayoutReady(int parentId);
    void refreshCoalesced();

private slots:
    void onGetLayoutReply(const QDBusPendingCall &pc, int parentId);
    void onGroupPropsReply(const QDBusPendingCall &pc);
    void onAboutToShowReply(const QDBusPendingCall &pc, int parentId);
    void onEventReply(QDBusPendingCallWatcher *w);
    void onLayoutUpdatedMsg(const QDBusMessage &m);
    void onItemsPropsMsg(const QDBusMessage &m);
    void coalesceTimeout();

private:
    void scheduleCoalescedRefresh(int parent, uint revision);

    QDBusConnection m_bus;
    QString m_service;
    QString m_path;
    MenuModel *m_model = nullptr;
    QTimer *m_aboutTimer = nullptr;
    int m_aboutParent = 0;
    bool m_aboutTimedOut = false;
    QTimer *m_coalesceTimer = nullptr;
    int m_pendingParent = 0;
    uint m_pendingRevision = 0;
    static constexpr const char *IFACE = "com.canonical.dbusmenu";
};
