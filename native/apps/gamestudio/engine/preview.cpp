// SPDX-License-Identifier: AGPL-3.0-or-later
#include "preview.h"

#include <QDir>
#include <QElapsedTimer>
#include <QFile>
#include <QFileInfo>
#include <QStandardPaths>
#include <QThread>

#include <signal.h>

using namespace Qt::StringLiterals;

namespace Taos::Game {

namespace {
// Signals the process and what it started. The process was put in its own session when it was started, so the
// group holds nothing but the preview; if there is no such group, only the process itself is signalled.
void signalTree(qint64 pid, int sig)
{
    if (pid <= 1)
        return;
    if (::kill(pid_t(-pid), sig) != 0)
        ::kill(pid_t(pid), sig);
}
void ownSession(QProcess *p)
{
    QProcess::UnixProcessParameters params;
    params.flags = QProcess::UnixProcessFlag::CreateNewSession;
    p->setUnixProcessParameters(params);
}
// The engine draws on the hidden display only: it is never handed the person's own session, and it draws in
// software so it does not take a graphics card that other work is using.
void hiddenEnvironment(QProcess *p, bool wrapped)
{
    if (!wrapped)
        return;
    QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
    env.remove(u"WAYLAND_DISPLAY"_s);
    env.insert(u"LIBGL_ALWAYS_SOFTWARE"_s, u"1"_s);
    p->setProcessEnvironment(env);
}
QString lastLines(const QByteArray &text, int n)
{
    QStringList keep;
    const QStringList lines = QString::fromUtf8(text).split(u'\n', Qt::SkipEmptyParts);
    for (int i = qMax(0, int(lines.size()) - n); i < lines.size(); ++i)
        keep << lines.at(i).trimmed();
    return keep.join(u' ');
}
QString framesDirOf(const QString &projectDir) { return projectDir + u"/.taos/preview-frames"_s; }
QString recordOf(const QString &projectDir) { return projectDir + u"/.taos/preview.json"_s; }

Outcome drawSnapshot(const QString &projectDir, QString *frame)
{
    bool ok = false;
    QString err;
    const QJsonObject game = readJsonFile(projectDir + u"/game.json"_s, &ok, &err);
    if (!ok)
        return Outcome::fail(u"The project cannot be shown: %1."_s.arg(err.contains(u"game.json"_s) ? err : u"game.json: "_s + err));
    const Level level = Level::fromJson(game.value(u"level"_s).toObject());
    QString why;
    if (!level.valid(&why))
        return Outcome::fail(u"The level cannot be drawn: %1"_s.arg(why));
    const QString out = projectDir + u"/.taos/snapshot.png"_s;
    if (!QDir().mkpath(projectDir + u"/.taos"_s) || !renderLevel(level, QSize(1280, 720)).save(out))
        return Outcome::fail(u"The picture could not be written into the project."_s);
    *frame = out;
    return Outcome::good();
}
} // namespace

// ---- the state machine --------------------------------------------------------------------------------------------
QString PreviewSource::stateName() const
{
    switch (m_state) {
    case Idle: return u"idle"_s;
    case Loading: return u"loading"_s;
    case Live: return u"live"_s;
    case Paused: return u"paused"_s;
    case Error: return u"error"_s;
    }
    return {};
}

bool PreviewSource::canMove(State from, State to)
{
    switch (from) {
    case Idle: return to == Loading;
    case Loading: return to == Live || to == Error || to == Idle;
    case Live: return to == Paused || to == Error || to == Idle;
    case Paused: return to == Live || to == Idle || to == Error;
    case Error: return to == Loading || to == Idle;
    }
    return false;
}

bool PreviewSource::move(State to)
{
    if (!canMove(m_state, to))
        return false;
    m_state = to;
    Q_EMIT stateChanged();
    return true;
}

bool PreviewSource::start(const QString &projectDir)
{
    if (m_state != Idle && m_state != Error)
        return false;
    m_error.clear();
    m_frames = 0;
    m_frame.clear();
    m_detail.clear();
    Q_EMIT frameChanged();
    move(Loading);
    QString err;
    if (!doStart(projectDir, &err))
        reportError(err);
    return true;
}

bool PreviewSource::pause()
{
    if (m_state != Live)
        return false;
    doPause();
    return move(Paused);
}

bool PreviewSource::resume()
{
    if (m_state != Paused || !canResume())
        return false;
    doResume();
    return move(Live);
}

void PreviewSource::stop()
{
    doStop();
    m_error.clear();
    m_detail.clear();
    if (m_state != Idle)
        move(Idle);
}

void PreviewSource::reportFrame(const QString &path)
{
    if (m_state != Loading && m_state != Live)
        return;
    m_frame = QUrl::fromLocalFile(path);
    ++m_frames;
    Q_EMIT frameChanged();
    if (m_state == Loading)
        move(Live);
}

void PreviewSource::reportError(const QString &text)
{
    if (m_state == Idle || m_state == Error)
        return;
    m_error = text.isEmpty() ? u"The preview stopped and gave no reason."_s : text;
    move(Error);
}

void PreviewSource::reportEnded()
{
    if (m_state == Live)
        move(Paused);
    else if (m_state == Loading)
        reportError(u"The engine ended before it drew a picture."_s);
}

void PreviewSource::setDetail(const QString &d)
{
    if (d == m_detail)
        return;
    m_detail = d;
    Q_EMIT stateChanged();
}

// ---- the snapshot -------------------------------------------------------------------------------------------------
bool SnapshotPreviewSource::doStart(const QString &projectDir, QString *)
{
    setDetail(u"Drawing the level"_s);
    // drawn on the next turn of the event loop, so "loading" is a state the face really shows
    QTimer::singleShot(0, this, [this, projectDir] {
        if (state() != Loading)
            return;
        QString frame;
        const Outcome r = drawSnapshot(projectDir, &frame);
        if (!r.ok) {
            reportError(r.error);
            return;
        }
        setDetail(u"A still picture of the level"_s);
        reportFrame(frame);
    });
    return true;
}

// ---- the Godot runner ---------------------------------------------------------------------------------------------
QStringList hiddenDisplayWrapper(QString *whyNot)
{
    if (whyNot) whyNot->clear();
    if (qEnvironmentVariableIsSet("TAOS_GAME_PREVIEW_WRAPPER")) {
        const QString v = qEnvironmentVariable("TAOS_GAME_PREVIEW_WRAPPER");
        if (v == u"none"_s)      // the caller already gives the engine a display nobody sees
            return {};
        return v.split(u' ', Qt::SkipEmptyParts);
    }
    const QString xvfb = QStandardPaths::findExecutable(u"xvfb-run"_s);
    if (xvfb.isEmpty()) {
        if (whyNot) *whyNot = u"There is no hidden display to run the engine on, and it is never run on your screen."_s;
        return {};
    }
    return {xvfb, u"-a"_s, u"-s"_s, u"-screen 0 1280x720x24"_s};
}

GodotPreviewSource::GodotPreviewSource(const GodotOptions &options, QObject *parent) : PreviewSource(parent), m_o(options)
{
    m_poll.setInterval(m_o.pollMs);
    connect(&m_poll, &QTimer::timeout, this, &GodotPreviewSource::poll);
    m_firstFrame.setSingleShot(true);
    connect(&m_firstFrame, &QTimer::timeout, this, [this] {
        const QString said = m_proc ? lastLines(m_proc->readAllStandardError(), 3) : QString();
        doStop();
        reportError(u"No picture came from the engine in %1 seconds.%2"_s.arg(m_o.firstFrameTimeoutMs / 1000)
                        .arg(said.isEmpty() ? QString() : u" It said: "_s + said));
    });
}

GodotPreviewSource::~GodotPreviewSource() { doStop(); }

QStringList GodotPreviewSource::arguments(const GodotOptions &o, const QString &projectDir, const QString &framesDir)
{
    return {u"--path"_s, projectDir, u"--write-movie"_s, framesDir + u"/frame.png"_s, u"--fixed-fps"_s, QString::number(o.fps),
            u"--resolution"_s, u"%1x%2"_s.arg(o.size.width()).arg(o.size.height()), u"--audio-driver"_s, u"Dummy"_s};
}

QString GodotPreviewSource::newestFinishedFrame(const QString &framesDir, bool processEnded)
{
    const QStringList frames = QDir(framesDir).entryList({u"frame*.png"_s}, QDir::Files, QDir::Name);
    const int at = int(frames.size()) - (processEnded ? 1 : 2);
    return at >= 0 ? framesDir + u'/' + frames.at(at) : QString();
}

bool GodotPreviewSource::doStart(const QString &projectDir, QString *error)
{
    doStop();
    m_stopping = false;
    m_shown.clear();
    m_framesDir = framesDirOf(projectDir);
    // only ever this folder of frames, made by an earlier preview of the same project
    QDir(m_framesDir).removeRecursively();
    if (!QDir().mkpath(m_framesDir)) {
        *error = u"The folder for the preview's pictures could not be made."_s;
        return false;
    }
    m_proc = new QProcess(this);
    ownSession(m_proc);
    hiddenEnvironment(m_proc, !m_o.wrapper.isEmpty());
    QStringList cmd = m_o.wrapper;
    cmd << m_o.program;
    cmd << arguments(m_o, projectDir, m_framesDir);
    QProcess *proc = m_proc;
    connect(proc, &QProcess::errorOccurred, this, [this, proc](QProcess::ProcessError e) {
        if (proc != m_proc || m_stopping || e != QProcess::FailedToStart)
            return;
        const QString why = proc->errorString();
        doStop();
        reportError(u"The engine could not be started: %1."_s.arg(why));
    });
    connect(proc, &QProcess::finished, this, [this, proc](int code, QProcess::ExitStatus st) {
        if (proc == m_proc)
            finished(code, st);
    });
    setDetail(u"Starting the engine"_s);
    proc->start(cmd.first(), cmd.mid(1));
    if (proc != m_proc)      // it failed to start at once: the error is already reported
        return true;
    m_poll.start();
    m_firstFrame.start(m_o.firstFrameTimeoutMs);
    return true;
}

void GodotPreviewSource::poll()
{
    const QString f = newestFinishedFrame(m_framesDir, m_proc == nullptr);
    if (f.isEmpty() || f == m_shown)
        return;
    m_firstFrame.stop();
    m_shown = f;
    setDetail(u"Running in the engine"_s);
    reportFrame(f);
    // keep the folder small: nothing older than the picture on screen is needed again
    const QDir d(m_framesDir);
    const QString shownName = QFileInfo(f).fileName();
    for (const QString &name : d.entryList({u"frame*.png"_s}, QDir::Files, QDir::Name)) {
        if (name >= shownName)
            break;
        QFile::remove(d.filePath(name));
    }
}

void GodotPreviewSource::finished(int code, QProcess::ExitStatus status)
{
    if (m_stopping)
        return;
    const QString said = lastLines(m_proc->readAllStandardError(), 3);
    m_proc->deleteLater();
    m_proc = nullptr;
    m_poll.stop();
    m_firstFrame.stop();
    if (status != QProcess::NormalExit || code != 0) {
        reportError(said.isEmpty() ? u"The engine stopped unexpectedly (code %1)."_s.arg(code)
                                   : u"The engine stopped: %1"_s.arg(said));
        return;
    }
    // it ended by itself: the last frame is whole now
    const QString last = newestFinishedFrame(m_framesDir, true);
    if (!last.isEmpty() && last != m_shown) {
        m_shown = last;
        reportFrame(last);
    }
    setDetail(u"The run ended"_s);
    reportEnded();
}

void GodotPreviewSource::doPause()
{
    if (m_proc && m_proc->state() != QProcess::NotRunning)
        signalTree(m_proc->processId(), SIGSTOP);
    m_poll.stop();
}

void GodotPreviewSource::doResume()
{
    if (m_proc && m_proc->state() != QProcess::NotRunning)
        signalTree(m_proc->processId(), SIGCONT);
    m_poll.start();
}

void GodotPreviewSource::doStop()
{
    m_poll.stop();
    m_firstFrame.stop();
    if (!m_proc)
        return;
    m_stopping = true;
    QProcess *p = m_proc;
    m_proc = nullptr;
    if (p->state() != QProcess::NotRunning) {
        const qint64 pid = p->processId();
        signalTree(pid, SIGCONT);    // a stopped process cannot act on the request to end
        signalTree(pid, SIGTERM);
        if (!p->waitForFinished(2000)) {
            signalTree(pid, SIGKILL);
            p->waitForFinished(2000);
        }
    }
    p->disconnect(this);
    p->deleteLater();
}

PreviewSource *makePreviewSource(QObject *parent)
{
    const QString godot = findTool(u"godot"_s);
    if (godot.isEmpty())
        return new SnapshotPreviewSource(parent);
    QString whyNot;
    GodotOptions o;
    o.program = godot;
    o.wrapper = hiddenDisplayWrapper(&whyNot);
    if (!whyNot.isEmpty())
        return new SnapshotPreviewSource(parent);
    return new GodotPreviewSource(o, parent);
}

// ---- the command line's preview -----------------------------------------------------------------------------------
Outcome previewStatus(const ProjectStore &store, const QString &projectId)
{
    const Outcome proj = store.get(projectId);
    if (!proj.ok)
        return proj;
    bool ok = false;
    const QJsonObject rec = readJsonFile(recordOf(store.projectDir(projectId)), &ok, nullptr);
    if (!ok)
        return Outcome::good({{u"state"_s, u"idle"_s}});
    QJsonObject out{{u"kind"_s, rec.value(u"kind"_s)}, {u"started"_s, rec.value(u"started"_s)}};
    if (rec.value(u"kind"_s).toString() == u"snapshot"_s) {
        out.insert(u"state"_s, u"live"_s);
        out.insert(u"frame"_s, rec.value(u"frame"_s));
        return Outcome::good(out);
    }
    const qint64 pid = qint64(rec.value(u"pid"_s).toDouble());
    const bool alive = processStartTicks(pid) != 0 && processStartTicks(pid) == qint64(rec.value(u"startTicks"_s).toDouble());
    const QString frame = GodotPreviewSource::newestFinishedFrame(rec.value(u"framesDir"_s).toString(), !alive);
    out.insert(u"pid"_s, double(pid));
    out.insert(u"frame"_s, frame);
    out.insert(u"state"_s, alive ? (frame.isEmpty() ? u"loading"_s : u"live"_s) : u"ended"_s);
    return Outcome::good(out);
}

Outcome previewStart(const ProjectStore &store, const QString &projectId)
{
    const Outcome proj = store.get(projectId);
    if (!proj.ok)
        return proj;
    const QString dir = store.projectDir(projectId);
    const Outcome now = previewStatus(store, projectId);
    const QString state = now.value.value(u"state"_s).toString();
    if (now.value.value(u"kind"_s).toString() == u"godot"_s && (state == u"live"_s || state == u"loading"_s))
        return Outcome::fail(u"A preview of this project is already running. Stop it first."_s);
    QJsonObject rec{{u"version"_s, 1}, {u"started"_s, isoNow()}};
    QString whyNot;
    const QString godot = findTool(u"godot"_s);
    const QStringList wrapper = godot.isEmpty() ? QStringList() : hiddenDisplayWrapper(&whyNot);
    if (godot.isEmpty() || !whyNot.isEmpty()) {
        QString frame;
        const Outcome drawn = drawSnapshot(dir, &frame);
        if (!drawn.ok)
            return drawn;
        rec.insert(u"kind"_s, u"snapshot"_s);
        rec.insert(u"frame"_s, frame);
        rec.insert(u"why"_s, godot.isEmpty() ? u"The engine is not installed, so this is a still picture."_s : whyNot);
    } else {
        const QString frames = framesDirOf(dir);
        QDir(frames).removeRecursively();
        if (!QDir().mkpath(frames))
            return Outcome::fail(u"The folder for the preview's pictures could not be made."_s);
        GodotOptions o;
        o.program = godot;
        QStringList cmd = wrapper;
        cmd << godot << GodotPreviewSource::arguments(o, dir, frames);
        QProcess p;
        ownSession(&p);
        hiddenEnvironment(&p, !wrapper.isEmpty());
        p.setProgram(cmd.first());
        p.setArguments(cmd.mid(1));
        p.setStandardOutputFile(dir + u"/.taos/preview.log"_s);
        p.setStandardErrorFile(dir + u"/.taos/preview.log"_s);
        qint64 pid = 0;
        if (!p.startDetached(&pid) || pid <= 0)
            return Outcome::fail(u"The engine could not be started: %1."_s.arg(p.errorString()));
        rec.insert(u"kind"_s, u"godot"_s);
        rec.insert(u"pid"_s, double(pid));
        rec.insert(u"startTicks"_s, double(processStartTicks(pid)));
        rec.insert(u"framesDir"_s, frames);
    }
    QString err;
    if (!writeJsonAtomic(recordOf(dir), rec, &err)) {
        // a preview nobody could stop later must not be left running
        if (rec.contains(u"pid"_s))
            signalTree(qint64(rec.value(u"pid"_s).toDouble()), SIGTERM);
        return Outcome::fail(u"The preview could not be recorded, so it was not started: %1."_s.arg(err));
    }
    Outcome out = previewStatus(store, projectId);
    if (out.ok && rec.contains(u"pid"_s))
        out.value.insert(u"pid"_s, rec.value(u"pid"_s));
    return out;
}

Outcome previewStop(const ProjectStore &store, const QString &projectId)
{
    const Outcome proj = store.get(projectId);
    if (!proj.ok)
        return proj;
    const QString dir = store.projectDir(projectId);
    bool ok = false;
    const QJsonObject rec = readJsonFile(recordOf(dir), &ok, nullptr);
    if (!ok)
        return Outcome::good({{u"state"_s, u"idle"_s}});
    if (rec.value(u"kind"_s).toString() == u"godot"_s) {
        const qint64 pid = qint64(rec.value(u"pid"_s).toDouble());
        const qint64 ticks = processStartTicks(pid);
        if (ticks != 0) {
            if (ticks != qint64(rec.value(u"startTicks"_s).toDouble()))
                return Outcome::fail(u"Process %1 is not the one this preview started, so it was left alone."_s.arg(pid));
            signalTree(pid, SIGCONT);
            signalTree(pid, SIGTERM);
            QElapsedTimer t;
            t.start();
            while (processStartTicks(pid) == ticks && t.elapsed() < 2500)
                QThread::msleep(50);
            if (processStartTicks(pid) == ticks)
                signalTree(pid, SIGKILL);
        }
        QDir(framesDirOf(dir)).removeRecursively();
    }
    if (!QFile::remove(recordOf(dir)))
        return Outcome::fail(u"The preview was stopped, but its record could not be removed."_s);
    return Outcome::good({{u"state"_s, u"idle"_s}});
}

} // namespace Taos::Game
