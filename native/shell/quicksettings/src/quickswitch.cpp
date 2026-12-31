// SPDX-License-Identifier: AGPL-3.0-or-later
#include "quickswitch.h"

#include "applaunch.h"

#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProcess>
#include <QStandardPaths>
#include <QTimer>

using namespace Qt::StringLiterals;

namespace {
constexpr int kTimeoutMs = 5000;
constexpr int kLookMs = 100;    // KWin takes a change over a moment later
constexpr int kLooks = 20;
constexpr int kTellAgain = 5;   // looks without the change after which the other program is told once more
bool hasProgram(const QString &name) { return !QStandardPaths::findExecutable(name).isEmpty(); }
} // namespace

QuickSwitch::Runner QuickSwitch::processRunner(QObject *context) {
    return [context](const QString &program, const QStringList &args, const Done &done) {
        auto *p = new QProcess(context);
        p->setProcessChannelMode(QProcess::MergedChannels);
        auto *limit = new QTimer(p);
        limit->setSingleShot(true);
        QObject::connect(limit, &QTimer::timeout, p, &QProcess::kill);
        const auto answer = [p, done](bool ok) {
            p->disconnect();
            p->deleteLater();
            done(ok, p->readAllStandardOutput());
        };
        QObject::connect(p, &QProcess::finished, p,
                         [answer](int code, QProcess::ExitStatus st) { answer(st == QProcess::NormalExit && code == 0); });
        QObject::connect(p, &QProcess::errorOccurred, p, [answer](QProcess::ProcessError e) {
            if (e == QProcess::FailedToStart) answer(false);
        });
        QProcessEnvironment env = taos::cleanAppEnvironment(QProcessEnvironment::systemEnvironment());
        env.insert(u"LC_ALL"_s, u"C"_s);
        p->setProcessEnvironment(env);
        limit->start(kTimeoutMs);
        p->start(program, args);
    };
}

QuickSwitch::QuickSwitch(Runner run, HasProgram has, const Words &words, QObject *parent)
    : QObject(parent), m_run(run ? std::move(run) : processRunner(this)), m_has(has ? std::move(has) : hasProgram), m_words(words) {}

void QuickSwitch::take(State state) {
    const bool available = state.has_value(), on = state.value_or(false), before = this->on();
    const bool same = m_available == available && before == on;
    m_available = available;
    m_on = on;
    m_busy = Idle;
    if (!same) emit changed();
}

void QuickSwitch::refresh() {
    if (m_busy != Idle) return;
    m_busy = Reading;
    read([this](State state) {
        take(state);
        if (const auto next = std::exchange(m_next, std::nullopt)) set(*next);
    });
}

void QuickSwitch::set(bool on) {
    if (m_busy != Idle) { m_next = on; return; }
    if (!m_available || m_on == on) return;
    m_busy = Setting;
    m_wanted = on;
    emit changed();
    write(on, [this](bool ok) {
        if (ok) look(kLooks);
        else read([this](State state) { finish(state, false); });
    });
}

void QuickSwitch::look(int triesLeft) {
    read([this, triesLeft](State state) {
        if (state == State(m_wanted)) finish(state, true);
        else if (triesLeft <= 1) finish(state, false);
        else {
            if ((triesLeft - 1) % kTellAgain == 0) tellAgain();
            QTimer::singleShot(kLookMs, this, [this, triesLeft] { look(triesLeft - 1); });
        }
    });
}

void QuickSwitch::finish(State state, bool ok) {
    ok = ok || state == State(m_wanted);   // what can be read back counts, not what the program said
    const bool on = m_wanted;
    // a program that does not answer once is not gone: the switch stays, as it was
    take(state.has_value() ? state : State(m_on));
    const QString error = ok ? QString() : m_words.failed;
    if (m_error != error) { m_error = error; emit errorChanged(); }
    emit announcement(ok ? (on ? m_words.on : m_words.off) : m_words.failed);
    if (const auto next = std::exchange(m_next, std::nullopt)) set(*next);
}

NightLight::NightLight(Runner run, HasProgram has, QObject *parent)
    : QuickSwitch(std::move(run), std::move(has), {tr("Night light on"), tr("Night light off"), tr("Night light could not be changed.")}, parent) {}

