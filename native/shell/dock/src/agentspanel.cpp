// SPDX-License-Identifier: AGPL-3.0-or-later
#include "agentspanel.h"

#include <QJsonArray>
#include <QJsonObject>
#include <QUrl>
#include <algorithm>

#include "dockcontroller.h"
#include "dockmetrics.h"
#include "taosqt/desktopsession.h"

using namespace Qt::StringLiterals;
using Taos::Apps::AgentDirectory;

AgentsPanel::AgentsPanel(DockController *dock, DockMetrics *metrics, const QDBusConnection &bus, QObject *parent)
    : QObject(parent), m_dock(dock), m_metrics(metrics), m_lock(bus) {
    connect(&m_lock, &Taos::Pairing::LockWatch::lockedChanged, this, &AgentsPanel::leaveIfNotAllowed);
    m_lock.start();
    connect(dock->engine(), &WindowEngine::windowsChanged, this, &AgentsPanel::leaveIfNotAllowed);
    connect(metrics, &DockMetrics::changed, this, [this] { if (m_views) rebuild(); });
    connect(metrics, &DockMetrics::agentsPolled, this, &AgentsPanel::polled);
}

AgentsPanel::~AgentsPanel() {
    delete m_dir;
    delete m_session;
}

// Unknown lock state counts as locked (lockwatch.h).
bool AgentsPanel::canOpen() const {
    if (m_lock.locked() || m_dock->editing()) return false;
    for (const WindowInfo &w : m_dock->model()->windows())
        if (w.fullscreen && w.focused && !w.minimised) return false;
    return true;
}

void AgentsPanel::leaveIfNotAllowed() {
    if (!m_views || canOpen()) return;
    drop();
    m_dock->closeMenu();
}

void AgentsPanel::opened() {
    if (!canOpen()) { m_dock->closeMenu(); return; }
    ++m_views;
    m_dock->setHeld(true);
    if (!m_dir) create();
    else if (m_session->state() == Taos::Session::SignedIn) m_dir->setRunning(true);
    m_order.clear();
    rebuild();
}

void AgentsPanel::closed() {
    if (m_views > 0 && --m_views > 0) return;
    drop();
}

void AgentsPanel::create() {
    m_session = new Taos::Session;
    // The one desktop sign-in every first-party app reads.
    m_session->setTokenSource(new Taos::DesktopSessionTokenSource(qEnvironmentVariable("XDG_RUNTIME_DIR"), m_session));
    m_dir = new AgentDirectory;
    m_dir->setSession(m_session);
    connect(m_session, &Taos::Session::stateChanged, this, [this](Taos::Session::State s) {
        if (!m_views) return;
        m_dir->setRunning(s == Taos::Session::SignedIn);
        rebuild();
    });
    connect(m_session, &Taos::Session::signInRequired, this, &AgentsPanel::rebuild);
    connect(m_session, &Taos::Session::signInFailed, this, &AgentsPanel::rebuild);
    connect(m_dir, &AgentDirectory::stateChanged, this, &AgentsPanel::rebuild);
    connect(m_dir, &AgentDirectory::viewChanged, this, &AgentsPanel::rebuild);
    connect(m_dir, &AgentDirectory::actionFinished, this, [this](const QString &name, const QString &, bool ok, const QString &text) {
        m_inFlight.remove(name);
        if (!m_views) { release(); return; }   // answered after the panel was closed: nothing changes
        if (!ok) emit refused(text);
        rebuild();
    });
    m_session->start();
}

void AgentsPanel::drop() {
    m_views = 0;
    m_dock->setHeld(false);
    m_confirm.clear();
    m_now.clear();
    m_nowAsked.clear();
    m_order.clear();
    if (m_dir) m_dir->setRunning(false);
    publish(u"closed"_s, {}, {});
    release();
}

// A request already sent is left to finish: ending the client now could cancel it half way.
void AgentsPanel::release() {
    if (m_views || !m_inFlight.isEmpty() || !m_dir) return;
    m_dir->disconnect(this);
    m_session->disconnect(this);
    m_dir->deleteLater();
    m_session->deleteLater();
    m_dir = nullptr;
    m_session = nullptr;
}

