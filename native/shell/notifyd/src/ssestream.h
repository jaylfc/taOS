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
    bool isOpen() const { return m_open; }

Q_SIGNALS:
    /// The stream answered 200: `since` is when this connection was asked for (seconds since the epoch).
    void opened(double since);
    void closed();
    void frame(const QJsonObject &frame);

private:
    void connectNow();
    void onData();
    void lost();
    void setOpen(bool on);

    ControllerHttp *m_http;
    QString m_path;
    int m_min, m_max, m_backoff;
    QPointer<QNetworkReply> m_reply;
    QByteArray m_buf;
    QTimer m_retry, m_silence;
    double m_askedAt = 0;
    bool m_open = false;
};

} // namespace Taos::Notifyd
