// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QElapsedTimer>
#include <QJsonArray>
#include <QJsonObject>
#include <QObject>
#include <QPointer>
#include <QTimer>
#include <QVariantList>

#include "taosqt/client.h"

namespace TaosSettings {

// "Update for all machines": a face over the controller's /api/updates/plan. The controller does the work and keeps the
// order; this only shows it, starts it, and answers when a machine needs a person. The web's card says the same words.
class UpdatePlan : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString phase READ phase NOTIFY changed)   // loading | unavailable | ready | restarting | lost
    Q_PROPERTY(bool known READ known NOTIFY changed)      // the controller has answered at least once
    Q_PROPERTY(QString title READ title NOTIFY changed)
    Q_PROPERTY(QString hint READ hint NOTIFY changed)
    Q_PROPERTY(QVariantList rows READ rows NOTIFY changed)
    Q_PROPERTY(double progress READ progress NOTIFY changed)   // 0 to 1
    Q_PROPERTY(QString error READ error NOTIFY changed)        // why the last press did nothing
    Q_PROPERTY(QString previewError READ previewError NOTIFY changed)
    Q_PROPERTY(bool confirmOld READ confirmOld NOTIFY changed) // the controller asks before older workers go without work
    Q_PROPERTY(QString oldMessage READ oldMessage NOTIFY changed)
    Q_PROPERTY(bool busy READ busy NOTIFY changed)             // a press is on its way
    Q_PROPERTY(bool checking READ checking NOTIFY changed)     // the person asked for a new look
    Q_PROPERTY(bool going READ going NOTIFY changed)
    Q_PROPERTY(bool paused READ paused NOTIFY changed)
    Q_PROPERTY(bool stopping READ stopping NOTIFY changed)
    Q_PROPERTY(bool anyNeeded READ anyNeeded NOTIFY changed)
    Q_PROPERTY(bool active READ active WRITE setActive NOTIFY activeChanged)   // the page can be seen
public:
    explicit UpdatePlan(QObject *parent = nullptr);

    void setClient(Taos::Client *c) { m_client = c; }
    void setPollMs(int going, int away) { m_goingMs = going; m_awayMs = away; }
    void setLostAfterMs(int ms) { m_lostAfterMs = ms; }

    QString phase() const { return m_phase; }
    bool known() const { return !m_plan.isEmpty() || !m_preview.isEmpty(); }
    QString title() const;
    QString hint() const;
    QVariantList rows() const;
    double progress() const;
    QString error() const { return m_error; }
    QString previewError() const { return going() ? QString() : m_preview.value(QLatin1String("error")).toString(); }
    bool confirmOld() const { return m_confirmOld; }
    QString oldMessage() const { return m_oldMessage; }
    bool busy() const { return m_busy; }
    bool checking() const { return m_checking; }
    bool going() const { return m_going; }
    bool paused() const;
    bool stopping() const { return going() && m_plan.value(QLatin1String("stopping")).toBool(); }
    bool anyNeeded() const;
    bool active() const { return m_active; }
    void setActive(bool on);

    Q_INVOKABLE void check();
    Q_INVOKABLE void askStart();
    Q_INVOKABLE void confirmStart();
    Q_INVOKABLE void cancelStart();
    Q_INVOKABLE void retry(const QString &device);
    Q_INVOKABLE void leaveOut(const QString &device);
    Q_INVOKABLE void stop();

signals:
    void changed();
    void activeChanged();

private:
    void load();
    void loaded(const Taos::Result &r);
    void act(const QString &path, const QJsonObject &body);
    void acted(const Taos::Result &r);
    void away();   // no answer though there was one before: the controller restarts while it updates itself
    void settle(); // tells the page, and sets when to look again
    QJsonArray devices() const;
    QJsonObject troubled() const;   // the machine that waits for a person

    QPointer<Taos::Client> m_client;   // none: the app's own
    QTimer m_poll;
    QElapsedTimer m_awaySince;
    QString m_phase = QStringLiteral("loading");
    QJsonObject m_plan;
    QJsonObject m_preview;
    QString m_error;
    QString m_oldMessage;
    bool m_confirmOld = false;
    bool m_going = false;
    bool m_busy = false;
    bool m_loading = false;
    bool m_checking = false;
    bool m_active = false;
    quint64 m_look = 0;   // an answer to an older look than this is thrown away
    int m_goingMs = 5000;
    int m_awayMs = 3000;
    int m_lostAfterMs = 5 * 60 * 1000;
};

} // namespace TaosSettings
