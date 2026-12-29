// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// A small WebSocket client (RFC 6455), client side only, for the controller's /ws/chat: the opening handshake with
// extra headers (the session cookie and User-Agent), masked text frames out, text frames in (fragmented or not),
// ping answered with pong, close answered and reported. No extensions, no subprotocols. Qt WebSockets is not part of
// the Qt the desktop ships, and this is all the chat socket needs. ws:// over TCP, wss:// over TLS.
#include <QByteArray>
#include <QList>
#include <QObject>
#include <QPair>
#include <QPointer>
#include <QTimer>
#include <QUrl>

class QTcpSocket;

namespace Taos::Notifyd {

class WsClient : public QObject
{
    Q_OBJECT
public:
    explicit WsClient(QObject *parent = nullptr);
    ~WsClient() override;
    void open(const QUrl &url, const QList<QPair<QByteArray, QByteArray>> &headers);
    void close();
    bool isOpen() const { return m_state == Open; }
    bool sendText(const QString &text);

    // The wire format, public for the tests.
    struct Frame
    {
        bool fin = true;
        int opcode = 0;
        QByteArray payload;
    };
    static QByteArray acceptFor(const QByteArray &key);
    /// A client frame (always masked, with `mask`).
    static QByteArray encode(int opcode, const QByteArray &payload, quint32 mask);
    /// One frame from the front of `buf`: bytes used, 0 when incomplete, -1 when it breaks the protocol.
    static qsizetype decode(const QByteArray &buf, Frame *out);

Q_SIGNALS:
    void opened();
    void closed(const QString &why);
    void textReceived(const QString &text);

private:
    enum State { Idle, Handshake, Open };
    void onConnected();
    void onData();
    bool handshake();
    void frames();
    void writeFrame(int opcode, const QByteArray &payload);
    void fail(const QString &why);

    QPointer<QTcpSocket> m_sock;
    State m_state = Idle;
    QUrl m_url;
    QList<QPair<QByteArray, QByteArray>> m_headers;
    QByteArray m_key, m_buf, m_message;
    int m_messageOp = 0;
    QTimer m_ping, m_silence;
};

} // namespace Taos::Notifyd
