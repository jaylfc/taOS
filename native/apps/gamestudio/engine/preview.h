// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The preview of a project, behind one interface so the face never knows how the picture is made. Two sources:
// the Godot runner (frames written by the engine binary, when one is installed) and a still snapshot drawn from
// the project's level. How a running game is finally embedded is an open engineering question; the face does not
// change when that is settled, only a new source is added.
#include <QObject>
#include <QProcess>
#include <QSize>
#include <QStringList>
#include <QTimer>
#include <QUrl>

#include "projects.h"

namespace Taos::Game {

class PreviewSource : public QObject
{
    Q_OBJECT
    Q_PROPERTY(State state READ state NOTIFY stateChanged)
    Q_PROPERTY(QString stateName READ stateName NOTIFY stateChanged)
    Q_PROPERTY(QString kind READ kind CONSTANT)
    Q_PROPERTY(QUrl frame READ frame NOTIFY frameChanged)
    Q_PROPERTY(int frameCount READ frameCount NOTIFY frameChanged)
    Q_PROPERTY(QString errorText READ errorText NOTIFY stateChanged)
    Q_PROPERTY(QString detail READ detail NOTIFY stateChanged)
    Q_PROPERTY(bool resumable READ resumable NOTIFY stateChanged)
public:
    enum State { Idle, Loading, Live, Paused, Error };
    Q_ENUM(State)
    explicit PreviewSource(QObject *parent = nullptr) : QObject(parent) {}

    State state() const { return m_state; }
    QString stateName() const;
    /// "godot" (moving frames from the engine) or "snapshot" (one still picture).
    virtual QString kind() const = 0;
    QUrl frame() const { return m_frame; }
    int frameCount() const { return m_frames; }
    QString errorText() const { return m_error; }
    /// One line on what the source is doing ("Starting the engine", "Still picture of the level").
    QString detail() const { return m_detail; }
    /// True when the preview is paused and can continue (false when the run ended by itself).
    bool resumable() const { return m_state == Paused && canResume(); }

    /// The only moves the preview may make. Everything else is refused and changes nothing.
    static bool canMove(State from, State to);

    /// Idle or Error -> Loading. False (and no change) from any other state.
    Q_INVOKABLE bool start(const QString &projectDir);
    Q_INVOKABLE bool pause();      // Live -> Paused
    Q_INVOKABLE bool resume();     // Paused -> Live
    Q_INVOKABLE void stop();       // anything -> Idle

Q_SIGNALS:
    void stateChanged();
    void frameChanged();

protected:
    virtual bool doStart(const QString &projectDir, QString *error) = 0;
    virtual void doPause() {}
    virtual void doResume() {}
    virtual void doStop() {}
    /// False when there is nothing left to continue (the run ended by itself).
    virtual bool canResume() const { return true; }
    /// A new picture. The first one moves Loading to Live. Ignored unless Loading or Live.
    void reportFrame(const QString &path);
    void reportError(const QString &text);
    /// The source finished by itself: the last picture stays, Paused.
    void reportEnded();
    void setDetail(const QString &d);

private:
    bool move(State to);
    State m_state = Idle;
    QUrl m_frame;
    int m_frames = 0;
    QString m_error;
    QString m_detail;
    friend class TstGamePreview;
};

/// One still picture drawn from the project's level. Always available.
class SnapshotPreviewSource : public PreviewSource
{
    Q_OBJECT
public:
    explicit SnapshotPreviewSource(QObject *parent = nullptr) : PreviewSource(parent) {}
    QString kind() const override { return QStringLiteral("snapshot"); }

protected:
    bool doStart(const QString &projectDir, QString *error) override;
};

struct GodotOptions
{
    QString program;                 // the engine binary
    QStringList wrapper;             // a command put in front (a hidden display); empty runs the binary directly
    int fps = 12;
    QSize size = QSize(960, 540);
    int firstFrameTimeoutMs = 20000;
    int pollMs = 150;
};
/// The command that gives the engine a display nobody sees, or empty with the reason when there is none: the
/// runner never opens a window on the person's screen.
QStringList hiddenDisplayWrapper(QString *whyNot);

/// Frames from the engine binary: it runs the project with its movie writer and the newest finished frame is the
/// picture. Pause and resume stop and continue the process.
class GodotPreviewSource : public PreviewSource
{
    Q_OBJECT
public:
    explicit GodotPreviewSource(const GodotOptions &options, QObject *parent = nullptr);
    ~GodotPreviewSource() override;
    QString kind() const override { return QStringLiteral("godot"); }
    qint64 processId() const { return m_proc ? m_proc->processId() : 0; }
    static QStringList arguments(const GodotOptions &o, const QString &projectDir, const QString &framesDir);
    /// The newest frame that is safe to show: the newest but one, since the newest may still be being written.
    static QString newestFinishedFrame(const QString &framesDir, bool processEnded);

protected:
    bool doStart(const QString &projectDir, QString *error) override;
    void doPause() override;
    void doResume() override;
    void doStop() override;
    bool canResume() const override { return m_proc != nullptr; }

private:
    void poll();
    void finished(int code, QProcess::ExitStatus status);
    GodotOptions m_o;
    QProcess *m_proc = nullptr;
    QTimer m_poll;
    QTimer m_firstFrame;
    QString m_framesDir;
    QString m_shown;
    bool m_stopping = false;
};

/// The Godot runner when the engine binary and a hidden display are there, otherwise the snapshot.
PreviewSource *makePreviewSource(QObject *parent);

// ---- the same thing for the command line: a preview that outlives the command that started it ----------------
/// Starts a preview for the project and records it in the project (.taos/preview.json): pid, the process start
/// time, the frames folder and the kind.
Outcome previewStart(const ProjectStore &store, const QString &projectId);
Outcome previewStatus(const ProjectStore &store, const QString &projectId);
/// Stops only the recorded process, and only when its start time still matches the record.
Outcome previewStop(const ProjectStore &store, const QString &projectId);

} // namespace Taos::Game
