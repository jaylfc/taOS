// SPDX-License-Identifier: AGPL-3.0-or-later
#include "soundengine.h"

#include <QCoreApplication>
#include <QCryptographicHash>
#include <QFileInfo>

#include "wavfile.h"

namespace {
QString sampleKey(const QString &path) {
    const QFileInfo fi(path);
    return QString::fromLatin1(QCryptographicHash::hash((path + '|' + QString::number(fi.lastModified().toSecsSinceEpoch()) + '|' + QString::number(fi.size())).toUtf8(), QCryptographicHash::Sha1).toHex().left(20));
}
bool isQuietRole(const QString &r) { return r == QLatin1String("event") || r == QLatin1String("notification") || r == QLatin1String("a11y"); }
}  // namespace

SoundEngine::SoundEngine(AudioBackend *b, SoundSettings *s, SoundCatalog *c, QObject *parent) : QObject(parent), m_b(b), m_s(s), m_c(c) {
    m_gap.setSingleShot(true);
    connect(&m_gap, &QTimer::timeout, this, &SoundEngine::playFeedback);
    m_settle.setSingleShot(true);
    m_settle.setInterval(90);
    connect(&m_settle, &QTimer::timeout, this, &SoundEngine::settleTimeout);
    connect(m_s, &SoundSettings::changed, this, [this] { m_paths.clear(); emit changed(); });
    connect(m_b, &AudioBackend::stateChanged, this, &SoundEngine::onBackendState);
    onBackendState();
    // Have the volume click decoded and on the server before the first key press.
    const QString p = soundPathFor(QStringLiteral("volume"));
    QVector<qint16> pcm;
    QString err;
    if (!p.isEmpty() && m_c->load(p, &pcm, &err)) {
        const QString key = keyFor(p);
        m_pcm.insert(key, pcm);
        m_b->prepareSample(key, pcm);
    }
}

bool SoundEngine::decoderAvailable() const { return SoundDecode::available(); }

QString SoundEngine::alert() const {
    const QString mine = m_s->text(QStringLiteral("alert"), QString());
    if (!mine.isEmpty() && !m_c->alertPath(theme(), mine).isEmpty()) return mine;
    SoundTheme t;
    if (m_c->theme(theme(), &t) && !t.defaultAlert.isEmpty() && !m_c->alertPath(theme(), t.defaultAlert).isEmpty()) return t.defaultAlert;
    return {};
}

bool SoundEngine::alertIsDefault() const {
    const QString mine = m_s->text(QStringLiteral("alert"), QString());
    return mine.isEmpty() || m_c->alertPath(theme(), mine).isEmpty();
}

QVariantList SoundEngine::themes() const {
    QVariantList l;
    for (const SoundTheme &t : m_c->themes())
        l << QVariantMap{{"id", t.id}, {"name", t.name}, {"comment", t.comment}, {"active", t.id == theme()}};
    return l;
}

QVariantList SoundEngine::alerts() const {
    QVariantList l;
    const QString cur = alert();
    for (const AlertInfo &a : m_c->alerts(theme()))
        l << QVariantMap{{"id", a.id}, {"name", a.name}, {"kind", a.kind}, {"active", a.id == cur}};
    return l;
}

QVariantList SoundEngine::events() const {
    QVariantList l;
    for (const SoundEventDef &d : SoundEvents::all())
        l << QVariantMap{{"id", QString::fromLatin1(d.id)}, {"title", tr(d.title)}, {"enabled", m_s->eventEnabled(QString::fromLatin1(d.id))}};
    return l;
}

QString SoundEngine::soundPathFor(const QString &event) const {
    auto it = m_paths.constFind(event);
    if (it != m_paths.constEnd()) return it.value();
    const QString p = soundPathUncached(event);
    m_paths.insert(event, p);
    return p;
}

QString SoundEngine::keyFor(const QString &path) {
    auto it = m_keys.constFind(path);
    if (it != m_keys.constEnd()) return it.value();
    return m_keys.insert(path, sampleKey(path)).value();
}

