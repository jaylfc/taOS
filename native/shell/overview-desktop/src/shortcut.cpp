// SPDX-License-Identifier: AGPL-3.0-or-later
#include "shortcut.h"

#include <QDBusConnection>
#include <QDBusConnectionInterface>
#include <QDBusMessage>
#include <QDBusObjectPath>
#include <QDBusReply>

static const QString kService = QStringLiteral("org.kde.kglobalaccel");
static const QString kPath = QStringLiteral("/kglobalaccel");
static const QString kIface = QStringLiteral("org.kde.KGlobalAccel");
static const QString kComponent = QStringLiteral("taos-overview-desktop");
static const QString kAction = QStringLiteral("toggle");

GlobalShortcut::GlobalShortcut(QObject *parent) : QObject(parent) {}

QStringList GlobalShortcut::actionId() {
    // component id, action id, component's friendly name, action's friendly name
    return {kComponent, kAction, QStringLiteral("taOS desktop"), QStringLiteral("taOS: switch between icons and the overview")};
}

bool GlobalShortcut::registerKey(QString *error) {
    QDBusConnection bus = QDBusConnection::sessionBus();
    if (!bus.isConnected() || !bus.interface() || !bus.interface()->isServiceRegistered(kService)) {
        if (error) *error = QStringLiteral("no global shortcut service on the session bus");
        return false;
    }
    auto call = [&](const QString &method, const QVariantList &args) {
        QDBusMessage m = QDBusMessage::createMethodCall(kService, kPath, kIface, method);
        m.setArguments(args);
        return bus.call(m, QDBus::Block, 5000);
    };
    const QStringList id = actionId();
    QDBusMessage r = call(QStringLiteral("doRegister"), {id});
    if (r.type() == QDBusMessage::ErrorMessage) { if (error) *error = r.errorMessage(); return false; }
    const QList<int> keys{kDefaultKey};
    // The default, then the active key: a key the person chose earlier is kept (the service loads it).
    call(QStringLiteral("setShortcut"), {id, QVariant::fromValue(keys), uint(1)});   // IsDefault
    r = call(QStringLiteral("setShortcut"), {id, QVariant::fromValue(keys), uint(2)});   // SetPresent
    if (r.type() == QDBusMessage::ErrorMessage) { if (error) *error = r.errorMessage(); return false; }
    QDBusReply<QDBusObjectPath> comp = bus.call(QDBusMessage::createMethodCall(kService, kPath, kIface, QStringLiteral("getComponent"))
                                                    << kComponent, QDBus::Block, 5000);
    if (!comp.isValid()) { if (error) *error = comp.error().message(); return false; }
    m_ok = bus.connect(kService, comp.value().path(), QStringLiteral("org.kde.kglobalaccel.Component"),
                       QStringLiteral("globalShortcutPressed"), this, SLOT(onPressed(QString,QString,qlonglong)));
    if (!m_ok && error) *error = QStringLiteral("cannot listen for the key");
    return m_ok;
}

GlobalShortcut::~GlobalShortcut() {
    if (!m_ok) return;
    // Mark the action inactive (not forgotten): the key stays reserved and comes back on the next start.
    QDBusMessage m = QDBusMessage::createMethodCall(kService, kPath, kIface, QStringLiteral("setInactive"));
    m.setArguments({actionId()});
    QDBusConnection::sessionBus().call(m, QDBus::NoBlock);
}

void GlobalShortcut::onPressed(const QString &component, const QString &action, qlonglong) {
    if (component == kComponent && action == kAction) emit pressed();
}