void AgentsPanel::publish(const QString &status, const QString &notice, const QVariantList &rows) {
    if (status == m_status && notice == m_notice && rows == m_rows) return;
    m_status = status;
    m_notice = notice;
    m_rows = rows;
    emit changed();
}

void AgentsPanel::rebuild() {
    if (!m_views || !m_dir) return;
    const QString unreachable = tr("The controller cannot be reached. Agents may still be running.");
    if (m_session->state() == Taos::Session::SigningIn) {
        publish(u"loading"_s, tr("Loading your agents."), {});
        return;
    }
    if (m_session->state() == Taos::Session::SignedOut) {
        if (m_session->unreachable()) publish(u"unreachable"_s, unreachable, {});
        else publish(u"signedout"_s, tr("You are not signed in. Open the Agents app to sign in."), {});
        return;
    }
    const QString kind = m_dir->errorKind();
    if (kind == u"forbidden"_s) { publish(u"forbidden"_s, tr("You are not allowed to see the agents on this controller."), {}); return; }
    if (kind == u"unauthenticated"_s) { publish(u"signedout"_s, tr("You are not signed in. Open the Agents app to sign in."), {}); return; }
    if (!m_dir->loaded()) {
        if (kind == u"network"_s) publish(u"unreachable"_s, unreachable, {});
        else if (!kind.isEmpty()) publish(u"error"_s, tr("The agents could not be read. %1").arg(m_dir->errorText()), {});
        else publish(u"loading"_s, tr("Loading your agents."), {});
        return;
    }

    QHash<QString, QString> moods;
    QStringList outside;
    for (const QVariant &v : m_metrics->agentMoods()) {
        const QVariantMap m = v.toMap();
        moods.insert(m.value(u"name"_s).toString(), m.value(u"mood"_s).toString());
        outside << m.value(u"name"_s).toString();
    }
    const QHash<QString, int> names = [this] {
        QHash<QString, int> out;
        const auto roles = m_dir->model()->roleNames();
        for (auto it = roles.cbegin(); it != roles.cend(); ++it) out.insert(QString::fromUtf8(it.value()), it.key());
        return out;
    }();
    QStringList listedNames;
    for (int i = 0; i < m_dir->model()->rowCount(); ++i)
        listedNames << m_dir->model()->data(m_dir->model()->index(i, 0), names.value(u"name"_s)).toString();
    for (const QString &n : std::as_const(listedNames)) outside.removeAll(n);

    QVariantList rows;
    for (const QString &name : listedNames + outside) {
        const bool own = listedNames.contains(name);
        const QVariantMap a = own ? m_dir->agent(name) : QVariantMap();
        const QString title = a.value(u"display_name"_s).toString().isEmpty() ? name : a.value(u"display_name"_s).toString();
        const QString emoji = a.value(u"emoji"_s).toString(), mood = moods.value(name);
        QStringList actions;
        for (const QVariant &x : a.value(u"actions"_s).toList())
            if (x.toString() != u"restart"_s) actions << x.toString();
        if (m_confirm == name && !actions.contains(u"stop"_s)) m_confirm.clear();
        const bool working = mood == u"working"_s;
        if (!working) m_now.remove(name);
        rows << QVariantMap{{u"name"_s, name}, {u"title"_s, title}, {u"mark"_s, emoji.isEmpty() ? title.left(1).toUpper() : emoji},
                            {u"state"_s, a.value(u"state"_s)}, {u"mood"_s, mood}, {u"waiting"_s, mood == u"needs_you"_s},
                            {u"now"_s, m_now.value(name)}, {u"busy"_s, AgentDirectory::progressLabel(m_dir->busyAction(name))},
                            {u"error"_s, m_dir->actionError(name)}, {u"actions"_s, actions}, {u"own"_s, own},
                            {u"confirm"_s, m_confirm == name}};
    }
    // Those waiting for an answer first; the rest keep the directory's order (by name).
    std::stable_partition(rows.begin(), rows.end(), [](const QVariant &r) { return r.toMap().value(u"waiting"_s).toBool(); });
    QStringList order;
    for (const QVariant &r : std::as_const(rows)) order << r.toMap().value(u"name"_s).toString();
    if (!m_order.isEmpty() && order != m_order) m_moved.restart();
    m_order = order;

    QString notice;
    if (kind == u"network"_s) notice = tr("The controller cannot be reached. This list may be out of date.");
    else if (!kind.isEmpty()) notice = tr("The list could not be refreshed. %1").arg(m_dir->errorText());
    if (rows.isEmpty()) publish(u"empty"_s, notice.isEmpty() ? tr("You have no agents yet. Make one in the Agents app.") : notice, {});
    else publish(u"ready"_s, notice, rows);
    for (const QString &name : std::as_const(order))
        if (moods.value(name) == u"working"_s && listedNames.contains(name) && !m_now.contains(name)) askNow(name);
}

