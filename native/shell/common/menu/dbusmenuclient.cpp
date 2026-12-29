// SPDX-License-Identifier: AGPL-3.0-or-later
#include "dbusmenuclient.h"

#include <QDBusVariant>
#include <QDBusMetaType>

DBusMenuClient::DBusMenuClient(const QDBusConnection &bus, const QString &service, const QString &path, QObject *parent)
    : QObject(parent), m_bus(bus) {
    registerDBusMenuTypes();
    m_service = service.isEmpty() ? QStringLiteral("com.example.dbusmenu") : service;
    m_path = path.isEmpty() ? QStringLiteral("/com/example/dbusmenu") : path;
    m_model = new MenuModel(this);

    m_coalesceTimer = new QTimer(this);
    m_coalesceTimer->setSingleShot(true);
    connect(m_coalesceTimer, &QTimer::timeout, this, &DBusMenuClient::coalesceTimeout);

    // subscribe to signals
    m_bus.connect(m_service, m_path, QLatin1String(IFACE), QStringLiteral("LayoutUpdated"), this,
                  SLOT(onLayoutUpdatedMsg(QDBusMessage)));
    m_bus.connect(m_service, m_path, QLatin1String(IFACE), QStringLiteral("ItemsPropertiesUpdated"), this,
                  SLOT(onItemsPropsMsg(QDBusMessage)));
}

DBusMenuClient::~DBusMenuClient() = default;

void DBusMenuClient::getLayout(int parentId, int recursionDepth, const QStringList &propertyNames) {
    QDBusMessage msg = QDBusMessage::createMethodCall(m_service, m_path, QLatin1String(IFACE), QStringLiteral("GetLayout"));
    msg.setArguments({parentId, recursionDepth, propertyNames});
    QDBusPendingCall pc = m_bus.asyncCall(msg, MenuCaps::GetLayoutTimeoutMs);
    auto *w = new QDBusPendingCallWatcher(pc, this);
    connect(w, &QDBusPendingCallWatcher::finished, this, [this, w, parentId, pc]() {
        w->deleteLater();
        onGetLayoutReply(pc, parentId);
    });
}

void DBusMenuClient::onGetLayoutReply(const QDBusPendingCall &pc, int parentId) {
    QDBusMessage reply = pc.reply();
    if (reply.type() != QDBusMessage::ReplyMessage) return;
    const QList<QVariant> args = reply.arguments();
    if (args.size() < 2 || reply.signature() != QLatin1String("u(ia{sv}av)")) return;  // not a menu
    uint revision = args.value(0).toUInt();
    const QDBusArgument &arg = args.value(1).value<QDBusArgument>();
    MenuLayoutItem item;
    arg >> item;
    int pid = parentId;
    if (item.id != 0 && item.id == parentId) pid = item.id;
    // if layout root id differs, use parentId passed
    if (m_model->applyLayout(pid, item, revision)) {
        emit layoutUpdated(revision, pid);
        emit modelChanged();
    }
}

void DBusMenuClient::getGroupProperties(const QList<int> &ids, const QStringList &propertyNames) {
    QVariantList idVars;
    for (int id : ids) idVars.append(id);
    QDBusMessage msg = QDBusMessage::createMethodCall(m_service, m_path, QLatin1String(IFACE), QStringLiteral("GetGroupProperties"));
    msg.setArguments({idVars, propertyNames});
    QDBusPendingCall pc = m_bus.asyncCall(msg, MenuCaps::GetLayoutTimeoutMs);
    auto *w = new QDBusPendingCallWatcher(pc, this);
    connect(w, &QDBusPendingCallWatcher::finished, this, [this, w, pc]() {
        w->deleteLater();
        onGroupPropsReply(pc);
    });
}

void DBusMenuClient::onGroupPropsReply(const QDBusPendingCall &pc) {
    QDBusMessage reply = pc.reply();
    if (reply.type() != QDBusMessage::ReplyMessage) return;
    const QList<QVariant> args = reply.arguments();
    if (args.isEmpty() || !reply.signature().startsWith(QLatin1String("a(ia{sv})"))) return;
    QDBusArgument arr = args.value(0).value<QDBusArgument>();
    arr.beginArray();
    while (!arr.atEnd()) {
        arr.beginStructure();
        int id = 0;
        QVariantMap props;
        arr >> id >> props;
        arr.endStructure();
        m_model->applyProperties(id, props);
    }
    arr.endArray();
    emit itemsPropertiesUpdated();
    emit modelChanged();
}

