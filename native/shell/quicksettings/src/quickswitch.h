// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// A switch of the phone's panel whose truth lies in another program (KWin). It says what that program says: a change
// counts only when it can be read back, else the switch goes back and says so in one line.
#include <QByteArray>
#include <QObject>
#include <QString>
#include <QStringList>

#include <functional>
#include <optional>

class QuickSwitch : public QObject {
    Q_OBJECT
    Q_PROPERTY(bool available READ available NOTIFY changed)
    Q_PROPERTY(bool on READ on NOTIFY changed)   // what was asked for while a change is on its way
    Q_PROPERTY(QString errorText READ errorText NOTIFY errorChanged)
public:
    using Done = std::function<void(bool ok, const QByteArray &out)>;
    using Runner = std::function<void(const QString &program, const QStringList &args, const Done &done)>;
    using HasProgram = std::function<bool(const QString &)>;
    // Runs a program and gives its output and its errors in one text. Ends it after five seconds.
    static Runner processRunner(QObject *context);

    bool available() const { return m_available; }
    bool on() const { return m_busy == Setting ? m_wanted : m_on; }
    QString errorText() const { return m_error; }

    Q_INVOKABLE void refresh();
    Q_INVOKABLE void set(bool on);

signals:
    void changed();
    void errorChanged();
    void announcement(const QString &text);

protected:
    using State = std::optional<bool>;   // none: this computer has no such switch, or it does not answer
    struct Words { QString on, off, failed; };
    QuickSwitch(Runner run, HasProgram has, const Words &words, QObject *parent);
    virtual void read(const std::function<void(State)> &done) = 0;
    virtual void write(bool on, const std::function<void(bool ok)> &done) = 0;
    virtual void tellAgain() {}   // the change is written, but the other program does not show it yet

    Runner m_run;
    HasProgram m_has;

private:
    void take(State state);
    void look(int triesLeft);
    void finish(State state, bool ok);

    enum Busy { Idle, Reading, Setting };
    Words m_words;
    Busy m_busy = Idle;
    bool m_available = false, m_on = false, m_wanted = false;
    std::optional<bool> m_next;   // asked for while busy
    QString m_error;
};

// The night light of KWin. Its interface on the bus can only be read; it is switched in kwinrc, and KWin hears of that
// through the notification `kwriteconfig6 --notify` sends (KWin's own `reconfigure` does not reach it). A busy KWin can
// miss that one and would then never change, so it is sent again while the change does not show.
class NightLight : public QuickSwitch {
    Q_OBJECT
public:
    explicit NightLight(Runner run = {}, HasProgram has = {}, QObject *parent = nullptr);
protected:
    void read(const std::function<void(State)> &done) override;
    void write(bool on, const std::function<void(bool)> &done) override;
    void tellAgain() override;
};

// Whether the phone's own screen turns by itself. Set with kscreen-doctor, which also ends well when it did not
// understand (the one of Debian 13 does not know the word), and read from the file KWin keeps its screens in.
class AutoRotation : public QuickSwitch {
    Q_OBJECT
public:
    static QString defaultFile();
    explicit AutoRotation(const QString &file = defaultFile(), Runner run = {}, HasProgram has = {}, QObject *parent = nullptr);
protected:
    void read(const std::function<void(State)> &done) override;
    void write(bool on, const std::function<void(bool)> &done) override;
private:
    QString m_file, m_screen;
};
