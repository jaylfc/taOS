// SPDX-License-Identifier: AGPL-3.0-or-later
// GpuPage, the apps in this computer's app groups: listed from taos-appgroups (groups, list and placement get, all
// --json) and set per app with `taos-appgroups placement set|clear <app-id>` (native/shell/appgroups/README.md).
// The controller's cards are named by uuid; the CLI takes PCI addresses, matched through the card list that
// `placement get --json` returns for this computer. App-group cards come from the controller's list, which is only
// this computer's when the controller is this computer: a card it cannot match is "not available", never guessed.
#include "gpupage.h"

#include "gpugroupapp.h"

#include <QCoreApplication>
#include <QJsonArray>
#include <QJsonDocument>
#include <QProcess>

using namespace Qt::StringLiterals;
namespace GP = TaosSettings::GpuPlacement;

namespace TaosSettings {

namespace {
QString tr(const char *s) { return QCoreApplication::translate("GpuPage", s); }
QString notYet()
{
    return tr("Choosing cards and memory for apps in app groups is not available yet on this computer. Nothing was changed.");
}

// The last JSON line taos-appgroups prints with --json (progress lines come first). Empty when there is none.
QJsonObject lastJson(const QByteArray &out)
{
    const QList<QByteArray> lines = out.split('\n');
    for (auto it = lines.crbegin(); it != lines.crend(); ++it) {
        const QJsonDocument d = QJsonDocument::fromJson(it->trimmed());
        if (d.isObject()) return d.object();
    }
    return {};
}
} // namespace

void GpuPage::runJson(const QStringList &args, int gen, const std::function<void(const QJsonObject &)> &take)
{
    // No taos-appgroups, or a failed answer, only means nothing is listed from it.
    auto *p = new QProcess(this);
    connect(p, &QProcess::finished, this, [this, p, gen, take](int code, QProcess::ExitStatus st) {
        p->deleteLater();
        if (gen != m_loadGen) return;
        if (st == QProcess::NormalExit && code == 0) take(lastJson(p->readAllStandardOutput()));
        finishLoad();
    });
    connect(p, &QProcess::errorOccurred, this, [this, p, gen](QProcess::ProcessError e) {
        if (e != QProcess::FailedToStart) return;
        p->deleteLater();
        if (gen == m_loadGen) finishLoad();
    });
    p->start(appGroupsProgram(), args);
}

void GpuPage::loadAppGroups(int gen)
{
    m_groupNames.clear();
    m_groupMemory.clear();
    m_localCards.clear();
    m_groupPlacements = {};
    m_placementVerb = false;
    runJson({u"groups"_s, u"--json"_s}, gen, [this](const QJsonObject &o) {
        for (const QJsonValue &v : o.value(u"groups"_s).toArray()) {
            const QJsonObject g = v.toObject();
            m_groupNames.insert(g.value(u"name"_s).toString(), g.value(u"display_name"_s).toString());
            m_groupMemory.insert(g.value(u"name"_s).toString(), g.value(u"default_memory"_s).toString());
        }
    });
    runJson({u"list"_s, u"--json"_s}, gen, [this](const QJsonObject &o) {
        for (const QJsonValue &v : o.value(u"apps"_s).toArray()) {
            const QJsonObject a = v.toObject();
            addSubject(GP::kGroupApp, a.value(u"id"_s).toString(), a.value(u"name"_s).toString());
            if (Subject *s = find(GP::kGroupApp, a.value(u"id"_s).toString())) {
                s->group = a.value(u"group"_s).toString();
                s->asksCompute = a.value(u"grants"_s).toObject().value(u"gpu_compute"_s).toBool();
                s->manifestLimit = a.value(u"memory_limit"_s).toString();
            }
        }
    });
    runJson({u"placement"_s, u"get"_s, u"--json"_s}, gen, [this](const QJsonObject &o) {
        m_placementVerb = true;
        m_localCards = GP::parseLocalCards(o);
        m_groupPlacements = o.value(u"apps"_s).toObject();
    });
}

void GpuPage::takeGroupApps()
{
    // Run once every answer is in: the stored settings name cards by PCI address, the page by uuid.
    for (Subject &s : m_subjects)
        if (s.kind == GP::kGroupApp) {
            s.choice = GP::parseGroupAppPlacement(m_groupPlacements.value(s.id).toObject(), m_localCards);
            s.defaultRamMib = GP::defaultRamMib(s.manifestLimit, m_groupMemory.value(s.group));
        }
}

QString GpuPage::labelOf(const Subject &s) const
{
    if (s.kind != GP::kGroupApp || s.group.isEmpty()) {
        if (s.kind == GP::kGroupApp) return tr("App");
        if (s.kind == GP::kApp) return tr("App");
        if (s.kind == GP::kEngine) return tr("Engine");
        return tr("Model");
    }
    return tr("In %1").arg(m_groupNames.value(s.group, s.group));
}

void GpuPage::groupAppView(const Subject &s, QVariantMap *v) const
{
    QStringList unavailable;
    for (const GP::Card &c : m_devices.cards)
        if (!m_localCards.contains(c.uuid)) unavailable << c.uuid;
    (*v)[u"unavailableCards"_s] = unavailable;
    if (!m_placementVerb) {
        (*v)[u"cardsChoosable"_s] = false;
        (*v)[u"ramCapApplies"_s] = false;
        (*v)[u"cardsNote"_s] = tr("Not available yet: this computer's app group tool cannot set cards or memory.");
    } else if (!s.asksCompute) {
        (*v)[u"cardsChoosable"_s] = false;
        (*v)[u"cardsNote"_s] = tr("%1 does not ask for a graphics card for its own work.").arg(s.name);
    } else if (m_localCards.isEmpty()) {
        (*v)[u"cardsChoosable"_s] = false;
        (*v)[u"cardsNote"_s] = tr("Not available: this computer's graphics driver names no card that taOS can hand to an app.");
    }
}

QString GpuPage::groupAppSentence(const Subject &s, const GP::Choice &c, int removedLimitMib) const
{
    QString out = !s.asksCompute ? GP::memoryOnlyEffect(s.name, c.ramLimitMib)
                : m_localCards.isEmpty() ? GP::unknownCardEffect(s.name, c.ramLimitMib)
                                         : GP::effectSentence(s.name, s.kind, c, m_devices);
    if (s.asksCompute && c.ramLimitMib <= 0 && s.defaultRamMib > 0)
        out += u' ' + tr("Its app group has no memory limit.");
    if (removedLimitMib > 0)
        out += u' ' + tr("Its memory limit of %1 is removed.").arg(GP::sizeGb(removedLimitMib));
    return out;
}

QString GpuPage::groupFilterName() const
{
    return m_groupFilter.isEmpty() ? QString() : m_groupNames.value(m_groupFilter, m_groupFilter);
}

void GpuPage::clearGroupFilter()
{
    m_groupFilter.clear();
    emit changed();
}

void GpuPage::openGroup(const QString &group)
{
    // One app: open it. Several (or none yet): list that group's apps.
    QStringList apps;
    for (const Subject &s : m_subjects)
        if (s.kind == GP::kGroupApp && s.group == group) apps << s.id;
    if (apps.size() == 1) {
        m_groupFilter.clear();
        select(GP::kGroupApp, apps.first());
        return;
    }
    closeSubject();
    m_groupFilter = group;
    emit changed();
}

void GpuPage::applyGroupApp(const GP::Choice &c)
{
    if (!m_placementVerb) {   // an older taos-appgroups: placement get did not answer
        setApplyResult(false, notYet());
        return;
    }
    const Subject *s = find(GP::kGroupApp, m_openId);
    // The page speaks of the limit that holds. One that is the default is no setting of the app's own, and a setting
    // that is left as it was stays.
    GP::Choice own = c;
    if (s && c.ramLimitMib == s->ramMib())
        own.ramLimitMib = s->choice.ramLimitMib;
    else if (s && c.ramLimitMib == s->defaultRamMib)
        own.ramLimitMib = -1;
    else if (c.ramLimitMib <= 0)
        own.ramLimitMib = GP::kNoLimit;
    QStringList missing;
    const QStringList args = GP::groupAppArgs(m_openId, own, s && s->asksCompute, m_localCards, &missing);
    if (!missing.isEmpty()) {
        setApplyResult(false, tr("A chosen card is not available to apps on this computer: taOS can only hand a card to an "
                                 "app group when this computer's graphics driver names it. Nothing was changed."));
        return;
    }
    runAppGroups(args, own);
}

void GpuPage::storedNotApplied(const GP::Choice &c, const QString &why)
{
    if (Subject *s = find(m_openKind, m_openId)) s->choice = c;
    emit changed();
    emit subjectChanged();
    setApplyResult(false, tr("The setting is saved, but it could not be applied to the app group yet: %1").arg(why));
}

void GpuPage::runAppGroups(const QStringList &args, const GP::Choice &c)
{
    auto *p = new QProcess(this);
    const QString name = subject().value(u"name"_s).toString();
    // Every end of the process lands in finished(), except a program that never started (errorOccurred).
    connect(p, &QProcess::finished, this, [this, p, c, name](int code, QProcess::ExitStatus st) {
        const QJsonObject res = lastJson(p->readAllStandardOutput());
        p->deleteLater();
        const QString err = res.value(u"error"_s).toString(tr("the app group tool reported a problem."));
        if (st != QProcess::NormalExit)
            setApplyResult(false, tr("The app group tool stopped before it finished. Nothing may have changed; try again."));
        else if (code == 0 && res.value(u"ok"_s).toBool(false))
            stored(c, res.value(u"restart_needed"_s).toBool()
                          ? tr("Saved. Close the apps in its app group, then restart the group, so the new card can be used.")
                          : tr("Saved. %1's app group uses it now.").arg(name));
        else if (code == 2 && res.isEmpty())   // the form is unknown: this taos-appgroups has no placement verb yet
            setApplyResult(false, notYet());
        else if (code == 4 || code == 7)   // saved, but Incus could not be reached or the group was busy
            storedNotApplied(c, err);
        else
            setApplyResult(false, tr("That change was not saved: %1").arg(err));
    });
    connect(p, &QProcess::errorOccurred, this, [this, p](QProcess::ProcessError e) {
        if (e != QProcess::FailedToStart) return;
        p->deleteLater();
        setApplyResult(false, tr("The app group tool (taos-appgroups) is not installed on this computer. Nothing was changed."));
    });
    p->start(appGroupsProgram(), args);
}

} // namespace TaosSettings
