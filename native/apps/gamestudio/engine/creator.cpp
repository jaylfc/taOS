// SPDX-License-Identifier: AGPL-3.0-or-later
#include "creator.h"

#include <QDir>
#include <QEventLoop>
#include <QFile>
#include <QFileInfo>
#include <QTemporaryDir>
#include <QTimer>

#include <signal.h>

using namespace Qt::StringLiterals;

namespace Taos::Game {

namespace {
const QString kNoBlender = u"Blender is not installed on this computer."_s;

void ownSession(QProcess *p)
{
    QProcess::UnixProcessParameters params;
    params.flags = QProcess::UnixProcessFlag::CreateNewSession;
    p->setUnixProcessParameters(params);
}
// The process was started in its own session, so the group holds only what it started.
void endTree(QProcess *p)
{
    if (!p || p->state() == QProcess::NotRunning)
        return;
    const qint64 pid = p->processId();
    if (pid > 1 && ::kill(pid_t(-pid), SIGTERM) != 0)
        ::kill(pid_t(pid), SIGTERM);
    if (!p->waitForFinished(2000)) {
        if (::kill(pid_t(-pid), SIGKILL) != 0)
            ::kill(pid_t(pid), SIGKILL);
        p->waitForFinished(2000);
    }
}
QString lastLines(const QByteArray &text, int n)
{
    QStringList keep;
    const QStringList lines = QString::fromUtf8(text).split(u'\n', Qt::SkipEmptyParts);
    for (int i = qMax(0, int(lines.size()) - n); i < lines.size(); ++i)
        keep << lines.at(i).trimmed();
    return keep.join(u' ');
}
} // namespace

QString shapeForPrompt(const QString &prompt)
{
    const QString p = prompt.toLower();
    if (p.contains(u"barrel"_s) || p.contains(u"drum"_s)) return u"barrel"_s;
    if (p.contains(u"pillar"_s) || p.contains(u"column"_s)) return u"pillar"_s;
    if (p.contains(u"ramp"_s) || p.contains(u"slope"_s)) return u"ramp"_s;
    return u"crate"_s;
}

BlenderHeadlessCreator::BlenderHeadlessCreator(const QString &blender, QObject *parent) : AssetCreator(parent), m_blender(blender) {}

QStringList BlenderHeadlessCreator::arguments(const QString &script, const AssetRequest &r, const QString &outDir)
{
    return {u"--background"_s, u"--factory-startup"_s, u"--python"_s, script, u"--"_s,
            u"--name"_s, r.name, u"--shape"_s, r.shape.isEmpty() ? u"crate"_s : r.shape, u"--out"_s, outDir,
            u"--turntable"_s, QString::number(r.turntable), u"--lods"_s, QString::number(r.lods)};
}

void BlenderHeadlessCreator::create(const AssetRequest &request, const QString &outDir)
{
    auto failLater = [this](const QString &why) {
        QTimer::singleShot(0, this, [this, why] { Q_EMIT finished({{u"ok"_s, false}, {u"error"_s, why}}); });
    };
    if (m_blender.isEmpty())
        return failLater(kNoBlender);
    if (m_proc)
        return failLater(u"Blender is still making the last asset."_s);
    if (request.name.simplified().isEmpty())
        return failLater(u"An asset needs a name."_s);
    // Blender needs the script as a file: it is written beside the output, from the copy inside this program
    const QString script = outDir + u"/make_asset.py"_s;
    QFile::remove(script);
    QFile::remove(outDir + u"/result.json"_s);
    if (!QDir().mkpath(outDir) || !QFile::copy(u":/taos-game/tools/make_asset.py"_s, script))
        return failLater(u"The Blender script could not be written to %1."_s.arg(outDir));
    m_proc = new QProcess(this);
    ownSession(m_proc);
    QProcess *proc = m_proc;
    auto *timer = new QTimer(proc);
    timer->setSingleShot(true);
    auto done = [this, proc, outDir](const QString &error) {
        if (proc != m_proc)
            return;
        m_proc = nullptr;
        proc->deleteLater();
        if (!error.isEmpty()) {
            Q_EMIT finished({{u"ok"_s, false}, {u"error"_s, error}});
            return;
        }
        bool ok = false;
        QString err;
        QJsonObject res = readJsonFile(outDir + u"/result.json"_s, &ok, &err);
        if (!ok || !QFileInfo(res.value(u"model"_s).toString()).isFile()) {
            Q_EMIT finished({{u"ok"_s, false}, {u"error"_s, u"Blender finished but wrote no model."_s}});
            return;
        }
        res.insert(u"ok"_s, true);
        res.insert(u"tool"_s, u"Blender"_s);
        Q_EMIT finished(res);
    };
    connect(proc, &QProcess::errorOccurred, this, [proc, done](QProcess::ProcessError e) {
        if (e == QProcess::FailedToStart)
            done(u"Blender could not be started: %1."_s.arg(proc->errorString()));
    });
    connect(proc, &QProcess::finished, this, [proc, done](int code, QProcess::ExitStatus st) {
        if (st != QProcess::NormalExit || code != 0) {
            const QString said = lastLines(proc->readAllStandardError(), 3);
            done(said.isEmpty() ? u"Blender stopped unexpectedly (code %1)."_s.arg(code) : u"Blender stopped: %1"_s.arg(said));
        } else {
            done(QString());
        }
    });
    connect(timer, &QTimer::timeout, this, [this, proc, done] {
        if (proc != m_proc)
            return;
        proc->disconnect(this);
        endTree(proc);
        done(u"Blender did not finish in %1 seconds, so it was stopped."_s.arg(timeoutMs / 1000));
    });
    timer->start(timeoutMs);
    proc->start(m_blender, arguments(script, request, outDir));
}

Outcome fileAssetProposal(const ProposalStore &proposals, const QString &projectId, const AssetRequest &request,
                          const QJsonObject &creation)
{
    if (!creation.value(u"ok"_s).toBool())
        return Outcome::fail(creation.value(u"error"_s).toString(u"Blender made nothing."_s));
    const int pictures = int(creation.value(u"turntable"_s).toArray().size());
    const int lods = int(creation.value(u"lods"_s).toArray().size());
    const QJsonObject asset{{u"file"_s, creation.value(u"model"_s)}, {u"name"_s, request.name.simplified()},
                            {u"tool"_s, u"Blender"_s}, {u"toolVersion"_s, creation.value(u"toolVersion"_s)},
                            {u"prompt"_s, request.prompt}, {u"shape"_s, request.shape}, {u"licence"_s, u"own"_s},
                            {u"turntable"_s, creation.value(u"turntable"_s)}, {u"lods"_s, lods},
                            {u"triangles"_s, creation.value(u"triangles"_s)}};
    QJsonArray checks{QJsonObject{{u"name"_s, u"Model exported"_s}, {u"state"_s, u"passed"_s}}};
    checks.append(QJsonObject{{u"name"_s, u"%1 pictures rendered"_s.arg(pictures)}, {u"state"_s, pictures > 0 ? u"passed"_s : u"failed"_s}});
    checks.append(QJsonObject{{u"name"_s, u"%1 smaller versions"_s.arg(lods)}, {u"state"_s, lods > 0 ? u"passed"_s : u"skipped"_s}});
    return proposals.create(projectId, {{u"title"_s, request.name.simplified()},
        {u"summary"_s, request.prompt.isEmpty() ? u"A %1 made with Blender."_s.arg(request.shape)
                                                 : u"Made with Blender from: %1"_s.arg(request.prompt)},
        {u"agent"_s, request.agent}, {u"kind"_s, u"asset"_s}, {u"asset"_s, asset}, {u"checks"_s, checks}});
}

Outcome createAssetProposal(const ProposalStore &proposals, const ProjectStore &projects, const QString &projectId,
                            const AssetRequest &request, int timeoutMs)
{
    const Outcome proj = projects.get(projectId);
    if (!proj.ok)
        return proj;
    const QString blender = findTool(u"blender"_s);
    if (blender.isEmpty())
        return Outcome::fail(kNoBlender);
    // made in the project's own working folder, then moved into the proposal
    QTemporaryDir work(projects.projectDir(projectId) + u"/.taos/make-XXXXXX"_s);
    if (!work.isValid())
        return Outcome::fail(u"A working folder could not be made in the project."_s);
    BlenderHeadlessCreator creator(blender);
    creator.timeoutMs = timeoutMs;
    QJsonObject result;
    QEventLoop loop;
    QObject::connect(&creator, &AssetCreator::finished, &loop, [&](const QJsonObject &r) { result = r; loop.quit(); });
    creator.create(request, work.path());
    loop.exec();
    return fileAssetProposal(proposals, projectId, request, result);
}

Outcome openInBlender(const AssetStore &assets, const ProjectStore &projects, const QString &projectId, const QString &assetId)
{
    Q_UNUSED(projects)
    const Outcome a = assets.get(projectId, assetId);
    if (!a.ok)
        return a;
    const QString blender = findTool(u"blender"_s);
    if (blender.isEmpty())
        return Outcome::fail(kNoBlender);
    const QString file = a.value.value(u"file"_s).toString();
    const QString ext = QFileInfo(file).suffix().toLower();
    QStringList args;
    if (ext == u"blend"_s) {
        args = {file};
    } else if (ext == u"glb"_s || ext == u"gltf"_s) {
        // Blender opens its own files directly; a GLB is brought in by its importer, the path passed as an argument
        args = {u"--python-expr"_s,
                u"import bpy, sys; bpy.ops.import_scene.gltf(filepath=sys.argv[sys.argv.index('--') + 1])"_s, u"--"_s, file};
    } else {
        return Outcome::fail(u"Blender opens models (.glb, .gltf, .blend). %1 is not one."_s.arg(a.value.value(u"name"_s).toString()));
    }
    qint64 pid = 0;
    if (!QProcess::startDetached(blender, args, QString(), &pid))
        return Outcome::fail(u"Blender could not be started."_s);
    return Outcome::good({{u"opened"_s, file}, {u"pid"_s, double(pid)}});
}

BlenderBridge::BlenderBridge(const QString &dataDir, QObject *parent) : QObject(parent), m_dataDir(dataDir) {}

BlenderBridge::~BlenderBridge() { stop(); }

bool BlenderBridge::installed() const { return !findTool(licenceId()).isEmpty(); }
bool BlenderBridge::accepted() const { return licenceAccepted(m_dataDir, licenceId()); }
bool BlenderBridge::running() const { return m_proc && m_proc->state() != QProcess::NotRunning; }

Outcome BlenderBridge::start()
{
    const QString program = findTool(licenceId());
    if (program.isEmpty())
        return Outcome::fail(u"The Blender bridge is not installed on this computer. It is a separate program that taOS does not come with."_s);
    if (!accepted())
        return Outcome::fail(u"The Blender bridge is a separate program under the %1 licence. Accept its licence before it is started."_s.arg(licenceName()));
    if (running())
        return Outcome::good({{u"pid"_s, double(m_proc->processId())}, {u"already"_s, true}});
    delete m_proc;
    m_proc = new QProcess(this);
    ownSession(m_proc);
    m_proc->start(program, QStringList());
    if (!m_proc->waitForStarted(3000)) {
        const QString why = m_proc->errorString();
        delete m_proc;
        m_proc = nullptr;
        return Outcome::fail(u"The Blender bridge could not be started: %1."_s.arg(why));
    }
    return Outcome::good({{u"pid"_s, double(m_proc->processId())}, {u"already"_s, false}});
}

void BlenderBridge::stop()
{
    if (!m_proc)
        return;
    endTree(m_proc);
    delete m_proc;
    m_proc = nullptr;
}

} // namespace Taos::Game
