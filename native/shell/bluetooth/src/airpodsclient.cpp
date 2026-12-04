// SPDX-License-Identifier: AGPL-3.0-or-later
#include "airpodsclient.h"

#include "airpodsbus.h"
#include "dbusutil.h"

AirPodsClient::AirPodsClient(const QDBusConnection &bus, QObject *parent)
    : QObject(parent), m_bus(bus), m_watcher(AirPodsBus::service(), bus, QDBusServiceWatcher::WatchForOwnerChange) {
    connect(&m_watcher, &QDBusServiceWatcher::serviceRegistered, this, [this] { fetch(); });
    connect(&m_watcher, &QDBusServiceWatcher::serviceUnregistered, this, [this] {
        m_available = false;
        m_s.clear();
        emit changed();
    });
}

void AirPodsClient::start() {
    if (!m_bus.isConnected()) return;
    m_bus.connect(AirPodsBus::service(), AirPodsBus::path(), AirPodsBus::iface(), QStringLiteral("StateChanged"), this,
                  SLOT(onStateChanged(QVariantMap)));
    fetch();
}

void AirPodsClient::fetch() {
    dbusutil::call(m_bus, AirPodsBus::service(), AirPodsBus::path(), AirPodsBus::iface(), QStringLiteral("GetState"), {}, this,
                   [this](const QDBusMessage &r) {
                       if (dbusutil::isError(r)) {
                           if (m_available) { m_available = false; emit changed(); }
                           return;
                       }
                       m_available = true;
                       applyState(dbusutil::toMap(r.arguments().value(0)));
                   });
}

void AirPodsClient::onStateChanged(const QVariantMap &s) {
    m_available = true;
    applyState(s);
}

void AirPodsClient::applyState(const QVariantMap &raw) {
    QVariantMap s;
    for (auto it = raw.cbegin(); it != raw.cend(); ++it) s.insert(it.key(), dbusutil::unwrap(it.value()));
    const QVariant modes = s.value(QStringLiteral("modes"));
    if (modes.metaType() == QMetaType::fromType<QDBusArgument>()) s[QStringLiteral("modes")] = qdbus_cast<QStringList>(modes.value<QDBusArgument>());
    const QString oldError = m_s.value(QStringLiteral("error")).toString(), newError = s.value(QStringLiteral("error")).toString();
    const bool wasPresent = present();
    const QString oldMode = mode();
    if (!m_available && !raw.isEmpty() && !m_bus.isConnected()) m_available = true;  // a screen fed by hand
    m_s = s;
    emit changed();
    if (!newError.isEmpty() && newError != oldError) setError(newError);
    if (present() && !wasPresent) emit announcement(tr("%1 connected").arg(name()));
    else if (!present() && wasPresent) emit announcement(tr("AirPods disconnected"));
    else if (!mode().isEmpty() && oldMode != mode()) emit announcement(tr("Noise control: %1").arg(modeLabel(mode())));
}

void AirPodsClient::callEngine(const QString &method, const QVariant &arg, const QString &okText) {
    clearError();
    if (!m_bus.isConnected()) {
        setError(tr("The AirPods engine is not running."));
        return;
    }
    dbusutil::call(m_bus, AirPodsBus::service(), AirPodsBus::path(), AirPodsBus::iface(), method,
                   arg.isValid() ? QVariantList{arg} : QVariantList{}, this,
                   [this, okText](const QDBusMessage &r) {
                       if (dbusutil::isError(r)) {
                           setError(r.errorMessage().isEmpty() ? tr("The AirPods engine did not answer.") : r.errorMessage());
                           return;
                       }
                       if (!okText.isEmpty()) emit announcement(okText);
                   });
}

void AirPodsClient::setMode(const QString &m) { callEngine(QStringLiteral("SetNoiseMode"), m, QString()); }
void AirPodsClient::setConversation(bool on) {
    callEngine(QStringLiteral("SetConversationalAwareness"), on, on ? tr("Conversation awareness on") : tr("Conversation awareness off"));
}
void AirPodsClient::setAutoPause(bool on) {
    callEngine(QStringLiteral("SetAutoPause"), on, on ? tr("Pause when a pod is taken out: on") : tr("Pause when a pod is taken out: off"));
}
void AirPodsClient::retry() { callEngine(QStringLiteral("Retry"), QVariant(), tr("Trying the AirPods again")); }
void AirPodsClient::rename(const QString &n) { callEngine(QStringLiteral("Rename"), n.trimmed(), tr("Renamed to %1").arg(n.trimmed())); }

void AirPodsClient::setError(const QString &e) {
    if (m_error == e) return;
    m_error = e;
    emit errorChanged();
    if (!e.isEmpty()) emit announcement(e);
}
void AirPodsClient::clearError() { setError(QString()); }

QString AirPodsClient::modeLabel(const QString &m) {
    if (m == QLatin1String("off")) return tr("Off");
    if (m == QLatin1String("anc")) return tr("Noise cancellation");
    if (m == QLatin1String("transparency")) return tr("Transparency");
    if (m == QLatin1String("adaptive")) return tr("Adaptive");
    return tr("Unknown");
}

QString AirPodsClient::batteryWords(int level, bool charging) {
    if (level < 0) return tr("unknown");
    return charging ? tr("%1 percent, charging").arg(level) : tr("%1 percent").arg(level);
}
