// SPDX-License-Identifier: AGPL-3.0-or-later
#include "gamestudio.h"

#include <QDateTime>
#include <QDir>
#include <QFileInfo>
#include <QLocale>
#include <QQmlEngine>
#include <QQuickImageProvider>
#include <QTemporaryDir>

using namespace Qt::StringLiterals;

namespace Taos::Game {

namespace {
QString sizeText(qint64 bytes)
{
    return QLocale().formattedDataSize(bytes, bytes < 1024 * 1024 ? 0 : 1, QLocale::DataSizeTraditionalFormat);
}
QString whenText(const QString &iso)
{
    const QDateTime t = QDateTime::fromString(iso, Qt::ISODate).toLocalTime();
    if (!t.isValid())
        return {};
    const qint64 days = t.date().daysTo(QDate::currentDate());
    if (days <= 0) return Studio::tr("Today");
    if (days == 1) return Studio::tr("Yesterday");
    if (days < 7) return Studio::tr("%1 days ago").arg(days);
    return QLocale().toString(t.date(), QLocale::ShortFormat);
}
QString sourceLabel(const QString &source)
{
    if (source == u"imported"_s) return Studio::tr("Imported");
    if (source == u"made-here"_s) return Studio::tr("Made here");
    if (source == u"generated"_s) return Studio::tr("Generated");
    if (source == u"pack"_s) return Studio::tr("From a pack");
    return Studio::tr("Not recorded");
}
QString kindLabel(const QString &kind)
{
    if (kind == u"image"_s) return Studio::tr("Image");
    if (kind == u"model"_s) return Studio::tr("3D model");
    if (kind == u"audio"_s) return Studio::tr("Sound");
    return Studio::tr("File");
}

// Covers, the before and after pictures of a proposal: drawn by the engine from the level, on request.
class GameImages : public QQuickImageProvider
{
public:
    explicit GameImages(const QString &dataDir)
        : QQuickImageProvider(QQuickImageProvider::Image), m_projects(dataDir), m_assets(&m_projects), m_proposals(&m_projects, &m_assets) {}
    QImage requestImage(const QString &id, QSize *size, const QSize &requested) override
    {
        const QSize px = requested.isValid() && !requested.isEmpty() ? requested : QSize(960, 540);
        const QStringList parts = id.section(u'?', 0, 0).split(u'/');
        QImage img;
        if (parts.value(0) == u"template"_s) {
            const QJsonObject t = TemplateCatalog::byId(parts.value(1));
            if (!t.isEmpty())
                img = renderLevel(Level::fromJson(t.value(u"level"_s).toObject()), px);
        } else if (parts.value(0) == u"project"_s) {
            const Outcome p = m_projects.get(parts.value(1));
            if (p.ok)
                img = renderLevel(Level::fromJson(p.value.value(u"level"_s).toObject()), px);
        } else if (parts.value(0) == u"proposal"_s) {
            img = m_proposals.picture(parts.value(1), parts.value(2), parts.value(3), px);
        }
        if (size)
            *size = img.size();
        return img;
    }

private:
    ProjectStore m_projects;
    AssetStore m_assets;
    ProposalStore m_proposals;
};
} // namespace

Studio::Studio(const QString &dataDir, QObject *parent)
    : QObject(parent), m_projects(dataDir), m_assets(&m_projects), m_proposals(&m_projects, &m_assets), m_bridge(dataDir)
{
    m_who = qEnvironmentVariable("USER", u"you"_s);
    // made up front so it can be followed: a project created from a terminal or by an agent then shows up here
    QDir().mkpath(dataDir + u"/projects"_s);
    m_preview = makePreviewSource(this);
    if (m_preview->kind() == u"snapshot"_s) {
        QString whyNot;
        if (findTool(u"godot"_s).isEmpty())
            m_previewNote = tr("The game engine is not installed on this computer, so this is a still picture of the level.");
        else if (hiddenDisplayWrapper(&whyNot).isEmpty() && !whyNot.isEmpty())
            m_previewNote = whyNot;
    }
    m_chat = new StudioChat(&m_projects, &m_proposals, this);
    m_chat->setWho(m_who);
    connect(m_chat, &StudioChat::decided, this, [this] {
        loadCurrent();
        loadAssets();
        loadProposals();
        loadProjects();
    });
    m_refresh.setSingleShot(true);
    m_refresh.setInterval(150);
    connect(&m_refresh, &QTimer::timeout, this, [this] {
        loadProjects();
        loadCurrent();
        loadAssets();
        loadProposals();
        m_chat->refreshRows();
        watch();
    });
    connect(&m_watcher, &QFileSystemWatcher::directoryChanged, this, [this] { m_refresh.start(); });
    // the list is read on the next turn of the event loop, so the window can draw its loading state first;
    // TAOS_GAME_HOLD_LOADING keeps that state on screen (pictures of it, nothing else)
    if (!qEnvironmentVariableIsSet("TAOS_GAME_HOLD_LOADING"))
        QTimer::singleShot(0, this, &Studio::reload);
}

Studio::~Studio()
{
    m_preview->stop();
    if (!m_workDir.isEmpty())
        QDir(m_workDir).removeRecursively();
}

QVariantList Studio::templates() const
{
    QVariantList out;
    for (const QJsonValue &v : TemplateCatalog::all()) {
        QVariantMap t = v.toObject().toVariantMap();
        t.remove(u"level"_s);
        t.insert(u"cover"_s, u"image://game/template/"_s + t.value(u"id"_s).toString());
        out << t;
    }
    return out;
}

QVariantList Studio::licences() const { return knownLicences().toVariantList(); }

QVariantMap Studio::tools() const
{
    QVariantMap t = toolsReport(m_projects.dataDir()).toVariantMap();
    t.insert(u"bridgeRunning"_s, m_bridge.running());
    return t;
}

QVariantMap Studio::projectRow(const QJsonObject &p) const
{
    QVariantMap m = p.toVariantMap();
    const QString id = p.value(u"id"_s).toString();
    m.remove(u"level"_s);
    m.insert(u"cover"_s, p.value(u"unreadable"_s).toBool() ? QString()
                 : u"image://game/project/%1/%2"_s.arg(id).arg(p.value(u"revision"_s).toInt()));
    m.insert(u"openedText"_s, whenText(p.value(u"opened"_s).toString()));
    m.insert(u"dir"_s, m_projects.projectDir(id));
    const Level level = Level::fromJson(p.value(u"level"_s).toObject());
    m.insert(u"pieces"_s, int(level.items.size()));
    // the scene outline the Shape room shows: one row per kind of piece
    QVariantList outline;
    for (const QString &kind : {u"player"_s, u"ground"_s, u"block"_s, u"track"_s, u"pickup"_s, u"hazard"_s, u"goal"_s}) {
        const int n = level.count(kind);
        if (n > 0)
            outline << QVariantMap{{u"kind"_s, kind}, {u"count"_s, n}};
    }
    m.insert(u"outline"_s, outline);
    m.insert(u"levelSize"_s, u"%1 x %2"_s.arg(level.width).arg(level.height));
    m.insert(u"view"_s, level.view);
    return m;
}

QVariantMap Studio::assetRow(const QJsonObject &a) const
{
    QVariantMap m = a.toVariantMap();
    const QString kind = a.value(u"kind"_s).toString();
    QString thumb;
    if (kind == u"image"_s)
        thumb = QUrl::fromLocalFile(a.value(u"file"_s).toString()).toString();
    QVariantList pictures;
    for (const QJsonValue &v : a.value(u"pictures"_s).toArray())
        if (QFileInfo(v.toString()).isFile())
            pictures << QUrl::fromLocalFile(v.toString()).toString();
    if (thumb.isEmpty() && !pictures.isEmpty())
        thumb = pictures.first().toString();
    m.insert(u"thumb"_s, thumb);
    m.insert(u"pictureUrls"_s, pictures);
    m.insert(u"sizeText"_s, sizeText(qint64(a.value(u"bytes"_s).toDouble())));
    m.insert(u"addedText"_s, whenText(a.value(u"added"_s).toString()));
    m.insert(u"kindLabel"_s, kindLabel(kind));
    m.insert(u"sourceLabel"_s, sourceLabel(a.value(u"source"_s).toString()));
    return m;
}

void Studio::reload()
{
    loadProjects();
    loadCurrent();
    loadAssets();
    loadProposals();
    watch();
    Q_EMIT toolsChanged();
}

void Studio::loadProjects()
{
    QVariantList rows;
    for (const QJsonValue &v : m_projects.list())
        rows << projectRow(v.toObject());
    const bool was = m_loaded;
    m_loaded = true;
    if (rows != m_projectRows || !was) {
        m_projectRows = rows;
        Q_EMIT projectsChanged();
    }
}

void Studio::loadCurrent()
{
    QVariantMap row;
    if (!m_current.isEmpty()) {
        const Outcome p = m_projects.get(m_current);
        if (p.ok)
            row = projectRow(p.value);
    }
    if (row != m_currentRow) {
        m_currentRow = row;
        Q_EMIT currentChanged();
    }
}

void Studio::loadAssets()
{
    QVariantList rows;
    QVariantMap report;
    if (!m_current.isEmpty()) {
        for (const QJsonValue &v : m_assets.list(m_current))
            rows << assetRow(v.toObject());
        report = m_assets.licenceReport(m_current).toVariantMap();
    }
    if (rows != m_assetRows || report != m_report) {
        m_assetRows = rows;
        m_report = report;
        Q_EMIT assetsChanged();
    }
}

void Studio::loadProposals()
{
    QVariantList rows;
    if (!m_current.isEmpty()) {
        for (const QJsonValue &v : m_proposals.list(m_current)) {
            const QJsonObject p = v.toObject();
            if (p.value(u"kind"_s).toString() == u"asset"_s && p.value(u"state"_s).toString() == u"open"_s)
                rows << m_chat->proposalCard(m_current, p.value(u"id"_s).toString());
        }
    }
    if (rows != m_assetProposals) {
        m_assetProposals = rows;
        Q_EMIT proposalsChanged();
    }
}

void Studio::watch()
{
    QStringList want{m_projects.dataDir() + u"/projects"_s};
    if (!m_current.isEmpty()) {
        const QString dir = m_projects.projectDir(m_current);
        want << dir << dir + u"/assets"_s << dir + u"/.taos/proposals"_s;
    }
    const QStringList have = m_watcher.directories();
    for (const QString &d : have)
        if (!want.contains(d))
            m_watcher.removePath(d);
    for (const QString &d : std::as_const(want))
        if (!have.contains(d) && QDir(d).exists())
            m_watcher.addPath(d);
}

void Studio::setLastError(const QString &e)
{
    if (e == m_lastError)
        return;
    m_lastError = e;
    Q_EMIT lastErrorChanged();
}

QString Studio::titleFor(const QString &prompt, const QString &templateId) const
{
    // a name from the first few words of the idea, or the template's own name: the person can change it
    QStringList words;
    for (const QString &w : prompt.simplified().split(u' ', Qt::SkipEmptyParts)) {
        QString clean;
        for (const QChar c : w)
            if (c.isLetterOrNumber() || c == u'\'' || c == u'-')
                clean += c;
        static const QStringList skip = {u"a"_s, u"an"_s, u"the"_s, u"where"_s, u"game"_s, u"with"_s, u"and"_s, u"of"_s, u"in"_s, u"on"_s, u"at"_s};
        if (clean.isEmpty() || skip.contains(clean.toLower()))
            continue;
        words << clean.left(1).toUpper() + clean.mid(1);
        if (words.size() == 3)
            break;
    }
    if (!words.isEmpty())
        return words.join(u' ');
    const QString t = TemplateCatalog::byId(templateId).value(u"title"_s).toString();
    return t.isEmpty() ? tr("My game") : tr("My %1").arg(t.toLower());
}

QString Studio::createProject(const QString &title, const QString &templateId, const QString &prompt)
{
    const Outcome r = m_projects.create(title, templateId, prompt);
    if (!r.ok) {
        setLastError(r.error);
        return {};
    }
    setLastError(QString());
    const QString id = r.value.value(u"id"_s).toString();
    loadProjects();
    openProject(id);
    return id;
}

bool Studio::openProject(const QString &id)
{
    const Outcome r = m_projects.open(id);
    if (!r.ok) {
        setLastError(r.error);
        return false;
    }
    setLastError(QString());
    m_preview->stop();
    m_current = id;
    loadProjects();
    loadCurrent();
    loadAssets();
    loadProposals();
    watch();
    m_chat->setProject(id);
    Q_EMIT currentChanged();
    return true;
}

void Studio::closeProject()
{
    m_preview->stop();
    m_current.clear();
    loadCurrent();
    loadAssets();
    loadProposals();
    watch();
    m_chat->setProject(QString());
    Q_EMIT currentChanged();
}

QString Studio::importAsset(const QUrl &file, const QString &licence, const QString &author, const QString &source)
{
    if (m_current.isEmpty())
        return tr("Open a project first.");
    QJsonObject prov{{u"licence"_s, licence.isEmpty() ? u"unknown"_s : licence}, {u"source"_s, source.isEmpty() ? u"imported"_s : source}};
    if (!author.trimmed().isEmpty())
        prov.insert(u"author"_s, author.trimmed());
    const Outcome r = m_assets.import(m_current, file.isLocalFile() ? file.toLocalFile() : file.toString(), prov);
    if (!r.ok)
        return r.error;
    loadAssets();
    return {};
}

QVariantMap Studio::asset(const QString &id) const
{
    const Outcome r = m_assets.get(m_current, id);
    return r.ok ? assetRow(r.value) : QVariantMap();
}

void Studio::makeAsset(const QString &name, const QString &prompt)
{
    if (m_current.isEmpty() || m_assetJob == u"working"_s)
        return;
    m_request = AssetRequest();
    m_request.name = name.simplified().isEmpty() ? prompt.simplified().left(40) : name.simplified();
    m_request.prompt = prompt.simplified();
    m_request.shape = shapeForPrompt(prompt + u' ' + name);
    const QString blender = findTool(u"blender"_s);
    delete m_creator;
    m_creator = new BlenderHeadlessCreator(blender, this);
    const QString project = m_current;
    connect(m_creator, &AssetCreator::finished, this, [this, project](const QJsonObject &result) {
        const Outcome filed = fileAssetProposal(m_proposals, project, m_request, result);
        if (!m_workDir.isEmpty())
            QDir(m_workDir).removeRecursively();
        m_workDir.clear();
        m_assetJob = filed.ok ? u"idle"_s : u"failed"_s;
        m_assetJobError = filed.ok ? QString() : filed.error;
        Q_EMIT assetJobChanged();
        loadProposals();
    });
    QTemporaryDir work(m_projects.projectDir(project) + u"/.taos/make-XXXXXX"_s);
    work.setAutoRemove(false);
    m_workDir = work.path();
    m_assetJob = u"working"_s;
    m_assetJobError.clear();
    Q_EMIT assetJobChanged();
    m_creator->create(m_request, m_workDir);
}

bool Studio::askAgentForAsset(const QString &name, const QString &prompt)
{
    if (m_current.isEmpty() || m_chat->state() != u"ready"_s)
        return false;
    const QString n = name.simplified().isEmpty() ? prompt.simplified().left(40) : name.simplified();
    // the request names the engine command, so any agent with a shell can do it the same way a person would
    m_chat->send(tr("Please make an asset for this project: %1\n\nMake it with Blender through the engine, then post the proposal reference it prints:\n`taos-game assets create %2 --name \"%3\" --prompt \"%4\" --agent %5`")
                     .arg(prompt.simplified(), m_current, n, prompt.simplified(), m_chat->agent()));
    return true;
}

void Studio::clearAssetJob()
{
    if (m_assetJob == u"working"_s)
        return;
    m_assetJob = u"idle"_s;
    m_assetJobError.clear();
    Q_EMIT assetJobChanged();
}

QString Studio::openInBlender(const QString &assetId)
{
    const Outcome r = Taos::Game::openInBlender(m_assets, m_projects, m_current, assetId);
    return r.ok ? QString() : r.error;
}

QString Studio::acceptProposal(const QString &id)
{
    const QString err = m_chat->accept(m_current, id);
    if (err.isEmpty()) {
        loadCurrent();
        loadAssets();
        loadProposals();
        loadProjects();
    }
    return err;
}

QString Studio::rejectProposal(const QString &id)
{
    const QString err = m_chat->reject(m_current, id);
    if (err.isEmpty())
        loadProposals();
    return err;
}

QString Studio::acceptBridgeLicence()
{
    const Outcome r = acceptLicence(m_projects.dataDir(), BlenderBridge::licenceId(), m_who);
    Q_EMIT toolsChanged();
    return r.ok ? QString() : r.error;
}

QString Studio::startBridge()
{
    const Outcome r = m_bridge.start();
    Q_EMIT toolsChanged();
    return r.ok ? QString() : r.error;
}

void Studio::stopBridge()
{
    m_bridge.stop();
    Q_EMIT toolsChanged();
}

bool Studio::startPreview()
{
    if (m_current.isEmpty())
        return false;
    return m_preview->start(m_projects.projectDir(m_current));
}

void Studio::stopPreview() { m_preview->stop(); }

void registerGameStudioQml()
{
    qmlRegisterUncreatableType<PreviewSource>("Taos.Game", 1, 0, "PreviewSource", u"owned by GameStudio"_s);
    qmlRegisterUncreatableType<StudioChat>("Taos.Game", 1, 0, "StudioChat", u"owned by GameStudio"_s);
    qmlRegisterSingletonType<Studio>("Taos.Game", 1, 0, "GameStudio", [](QQmlEngine *engine, QJSEngine *) -> QObject * {
        const QString dir = gameDataDir();
        if (!engine->imageProvider(u"game"_s))
            engine->addImageProvider(u"game"_s, new GameImages(dir));
        return new Studio(dir);
    });
}

} // namespace Taos::Game
