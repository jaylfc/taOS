// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Making assets with outside tools, behind one interface. Blender is a separate program under its own licence: it
// is found on the PATH, never installed by taOS and never linked. Two paths: headless Blender runs a script and
// writes a model, its turntable pictures and smaller versions; the bridge lets an agent drive a running Blender
// through a community server that is also a separate program, started only after its licence was accepted.
#include <QObject>
#include <QProcess>
#include <QStringList>

#include "proposals.h"

namespace Taos::Game {

struct AssetRequest
{
    QString name;
    QString prompt;       // what was asked for, kept in the recipe
    QString shape;        // the primitive recipe the script builds from: crate | barrel | pillar | ramp
    QString agent;        // who asked ("" for the person)
    int turntable = 8;    // pictures around the object
    int lods = 2;         // smaller versions
};
/// The shape the built-in script can make that best fits the words of a request ("crate" when nothing fits).
QString shapeForPrompt(const QString &prompt);

class AssetCreator : public QObject
{
    Q_OBJECT
public:
    explicit AssetCreator(QObject *parent = nullptr) : QObject(parent) {}
    virtual bool available() const = 0;
    virtual QString toolName() const = 0;
    /// Starts the work; `finished` follows exactly once. `outDir` gets <name>.glb, turntable-N.png, <name>-lodN.glb.
    virtual void create(const AssetRequest &request, const QString &outDir) = 0;
    virtual bool busy() const = 0;
Q_SIGNALS:
    /// `result`: ok, error, model, turntable [paths], lods [paths], tool, toolVersion.
    void finished(const QJsonObject &result);
};

class BlenderHeadlessCreator : public AssetCreator
{
    Q_OBJECT
public:
    explicit BlenderHeadlessCreator(const QString &blender, QObject *parent = nullptr);
    bool available() const override { return !m_blender.isEmpty(); }
    QString toolName() const override { return QStringLiteral("Blender"); }
    void create(const AssetRequest &request, const QString &outDir) override;
    bool busy() const override { return m_proc != nullptr; }
    static QStringList arguments(const QString &script, const AssetRequest &r, const QString &outDir);
    int timeoutMs = 120000;

private:
    QString m_blender;
    QProcess *m_proc = nullptr;
};

/// Files a finished creation as a proposal of kind "asset": nothing joins the project until a person accepts it.
Outcome fileAssetProposal(const ProposalStore &proposals, const QString &projectId, const AssetRequest &request,
                          const QJsonObject &creation);
/// Runs headless Blender for the request and files the result (above). Blocks until Blender finishes: for the
/// command line and for tests. The app uses the creator's signal instead.
Outcome createAssetProposal(const ProposalStore &proposals, const ProjectStore &projects, const QString &projectId,
                            const AssetRequest &request, int timeoutMs = 120000);

/// Opens the asset in Blender for the person (a separate window, their own Blender).
Outcome openInBlender(const AssetStore &assets, const ProjectStore &projects, const QString &projectId,
                      const QString &assetId);

/// The bridge an agent uses to drive Blender: a community server, GPL-3.0, a separate process. taOS does not ship
/// it: it is found on the PATH (or named by the person) and started only after the person accepted its licence.
class BlenderBridge : public QObject
{
    Q_OBJECT
public:
    explicit BlenderBridge(const QString &dataDir, QObject *parent = nullptr);
    ~BlenderBridge() override;
    static QString licenceId() { return QStringLiteral("blender-mcp"); }
    static QString licenceName() { return QStringLiteral("GPL-3.0"); }
    bool installed() const;
    bool accepted() const;
    bool running() const;
    qint64 processId() const { return m_proc ? m_proc->processId() : 0; }
    /// Refused, with the reason, when the bridge is not installed or its licence was not accepted.
    Outcome start();
    void stop();

private:
    QString m_dataDir;
    QProcess *m_proc = nullptr;
};

} // namespace Taos::Game