QString SoundEngine::soundPathUncached(const QString &event) const {
    const SoundEventDef *d = SoundEvents::find(event);
    if (!d) return {};
    if (event == QLatin1String("notification")) {
        const QString a = alert();
        if (!a.isEmpty()) return m_c->alertPath(theme(), a);
    }
    QString p = m_c->findEvent(theme(), QString::fromLatin1(d->fd));
    if (p.isEmpty()) p = m_c->findEvent(QStringLiteral("taos"), QString::fromLatin1(d->fd));
    return p;
}

QString SoundEngine::blockedReason(const QString &event, bool justUnmuted) const {
    if (!SoundEvents::find(event)) return QStringLiteral("unknown event");
    if (!m_s->eventEnabled(event)) return QStringLiteral("off");
    if (event == QLatin1String("volume") && !m_s->volumeFeedback()) return QStringLiteral("off");
    const AudioState &st = m_b->state();
    const AudioDevice *sink = st.defaultSinkDevice();
    if (!st.connected || !sink) return QStringLiteral("no output");
    if (sink->mute && !justUnmuted) return QStringLiteral("muted");
    if (m_locked && m_locked() && !m_s->allowOnLock()) return QStringLiteral("lock screen");
    if (m_dnd && m_dnd() && m_s->respectDnd()) return QStringLiteral("do not disturb");
    const quint32 self = quint32(QCoreApplication::applicationPid());
    bool media = false, call = false, recording = false;
    for (const AudioStream &s : st.streams) {
        if (s.corked || s.pid == self || isQuietRole(s.role)) continue;
        if (s.role == QLatin1String("phone")) call = true;
        else media = true;
    }
    for (const AudioStream &s : st.recordings)
        if (!s.corked && s.pid != self) recording = true;
    if (call) return QStringLiteral("call");
    if (recording) return QStringLiteral("recording");
    if (event == QLatin1String("volume") && media) return QStringLiteral("media playing");
    return {};
}

bool SoundEngine::start(const QString &path, int gain, bool cut) {
    if (path.isEmpty()) return false;
    const QFileInfo fi(path);
    const QString key = keyFor(path);
    if (!m_pcm.contains(key)) {
        QVector<qint16> pcm;
        QString err;
        if (!m_c->load(path, &pcm, &err)) { setError(tr("Could not play %1: %2").arg(fi.fileName(), err)); return false; }
        m_pcm.insert(key, pcm);
    }
    const AudioDevice *sink = m_b->state().defaultSinkDevice();
    if (!sink) return false;
    QVector<qint16> pcm = m_pcm.value(key);
    QString sample = key;
    if (sink->suspended) {  // a sleeping Bluetooth or HDMI sink loses the start of the first sound: give it a lead-in
        pcm = Wav::withLeadIn(pcm, kLeadInMs);
        sample += QStringLiteral("|lead");
    }
    return m_b->playSample(sample, pcm, sink->index, gain, cut);
}

QString SoundEngine::playEvent(const QString &event) { return play(event, false); }

QString SoundEngine::play(const QString &event, bool justUnmuted) {
    const QString why = blockedReason(event, justUnmuted);
    if (!why.isEmpty()) return why;
    const int gain = event == QLatin1String("volume") ? 100 : m_s->alertVolume();
    if (gain <= 0) return QStringLiteral("alert volume is zero");
    if (!start(soundPathFor(event), gain, event == QLatin1String("volume"))) return QStringLiteral("could not start");
    emit played(event);
    return {};
}

void SoundEngine::volumeChangedByPerson(int percent, bool muted, bool immediate) {
    if (!m_s->volumeFeedback()) return;
    if (immediate) {
        m_settle.stop();
        m_pending = false;
        if (muted || percent <= 0) { m_gap.stop(); return; }
        // A wheel spun fast or a held key: one sound per gap, and one more for the level it came to rest at.
        const qint64 wait = m_lastFeedback.isValid() ? kFeedbackGapMs - m_lastFeedback.elapsed() : 0;
        if (wait <= 0) playFeedback();
        else if (!m_gap.isActive()) m_gap.start(int(wait));
        return;
    }
    m_gap.stop();
    m_pending = true;  // slider: latest wins, once it stops moving
    m_pendingPercent = percent;
    m_pendingMuted = muted;
    m_settle.start();
}