// What a working agent did last: the kind of its newest recorded step, read the way the Agents app reads it.
void AgentsPanel::askNow(const QString &name) {
    if (!m_session || m_nowAsked.contains(name) || m_nowAsked.size() >= kNowMax) return;
    m_nowAsked.insert(name);
    const QString path = u"/api/agents/"_s + QString::fromUtf8(QUrl::toPercentEncoding(name)) + u"/trace"_s;
    m_session->client()->http(u"GET"_s, path, {{u"limit"_s, 1}})->then(this, [this, name](const Taos::Result &r) {
        if (!m_views) return;
        const QString kind = r.ok() ? r.value.toObject().value(u"events"_s).toArray().first().toObject().value(u"kind"_s).toString() : QString();
        m_now.insert(name, kind);   // kept even when empty: asked again at the island's next poll, not before
        rebuild();
    });
}

// The island has just read who works and who waits: read each working agent's step again, and try a controller
// that could not be reached once more.
void AgentsPanel::polled() {
    if (!m_views || !m_session) return;
    m_nowAsked.clear();
    m_now.clear();
    if (m_session->state() == Taos::Session::SignedOut && m_session->unreachable()) m_session->start();
    else rebuild();
}

bool AgentsPanel::listed(const QString &name, const QString &action) const {
    for (const QVariant &r : m_rows)
        if (r.toMap().value(u"name"_s).toString() == name)
            return r.toMap().value(u"actions"_s).toStringList().contains(action);
    return false;
}

void AgentsPanel::act(const QString &name, const QString &action) {
    if (!m_views || !listed(name, action) || (m_moved.isValid() && m_moved.elapsed() < kSettleMs)) return;
    if (m_dir->isBusy(name)) return;
    if (action == u"stop"_s) {
        m_confirm = name;
        rebuild();
        return;
    }
    send(name, action);
}

void AgentsPanel::confirmStop(const QString &name) {
    if (!m_views || m_confirm != name || !listed(name, u"stop"_s)) return;
    m_confirm.clear();
    send(name, u"stop"_s);
}

void AgentsPanel::cancelStop() {
    if (m_confirm.isEmpty()) return;
    m_confirm.clear();
    rebuild();
}

void AgentsPanel::send(const QString &name, const QString &action) {
    if (!canOpen() || m_dir->isBusy(name)) return;
    m_inFlight.insert(name);
    m_dir->act(name, action);
    rebuild();
}

// Messages and the Agents app are started the way the dock starts everything.
void AgentsPanel::message(const QString &name) {
    if (!m_views || !canMessage()) return;
    m_dock->closeMenu();
    m_dock->runCommand(u"taos-messages"_s, {u"--agent"_s, name});
}

void AgentsPanel::openAgent(const QString &name) {
    if (!m_views) return;
    m_dock->closeMenu();
    m_dock->runCommand(u"taos-agents"_s, {u"--agent"_s, name});
}

void AgentsPanel::openApp() {
    m_dock->closeMenu();
    m_dock->openAgentsApp();
}

void AgentsPanel::retry() {
    if (!m_views || !m_session) return;
    if (m_session->state() == Taos::Session::SignedIn) m_dir->refresh();
    else if (m_session->state() == Taos::Session::SignedOut) m_session->start();
}
