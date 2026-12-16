// SPDX-License-Identifier: AGPL-3.0-or-later
#include "wsclient.h"

#include <QCryptographicHash>
#include <QRandomGenerator>
#include <QSslSocket>
#include <QTcpSocket>
#include <QtEndian>

using namespace Qt::StringLiterals;

namespace Taos::Notifyd {

static constexpr qsizetype kMaxMessage = 1 << 20; // a chat frame is small; anything larger is refused
static constexpr int kPingMs = 30000, kSilenceMs = 75000;

WsClient::WsClient(QObject *parent) : QObject(parent)
{
    m_ping.setInterval(kPingMs);
    connect(&m_ping, &QTimer::timeout, this, [this] { writeFrame(0x9, "taos"); });
    m_silence.setSingleShot(true);
    m_silence.setInterval(kSilenceMs);
    connect(&m_silence, &QTimer::timeout, this, [this] { fail(u"no answer from the chat socket"_s); });
}

WsClient::~WsClient()
{
    if (m_sock) {
        m_sock->disconnect(this);
        m_sock->abort();
        delete m_sock;
    }
}

QByteArray WsClient::acceptFor(const QByteArray &key)
{
    return QCryptographicHash::hash(key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11", QCryptographicHash::Sha1).toBase64();
}

QByteArray WsClient::encode(int opcode, const QByteArray &payload, quint32 mask)
{
    QByteArray f;
    f.append(char(0x80 | (opcode & 0x0f)));
    const qsizetype n = payload.size();
    if (n < 126) {
        f.append(char(0x80 | n));
    } else if (n < 65536) {
        f.append(char(0x80 | 126));
        f.append(char(n >> 8)).append(char(n & 0xff));
    } else {
        f.append(char(0x80 | 127));
        for (int i = 7; i >= 0; --i)
            f.append(char((quint64(n) >> (8 * i)) & 0xff));
    }
    const char m[4] = {char(mask >> 24), char(mask >> 16), char(mask >> 8), char(mask)};
    f.append(m, 4);
    for (qsizetype i = 0; i < n; ++i)
        f.append(char(payload[i] ^ m[i % 4]));
    return f;
}

qsizetype WsClient::decode(const QByteArray &buf, Frame *out)
{
    if (buf.size() < 2)
        return 0;
    const auto b0 = quint8(buf[0]), b1 = quint8(buf[1]);
    if (b0 & 0x70)
        return -1; // reserved bits: no extension was agreed
    const bool masked = b1 & 0x80; // a server never masks, but tolerate it
    quint64 n = b1 & 0x7f;
    qsizetype at = 2;
    if (n == 126) {
        if (buf.size() < 4) return 0;
        n = (quint64(quint8(buf[2])) << 8) | quint8(buf[3]);
        at = 4;
    } else if (n == 127) {
        if (buf.size() < 10) return 0;
        n = 0;
        for (int i = 0; i < 8; ++i)
            n = (n << 8) | quint8(buf[2 + i]);
        at = 10;
    }
    if (n > quint64(kMaxMessage))
        return -1;
    const qsizetype maskAt = at;
    if (masked)
        at += 4;
    if (buf.size() < at + qsizetype(n))
        return 0;
    out->fin = b0 & 0x80;
    out->opcode = b0 & 0x0f;
    out->payload = buf.mid(at, qsizetype(n));
    if (masked)
        for (qsizetype i = 0; i < out->payload.size(); ++i)
            out->payload[i] = char(out->payload[i] ^ buf[maskAt + i % 4]);
    if (out->opcode >= 8 && (!out->fin || n > 125))
        return -1; // control frames are whole and short
    return at + qsizetype(n);
}

void WsClient::open(const QUrl &url, const QList<QPair<QByteArray, QByteArray>> &headers)
{
    close();
    m_url = url;
    m_headers = headers;
    m_buf.clear();
    m_message.clear();
    m_messageOp = 0;
    const bool tls = url.scheme() == u"wss"_s;
    if (tls && !QSslSocket::supportsSsl()) {
        fail(u"TLS is not available"_s);
        return;
    }
    m_sock = tls ? new QSslSocket(this) : new QTcpSocket(this);
    m_state = Handshake;
    connect(m_sock, &QTcpSocket::readyRead, this, &WsClient::onData);
    connect(m_sock, &QTcpSocket::disconnected, this, [this] { fail(u"the chat socket closed"_s); });
    connect(m_sock, &QTcpSocket::errorOccurred, this, [this] { fail(m_sock ? m_sock->errorString() : QString()); });
    m_silence.start();
    if (tls) {
        auto *s = static_cast<QSslSocket *>(m_sock.data());
        connect(s, &QSslSocket::encrypted, this, &WsClient::onConnected);
        s->connectToHostEncrypted(url.host(), quint16(url.port(443)));
    } else {
        connect(m_sock, &QTcpSocket::connected, this, &WsClient::onConnected);
        m_sock->connectToHost(url.host(), quint16(url.port(80)));
    }
}

void WsClient::onConnected()
{
    QByteArray k(16, Qt::Uninitialized);
    for (char &c : k)
        c = char(QRandomGenerator::global()->bounded(256));
    m_key = k.toBase64();
    QByteArray path = m_url.path(QUrl::FullyEncoded).toUtf8();
    if (path.isEmpty())
        path = "/";
    if (m_url.hasQuery())
        path += '?' + m_url.query(QUrl::FullyEncoded).toUtf8();
    QByteArray req = "GET " + path + " HTTP/1.1\r\nHost: " + m_url.host().toUtf8();
    if (m_url.port() > 0)
        req += ':' + QByteArray::number(m_url.port());
    req += "\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: " + m_key + "\r\n";
    for (const auto &h : std::as_const(m_headers))
        req += h.first + ": " + h.second + "\r\n";
    m_sock->write(req + "\r\n");
}

void WsClient::onData()
{
    if (!m_sock)
        return;
    m_silence.start();
    m_buf += m_sock->readAll();
    if (m_state == Handshake && !handshake())
        return;
    if (m_state == Open)
        frames();
}

bool WsClient::handshake()
{
    const qsizetype end = m_buf.indexOf("\r\n\r\n");
    if (end < 0) {
        if (m_buf.size() > 16384)
            fail(u"the chat socket's answer is too long"_s);
        return false;
    }
    const QList<QByteArray> lines = m_buf.left(end).split('\n');
    m_buf.remove(0, end + 4);
    const QList<QByteArray> status = lines.value(0).trimmed().split(' ');
    if (status.value(1) != "101") {
        fail(u"the chat socket refused (%1)"_s.arg(QString::fromLatin1(status.value(1))));
        return false;
    }
    QByteArray accept;
    for (const QByteArray &l : lines) {
        const qsizetype c = l.indexOf(':');
        if (c > 0 && l.left(c).trimmed().toLower() == "sec-websocket-accept")
            accept = l.mid(c + 1).trimmed();
    }
    if (accept != acceptFor(m_key)) {
        fail(u"the chat socket's handshake does not match"_s);
        return false;
    }
    m_state = Open;
    m_ping.start();
    Q_EMIT opened();
    return true;
}

void WsClient::frames()
{
    while (m_state == Open) {
        Frame f;
        const qsizetype used = decode(m_buf, &f);
        if (used == 0)
            return;
        if (used < 0) {
            fail(u"the chat socket sent a broken frame"_s);
            return;
        }
        m_buf.remove(0, used);
        switch (f.opcode) {
        case 0x9: writeFrame(0xA, f.payload); break;           // ping: pong with the same data
        case 0xA: break;                                       // pong
        case 0x8: writeFrame(0x8, f.payload.left(2)); fail(u"the chat socket closed"_s); return;
        case 0x1: case 0x2: case 0x0:
            // A continuation needs a message to continue; a new one may not start inside another.
            if ((f.opcode == 0) == (m_messageOp == 0)) { fail(u"the chat socket broke a message"_s); return; }
            if (f.opcode != 0) { m_message = f.payload; m_messageOp = f.opcode; }
            else m_message += f.payload;
            if (m_message.size() > kMaxMessage) { fail(u"the chat socket sent too much"_s); return; }
            if (f.fin) {
                if (m_messageOp == 0x1)
                    Q_EMIT textReceived(QString::fromUtf8(m_message));
                m_message.clear();
                m_messageOp = 0;
            }
            break;
        default: fail(u"the chat socket sent an unknown frame"_s); return;
        }
    }
}

void WsClient::writeFrame(int opcode, const QByteArray &payload)
{
    if (m_sock && m_state == Open)
        m_sock->write(encode(opcode, payload, QRandomGenerator::global()->generate()));
}

bool WsClient::sendText(const QString &text)
{
    if (m_state != Open)
        return false;
    writeFrame(0x1, text.toUtf8());
    return true;
}

void WsClient::close()
{
    m_ping.stop();
    m_silence.stop();
    if (m_sock) {
        if (m_state == Open)
            writeFrame(0x8, QByteArray("\x03\xe8", 2)); // 1000: normal closure
        m_sock->disconnect(this);
        m_sock->abort();
        m_sock->deleteLater();
        m_sock = nullptr;
    }
    m_state = Idle;
}

void WsClient::fail(const QString &why)
{
    const bool was = m_state != Idle;
    close();
    if (was)
        Q_EMIT closed(why);
}

} // namespace Taos::Notifyd
