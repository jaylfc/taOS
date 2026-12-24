// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QJsonObject>
#include <QObject>
#include <QTimer>
#include <QVariantList>
#include <functional>

namespace TaosSettings {

struct UpdatePrograms {
    QString program = QStringLiteral("/usr/lib/taos/update/taos-desktop-update");
    QString elevate = QStringLiteral("/usr/bin/pkexec");
    int pollMs = 1000;
    int startTimeoutMs = 20000;   // how long an accepted action may stay silent
};

// Settings > Software update: a face over taos-desktop-update (native/update). It keeps no update state of its own:
// "status" and "check" are asked as the person, "install <commit>" and "back" through pkexec, and progress is read
// back from "status". Nothing here takes a path or an address from anywhere.
//   view: "checking" | "available" | "uptodate" | "offline" | "unverified" | "error" | "working" | "missing"
class UpdatePage : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString view READ view NOTIFY changed)
    Q_PROPERTY(QString message READ message NOTIFY changed)
    Q_PROPERTY(QString installed READ installed NOTIFY changed)
    Q_PROPERTY(QString offerText READ offerText NOTIFY changed)
    Q_PROPERTY(QVariantList changes READ changes NOTIFY changed)
    Q_PROPERTY(bool canGoBack READ canGoBack NOTIFY changed)
    Q_PROPERTY(QString previous READ previous NOTIFY changed)
    Q_PROPERTY(QString step READ step NOTIFY changed)
    Q_PROPERTY(int percent READ percent NOTIFY changed)
    Q_PROPERTY(QString outcome READ outcome NOTIFY changed)          // "", "done", "failed": of the last action
    Q_PROPERTY(QString outcomeText READ outcomeText NOTIFY changed)
    Q_PROPERTY(QVariantList history READ history NOTIFY changed)
public:
    using Programs = UpdatePrograms;
    explicit UpdatePage(const Programs &p = Programs(), QObject *parent = nullptr);

    QString view() const;
    QString message() const { return m_message; }
    QString installed() const;
    QString offerText() const;
    QVariantList changes() const;
    bool canGoBack() const { return m_status.value(QLatin1String("can_go_back")).toBool(); }
    QString previous() const;
    QString step() const;
    int percent() const;
    QString outcome() const { return m_outcome; }
    QString outcomeText() const { return m_outcomeText; }
    QVariantList history() const;

    Q_INVOKABLE void refresh();   // status, then check
    Q_INVOKABLE void install();   // the version "check" offered
    Q_INVOKABLE void goBack();
signals:
    void changed();
private:
    using Done = std::function<void(int exit, const QByteArray &out, const QByteArray &err)>;
    void run(const QString &program, const QStringList &args, const Done &done);
    void readStatus(const std::function<void()> &then = {});
    void act(const QStringList &args);
    void poll();
    void finish(const QString &outcome, const QString &text);

    Programs m_programs;
    QJsonObject m_status, m_check;
    QString m_message, m_outcome, m_outcomeText;
    QTimer m_poll;
    bool m_checking = false, m_acting = false;
    double m_since = 0;     // progress written before this belongs to an earlier run
    qint64 m_deadline = 0;
};

} // namespace TaosSettings
