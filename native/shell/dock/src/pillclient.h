// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QDBusConnection>
#include <QDBusServiceWatcher>
#include <QElapsedTimer>
#include <QObject>
#include <QString>
#include <QVariantList>
#include <functional>

// D-Bus face client for my.taos.Pilld (/my/taos/Pilld, my.taos.Pilld1).
// Registers as a face at start and again on every restart of taos-pilld, keeps the highest-priority
// pill item in QML-bindable PlainText properties, and forwards answer/dismiss actions back to pilld.
class DecisionCountSource;

class PillClient : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString kind READ kind NOTIFY changed)
    Q_PROPERTY(QString itemId READ itemId NOTIFY changed)
    Q_PROPERTY(quint32 notifyId READ notifyId NOTIFY changed)
    Q_PROPERTY(QString title READ title NOTIFY changed)
    Q_PROPERTY(QString body READ body NOTIFY changed)
    Q_PROPERTY(QString appName READ appName NOTIFY changed)
    Q_PROPERTY(int percent READ percent NOTIFY changed)
    Q_PROPERTY(bool muted READ muted NOTIFY changed)
    Q_PROPERTY(bool locked READ locked NOTIFY changed)
    Q_PROPERTY(bool expanded READ expanded NOTIFY changed)
    Q_PROPERTY(bool cardShown READ cardShown NOTIFY changed)
    // How much waits in Decisions (-1: unknown), what the resting pill says about it, and whether a press goes there.
    Q_PROPERTY(int waiting READ waiting WRITE setWaiting NOTIFY changed)
    Q_PROPERTY(QString restText READ restText NOTIFY changed)
    Q_PROPERTY(bool decisionsWaiting READ decisionsWaiting NOTIFY changed)
    Q_PROPERTY(bool copyFailed READ copyFailed NOTIFY changed)
    Q_PROPERTY(QVariantMap media READ media NOTIFY changed)
    Q_PROPERTY(QVariantMap timer READ timer NOTIFY changed)
    Q_PROPERTY(bool connected READ connected NOTIFY changed)
    Q_PROPERTY(QVariantList actions READ actions NOTIFY changed)
    Q_PROPERTY(QString announcement READ announcement NOTIFY announcementChanged)
public:
    explicit PillClient(const QDBusConnection &bus = QDBusConnection::sessionBus(), QObject *parent = nullptr);
    void start();

    QString kind() const { return m_kind; }
    QString itemId() const { return m_itemId; }
    quint32 notifyId() const { return m_notifyId; }
    QString title() const { return m_title; }
    QString body() const { return m_body; }
    QString appName() const { return m_appName; }
    int percent() const { return m_percent; }
    bool muted() const { return m_muted; }
    bool locked() const { return m_locked; }
    bool expanded() const { return m_kind == QLatin1String("question") || cardShown(); }
    // The open music and timer card. A question, code, level or notification shows in its place meanwhile.
    bool cardShown() const {
        return m_open && !m_locked && (m_kind == QLatin1String("rest") || m_kind == QLatin1String("media")
               || m_kind == QLatin1String("timer") || m_kind == QLatin1String("timer_end")
               || m_kind == QLatin1String("privacy"));
    }
    QVariantMap media() const { return m_media; }
    QVariantMap timer() const { return m_timer; }
    bool connected() const { return m_connected; }
    QVariantList actions() const { return m_actions; }
    QString announcement() const { return m_announcement; }

    Q_INVOKABLE void invokeAction(quint32 notifyId, const QString &key);
    Q_INVOKABLE void dismiss(const QString &id);
    Q_INVOKABLE void openCard(quint32 notifyId, const QString &output = QString());

    void setOpenCardHandler(std::function<void(quint32, const QString &)> fn) { m_openCardHandler = std::move(fn); }
    void setAnswerGuardMs(int ms) { m_answerGuardMs = ms; }
    Q_INVOKABLE void setOpen(bool open);
    // Copy: the code goes on the clipboard, and is consumed only once that has held.
    Q_INVOKABLE void copyCode(const QString &id);
    int waiting() const { return m_waiting; }
    QString restText() const;
    bool decisionsWaiting() const;
    void setWaiting(int count);
    void follow(DecisionCountSource *source);   // the count on the Decisions icon; null: stays unknown
    bool copyFailed() const { return m_copyFailed; }
    // Tests replace the desktop clipboard; an empty pair restores it.
    void setClipboard(std::function<void(const QString &)> set, std::function<bool()> held) {
        m_clipSet = std::move(set);
        m_clipHeld = std::move(held);
    }
    Q_INVOKABLE void mediaControl(const QString &action);
    Q_INVOKABLE void seekMedia(double positionMs, double track);
    Q_INVOKABLE void startTimer(int seconds, const QString &kind) { call(QStringLiteral("StartTimer"), {seconds, kind}); }
    Q_INVOKABLE void pauseTimer() { call(QStringLiteral("PauseTimer")); }
    Q_INVOKABLE void resumeTimer() { call(QStringLiteral("ResumeTimer")); }
    Q_INVOKABLE void cancelTimer() { call(QStringLiteral("CancelTimer")); }

    // For offline tests and dockshot: feed a raw GetItems JSON payload directly.
    void applyItemsJson(const QString &json);
    void setLockedState(bool locked);

signals:
    void changed();
    void announcementChanged(const QString &text);

private slots:
    void onItemsChanged(const QString &json);
    void onLockedChanged(bool locked);
    void onServiceRegistered(const QString &service);
    void onServiceUnregistered(const QString &service);

private:
    static void primaryLast(QVariantList &actions);
    void registerAndFetch();
    void call(const QString &method, const QVariantList &args = {});
    void refreshMedia();
    bool clearItem();

    QDBusConnection m_bus;
    QDBusServiceWatcher *m_watcher = nullptr;
    bool m_connected = false;
    bool m_locked = false;
    QString m_kind = QStringLiteral("rest");
    int m_waiting = -1;
    bool m_lockKnown = false;
    QString m_itemId;
    quint32 m_notifyId = 0;
    QString m_title;
    QString m_body;
    QString m_appName;
    int m_percent = 0;
    bool m_muted = false;
    QVariantList m_actions;
    QVariantMap m_media;
    QVariantMap m_timer;
    bool m_open = false;
    bool m_copying = false;
    bool m_copyFailed = false;
    std::function<void(const QString &)> m_clipSet;
    std::function<bool()> m_clipHeld;
    void copyDone(const QString &id, bool held);
    QString m_lastAnnouncedQuestionId;
    QString m_announcement;
    QElapsedTimer m_itemChangedTimer;
    int m_answerGuardMs = 400;
    std::function<void(quint32, const QString &)> m_openCardHandler;
};
