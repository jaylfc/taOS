// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// A reconnecting server-sent-events stream from the controller, as the signed-in person. Each `data:` event that is
// a JSON object comes out as frame(). Lost, refused or silent for too long (the controller sends a keepalive every
// 10 s): it reconnects after a backoff that doubles up to a ceiling, reading the session file again each time.
#include <QJsonObject>
#include <QObject>
#include <QPointer>
#include <QTimer>

class QNetworkReply;

namespace Taos::Notifyd {

class ControllerHttp;

class SseStream : public QObject
{
    Q_OBJECT
public:
    SseStream(ControllerHttp *http, const QString &path, int backoffMinMs, int backoffMaxMs, QObject *parent = nullptr);
    ~SseStream() override;
    void start();
    /// Drops the connection and does not reconnect until start().
    void stop();
    bool isOpen() const { return m_open; }
    /// An HTTP Date header ("Wed, 16 Dec 2026 10:00:00 GMT") in seconds since the epoch; 0 when unreadable.
    static double httpDate(const QByteArray &value);

Q_SIGNALS:
    /// The stream answered 200: `serverNow` is the controller's clock from its Date header (seconds since the
    /// epoch; 0 when it sent none).
    void opened(double serverNow);
    void closed();
    void frame(const QJsonObject &frame);

private:
    void connectNow();
    void drop(); ///< the reply, silently
    void onData();
    void lost();
    void setOpen(bool on);

    ControllerHttp *m_http;
    QString m_path;
    int m_min, m_max, m_backoff;
    QPointer<QNetworkReply> m_reply;
    QByteArray m_buf;
    QTimer m_retry, m_silence;
    bool m_open = false;
};

} // namespace Taos::Notifyd