void NightLight::read(const std::function<void(State)> &done) {
    if (!m_has(u"kwriteconfig6"_s) || !m_has(u"busctl"_s)) { done({}); return; }
    const auto ask = [this](const QString &what, const std::function<void(State)> &answer) {
        m_run(u"busctl"_s, {u"--user"_s, u"get-property"_s, u"org.kde.KWin"_s, u"/org/kde/KWin/NightLight"_s, u"org.kde.KWin.NightLight"_s, what},
              [answer](bool ok, const QByteArray &out) {
                  const QByteArray word = out.trimmed();
                  answer(ok && word == "b true" ? State(true) : ok && word == "b false" ? State(false) : State());
              });
    };
    ask(u"available"_s, [ask, done](State available) {
        if (available == State(true)) ask(u"enabled"_s, done);
        else done({});
    });
}

void NightLight::write(bool on, const std::function<void(bool)> &done) {
    const auto put = [this](const QStringList &what, const Done &answer) {
        m_run(u"kwriteconfig6"_s, QStringList{u"--notify"_s, u"--file"_s, u"kwinrc"_s, u"--group"_s, u"NightColor"_s, u"--key"_s} + what, answer);
    };
    const auto active = [put, on, done] {
        put({u"Active"_s, u"--type"_s, u"bool"_s, on ? u"true"_s : u"false"_s}, [done](bool ok, const QByteArray &) { done(ok); });
    };
    if (!on) { active(); return; }
    // on means warm now, not from sunset on
    put({u"Mode"_s, u"Constant"_s}, [active, done](bool ok, const QByteArray &) { if (ok) active(); else done(false); });
}

void NightLight::tellAgain() {
    // {"NightColor": ["Active", "Mode"]}, each name as its bytes: what kwriteconfig6 --notify sends. Calling that again
    // would send nothing, because the file already says so.
    m_run(u"busctl"_s, {u"--user"_s, u"emit"_s, u"/kwinrc"_s, u"org.kde.kconfig.notify"_s, u"ConfigChanged"_s, u"a{saay}"_s,
                        u"1"_s, u"NightColor"_s, u"2"_s, u"6"_s, u"65"_s, u"99"_s, u"116"_s, u"105"_s, u"118"_s, u"101"_s,
                        u"4"_s, u"77"_s, u"111"_s, u"100"_s, u"101"_s}, [](bool, const QByteArray &) {});
}

QString AutoRotation::defaultFile() {
    return QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation) + u"/kwinoutputconfig.json"_s;
}

AutoRotation::AutoRotation(const QString &file, Runner run, HasProgram has, QObject *parent)
    : QuickSwitch(std::move(run), std::move(has), {tr("The screen turns with the phone"), tr("The screen stays as it is"), tr("Rotation could not be changed.")}, parent), m_file(file) {}

void AutoRotation::read(const std::function<void(State)> &done) {
    m_screen.clear();
    QFile f(m_file);
    if (!m_has(u"kscreen-doctor"_s) || !f.open(QIODevice::ReadOnly)) { done({}); return; }
    const QJsonArray parts = QJsonDocument::fromJson(f.readAll()).array();
    for (const QJsonValue &part : parts) {
        if (part[u"name"_s].toString() != u"outputs"_s) continue;
        const QJsonArray screens = part[u"data"_s].toArray();
        for (const QJsonValue &s : screens) {
            const QString name = s[u"connectorName"_s].toString();
            if (!name.startsWith(u"DSI"_s) && !name.startsWith(u"eDP"_s) && !name.startsWith(u"LVDS"_s)) continue;
            if (!s[u"autoRotation"_s].isString()) continue;
            m_screen = name;
            done(s[u"autoRotation"_s].toString() != u"Never"_s);
            return;
        }
    }
    done({});
}

void AutoRotation::write(bool on, const std::function<void(bool)> &done) {
    m_run(u"kscreen-doctor"_s, {u"output.%1.autoRotatePolicy.%2"_s.arg(m_screen, on ? u"always"_s : u"never"_s)},
          [done](bool ok, const QByteArray &out) { done(ok && !out.contains("Unable to parse")); });
}
