// SPDX-License-Identifier: AGPL-3.0-or-later
#include "brightness.h"

#include "applaunch.h"

#include <QDir>
#include <QProcess>
#include <QProcessEnvironment>
#include <QRegularExpression>
#include <QTimer>

using namespace Qt::StringLiterals;

namespace {
constexpr int kTimeoutMs = 5000;

struct Screen { QString name; int percent; };

// `kscreen-doctor -o` is the one place a released Plasma 6.3 reports brightness (its -j output has none).
QList<Screen> capable(const QByteArray &out) {
    static const QRegularExpression colour(u"\x1b\\[[0-9;]*m"_s);
    static const QRegularExpression head(u"^Output:\\s+\\d+\\s+(\\S+)"_s);
    static const QRegularExpression control(u"Brightness control:\\s*supported, set to (\\d+)%"_s);
    QList<Screen> found;
    QString name;
    const QStringList lines = QString::fromUtf8(out).remove(colour).split(u'\n');
    for (const QString &line : lines) {
        if (const auto h = head.match(line); h.hasMatch()) name = h.captured(1);
        else if (const auto c = control.match(line); c.hasMatch() && !name.isEmpty()) found << Screen{name, c.captured(1).toInt()};
    }
    return found;
}
}   // namespace

Brightness::Run Brightness::processRunner(QObject *context) {
    return [context](const QString &program, const QStringList &args, const Done &done) {
        auto *p = new QProcess(context);
        auto *limit = new QTimer(p);
        limit->setSingleShot(true);
        QObject::connect(limit, &QTimer::timeout, p, &QProcess::kill);   // only the child started here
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
        // Without what only a shell part may have (the layer-shell surface setting): kscreen-doctor is a Qt program.
        QProcessEnvironment env = taos::cleanAppEnvironment(QProcessEnvironment::systemEnvironment());
        env.insert(u"LC_ALL"_s, u"C"_s);
        p->setProcessEnvironment(env);
        limit->start(kTimeoutMs);
        p->start(program, args);
    };
}

Brightness::Brightness(Run run, const QString &backlightDir, QObject *parent)
    : QObject(parent), m_run(run ? std::move(run) : processRunner(this)), m_backlightDir(backlightDir) {}

void Brightness::refresh(const QString &preferred) {
    if (!preferred.isEmpty()) m_preferred = preferred;
    if (m_reading || m_setting) return;
    m_reading = true;
    const unsigned generation = m_generation;
    m_run(u"kscreen-doctor"_s, {u"-o"_s}, [this, generation](bool ok, const QByteArray &out) {
        if (generation != m_generation) { m_reading = false; return; }
        const QList<Screen> screens = ok ? capable(out) : QList<Screen>();
        if (screens.isEmpty()) { readBacklight(); return; }
        Screen pick = screens.first();
        for (const Screen &s : screens)
            if (s.name == m_preferred) pick = s;
        finish(Way::Compositor, pick.name, pick.percent);
    });
}

void Brightness::readBacklight() {
    const QStringList found = QDir(m_backlightDir).entryList(QDir::Dirs | QDir::NoDotAndDotDot, QDir::Name);
    if (found.isEmpty()) { finish(Way::None, {}, 0); return; }
    const QString name = found.first(), dir = m_backlightDir + u'/' + name + u'/';
    const unsigned generation = m_generation;
    // Read in a child too: some firmware takes its time over these two files.
    m_run(u"cat"_s, {dir + u"max_brightness"_s, dir + u"brightness"_s}, [this, name, generation](bool ok, const QByteArray &out) {
        if (generation != m_generation) { m_reading = false; return; }
        const QList<QByteArray> v = out.simplified().split(' ');
        const int max = ok && v.size() == 2 ? v.at(0).toInt() : 0;
        if (max <= 0) { finish(Way::None, {}, 0); return; }
        finish(Way::Backlight, name, qRound(100.0 * v.at(1).toInt() / max), max);
    });
}

void Brightness::finish(Way way, const QString &output, int percent, int rawMax) {
    m_reading = false;
    m_way = way;
    m_output = output;
    m_percent = qBound(0, percent, 100);
    m_rawMax = rawMax;
    emit changed();
    if (!busy()) emit idle();
}

void Brightness::setPercent(int percent) {
    if (!available()) return;
    m_percent = qBound(kMin, percent, 100);
    m_wanted = m_percent;
    ++m_generation;
    m_error.clear();
    emit changed();
    if (!m_setting) write();
}

void Brightness::write() {
    const int percent = m_wanted;
    m_wanted = -1;
    m_setting = true;
    const Done done = [this](bool ok, const QByteArray &) {
        m_setting = false;
        if (m_wanted >= 0) { write(); return; }
        if (!ok) {
            m_error = tr("The screen did not take the new brightness.");
            emit changed();
            refresh();   // show what the screen really has
            return;
        }
        emit idle();
    };
    if (m_way == Way::Compositor) {
        m_run(u"kscreen-doctor"_s, {u"output.%1.brightness.%2"_s.arg(m_output).arg(percent)}, done);
    } else {
        m_run(u"busctl"_s,
              {u"call"_s, u"org.freedesktop.login1"_s, u"/org/freedesktop/login1/session/auto"_s,
               u"org.freedesktop.login1.Session"_s, u"SetBrightness"_s, u"ssu"_s, u"backlight"_s, m_output,
               QString::number(qMax(1, qRound(m_rawMax * percent / 100.0)))},
              done);
    }
}