void SoundEngine::settleTimeout() {
    if (!m_pending) return;
    m_pending = false;
    if (m_pendingMuted || m_pendingPercent <= 0) return;
    playFeedback();
}

void SoundEngine::playFeedback() {
    m_lastFeedback.restart();
    play(QStringLiteral("volume"), true);  // only reached when the person left the output unmuted
}

void SoundEngine::onBackendState() {
    const AudioState &st = m_b->state();
    if (!st.connected) { m_seeded = false; m_sinkNames.clear(); return; }
    QStringList now;
    for (const AudioDevice &d : st.sinks) if (!d.monitor) now << d.name;
    now.sort();
    if (m_seeded) {
        bool added = false, removed = false;
        for (const QString &n : now) if (!m_sinkNames.contains(n)) added = true;
        for (const QString &n : m_sinkNames) if (!now.contains(n)) removed = true;
        m_sinkNames = now;
        if (added) playEvent(QStringLiteral("deviceAdded"));
        else if (removed) playEvent(QStringLiteral("deviceRemoved"));
    } else {
        m_sinkNames = now;
        m_seeded = true;
    }
}

void SoundEngine::preview(const QString &id) {
    const QString p = m_c->alertPath(theme(), id);
    if (p.isEmpty()) { setError(tr("That sound is not there any more.")); return; }
    if (!m_b->state().defaultSinkDevice()) { setError(tr("There is no sound output to play on.")); return; }
    start(p, 100, true);
}

void SoundEngine::apply(const QString &err) { m_paths.clear(); setError(err); emit changed(); }

void SoundEngine::chooseAlert(const QString &id) {
    if (m_c->alertPath(theme(), id).isEmpty()) { setError(tr("That sound is not there any more.")); return; }
    const QString err = m_s->set(QStringLiteral("alert"), id);
    apply(err);
    if (err.isEmpty()) preview(id);
}
void SoundEngine::useThemeAlert() { apply(m_s->unset(QStringLiteral("alert"))); }
void SoundEngine::setTheme(const QString &id) {
    SoundTheme t;
    if (!m_c->theme(id, &t)) { setError(tr("That sound theme is not installed.")); return; }
    apply(m_s->set(QStringLiteral("theme"), id));
}
void SoundEngine::setAlertVolume(int p) { apply(m_s->set(QStringLiteral("alertVolume"), QString::number(p))); }
void SoundEngine::setVolumeFeedback(bool on) { apply(m_s->set(QStringLiteral("volumeFeedback"), on ? "on" : "off")); }
void SoundEngine::setEventEnabled(const QString &e, bool on) { apply(m_s->set("event." + e, on ? "on" : "off")); }
void SoundEngine::setAllowOnLock(bool on) { apply(m_s->set(QStringLiteral("allowOnLock"), on ? "on" : "off")); }
void SoundEngine::setRespectDnd(bool on) { apply(m_s->set(QStringLiteral("respectDnd"), on ? "on" : "off")); }

bool SoundEngine::importFile(const QString &path) {
    QString err;
    const QString id = m_c->import(path, &err);
    if (id.isEmpty()) { setError(err); return false; }
    setError({});
    m_paths.clear();
    emit changed();
    return true;
}
void SoundEngine::removeImported(const QString &id) {
    const QString err = m_c->removeImported(id);
    if (err.isEmpty() && m_s->text(QStringLiteral("alert"), QString()) == id) m_s->unset(QStringLiteral("alert"));
    apply(err);
}
void SoundEngine::resetAll() { apply(m_s->reset()); }

void SoundEngine::setError(const QString &t) {
    if (t == m_error) return;
    m_error = t;
    emit errorChanged();
}
