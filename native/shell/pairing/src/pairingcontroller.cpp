// SPDX-License-Identifier: AGPL-3.0-or-later
#include "pairingcontroller.h"

#include <QDateTime>
#include <QJsonArray>
#include <QJsonDocument>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QRegularExpression>

using namespace Qt::StringLiterals;
using Taos::Shell::Credentials;
using Taos::Shell::readCredentials;

namespace Taos::Pairing {

namespace {
constexpr qsizetype kStreamLineCap = 1 << 20;

/// A device chooses its own name: no control or direction-changing characters reach the screen.
QString plain(const QString &s, int max)
{
    QString out;
    for (const QChar c : s) {
        if (c.category() != QChar::Other_Control && c.category() != QChar::Other_Format)
            out += c;
    }
    return out.trimmed().left(max);
}

QString keyOf(const Credentials &c) { return c.baseUrl + u'\n' + c.session; }

int statusOf(const QNetworkReply *r) { return r->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt(); }
} // namespace

PairingController::PairingController(const Options &o, QObject *parent)
    : QObject(parent), m_o(o), m_backoff(o.retryMinMs)
{
    m_reconnect.setSingleShot(true);
    m_expiry.setSingleShot(true);
    m_dismiss.setSingleShot(true);
    connect(&m_reconnect, &QTimer::timeout, this, &PairingController::connectStream);
    connect(&m_poll, &QTimer::timeout, this, &PairingController::refresh);
    connect(&m_expiry, &QTimer::timeout, this, &PairingController::refresh);
    connect(&m_dismiss, &QTimer::timeout, this, &PairingController::dismiss);
}

PairingController::~PairingController()
{
    // No answer is delivered into a half-destroyed object.
    for (QNetworkReply *r : m_net.findChildren<QNetworkReply *>())
        r->disconnect(this);
}

void PairingController::start()
{
    m_started = true;
    connectStream();
}

void PairingController::setLocked(bool locked)
{
    if (locked == m_locked)
        return;
    m_locked = locked;
    if (locked) {
        // Nothing is shown, nothing is sent, the code is dropped. An answer already on its way stays sent.
        ++m_generation;
        if (m_active)
            m_active->abort();
        m_again = false;
        clear();
        Q_EMIT changed();
    } else {
        refresh();
    }
}

QString PairingController::platformLabel() const { return m_req.id.isEmpty() ? QString() : tr("Small device"); }

QNetworkRequest PairingController::request(const Credentials &c, const QString &path, int timeoutMs) const
{
    QNetworkRequest req{QUrl(c.baseUrl + path)};
    req.setHeader(QNetworkRequest::UserAgentHeader, c.userAgent);
    req.setTransferTimeout(timeoutMs);
    // The session cookie goes where it was issued and nowhere else.
    req.setAttribute(QNetworkRequest::RedirectPolicyAttribute, QNetworkRequest::ManualRedirectPolicy);
    req.setAttribute(QNetworkRequest::CookieLoadControlAttribute, QNetworkRequest::Manual);
    req.setAttribute(QNetworkRequest::CookieSaveControlAttribute, QNetworkRequest::Manual);
    req.setAttribute(QNetworkRequest::CacheSaveControlAttribute, false);
    const QString csrf = m_csrf.isEmpty() ? c.csrf : m_csrf;
    QString cookie = u"taos_session="_s + c.session;
    if (!csrf.isEmpty()) {
        cookie += u"; csrf_token="_s + csrf;
        req.setRawHeader("X-CSRF-Token", csrf.toUtf8());
    }
    req.setRawHeader("Cookie", cookie.toUtf8());
    return req;
}

// ---- the event stream -------------------------------------------------------

void PairingController::connectStream()
{
    if (!m_started || m_stream)
        return;
    const Credentials c = readCredentials(m_o.runtimeDir);
    if (!c.valid()) { // not signed in yet: look again shortly
        m_reconnect.start(m_backoff);
        m_backoff = qMin(m_backoff * 2, m_o.retryMaxMs);
        return;
    }
    m_streamKey = keyOf(c);
    m_streamBuf.clear();
    QNetworkReply *r = m_net.get(request(c, u"/api/events/stream"_s, m_o.streamTimeoutMs));
    m_stream = r;
    connect(r, &QNetworkReply::metaDataChanged, this, [this, r] {
        if (statusOf(r) != 200)
            return;
        m_backoff = m_o.retryMinMs;
        offline(false);
        refresh(); // events sent while we were away are asked for, not waited for
    });
    connect(r, &QNetworkReply::readyRead, this, &PairingController::streamData);
    connect(r, &QNetworkReply::finished, this, [this, r] {
        r->deleteLater();
        if (m_stream == r)
            m_stream = nullptr;
        const int status = statusOf(r);
        if (status == 0 || status >= 500 || status == 200)
            offline(true);
        m_reconnect.start(m_backoff);
        m_backoff = qMin(m_backoff * 2, m_o.retryMaxMs);
    });
}

void PairingController::streamData()
{
    QNetworkReply *r = m_stream;
    if (!r || statusOf(r) != 200)
        return;
    // Signed in again, or moved to another controller: listen as the new session.
    const Credentials now = readCredentials(m_o.runtimeDir);
    if (now.valid() && keyOf(now) != m_streamKey) {
        m_csrf.clear();
        r->abort();
        return;
    }
    m_streamBuf += r->readAll();
    bool ask = false;
    for (qsizetype nl = m_streamBuf.indexOf('\n'); nl >= 0; nl = m_streamBuf.indexOf('\n')) {
        const QByteArray line = m_streamBuf.left(nl);
        m_streamBuf.remove(0, nl + 1);
        if (!line.startsWith("data:"))
            continue;
        const QJsonObject o = QJsonDocument::fromJson(line.mid(5).trimmed()).object();
        if (o.value(u"type"_s).toString() == u"device_pair_request"_s)
            ask = true;
    }
    if (m_streamBuf.size() > kStreamLineCap)
        m_streamBuf.clear();
    if (ask)
        refresh();
}

void PairingController::offline(bool on)
{
    const QString text = on ? tr("Cannot reach your controller. Trying again.") : QString();
    if (text == m_offline)
        return;
    m_offline = text;
    Q_EMIT changed();
}

// ---- what to show -----------------------------------------------------------

void PairingController::refresh()
{
    if (!m_started || m_locked)
        return;
    const int every = m_view == Open ? m_o.pollMs : m_o.idlePollMs;
    if (!m_poll.isActive() || m_poll.interval() != every)
        m_poll.start(every);
    if (m_active || m_deciding) {
        m_again = true;
        return;
    }
    const Credentials c = readCredentials(m_o.runtimeDir);
    if (!c.valid()) { // signed out, unlinked or refused: nothing of that account stays on the screen
        signedOut();
        return;
    }
    QNetworkReply *r = m_net.get(request(c, u"/api/devices/pair-requests/active"_s, m_o.requestTimeoutMs));
    m_active = r;
    const quint64 generation = m_generation;
    connect(r, &QNetworkReply::finished, this, [this, r, generation] {
        r->deleteLater();
        if (m_active == r)
            m_active = nullptr;
        if (generation == m_generation && !m_locked && !m_deciding)
            answered(statusOf(r), r->readAll());
        if (m_again && !m_deciding) {
            m_again = false;
            refresh();
        }
    });
}

void PairingController::signedOut()
{
    ++m_generation;
    m_csrf.clear();
    if (m_view != Hidden) {
        clear();
        Q_EMIT changed();
    }
}

void PairingController::answered(int status, QByteArray body)
{
    if (status == 401 || status == 403) {
        signedOut();
        return;
    }
    if (status != 200) {
        offline(status == 0 || status >= 500);
        if (m_view == Open && expired())
            end(tr("Request expired"), tr("This pairing request expired. Start pairing again on the device."));
        return;
    }
    const QJsonDocument doc = QJsonDocument::fromJson(body);
    body.fill('\0');
    if (!doc.isObject() || !doc.object().contains(u"request"_s))
        return; // not the route's answer (a portal, a proxy)
    offline(false);
    const QJsonObject o = doc.object().value(u"request"_s).toObject();
    const QString id = o.value(u"id"_s).toString();
    const bool forUs = !id.isEmpty() && o.value(u"platform"_s).toString() == u"embedded"_s
        && !(id == m_closedId && QDateTime::currentMSecsSinceEpoch() < m_closedUntil);
    // The sentence about a stuck request goes when that request does (answered elsewhere, or replaced).
    if (m_view == Ended && !m_stuckId.isEmpty() && (!forUs || id != m_stuckId)) {
        clear();
        Q_EMIT changed();
    }
    // Anything but "waiting" and "scanned" offers no code and no Approve.
    const QString state = o.value(u"state"_s).toString();
    if (forUs && state != u"waiting"_s && state != u"scanned"_s) {
        if (m_view == Ended && m_stuckId == id)
            return;
        clear();
        if (id != m_dismissedStuck) {
            m_req.name = plain(o.value(u"display_name"_s).toString(), 64);
            if (state == u"locked"_s)
                end(tr("Too many wrong tries"), tr("Start again on the device."));
            else
                end(tr("Cannot be answered here"), tr("Start again on the device."));
            m_dismiss.stop(); // stays until Done
            m_stuckId = id;
        }
        Q_EMIT changed();
        return;
    }
    // A newer request takes the place of the one shown, or of a sentence saying that one ran out. Approve starts
    // inactive for it, as for any new request.
    if (m_view != Hidden && forUs && id != m_req.id && !m_approved) {
        const bool replaced = m_view == Open && !m_late;
        const QString name = m_req.name, address = m_req.address;
        clear();
        show(o);
        m_guardUntil = QDateTime::currentMSecsSinceEpoch() + m_o.guardMs;
        // The same device asking again just gets its new code: a sentence about it reads as "this is the old one".
        if (replaced && (name != m_req.name || address != m_req.address)) {
            m_message = tr("This is a new request. The earlier one has ended.");
            Q_EMIT changed();
        }
        return;
    }
    if (m_view == Ended)
        return; // the next one waits until the sentence is closed
    if (m_view == Open && !forUs) {
        // Answered somewhere else: it just goes. Only running out is worth a sentence.
        if (expired() && !m_late) {
            end(tr("Request expired"), tr("This pairing request expired. Start pairing again on the device."));
        } else {
            clear();
            Q_EMIT changed();
        }
        return;
    }
    if (forUs) {
        show(o);
        if (m_late == 409) { // still there, so it was a real refusal
            m_message = tr("Your controller refused this: it has not seen the scan, or the request has ended.");
            Q_EMIT changed();
        }
        m_late = 0;
    }
}

void PairingController::show(const QJsonObject &o)
{
    if (m_view != Open) {
        clear();
        m_view = Open;
        m_req.id = o.value(u"id"_s).toString();
        m_poll.start(m_o.pollMs);
    }
    m_req.name = plain(o.value(u"display_name"_s).toString(), 64);
    if (m_req.name.isEmpty())
        m_req.name = tr("No name");
    m_req.address = plain(o.value(u"address"_s).toString(), 64);
    const bool wasScanned = m_req.scanned;
    m_req.scanned = o.value(u"state"_s).toString() == u"scanned"_s;
    m_req.reason = plain(o.value(u"qr_unavailable_reason"_s).toString(), 300);
    const QDateTime until = QDateTime::fromString(o.value(u"expires_at"_s).toString(), Qt::ISODateWithMs);
    m_req.expiresMs = until.isValid() ? until.toMSecsSinceEpoch() : 0;
    if (m_req.expiresMs) {
        const qint64 left = m_req.expiresMs - QDateTime::currentMSecsSinceEpoch();
        m_expiry.start(int(qBound(qint64(500), left + 500, qint64(3600 * 1000))));
    }
    // Shown to be typed by a person, so only ever six digits.
    static const QRegularExpression sixDigits(u"^[0-9]{6}$"_s);
    QString pin = o.value(u"pin"_s).toString();
    if (!sixDigits.match(pin).hasMatch())
        pin.clear();
    m_req.pinRequest = o.value(u"pair_method"_s).toString() == u"pin"_s || !pin.isEmpty();
    m_req.pin = m_req.scanned || pin.isEmpty() ? QString() : pin.left(3) + u' ' + pin.mid(3);
    if (m_req.scanned) {
        if (!wasScanned)
            m_message.clear(); // what was said about the wait no longer applies
        dropQr();
    } else if (!m_req.pin.isEmpty()) {
        m_req.reason.clear();
        dropQr();
    } else {
        takeQr(o.value(u"qr_text"_s));
    }
    Q_EMIT changed();
}

void PairingController::takeQr(const QJsonValue &text)
{
    QByteArray secret = text.toString().toUtf8();
    if (secret.isEmpty()) {
        dropQr();
        if (m_req.reason.isEmpty())
            m_req.reason = tr("The controller sent no code to show.");
        return;
    }
    Taos::Qr::QrResult next = Taos::Qr::qrEncode(secret, true); // level M
    secret.fill('\0');
    if (!next.ok) {
        dropQr();
        m_req.reason = tr("The code could not be drawn.");
        return;
    }
    m_req.reason.clear();
    if (m_qr.ok && m_qr.modules == next.modules)
        return;
    m_qr = next;
    Q_EMIT qrChanged();
}

bool PairingController::expired() const
{
    return m_req.expiresMs && QDateTime::currentMSecsSinceEpoch() >= m_req.expiresMs;
}

// ---- the answer -------------------------------------------------------------

void PairingController::approve()
{
    if (m_view == Open && m_req.scanned && QDateTime::currentMSecsSinceEpoch() >= m_guardUntil)
        decide(true);
}

void PairingController::setShareSessions(bool on)
{
    if (m_view != Open || !m_req.scanned || m_deciding || on == m_req.sessions)
        return;
    m_req.sessions = on;
    Q_EMIT changed();
}

void PairingController::setShareTasks(bool on)
{
    if (m_view != Open || !m_req.scanned || m_deciding || on == m_req.tasks)
        return;
    m_req.tasks = on;
    Q_EMIT changed();
}

void PairingController::deny()
{
    if (m_view == Open && QDateTime::currentMSecsSinceEpoch() >= m_guardUntil)
        decide(false);
}

void PairingController::close()
{
    if (m_view != Open)
        return;
    // It goes at once, whether or not the controller can be told.
    m_closedId = m_req.id;
    m_closedUntil = QDateTime::currentMSecsSinceEpoch() + m_o.closedMs;
    decide(false, true);
    clear();
    Q_EMIT changed();
}

void PairingController::decide(bool approve, bool closed)
{
    if (m_deciding || m_locked)
        return;
    m_deciding = true;
    m_message.clear();
    Q_EMIT changed();
    QJsonObject answer{{u"approve"_s, approve}};
    if (closed)
        answer.insert(u"closed"_s, true);
    QJsonArray rights;
    if (m_req.sessions)
        rights.append(u"sessions:read"_s);
    if (m_req.tasks)
        rights.append(u"tasks:read"_s);
    if (approve && !rights.isEmpty())
        answer.insert(u"device_rights"_s, rights);
    post(m_req.id, answer, false);
}

void PairingController::post(const QString &id, const QJsonObject &answer, bool csrfReplay)
{
    const bool approve = answer.value(u"approve"_s).toBool();
    const Credentials c = readCredentials(m_o.runtimeDir);
    if (!c.valid()) {
        decided(approve, 401, {});
        return;
    }
    QNetworkRequest req = request(c, u"/api/devices/pair-requests/"_s + QString::fromUtf8(QUrl::toPercentEncoding(id))
                                         + u"/decision"_s, m_o.requestTimeoutMs);
    req.setHeader(QNetworkRequest::ContentTypeHeader, u"application/json"_s);
    const QString sent = m_csrf.isEmpty() ? c.csrf : m_csrf;
    QNetworkReply *r = m_net.post(req, QJsonDocument(answer).toJson(QJsonDocument::Compact));
    connect(r, &QNetworkReply::finished, this, [this, r, id, answer, approve, csrfReplay, sent] {
        r->deleteLater();
        const int status = statusOf(r);
        // The CSRF middleware re-issues the token on the response that refused it: use it once. It deletes the
        // old cookie first and sets the new one after it, so the last value is the one that counts.
        if (status == 403 && !csrfReplay) {
            QString fresh;
            for (const QByteArray &h : r->rawHeader("Set-Cookie").split('\n')) {
                if (!h.startsWith("csrf_token="))
                    continue;
                const QByteArray value = h.mid(11).split(';').first().trimmed();
                if (!value.isEmpty() && value != "\"\"")
                    fresh = QString::fromUtf8(value);
            }
            if (!fresh.isEmpty() && fresh != sent) {
                m_csrf = fresh;
                post(id, answer, true);
                return;
            }
        }
        decided(approve, status, r->readAll());
    });
}

void PairingController::decided(bool approve, int status, const QByteArray &)
{
    m_deciding = false;
    m_again = false;
    if (m_view != Open) { // the desktop was locked meanwhile
        refresh();
        return;
    }
    if (status == 200) {
        if (approve) {
            end(tr("Device approved"), tr("%1 can now finish pairing.").arg(m_req.name));
            m_approved = true;
            return;
        }
        clear();
        Q_EMIT changed();
    } else if (status == 0 || status >= 500) {
        m_message = tr("Could not reach your controller. Try again.");
    } else if (status == 409 || status == 404) {
        m_late = status; // perhaps answered elsewhere: `active` decides between going quietly and saying so
    } else if (status == 401 || status == 403) {
        m_message = tr("Your controller did not accept your sign-in. Sign in again, then try once more.");
    } else {
        m_message = tr("Your controller could not do that (error %1). Try again.").arg(status);
    }
    Q_EMIT changed();
    refresh();
}

void PairingController::end(const QString &title, const QString &text)
{
    const Request was = m_req;
    clear();
    m_view = Ended;
    m_req.name = was.name;
    m_endedTitle = title;
    m_endedText = text;
    m_dismiss.start(m_o.endedMs);
    Q_EMIT changed();
}

void PairingController::dismiss()
{
    if (m_view != Ended)
        return;
    if (!m_stuckId.isEmpty())
        m_dismissedStuck = m_stuckId;
    clear();
    Q_EMIT changed();
    refresh();
}

void PairingController::clear()
{
    if (m_started)
        m_poll.start(m_o.idlePollMs); // however it went, keep asking: the next request may come with no event
    m_expiry.stop();
    m_dismiss.stop();
    m_view = Hidden;
    m_approved = false;
    m_stuckId.clear();
    m_late = 0;
    m_req.pin.fill(u'0');
    m_req = Request();
    m_message.clear();
    m_endedTitle.clear();
    m_endedText.clear();
    dropQr();
}

void PairingController::dropQr()
{
    if (!m_qr.ok && m_qr.modules.isEmpty())
        return;
    for (auto &row : m_qr.modules)
        row.fill(false);
    m_qr = Taos::Qr::QrResult();
    Q_EMIT qrChanged();
}

} // namespace Taos::Pairing
