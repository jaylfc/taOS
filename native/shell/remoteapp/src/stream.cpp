// SPDX-License-Identifier: GPL-3.0-or-later
#include "stream.h"
#include <Limelight.h>
#include <QRandomGenerator>
#include <QtEndian>
#include <algorithm>
#include <cmath>
#include <cstdarg>
#include <cstdio>
#include <cstring>

// moonlight-common-c knows one connection per process and calls plain functions.
static Stream *self = nullptr;

struct Glue {
    static int setup(int format, int w, int h, int, void *, int) {
        const bool hevc = format & VIDEO_FORMAT_MASK_H265;
        const bool ok = self->m_decoder.open(hevc, w, h, self->m_c.hardware, self->m_out);
        qInfo("picture %dx%d %s, decoder %s", w, h, hevc ? "HEVC" : "H.264", ok ? self->m_decoder.name().c_str() : "none");
        return ok ? 0 : -1;
    }
    static void nothing() {}
    static void cleanup() { self->m_decoder.close(); }
    static int unit(PDECODE_UNIT u) {
        auto &b = self->m_unit;
        b.resize(size_t(u->fullLength));
        size_t n = 0;
        for (PLENTRY e = u->bufferList; e; e = e->next) { std::memcpy(b.data() + n, e->data, size_t(e->length)); n += size_t(e->length); }
        ++self->m_received;
        return self->m_decoder.decode(b.data(), int(n), int64_t(u->presentationTimeUs)) ? DR_OK : DR_NEED_IDR;
    }
    static int audioInit(int, const POPUS_MULTISTREAM_CONFIGURATION c, void *, int) { return self->m_audio.open(c, self->m_c.title.toStdString()) ? 0 : -1; }
    static void audioCleanup() { self->m_audio.close(); }
    static void audioPlay(char *d, int n) { self->m_audio.play(d, n); }
    static void stage(int) {}
    static void failed(int s, int e) { qWarning("connecting: %s failed (%d)", LiGetStageName(s), e); }
    static void started() {}
    static void terminated(int code) {
        QMutexLocker l(&self->m_lock);
        self->m_live = false;
        self->m_terminated = true;
        self->m_endCode = code;
        self->m_wake.wakeAll();
    }
    static void log(const char *f, ...) {
        va_list a;
        va_start(a, f);
        std::vfprintf(stderr, f, a);
        va_end(a);
    }
    static void status(int) {}
    static void hdr(bool) {}
    static void rumble(unsigned short, unsigned short, unsigned short) {}
    static void triggers(uint16_t, uint16_t, uint16_t) {}
    static void motion(uint16_t, uint8_t, uint16_t) {}
    static void led(uint16_t, uint8_t, uint8_t, uint8_t) {}
    static void adaptive(uint16_t, uint8_t, uint8_t, uint8_t, uint8_t *, uint8_t *) {}
};

Stream::Stream(StreamConfig c, std::function<void(FramePtr)> out) : m_c(std::move(c)), m_out(std::move(out)) {
    self = this;
    LiSetLoggingCallback(Glue::log);
}
Stream::~Stream() { finish(); wait(); self = nullptr; }

int Stream::pauseMs(int attempt) { return std::min(5000, 250 << std::clamp(attempt, 0, 5)); }

void Stream::resize(QSize p, double scale) {
    QMutexLocker l(&m_lock);
    if (p == m_c.size && scale == m_c.scale) return;
    m_c.size = p;
    m_c.scale = scale;
    m_resize = true;
    m_wake.wakeAll();
}
void Stream::setSeen(bool seen) {
    QMutexLocker l(&m_lock);
    if (seen == m_seen) return;
    m_seen = seen;
    m_wake.wakeAll();
}
void Stream::retry() { QMutexLocker l(&m_lock); m_retry = true; m_wake.wakeAll(); }
void Stream::finish() {
    QMutexLocker l(&m_lock);
    if (m_stop) return;
    m_stop = true;
    if (m_starting) LiInterruptConnection();
    m_wake.wakeAll();
}

QString Stream::startQuery(const StreamConfig &c, const QByteArray &key, quint32 keyId, bool withExtras) {
    QUrlQuery q;
    const QString size = QStringLiteral("%1x%2").arg(c.size.width()).arg(c.size.height());
    q.addQueryItem("appid", QString::number(c.appId));
    q.addQueryItem("mode", QStringLiteral("%1x%2").arg(size).arg(c.fps));
    q.addQueryItem("additionalStates", "1");
    q.addQueryItem("sops", "0");
    q.addQueryItem("rikey", key.toHex());
    q.addQueryItem("rikeyid", QString::number(qint32(keyId)));
    q.addQueryItem("localAudioPlayMode", "0");
    q.addQueryItem("surroundAudioInfo", QString::number(SURROUNDAUDIOINFO_FROM_AUDIO_CONFIGURATION(AUDIO_CONFIGURATION_STEREO)));
    q.addQueryItem("remoteControllersBitmap", "0");
    q.addQueryItem("gcmap", "0");
    if (withExtras) {
        q.addQueryItem("pocketDisplay", size);
        q.addQueryItem("pocketDensity", QString::number(c.scale, 'g', 4));
    }
    return q.toString() + QString::fromLatin1(LiGetLaunchUrlQueryParameters());
}

