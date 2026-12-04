// SPDX-License-Identifier: AGPL-3.0-or-later
#include "airpodsservice.h"

#include <QCryptographicHash>
#include <QDir>
#include <QFileInfo>
#include <QSettings>
#include <QStandardPaths>

#include "bluezclient.h"
#include "mediapauser.h"
#include "pulsebackend.h"

using namespace Aap;

namespace {
QString phaseName(AapSession::Phase p) {
    switch (p) {
    case AapSession::Phase::Connecting: return QStringLiteral("connecting");
    case AapSession::Phase::Starting: return QStringLiteral("starting");
    case AapSession::Phase::Ready: return QStringLiteral("ready");
    case AapSession::Phase::Failed: return QStringLiteral("failed");
    case AapSession::Phase::Idle: break;
    }
    return {};
}
// The plugin's own data folder (the host passes it); never a file in the OS's or the person's config.
QString defaultSettingsPath() {
    const QString data = qEnvironmentVariable("TAOS_PLUGIN_DATA");
    return (data.isEmpty() ? QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation) + QStringLiteral("/taos/plugin-data/org.taos.airpods")
                           : data) + QStringLiteral("/airpods.conf");
}
const char *kAapUuid = "74ec2172-0bad-4d01-8f77-997b2be0722a";
}  // namespace

AirPodsService::AirPodsService(const Options &o, QObject *parent) : QObject(parent), m_o(o) {
    if (m_o.settingsPath.isEmpty()) m_o.settingsPath = defaultSettingsPath();
    if (m_o.busName.isEmpty()) m_o.busName = qEnvironmentVariable("TAOS_PLUGIN_BUS_NAME");
    if (m_o.busName.isEmpty()) m_o.busName = PluginApi::engineBusName(QStringLiteral("org.taos.airpods"));
    if (m_o.matcher.isEmpty()) m_o.matcher = manifestMatcher();
    m_autoPause = QSettings(m_o.settingsPath, QSettings::IniFormat).value(QStringLiteral("autoPause"), false).toBool();
    m_audio = m_o.audio;
    if (!m_audio) {
        m_ownAudio = std::make_unique<PulseBackend>();
        m_audio = m_ownAudio.get();
    }
    m_bluez = std::make_unique<BluezClient>(m_o.system);
    m_media = std::make_unique<MediaPauser>(m_o.session);
    m_retry.setSingleShot(true);
    m_publish.setSingleShot(true);
    m_publish.setInterval(0);
    connect(&m_publish, &QTimer::timeout, this, &AirPodsService::publish);
    connect(&m_retry, &QTimer::timeout, this, [this] {
        if (m_session) m_session->start(m_address);
    });
    // Any change in BlueZ's device list: is a pair of AirPods connected now, and which one.
    BtModel *devices = m_bluez->devices();
    for (auto sig : {&QAbstractItemModel::rowsInserted, &QAbstractItemModel::rowsRemoved})
        connect(devices, sig, this, &AirPodsService::scan);
    connect(devices, &QAbstractItemModel::dataChanged, this, &AirPodsService::scan);
    connect(devices, &QAbstractItemModel::modelReset, this, &AirPodsService::scan);
}

AirPodsService::~AirPodsService() {
    if (m_session) m_session->stop();
    if (m_registered) {
        QDBusConnection s = m_o.session;
        s.unregisterService(m_o.busName);
        s.unregisterObject(PluginApi::enginePath());
    }
}

bool AirPodsService::start(QString *error) {
    QDBusConnection s = m_o.session;
    if (!s.isConnected()) {
        if (error) *error = tr("No session bus.");
        return false;
    }
    if (!s.registerObject(PluginApi::enginePath(), this, QDBusConnection::ExportScriptableSlots | QDBusConnection::ExportScriptableSignals)) {
        if (error) *error = tr("Could not offer %1 on the session bus.").arg(PluginApi::enginePath());
        return false;
    }
    if (!s.registerService(m_o.busName)) {
        s.unregisterObject(PluginApi::enginePath());
        if (error) *error = tr("The AirPods engine is already running.");
        return false;
    }
    m_registered = true;
    m_bluez->start();
    publish();
    return true;
}

DeviceMatcher AirPodsService::manifestMatcher() {
    const QString dir = qEnvironmentVariable("TAOS_PLUGIN_DIR");
    if (!dir.isEmpty()) {
        const PluginManifest m = PluginManifest::load(dir);
        if (m.valid() && !m.match.isEmpty()) return m.match;
    }
    DeviceMatcher d;
    d.uuids << QString::fromLatin1(kAapUuid);
    return d;
}

