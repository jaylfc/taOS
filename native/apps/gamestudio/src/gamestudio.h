// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// What the Game Studio window talks to: a thin object over the taos-game engine. It holds no rule of its own; it
// turns engine answers into lists the QML shows and follows the project folder, so a change made from the command
// line or by an agent appears in the window without a reload.
#include <QFileSystemWatcher>
#include <QObject>
#include <QTimer>
#include <QUrl>
#include <QVariantList>
#include <QVariantMap>

#include "assets.h"
#include "creator.h"
#include "preview.h"
#include "projects.h"
#include "proposals.h"
#include "studiochat.h"

namespace Taos::Game {

class Studio : public QObject
{
    Q_OBJECT
    Q_PROPERTY(bool loaded READ loaded NOTIFY projectsChanged)
    Q_PROPERTY(QVariantList projects READ projects NOTIFY projectsChanged)
    Q_PROPERTY(QVariantList templates READ templates CONSTANT)
    Q_PROPERTY(QString currentId READ currentId NOTIFY currentChanged)
    Q_PROPERTY(QVariantMap current READ current NOTIFY currentChanged)
    Q_PROPERTY(QVariantList assets READ assets NOTIFY assetsChanged)
    Q_PROPERTY(QVariantMap licenceReport READ licenceReport NOTIFY assetsChanged)
    Q_PROPERTY(QVariantList licences READ licences CONSTANT)
    Q_PROPERTY(QVariantList assetProposals READ assetProposals NOTIFY proposalsChanged)
    Q_PROPERTY(QVariantMap tools READ tools NOTIFY toolsChanged)
    Q_PROPERTY(QObject *preview READ previewObject CONSTANT)
    Q_PROPERTY(QString previewNote READ previewNote CONSTANT)
    Q_PROPERTY(QObject *chat READ chatObject CONSTANT)
    /// idle | working | failed
    Q_PROPERTY(QString assetJob READ assetJob NOTIFY assetJobChanged)
    Q_PROPERTY(QString assetJobError READ assetJobError NOTIFY assetJobChanged)
    Q_PROPERTY(bool bridgeRunning READ bridgeRunning NOTIFY toolsChanged)
    Q_PROPERTY(QString lastError READ lastError NOTIFY lastErrorChanged)
public:
    explicit Studio(const QString &dataDir, QObject *parent = nullptr);
    ~Studio() override;

    bool loaded() const { return m_loaded; }
    QVariantList projects() const { return m_projectRows; }
    QVariantList templates() const;
    QString currentId() const { return m_current; }
    QVariantMap current() const { return m_currentRow; }
    QVariantList assets() const { return m_assetRows; }
    QVariantMap licenceReport() const { return m_report; }
    QVariantList licences() const;
    QVariantList assetProposals() const { return m_assetProposals; }
    QVariantMap tools() const;
    QObject *previewObject() { return m_preview; }
    PreviewSource *preview() { return m_preview; }
    QString previewNote() const { return m_previewNote; }
    QObject *chatObject() { return m_chat; }
    StudioChat *chat() { return m_chat; }
    QString assetJob() const { return m_assetJob; }
    QString assetJobError() const { return m_assetJobError; }
    bool bridgeRunning() const { return m_bridge.running(); }
    QString lastError() const { return m_lastError; }
    const ProjectStore &projectStore() const { return m_projects; }
    const ProposalStore &proposalStore() const { return m_proposals; }

    Q_INVOKABLE void reload();
    /// The id of the new project, or "" with the reason in lastError.
    Q_INVOKABLE QString createProject(const QString &title, const QString &templateId, const QString &prompt);
    Q_INVOKABLE bool openProject(const QString &id);
    Q_INVOKABLE void closeProject();
    /// "" when added, otherwise the reason.
    Q_INVOKABLE QString importAsset(const QUrl &file, const QString &licence, const QString &author, const QString &source);
    Q_INVOKABLE QVariantMap asset(const QString &id) const;
    /// Headless Blender on this computer, filed as a proposal for the person to accept.
    Q_INVOKABLE void makeAsset(const QString &name, const QString &prompt);
    /// The same request put to the project's agent, with the engine command it should run.
    Q_INVOKABLE bool askAgentForAsset(const QString &name, const QString &prompt);
    Q_INVOKABLE void clearAssetJob();
    Q_INVOKABLE QString openInBlender(const QString &assetId);
    Q_INVOKABLE QString acceptProposal(const QString &id);
    Q_INVOKABLE QString rejectProposal(const QString &id);
    Q_INVOKABLE QString acceptBridgeLicence();
    Q_INVOKABLE QString startBridge();
    Q_INVOKABLE void stopBridge();
    Q_INVOKABLE bool startPreview();
    Q_INVOKABLE void stopPreview();
    Q_INVOKABLE QString titleFor(const QString &prompt, const QString &templateId) const;

Q_SIGNALS:
    void projectsChanged();
    void currentChanged();
    void assetsChanged();
    void proposalsChanged();
    void toolsChanged();
    void assetJobChanged();
    void lastErrorChanged();

private:
    QVariantMap projectRow(const QJsonObject &p) const;
    QVariantMap assetRow(const QJsonObject &a) const;
    void loadProjects();
    void loadCurrent();
    void loadAssets();
    void loadProposals();
    void watch();
    void setLastError(const QString &e);

    ProjectStore m_projects;
    AssetStore m_assets;
    ProposalStore m_proposals;
    BlenderBridge m_bridge;
    PreviewSource *m_preview = nullptr;
    StudioChat *m_chat = nullptr;
    BlenderHeadlessCreator *m_creator = nullptr;
    AssetRequest m_request;
    QString m_workDir;
    QFileSystemWatcher m_watcher;
    QTimer m_refresh;
    bool m_loaded = false;
    QVariantList m_projectRows;
    QString m_current;
    QVariantMap m_currentRow;
    QVariantList m_assetRows;
    QVariantMap m_report;
    QVariantList m_assetProposals;
    QString m_previewNote;
    QString m_assetJob = QStringLiteral("idle");
    QString m_assetJobError;
    QString m_lastError;
    QString m_who;
};

/// Registers `Taos.Game 1.0` (the GameStudio singleton) and the image provider that draws covers and the before
/// and after pictures. Each QML engine gets its own Studio on $TAOS_GAME_DIR (or the person's data folder).
void registerGameStudioQml();

} // namespace Taos::Game