bool Stream::connectOnce(bool *hopeless, QString *error) {
    StreamConfig c;
    { QMutexLocker l(&m_lock); c = m_c; m_resize = m_terminated = false; m_endCode = 0; }
    Host host(c.address, c.port, c.id, c.pinned, &m_stop);
    HostInfo info;
    *hopeless = false;
    if (!host.info(&info, error)) { *hopeless = host.refused(); return false; }
    if (!c.appId) {
        if (!host.findApp(c.title, &c.appId, error)) { *hopeless = host.refused(); return false; }
        QMutexLocker l(&m_lock);
        m_c.appId = c.appId;
    }
    if (info.currentApp && info.currentApp != c.appId) {
        *hopeless = true;
        *error = "Another app is already open on " + c.machine;
        return false;
    }
    QByteArray key(16, 0);
    QRandomGenerator::system()->generate(key.begin(), key.end());
    const quint32 keyId = QRandomGenerator::system()->generate();
    QString rtsp;
    if (!host.start(info.currentApp ? "resume" : "launch", QUrlQuery(startQuery(c, key, keyId, true)), &rtsp, error)) {
        *hopeless = host.refused();
        return false;
    }

    STREAM_CONFIGURATION s;
    LiInitializeStreamConfiguration(&s);
    s.width = c.size.width();
    s.height = c.size.height();
    s.fps = c.fps;
    s.bitrate = c.kbps;
    s.packetSize = 1392;
    s.streamingRemotely = STREAM_CFG_LOCAL;
    s.audioConfiguration = AUDIO_CONFIGURATION_STEREO;
    s.supportedVideoFormats = VIDEO_FORMAT_H264 | (c.hevc ? VIDEO_FORMAT_H265 : 0);
    s.colorSpace = COLORSPACE_REC_709;
    s.colorRange = COLOR_RANGE_LIMITED;
    s.encryptionFlags = int(ENCFLG_ALL);
    std::memcpy(s.remoteInputAesKey, key.constData(), 16);
    const quint32 iv = qToBigEndian(keyId);
    std::memset(s.remoteInputAesIv, 0, 16);
    std::memcpy(s.remoteInputAesIv, &iv, 4);

    const QByteArray addr = c.address.toUtf8(), app = info.appVersion.toUtf8(), gfe = info.gfeVersion.toUtf8(), url = rtsp.toUtf8();
    SERVER_INFORMATION si;
    LiInitializeServerInformation(&si);
    si.address = addr.constData();
    si.serverInfoAppVersion = app.constData();
    si.serverInfoGfeVersion = gfe.constData();
    si.rtspSessionUrl = url.isEmpty() ? nullptr : url.constData();
    si.serverCodecModeSupport = info.codecs;

    DECODER_RENDERER_CALLBACKS d;
    LiInitializeVideoCallbacks(&d);
    d.setup = Glue::setup;
    d.start = d.stop = Glue::nothing;
    d.cleanup = Glue::cleanup;
    d.submitDecodeUnit = Glue::unit;
    AUDIO_RENDERER_CALLBACKS a;
    LiInitializeAudioCallbacks(&a);
    a.init = Glue::audioInit;
    a.start = a.stop = Glue::nothing;
    a.cleanup = Glue::audioCleanup;
    a.decodeAndPlaySample = Glue::audioPlay;
    CONNECTION_LISTENER_CALLBACKS l;
    LiInitializeConnectionCallbacks(&l);
    l.stageStarting = l.stageComplete = Glue::stage;
    l.stageFailed = Glue::failed;
    l.connectionStarted = Glue::started;
    l.connectionTerminated = Glue::terminated;
    l.connectionStatusUpdate = Glue::status;
    l.setHdrMode = Glue::hdr;
    l.rumble = Glue::rumble;
    l.rumbleTriggers = Glue::triggers;
    l.setMotionEventState = Glue::motion;
    l.setControllerLED = Glue::led;
    l.setAdaptiveTriggers = Glue::adaptive;

    { QMutexLocker k(&m_lock); if (m_stop) return false; m_starting = true; }
    const int r = LiStartConnection(&si, &s, &l, &d, &a, nullptr, 0, nullptr, 0);
    QMutexLocker k(&m_lock);
    m_starting = false;
    if (r != 0) { *error = "The picture did not start"; return false; }
    m_live = !m_terminated;
    return true;
}

