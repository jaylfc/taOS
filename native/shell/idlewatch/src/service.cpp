// SPDX-License-Identifier: AGPL-3.0-or-later
#include "service.h"

#include <QDBusConnectionInterface>
#include <QDBusError>
#include <QJsonDocument>
#include <QTimer>

using namespace Qt::StringLiterals;

namespace Taos::IdleWatch {

static const QString kName = u"org.taos.IdleWatch"_s;
static const QString kPath = u"/org/taos/IdleWatch"_s;

InhibitorFeed::InhibitorFeed(BlockerList *list, QObject *parent)
    : QObject(parent), m_list(list)
{
}

void InhibitorFeed::setInhibitors(const QVariantList &rows)
{
    m_list->setWaylandInhibitors(rows);
}

Service::Service(BlockerList *list, IdleState *idle, LogindSource *logind, QObject *parent)
    : QObject(parent), m_list(list), m_idle(idle), m_logind(logind)
{
    new ServiceAdaptor(this);
}

bool Service::start(const QDBusConnection &bus, QString *error)
{
    QDBusConnection c = bus;
    if (!c.isConnected()) {
        if (error) *error = u"no session bus"_s;
        return false;
    }
    if (!c.registerObject(kPath, this, QDBusConnection::ExportAdaptors)) {
        if (error) *error = u"cannot register %1"_s.arg(kPath);
        return false;
    }
    const auto reply = c.interface()->registerService(
        kName, QDBusConnectionInterface::DontQueueService,
        QDBusConnectionInterface::DontAllowReplacement);
    if (!reply.isValid() || reply.value() != QDBusConnectionInterface::ServiceRegistered) {
        c.unregisterObject(kPath);
        if (error) *error = u"%1 is already owned by another service"_s.arg(kName);
        return false;
    }
    return true;
}

QVariantMap Service::status() const
{
    QJsonObject o = m_list->reportJson();
    QVariantMap m;
    const QJsonDocument doc{o};
    // Convert the report to a QVariantMap for D-Bus (a(a{sv}) shape).
    QJsonObject round = QJsonDocument::fromJson(doc.toJson()).object();
    for (auto it = round.begin(); it != round.end(); ++it)
        m.insert(it.key(), it.value().toVariant());
    return m;
}

QString Service::statusJson() const
{
    return QString::fromUtf8(QJsonDocument(m_list->reportJson()).toJson());
}

QVariantList Service::blockers() const
{
    return m_list->blockers();
}

QString Service::idleState() const
{
    return m_idle ? m_idle->stateName() : QStringLiteral("unknown");
}

bool Service::screenStaysOn() const
{
    return m_list->screenStaysOn();
}

void Service::setAppsAllowed(bool allowed)
{
    m_list->setAppsAllowed(allowed);
    emit statusChanged();
}

bool Service::appsAllowed() const
{
    return m_list->ignoreSettings().appsAllowed;
}

void Service::ignoreApp(const QString &appKey)
{
    m_list->setAppIgnored(appKey, true);
    emit statusChanged();
}

void Service::removeIgnoredApp(const QString &appKey)
{
    m_list->setAppIgnored(appKey, false);
    emit statusChanged();
}

QStringList Service::ignoredApps() const
{
    return m_list->ignoreSettings().ignoredApps;
}

void Service::feedInhibitors(const QVariantList &rows)
{
    m_list->setWaylandInhibitors(rows);
    emit statusChanged();
}

ServiceAdaptor::ServiceAdaptor(Service *svc) : QDBusAbstractAdaptor(svc), m_svc(svc)
{
}

QVariantMap ServiceAdaptor::status() { return m_svc->status(); }
QString ServiceAdaptor::statusJson() { return m_svc->statusJson(); }
QVariantList ServiceAdaptor::blockers() { return m_svc->blockers(); }
QString ServiceAdaptor::idleState() { return m_svc->idleState(); }
bool ServiceAdaptor::screenStaysOn() { return m_svc->screenStaysOn(); }
void ServiceAdaptor::setAppsAllowed(bool allowed) { m_svc->setAppsAllowed(allowed); }
bool ServiceAdaptor::appsAllowed() { return m_svc->appsAllowed(); }
void ServiceAdaptor::ignoreApp(const QString &k) { m_svc->ignoreApp(k); }
void ServiceAdaptor::removeIgnoredApp(const QString &k) { m_svc->removeIgnoredApp(k); }
QStringList ServiceAdaptor::ignoredApps() { return m_svc->ignoredApps(); }
void ServiceAdaptor::feedInhibitors(const QVariantList &rows) { m_svc->feedInhibitors(rows); }

}  // namespace Taos::IdleWatch