void DBusMenuClient::aboutToShow(int parentId) {
    m_aboutParent = parentId;
    m_aboutTimedOut = false;
    if (m_aboutTimer) { m_aboutTimer->stop(); m_aboutTimer->deleteLater(); }
    m_aboutTimer = new QTimer(this);
    m_aboutTimer->setSingleShot(true);
    connect(m_aboutTimer, &QTimer::timeout, this, [this, parentId]() {
        m_aboutTimedOut = true;
        emit staleLayoutReady(parentId);
    });
    m_aboutTimer->start(MenuCaps::AboutToShowTimeoutMs);

    QDBusMessage msg = QDBusMessage::createMethodCall(m_service, m_path, QLatin1String(IFACE), QStringLiteral("AboutToShow"));
    msg.setArguments({parentId});
    QDBusPendingCall pc = m_bus.asyncCall(msg, MenuCaps::AboutToShowTimeoutMs);
    auto *w = new QDBusPendingCallWatcher(pc, this);
    connect(w, &QDBusPendingCallWatcher::finished, this, [this, w, parentId, pc]() {
        w->deleteLater();
        onAboutToShowReply(pc, parentId);
    });
}

void DBusMenuClient::onAboutToShowReply(const QDBusPendingCall &pc, int parentId) {
    QDBusMessage reply = pc.reply();
    if (m_aboutTimer) { m_aboutTimer->stop(); m_aboutTimer->deleteLater(); m_aboutTimer = nullptr; }
    if (reply.type() != QDBusMessage::ReplyMessage) return;
    const QList<QVariant> args = reply.arguments();
    bool needUpdate = args.isEmpty() ? true : args.value(0).toBool();
    emit aboutToShowFinished(parentId, needUpdate);
    if (needUpdate) getLayout(parentId, -1, QStringList());
}

void DBusMenuClient::sendEvent(int id, const QString &eventId, const QVariant &data, uint timestamp) {
    QDBusMessage msg = QDBusMessage::createMethodCall(m_service, m_path, QLatin1String(IFACE), QStringLiteral("Event"));
    // The data is a D-Bus variant ("v"): a bare string makes the signature "issu", which no toolkit answers to.
    const QDBusVariant d(data.isValid() ? data : QVariant(QString()));
    msg.setArguments({id, eventId, QVariant::fromValue(d), timestamp});
    QDBusPendingCall pc = m_bus.asyncCall(msg, MenuCaps::EventTimeoutMs);
    auto *w = new QDBusPendingCallWatcher(pc, this);
    connect(w, &QDBusPendingCallWatcher::finished, this, [this, w]() {
        onEventReply(w);
    });
}

void DBusMenuClient::onEventReply(QDBusPendingCallWatcher *w) {
    w->deleteLater();
}

void DBusMenuClient::onLayoutUpdatedMsg(const QDBusMessage &m) {
    const QList<QVariant> args = m.arguments();
    uint revision = args.isEmpty() ? 0 : args.value(0).toUInt();
    int parent = args.size() > 1 ? args.value(1).toInt() : 0;
    scheduleCoalescedRefresh(parent, revision);
}

void DBusMenuClient::onItemsPropsMsg(const QDBusMessage &m) {
    const QList<QVariant> args = m.arguments();
    // args[0]: array of (id, dict); args[1]: removed ids
    if (args.isEmpty() || !m.signature().startsWith(QLatin1String("a(ia{sv})"))) return;
    QDBusArgument arr = args.value(0).value<QDBusArgument>();
    arr.beginArray();
    while (!arr.atEnd()) {
        arr.beginStructure();
        int id = 0;
        QVariantMap props;
        arr >> id >> props;
        arr.endStructure();
        m_model->applyProperties(id, props);
    }
    arr.endArray();
    emit itemsPropertiesUpdated();
    emit modelChanged();
}

void DBusMenuClient::scheduleCoalescedRefresh(int parent, uint revision) {
    // Two different parents inside one pause: ask for the whole menu once.
    m_pendingParent = m_coalesceTimer->isActive() && parent != m_pendingParent ? 0 : parent;
    if (revision >= m_pendingRevision) m_pendingRevision = revision;
    if (!m_coalesceTimer->isActive()) m_coalesceTimer->start(250);
}

void DBusMenuClient::coalesceTimeout() {
    int p = m_pendingParent;
    uint r = m_pendingRevision;
    m_pendingRevision = 0;
    getLayout(p, -1, QStringList());
    emit refreshCoalesced();
}