void AirPodsService::scan() {
    // The first connected device paired with this computer that the matcher takes. Only a pair this
    // computer has paired with: never open the AirPods link to a stranger's device.
    QString path;
    BtModel *model = m_bluez->devices();
    for (int i = 0; i < model->rowCount() && path.isEmpty(); ++i) {
        const QModelIndex x = model->index(i);
        if (x.data(BtModel::ConnectedRole).toBool() && x.data(BtModel::PairedRole).toBool()
            && m_o.matcher.matches(x.data(BtModel::UuidsRole).toStringList(), x.data(BtModel::ModaliasRole).toString()))
            path = x.data(BtModel::PathRole).toString();
    }
    const BtEntry *e = path.isEmpty() ? nullptr : m_bluez->devices()->entry(path);
    if (e) m_bluezName = e->name;
    if (path == m_device) {
        m_publish.start();
        return;
    }
    endSession();
    if (e) startSession(path, e->address);
}

void AirPodsService::startSession(const QString &path, const QString &address) {
    m_device = path;
    m_address = address;
    m_attempts = 0;
    AapTransport *t = m_o.transport ? m_o.transport() : new L2capTransport;
    m_session = std::make_unique<AapSession>(t);
    m_session->setTimeouts(m_o.timeouts);
    connect(m_session.get(), &AapSession::changed, this, [this] {
        // The link would not open, or dropped while BlueZ still has the device: try again a few times,
        // waiting twice as long each time. Reaching Ready does not reset the count, so a link that drops
        // right after it starts cannot loop for ever; a new connection in BlueZ, or Retry, starts afresh.
        if (m_session->phase() == AapSession::Phase::Failed && m_attempts < m_o.retries && !m_retry.isActive()) {
            m_retry.start(m_o.retryMs << m_attempts);
            ++m_attempts;
        }
        m_publish.start();
    });
    connect(m_session.get(), &AapSession::earChanged, this, &AirPodsService::onEar);
    m_session->start(address);
    m_publish.start();
}

void AirPodsService::endSession() {
    m_retry.stop();
    m_media->forget();  // what was paused stays paused: the AirPods are gone
    if (m_session) {
        m_session->disconnect(this);
        m_session->stop();
        m_session.reset();
    }
    const bool had = !m_device.isEmpty();
    m_device.clear();
    m_address.clear();
    if (had) m_publish.start();
}

void AirPodsService::onEar(EarState before, EarState now) {
    if (!m_autoPause) { m_media->forget(); return; }
    // A pod put away in the case: nothing is resumed later (the next time they are worn may be tomorrow).
    if (now.primary == Ear::InCase || now.secondary == Ear::InCase) {
        m_media->forget();
        return;
    }
    const bool wasIn = before.primary == Ear::InEar && before.secondary == Ear::InEar;
    const bool isIn = now.primary == Ear::InEar && now.secondary == Ear::InEar;
    // Like the AirPods do with Apple devices: a pod taken out pauses, both back in resumes what
    // was paused here (and nothing else).
    // Only while the AirPods are the sound output (as LibrePods does): music on the speakers is left alone.
    if (wasIn && !isIn) { if (airPodsAreOutput()) m_media->pausePlaying(); }
    else if (isIn && !wasIn && !m_media->paused().isEmpty()) m_media->resumePaused();
}

bool AirPodsService::airPodsAreOutput() const {
    const AudioState &st = m_audio->state();
    if (!st.connected || m_address.isEmpty()) return false;  // unknown: do not pause
    return st.defaultSink.startsWith(QStringLiteral("bluez_output.") + m_address.toUpper().replace(QLatin1Char(':'), QLatin1Char('_')));
}