Stream::Leave Stream::waitForEnd() {
    QMutexLocker l(&m_lock);
    while (!m_stop && !m_terminated && !m_resize && m_seen) m_wake.wait(&m_lock);
    if (m_stop) return Leave::Stop;
    if (m_terminated) return m_endCode == ML_ERROR_GRACEFUL_TERMINATION ? Leave::Ended : Leave::Lost;
    return m_resize ? Leave::Resize : Leave::Unseen;
}

void Stream::sleepFor(int ms) {
    QMutexLocker l(&m_lock);
    if (!m_stop && !m_retry) m_wake.wait(&m_lock, ms < 0 ? QDeadlineTimer(QDeadlineTimer::Forever) : QDeadlineTimer(ms));
}

void Stream::run() {
    bool was = false, ended = false;
    int attempt = 0;
    // An app that was quit over there may be back in a few seconds: a no counts only after this time.
    QDeadlineTimer patience(0);
    emit stateChanged(Connecting, {});
    while (!m_stop) {
        bool hopeless = false;
        QString error;
        {
            QMutexLocker l(&m_lock);
            while (!m_seen && !m_stop) m_wake.wait(&m_lock);
            if (m_stop) break;
            m_retry = false;
        }
        if (connectOnce(&hopeless, &error)) {
            attempt = 0;
            was = true;
            ended = false;
            const QDeadlineTimer steady(5000);
            emit stateChanged(Running, {});
            const Leave why = waitForEnd();
            m_live = false;
            LiStopConnection();
            if (why == Leave::Stop) break;
            ended = why == Leave::Ended;
            if (why == Leave::Unseen) { qInfo("not seen: stream stopped"); emit stateChanged(Rejoining, "One moment..."); continue; }
            // Ending again and again right after the start does not begin a new wait.
            if (steady.hasExpired() || patience.hasExpired()) patience.setRemainingTime(kPatienceMs);
            emit stateChanged(Rejoining, why == Leave::Resize ? QString() : ended ? m_c.title + " was closed there. Opening it again..." : QStringLiteral("Connection lost. Joining again..."));
            if (why != Leave::Resize) sleepFor(pauseMs(ended ? 2 : 0));
            continue;
        }
        if (m_stop) break;
        qWarning("not connected: %s", qPrintable(error));
        // A clear no from the computer is shown and waits for a tap; a missing network is tried again.
        if (hopeless && patience.hasExpired()) { emit stateChanged(Failed, error); sleepFor(-1); emit stateChanged(Connecting, {}); continue; }
        emit stateChanged(was ? Rejoining : Connecting, was ? (ended ? m_c.title + " was closed there. Opening it again..." : QStringLiteral("Connection lost. Joining again...")) : attempt > 1 ? m_c.machine + " does not answer yet" : QString());
        sleepFor(pauseMs(attempt++));
    }
    if (was) {
        QString e;
        Host h(m_c.address, m_c.port, m_c.id, m_c.pinned, &m_stop);
        if (!h.cancel(&e)) qWarning("closing the app: %s", qPrintable(e));
    }
}

void Stream::mousePosition(double x, double y, double w, double h) {
    if (!m_live || w < 1 || h < 1) return;
    // In real pixels of the picture, so that no step is lost.
    QSize s;
    { QMutexLocker l(&m_lock); s = m_c.size; }
    LiSendMousePositionEvent(short(std::lround(x * s.width() / w)), short(std::lround(y * s.height() / h)), short(s.width()), short(s.height()));
}
void Stream::mouseMotion(double dx, double dy, double w, double h) {
    if (!m_live || w < 1 || h < 1) return;
    QSize s;
    { QMutexLocker l(&m_lock); s = m_c.size; }
    m_restX += dx * s.width() / w;
    m_restY += dy * s.height() / h;
    const int ix = int(m_restX), iy = int(m_restY);
    m_restX -= ix;
    m_restY -= iy;
    if (ix || iy) LiSendMouseMoveEvent(short(ix), short(iy));
}
void Stream::mouseButton(int b, bool down) { if (m_live) LiSendMouseButtonEvent(down ? BUTTON_ACTION_PRESS : BUTTON_ACTION_RELEASE, b); }
void Stream::wheel(int v, int h) { if (!m_live) return; if (v) LiSendHighResScrollEvent(short(v)); if (h) LiSendHighResHScrollEvent(short(h)); }
void Stream::key(int vk, bool down, char mods) { if (m_live) LiSendKeyboardEvent(short(0x8000 | vk), down ? KEY_ACTION_DOWN : KEY_ACTION_UP, mods); }
void Stream::text(const QString &s) { const QByteArray b = s.toUtf8(); if (m_live) LiSendUtf8TextEvent(b.constData(), unsigned(b.size())); }
