// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The desktop's side of pairing a small device. It listens to the controller's event stream as the
// signed-in person, asks for the request to show, and answers it. No window, no QML: the dialog binds to
// the properties below.
//
// The QR text is a secret. It exists only inside takeQr(): it is turned into the module matrix at once and
// wiped. It is never a property, never logged, never written anywhere. The matrix is dropped with the dialog.
#include <QJsonObject>
#include <QNetworkAccessManager>
#include <QObject>
#include <QPointer>
#include <QTimer>

#include <functional>

#include "desktopcreds.h"
#include "qrcode.h"

class QNetworkReply;
class QNetworkRequest;

namespace Taos::Pairing {

class PairingController : public QObject
{
    Q_OBJECT
    Q_PROPERTY(View view READ view NOTIFY changed)
    Q_PROPERTY(QString requestId READ requestId NOTIFY changed)
    Q_PROPERTY(QString deviceName READ deviceName NOTIFY changed)
    Q_PROPERTY(QString platformLabel READ platformLabel NOTIFY changed)
    Q_PROPERTY(QString address READ address NOTIFY changed)
    Q_PROPERTY(bool scanned READ scanned NOTIFY changed)
    Q_PROPERTY(bool hasQr READ hasQr NOTIFY changed)
    Q_PROPERTY(bool pinRequest READ pinRequest NOTIFY changed)
    Q_PROPERTY(QString pin READ pin NOTIFY changed)
    Q_PROPERTY(QString unavailableReason READ unavailableReason NOTIFY changed)
    Q_PROPERTY(QString message READ message NOTIFY changed)
    Q_PROPERTY(QString endedTitle READ endedTitle NOTIFY changed)
    Q_PROPERTY(QString endedText READ endedText NOTIFY changed)
    Q_PROPERTY(bool busy READ busy NOTIFY changed)
    Q_PROPERTY(bool shareSessions READ shareSessions WRITE setShareSessions NOTIFY changed)
    Q_PROPERTY(bool shareTasks READ shareTasks WRITE setShareTasks NOTIFY changed)
public:
    /// Hidden: nothing on screen. Open: a request is shown. Ended: a plain sentence about the one that was.
    enum View { Hidden, Open, Ended };
    Q_ENUM(View)

    struct Options
    {
        QString runtimeDir;
        int retryMinMs = 1000;
        int retryMaxMs = 15000;
        int closedMs = 60000;         ///< how long a closed request stays away here, also if the answer is lost
        int idlePollMs = 10000;       ///< while nothing is shown: the end of a silence sends no event
        int pollMs = 5000;            ///< while a request is shown, in case an event was missed
        int guardMs = 800;            ///< after one request takes another's place: presses meant for the old one
        int endedMs = 12000;          ///< how long the closing sentence stays
        int requestTimeoutMs = 10000;
        int streamTimeoutMs = 35000;  ///< the controller sends a keepalive every 10 s
    };

    explicit PairingController(const Options &o, QObject *parent = nullptr);
    ~PairingController() override;

    /// Start listening. The desktop counts as locked until setLocked(false) says otherwise.
    void start();
    void setLocked(bool locked);
    bool locked() const { return m_locked; }

    View view() const { return m_view; }
    QString requestId() const { return m_req.id; }
    QString deviceName() const { return m_req.name; }
    QString platformLabel() const;
    QString address() const { return m_req.address; }
    bool scanned() const { return m_req.scanned; }
    bool hasQr() const { return m_qr.ok; }
    /// A device without a camera: the person types a PIN on it instead. `pin` is empty once it has been typed.
    bool pinRequest() const { return m_req.pinRequest; }
    QString pin() const { return m_req.pin; }
    QString unavailableReason() const { return m_req.reason; }
    QString message() const { return !m_message.isEmpty() ? m_message : m_offline; }
    QString endedTitle() const { return m_endedTitle; }
    QString endedText() const { return m_endedText; }
    bool busy() const { return m_deciding; }
    /// The two rights beyond the usual ones; off for every new request, settable only after its scan.
    bool shareSessions() const { return m_req.sessions; }
    bool shareTasks() const { return m_req.tasks; }
    void setShareSessions(bool on);
    void setShareTasks(bool on);
    /// For the painter only. Not reachable from QML, IPC or the accessibility tree.
    const Taos::Qr::QrResult &qr() const { return m_qr; }

    /// Only after the scan, and only for the request that is on screen.
    Q_INVOKABLE void approve();
    Q_INVOKABLE void deny();
    /// Esc: the dialog goes away. The controller stays quiet for a minute, not the ten minutes of Deny.
    Q_INVOKABLE void close();
    /// Close the closing sentence.
    Q_INVOKABLE void dismiss();

Q_SIGNALS:
    void changed();
    void qrChanged();

private:
    struct Request
    {
        QString id, name, address, reason, pin;
        qint64 expiresMs = 0;
        bool pinRequest = false, scanned = false, sessions = false, tasks = false;
    };

    QNetworkRequest request(const Taos::Shell::Credentials &c, const QString &path, int timeoutMs) const;
    void connectStream();
    void streamData();
    void refresh();
    void answered(int status, QByteArray body);
    void signedOut();
    void show(const QJsonObject &o);
    void takeQr(const QJsonValue &text);
    void decide(bool approve, bool closed = false);
    void post(const QString &id, const QJsonObject &answer, bool csrfReplay);
    void decided(bool approve, int status, const QByteArray &body);
    void end(const QString &title, const QString &text);
    void clear();
    void dropQr();
    bool expired() const;
    void offline(bool on);

    Options m_o;
    QNetworkAccessManager m_net;
    QPointer<QNetworkReply> m_stream, m_active;
    QByteArray m_streamBuf;
    QString m_streamKey;          ///< controller and session the stream was opened with
    QString m_csrf;               ///< a CSRF token handed back by the controller, newer than the file's
    QString m_stuckId;          ///< the request the sentence on screen says cannot be answered
    QString m_dismissedStuck;   ///< and the one the person has closed that sentence for
    int m_late = 0;             ///< 409 or 404 to our answer, until `active` says whether the request is still there
    QString m_closedId;         ///< closed with Esc: kept away until m_closedUntil
    qint64 m_closedUntil = 0;
    qint64 m_guardUntil = 0; ///< Deny and Approve are ignored until then
    bool m_approved = false; ///< the sentence on screen is "Device approved": it stays its time
    QTimer m_reconnect, m_poll, m_expiry, m_dismiss;
    int m_backoff;
    quint64 m_generation = 0;     ///< bumped on lock: answers asked before it are dropped
    bool m_started = false, m_locked = true, m_again = false, m_deciding = false;
    View m_view = Hidden;
    Request m_req;
    Taos::Qr::QrResult m_qr;
    QString m_message, m_offline, m_endedTitle, m_endedText;
};

} // namespace Taos::Pairing
