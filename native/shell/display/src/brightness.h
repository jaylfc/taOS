// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Screen brightness, without ever waiting on the screen: every read and write is a child process whose answer comes
// back later. Two ways, in this order: the compositor's own control (kscreen-doctor, KWin), else the machine's
// backlight (read from sysfs, set through logind, which needs no root). Neither: `available` stays false.
#include <QByteArray>
#include <QObject>
#include <QString>
#include <QStringList>

#include <functional>

class Brightness : public QObject {
    Q_OBJECT
    Q_PROPERTY(bool available READ available NOTIFY changed)
    Q_PROPERTY(int percent READ percent NOTIFY changed)
    Q_PROPERTY(QString output READ output NOTIFY changed)
    Q_PROPERTY(QString errorText READ errorText NOTIFY changed)
public:
    static constexpr int kMin = 5;   // never a black screen from a slider
    using Done = std::function<void(bool ok, const QByteArray &out)>;
    using Run = std::function<void(const QString &program, const QStringList &args, const Done &done)>;
    static Run processRunner(QObject *context);

    explicit Brightness(Run run = {}, const QString &backlightDir = QStringLiteral("/sys/class/backlight"), QObject *parent = nullptr);

    bool available() const { return m_way != Way::None; }
    int percent() const { return m_percent; }
    QString output() const { return m_output; }   // the screen (or backlight) the number belongs to
    QString errorText() const { return m_error; }
    bool busy() const { return m_setting || m_reading; }

    // Read again. `preferred`: the screen to show when it can do it (the one the person is looking at).
    Q_INVOKABLE void refresh(const QString &preferred = {});
    // kMin..100. While a write is under way only the newest value waits (a drag does not queue hundreds).
    Q_INVOKABLE void setPercent(int percent);

signals:
    void changed();
    void idle();   // no read and no write is left under way

private:
    enum class Way { None, Compositor, Backlight };
    void readBacklight();
    void write();
    void finish(Way way, const QString &output, int percent, int rawMax = 0);

    Run m_run;
    QString m_backlightDir, m_output, m_preferred, m_error;
    Way m_way = Way::None;
    int m_percent = 0, m_rawMax = 0, m_wanted = -1;
    bool m_setting = false, m_reading = false;
    unsigned m_generation = 0;   // a write makes an older read stale
};