QVariantMap AirPodsService::state() const {
    QVariantMap s;
    s[QStringLiteral("present")] = !m_device.isEmpty();
    s[QStringLiteral("autoPause")] = m_autoPause;
    if (!m_session) {
        s[QStringLiteral("phase")] = QString();
        return s;
    }
    const AapSession &a = *m_session;
    const Model model = a.model();
    const Battery &b = a.battery();
    // An opaque id for this pair (not the Bluetooth address or the BlueZ path), stable while connected.
    s[QStringLiteral("id")] = QString::fromLatin1(QCryptographicHash::hash(("taos-airpods:" + m_address).toUtf8(), QCryptographicHash::Sha256).toHex().left(12));
    s[QStringLiteral("phase")] = phaseName(a.phase());
    s[QStringLiteral("ready")] = a.phase() == AapSession::Phase::Ready || a.phase() == AapSession::Phase::Starting;
    s[QStringLiteral("connecting")] = a.phase() == AapSession::Phase::Connecting;
    s[QStringLiteral("failed")] = a.phase() == AapSession::Phase::Failed;
    s[QStringLiteral("name")] = a.metadata().name.isEmpty() ? m_bluezName : a.metadata().name;
    s[QStringLiteral("modelNumber")] = model.number;
    s[QStringLiteral("modelName")] = model.name;
    const bool headset = model.headset || (b.headset.level >= 0 && b.left.level < 0 && b.right.level < 0);
    s[QStringLiteral("headset")] = headset;
    s[QStringLiteral("left")] = b.left.level;
    s[QStringLiteral("right")] = b.right.level;
    s[QStringLiteral("case")] = b.caseCell.level;
    s[QStringLiteral("headsetLevel")] = b.headset.level;
    s[QStringLiteral("leftCharging")] = b.left.charging;
    s[QStringLiteral("rightCharging")] = b.right.charging;
    s[QStringLiteral("caseCharging")] = b.caseCell.charging;
    s[QStringLiteral("headsetCharging")] = b.headset.charging;
    // Before the model is known, a reported mode means it has noise control.
    QStringList modes;
    const bool nc = model.known ? model.noiseControl : a.mode() != NoiseMode::Unknown;
    if (nc) modes << QStringLiteral("off") << QStringLiteral("anc") << QStringLiteral("transparency");
    if (nc && model.adaptive) modes << QStringLiteral("adaptive");
    s[QStringLiteral("modes")] = modes;
    s[QStringLiteral("mode")] = modeName(a.mode());
    s[QStringLiteral("pendingMode")] = modeName(a.pendingMode());
    s[QStringLiteral("conversationSupported")] = model.known ? model.conversation : a.conversation() >= 0;
    s[QStringLiteral("conversation")] = a.conversation() == 1;
    // Ear detection speaks of the primary and secondary pod; the battery report says which is which.
    QString left = QStringLiteral("unknown"), right = left;
    const EarState e = a.ear();
    if (b.primary == Left) { left = earName(e.primary); right = earName(e.secondary); }
    else if (b.primary == Right) { right = earName(e.primary); left = earName(e.secondary); }
    s[QStringLiteral("earLeft")] = left;
    s[QStringLiteral("earRight")] = right;
    s[QStringLiteral("error")] = a.error();
    return s;
}

void AirPodsService::publish() {
    const QVariantMap s = state();
    if (s == m_last) return;
    m_last = s;
    emit StateChanged(s);
}

QVariantMap AirPodsService::GetState() { return state(); }

bool AirPodsService::refuse(const QString &name, const QString &text) {
    if (calledFromDBus()) sendErrorReply(QStringLiteral("org.taos.Plugin.Error.") + name, text);
    return false;
}

void AirPodsService::Invoke(const QString &action, const QDBusVariant &value) {
    const QVariant v = value.variant();
    if (action == QLatin1String("setMode")) setNoiseMode(v.toString());
    else if (action == QLatin1String("setConversation")) setConversation(v.toBool());
    else if (action == QLatin1String("setAutoPause")) setAutoPause(v.toBool());
    else if (action == QLatin1String("rename")) rename(v.toString());
    else if (action == QLatin1String("retry")) retry();
    else refuse(QStringLiteral("UnknownAction"), tr("The AirPods plugin has no action \"%1\".").arg(action));
}

void AirPodsService::setNoiseMode(const QString &mode) {
    const NoiseMode m = modeFromName(mode);
    if (m == NoiseMode::Unknown) { refuse(QStringLiteral("InvalidArgs"), tr("The mode is one of off, anc, transparency, adaptive.")); return; }
    if (!m_session) { refuse(QStringLiteral("NotConnected"), tr("No AirPods are connected.")); return; }
    if (!m_session->setNoiseMode(m)) refuse(QStringLiteral("Failed"), m_session->error());
}

void AirPodsService::setConversation(bool on) {
    if (!m_session) { refuse(QStringLiteral("NotConnected"), tr("No AirPods are connected.")); return; }
    if (!m_session->setConversation(on)) refuse(QStringLiteral("Failed"), m_session->error());
}

void AirPodsService::setAutoPause(bool on) {
    QDir().mkpath(QFileInfo(m_o.settingsPath).absolutePath());
    QSettings st(m_o.settingsPath, QSettings::IniFormat);
    st.setValue(QStringLiteral("autoPause"), on);
    st.sync();
    if (st.status() != QSettings::NoError) { refuse(QStringLiteral("Failed"), tr("Could not save the setting.")); return; }
    m_autoPause = on;
    publish();
}

void AirPodsService::retry() {
    if (!m_session) { refuse(QStringLiteral("NotConnected"), tr("No AirPods are connected.")); return; }
    m_retry.stop();
    m_attempts = 0;
    m_session->start(m_address);
}

void AirPodsService::rename(const QString &name) {
    if (!m_session) { refuse(QStringLiteral("NotConnected"), tr("No AirPods are connected.")); return; }
    if (!m_session->rename(name)) { refuse(QStringLiteral("Failed"), m_session->error()); return; }
    // The name the rest of the desktop shows comes from BlueZ.
    dbusutil::setProperty(m_o.system, QStringLiteral("org.bluez"), m_device, QStringLiteral("org.bluez.Device1"),
                          QStringLiteral("Alias"), name.trimmed(), this);
}
