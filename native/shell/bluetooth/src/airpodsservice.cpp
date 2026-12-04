// SPDX-License-Identifier: AGPL-3.0-or-later
#include "airpodsservice.h"

#include <QDir>
#include <QSettings>
#include <QStandardPaths>

#include <QCryptographicHash>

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
QString defaultSettingsPath() {
    return QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation) + QStringLiteral("/taos/airpods.conf");
}
}  // namespace

AirPodsService::AirPodsService(const Options &o, QObject *parent) : QObject(parent), m_o(o) {
    if (m_o.settingsPath.isEmpty()) m_o.settingsPath = defaultSettingsPath();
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
        s.unregisterService(AirPodsBus::service());
        s.unregisterObject(AirPodsBus::path());
    }
}

bool AirPodsService::start(QString *error) {
    QDBusConnection s = m_o.session;
    if (!s.isConnected()) {
        if (error) *error = tr("No session bus.");
        return false;
    }
    if (!s.registerObject(AirPodsBus::path(), this, QDBusConnection::ExportScriptableSlots | QDBusConnection::ExportScriptableSignals)) {
        if (error) *error = tr("Could not offer %1 on the session bus.").arg(AirPodsBus::path());
        return false;
    }
    if (!s.registerService(AirPodsBus::service())) {
        s.unregisterObject(AirPodsBus::path());
        if (error) *error = tr("The AirPods engine is already running.");
        return false;
    }
    m_registered = true;
    m_bluez->start();
    publish();
    return true;
}

void AirPodsService::scan() {
    const QString path = m_bluez->connectedAirPods();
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
    if (calledFromDBus()) sendErrorReply(QStringLiteral("org.taos.AirPods.Error.") + name, text);
    return false;
}

void AirPodsService::SetNoiseMode(const QString &mode) {
    const NoiseMode m = modeFromName(mode);
    if (m == NoiseMode::Unknown) { refuse(QStringLiteral("InvalidArgs"), tr("The mode is one of off, anc, transparency, adaptive.")); return; }
    if (!m_session) { refuse(QStringLiteral("NotConnected"), tr("No AirPods are connected.")); return; }
    if (!m_session->setNoiseMode(m)) refuse(QStringLiteral("Failed"), m_session->error());
}

void AirPodsService::SetConversationalAwareness(bool on) {
    if (!m_session) { refuse(QStringLiteral("NotConnected"), tr("No AirPods are connected.")); return; }
    if (!m_session->setConversation(on)) refuse(QStringLiteral("Failed"), m_session->error());
}

void AirPodsService::SetAutoPause(bool on) {
    QDir().mkpath(QFileInfo(m_o.settingsPath).absolutePath());
    QSettings st(m_o.settingsPath, QSettings::IniFormat);
    st.setValue(QStringLiteral("autoPause"), on);
    st.sync();
    if (st.status() != QSettings::NoError) { refuse(QStringLiteral("Failed"), tr("Could not save the setting.")); return; }
    m_autoPause = on;
    publish();
}

void AirPodsService::Retry() {
    if (!m_session) { refuse(QStringLiteral("NotConnected"), tr("No AirPods are connected.")); return; }
    m_retry.stop();
    m_attempts = 0;
    m_session->start(m_address);
}

void AirPodsService::Rename(const QString &name) {
    if (!m_session) { refuse(QStringLiteral("NotConnected"), tr("No AirPods are connected.")); return; }
    if (!m_session->rename(name)) { refuse(QStringLiteral("Failed"), m_session->error()); return; }
    // The name the rest of the desktop shows comes from BlueZ.
    dbusutil::setProperty(m_o.system, QStringLiteral("org.bluez"), m_device, QStringLiteral("org.bluez.Device1"),
                          QStringLiteral("Alias"), name.trimmed(), this);
}
