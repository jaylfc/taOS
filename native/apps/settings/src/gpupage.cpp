// SPDX-License-Identifier: AGPL-3.0-or-later
#include "gpupage.h"

#include <QCoreApplication>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QProcess>
#include <algorithm>

using namespace Qt::StringLiterals;
namespace GP = TaosSettings::GpuPlacement;

namespace TaosSettings {

namespace {
QString tr(const char *s) { return QCoreApplication::translate("GpuPage", s); }

QString kindLabel(const QString &kind)
{
    if (kind == GP::kAppGroup) return tr("App group");
    if (kind == GP::kApp) return tr("App");
    if (kind == GP::kEngine) return tr("Engine");
    return tr("Model");
}
int kindOrder(const QString &kind)
{
    return kind == GP::kAppGroup ? 0 : kind == GP::kApp ? 1 : kind == GP::kEngine ? 2 : 3;
}
// The last JSON line taos-appgroups prints with --json (progress lines come first).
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

GpuPage::GpuPage(QObject *parent) : QObject(parent) {}

Taos::Client *GpuPage::client() const { return m_client ? m_client.data() : Taos::defaultClient(); }

QString GpuPage::appGroupsProgram() const
{
    if (!m_appGroups.isEmpty()) return m_appGroups;
    const QString sibling = QCoreApplication::applicationDirPath() + u"/taos-appgroups"_s;
    return QFileInfo::exists(sibling) ? sibling : u"taos-appgroups"_s;
}

void GpuPage::setActive(bool on)
{
    if (on == active()) return;
    if (on && client()) {
        m_stream = client()->openStream(u"/api/gpu/stream"_s, {}, this);
        connect(m_stream, &Taos::EventStream::eventReceived, this, [this](const QString &event, const QString &, const QJsonValue &data) {
            if (event == u"devices"_s) takeDevices(data.toObject());
        });
        m_stream->start();
        refresh();
    } else if (!on && m_stream) {
        m_stream->deleteLater();
        m_stream = nullptr;
    }
    emit activeChanged();
}

QVariantList GpuPage::cards() const
{
    QVariantList out;
    for (const GP::Card &c : m_devices.cards) out << GP::cardView(c, m_devices.cards);
    return out;
}

QVariantList GpuPage::subjects() const
{
    QList<Subject> sorted = m_subjects;
    std::stable_sort(sorted.begin(), sorted.end(), [](const Subject &a, const Subject &b) {
        return kindOrder(a.kind) != kindOrder(b.kind) ? kindOrder(a.kind) < kindOrder(b.kind)
                                                      : a.name.localeAwareCompare(b.name) < 0;
    });
    QVariantList out;
    for (const Subject &s : sorted)
        out << QVariantMap{{u"kind"_s, s.kind}, {u"id"_s, s.id}, {u"name"_s, s.name}, {u"kindLabel"_s, kindLabel(s.kind)},
                           {u"summary"_s, GP::shortSummary(s.choice, m_devices)}};
    return out;
}

QVariantMap GpuPage::subject() const
{
    for (const Subject &s : m_subjects) {
        if (s.kind != m_openKind || s.id != m_openId) continue;
        return {{u"kind"_s, s.kind}, {u"id"_s, s.id}, {u"name"_s, s.name}, {u"kindLabel"_s, kindLabel(s.kind)},
                {u"anyCard"_s, s.choice.anyCard || s.choice.gpus.isEmpty()}, {u"gpus"_s, GP::canonicalGpus(s.choice.gpus, m_devices)},
                {u"ramLimitMib"_s, s.choice.ramLimitMib}, {u"ramCapApplies"_s, GP::ramCapApplies(s.kind)}};
    }
    return {};
}

GpuPage::Subject *GpuPage::find(const QString &kind, const QString &id)
{
    for (Subject &s : m_subjects)
        if (s.kind == kind && s.id == id) return &s;
    return nullptr;
}

void GpuPage::addSubject(const QString &kind, const QString &id, const QString &name)
{
    if (id.isEmpty()) return;
    if (Subject *s = find(kind, id)) {
        if (!name.isEmpty() && s->name == s->id) s->name = name;
        return;
    }
    m_subjects.append({kind, id, name.isEmpty() ? id : name, {}});
}

void GpuPage::takeDevices(const QJsonObject &doc)
{
    m_devices = GP::parseDevices(doc);
    // Engines that live on a card are things a person may want to place, stored or not.
    for (const QJsonValue &v : doc.value(u"devices"_s).toArray())
        for (const QJsonValue &r : v.toObject().value(u"resident"_s).toArray())
            addSubject(GP::kEngine, r.toObject().value(u"engine"_s).toString(), r.toObject().value(u"label"_s).toString());
    emit changed();
}

void GpuPage::refresh()
{
    Taos::Client *c = client();
    m_phase = u"loading"_s;
    m_loadError.clear();
    emit changed();
    if (!c) {
        m_phase = u"error"_s;
        m_message = tr("Settings is not connected to a taOS controller. Sign in under Controller, then try again.");
        emit changed();
        return;
    }
    // Rebuilt from what the controller and this computer report now; the open subject stays open.
    QList<Subject> keep;
    for (const Subject &s : m_subjects)
        if (s.kind == m_openKind && s.id == m_openId) keep << s;
    m_subjects = keep;
    m_pending = 3;
    // Each refresh counts only its own three answers: one still on its way from an earlier refresh is dropped.
    const int gen = ++m_loadGen;
    c->http(u"GET"_s, u"/api/gpu/devices"_s)->then(this, [this, gen](const Taos::Result &r) {
        if (gen != m_loadGen) return;
        if (r.ok()) takeDevices(r.value.toObject());
        else m_loadError = r.error.httpStatus() == 404
                ? tr("This controller does not report its graphics cards yet. Update taOS on the controller, then try again.")
                : tr("Could not read the graphics cards: %1").arg(r.error.userMessage());
        finishLoad();
    });
    c->http(u"GET"_s, u"/api/gpu/placement"_s)->then(this, [this, gen](const Taos::Result &r) {
        if (gen != m_loadGen) return;
        if (r.ok()) {
            for (const QJsonValue &v : r.value.toObject().value(u"placements"_s).toArray()) {
                const QJsonObject row = v.toObject();
                addSubject(row.value(u"kind"_s).toString(), row.value(u"id"_s).toString(), QString());
                if (Subject *s = find(row.value(u"kind"_s).toString(), row.value(u"id"_s).toString()))
                    s->choice = GP::parsePlacement(row);
            }
        } else if (m_loadError.isEmpty()) {
            m_loadError = tr("Could not read where things run: %1").arg(r.error.userMessage());
        }
        finishLoad();
    });
    loadAppGroups(gen);
}

void GpuPage::loadAppGroups(int gen)
{
    // App groups live on this desktop. No taos-appgroups (or no groups) only means none are listed.
    auto *p = new QProcess(this);
    connect(p, &QProcess::finished, this, [this, p, gen](int code, QProcess::ExitStatus st) {
        p->deleteLater();
        if (gen != m_loadGen) return;
        if (st == QProcess::NormalExit && code == 0)
            for (const QJsonValue &v : lastJson(p->readAllStandardOutput()).value(u"groups"_s).toArray())
                addSubject(GP::kAppGroup, v.toObject().value(u"name"_s).toString(), v.toObject().value(u"display_name"_s).toString());
        finishLoad();
    });
    connect(p, &QProcess::errorOccurred, this, [this, p, gen](QProcess::ProcessError e) {
        if (e != QProcess::FailedToStart) return;
        p->deleteLater();
        if (gen == m_loadGen) finishLoad();
    });
    p->start(appGroupsProgram(), {u"groups"_s, u"--json"_s});
}

void GpuPage::finishLoad()
{
    if (--m_pending > 0) return;
    m_phase = m_loadError.isEmpty() ? u"ready"_s : u"error"_s;
    m_message = m_loadError;
    emit changed();
    if (!m_pendingToken.isEmpty()) {
        const QString t = m_pendingToken;
        m_pendingToken.clear();
        selectToken(t);
    }
    emit subjectChanged();
}

void GpuPage::select(const QString &kind, const QString &id, const QString &name)
{
    addSubject(kind, id, name);
    m_openKind = kind;
    m_openId = id;
    clearApplyMessages();
    emit changed();
    emit subjectChanged();
}

bool GpuPage::selectToken(const QString &token)
{
    const int colon = token.indexOf(u':');
    const QString kind = token.left(colon), id = token.mid(colon + 1);
    if (colon <= 0 || id.isEmpty() || !QStringList{GP::kApp, GP::kEngine, GP::kModel, GP::kAppGroup}.contains(kind))
        return false;
    if (m_phase == u"loading"_s) m_pendingToken = token;   // opened once the list is known (its name with it)
    else select(kind, id);
    return true;
}

void GpuPage::closeSubject()
{
    m_openKind.clear();
    m_openId.clear();
    clearApplyMessages();
    emit subjectChanged();
}

QString GpuPage::effect(bool anyCard, const QStringList &gpus, int ramLimitMib) const
{
    return GP::effectSentence(subject().value(u"name"_s).toString(), m_openKind, {anyCard, gpus, ramLimitMib}, m_devices);
}

QString GpuPage::resetEffect() const
{
    for (const Subject &s : m_subjects)
        if (s.kind == m_openKind && s.id == m_openId)
            return GP::resetSentence(s.name, s.kind, s.choice, m_devices);
    return {};
}

QString GpuPage::restartNote() const { return GP::restartNote(subject().value(u"name"_s).toString(), m_openKind); }

void GpuPage::clearApplyMessages()
{
    m_applyError.clear();
    m_applyNotice.clear();
    emit applyChanged();
}

void GpuPage::setApplyResult(bool ok, const QString &text)
{
    m_busy = false;
    m_applyNotice = ok ? text : QString();
    m_applyError = ok ? QString() : text;
    emit applyChanged();
    emit applied(ok);
}

void GpuPage::stored(const GP::Choice &c, const QString &notice)
{
    if (Subject *s = find(m_openKind, m_openId)) s->choice = c;
    emit changed();
    emit subjectChanged();
    setApplyResult(true, notice);
}

void GpuPage::apply(bool anyCard, const QStringList &gpus, int ramLimitMib)
{
    if (m_busy || m_openId.isEmpty()) return;
    GP::Choice c{anyCard || gpus.isEmpty(), anyCard ? QStringList() : gpus, GP::ramCapApplies(m_openKind) ? ramLimitMib : -1};
    m_busy = true;
    clearApplyMessages();
    if (m_openKind == GP::kAppGroup) runAppGroups(GP::appGroupArgs(m_openId, c), c);
    else putController(c);
}

void GpuPage::resetToDefault()
{
    if (m_busy || m_openId.isEmpty()) return;
    m_busy = true;
    clearApplyMessages();
    if (m_openKind == GP::kAppGroup) {
        runAppGroups(GP::appGroupArgs(m_openId, {}), {});
        return;
    }
    if (!client()) { setApplyResult(false, tr("Settings is not connected to a taOS controller.")); return; }
    client()->http(u"DELETE"_s, GP::apiPath(m_openKind, m_openId))->then(this, [this](const Taos::Result &r) {
        if (r.ok() || r.error.httpStatus() == 404)   // 404: nothing stored, it already reads as any card
            stored({}, tr("Back to any card, with no memory limit."));
        else
            setApplyResult(false, r.error.httpStatus() == 403 ? tr("Only an admin can change where things run.")
                                                              : tr("That change was not saved: %1").arg(r.error.userMessage()));
    });
}

void GpuPage::putController(const GP::Choice &c)
{
    if (!client()) { setApplyResult(false, tr("Settings is not connected to a taOS controller.")); return; }
    const QString name = subject().value(u"name"_s).toString();
    client()->http(u"PUT"_s, GP::apiPath(m_openKind, m_openId), {}, GP::apiPayload(m_openKind, c))
        ->then(this, [this, name](const Taos::Result &r) {
            if (!r.ok()) {
                setApplyResult(false, r.error.httpStatus() == 403 ? tr("Only an admin can change where things run.")
                                                                  : tr("That change was not saved: %1").arg(r.error.message().isEmpty() ? r.error.userMessage() : r.error.message()));
                return;
            }
            stored(GP::parsePlacement(r.value.toObject()), tr("Saved. New work for %1 follows this setting.").arg(name));
        });
}

void GpuPage::runAppGroups(const QStringList &args, const GP::Choice &c)
{
    auto *p = new QProcess(this);
    const QString name = subject().value(u"name"_s).toString();
    // Every end of the process lands in finished(), except a program that never started (errorOccurred).
    connect(p, &QProcess::finished, this, [this, p, c, name](int code, QProcess::ExitStatus st) {
        const QJsonObject res = lastJson(p->readAllStandardOutput());
        p->deleteLater();
        if (st != QProcess::NormalExit)
            setApplyResult(false, tr("The app group tool stopped before it finished. Nothing may have changed; try again."));
        else if (code == 0 && res.value(u"ok"_s).toBool(true))
            stored(c, tr("Saved. Apps in %1 use it the next time they open.").arg(name));
        else if (code == 2)   // a usage error: this taos-appgroups has no placement verb yet
            setApplyResult(false, tr("Choosing cards and memory for an app group is not available yet on this computer. Nothing was changed."));
        else
            setApplyResult(false, tr("That change was not saved: %1").arg(res.value(u"error"_s).toString(tr("the app group tool reported a problem."))));
    });
    connect(p, &QProcess::errorOccurred, this, [this, p](QProcess::ProcessError e) {
        if (e != QProcess::FailedToStart) return;
        p->deleteLater();
        setApplyResult(false, tr("The app group tool (taos-appgroups) is not installed on this computer. Nothing was changed."));
    });
    p->start(appGroupsProgram(), args);
}

} // namespace TaosSettings
