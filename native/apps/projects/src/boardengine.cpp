// SPDX-License-Identifier: AGPL-3.0-or-later
#include "boardengine.h"

#include <QCoreApplication>
#include <QDir>
#include <QDateTime>
#include <QJsonDocument>
#include <QSettings>
#include <QtQml/qqml.h>
#include <memory>
#include <algorithm>

#include "boardcache.h"
#include "chatlogic.h"
#include "taosqt/api.h"

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

namespace {
qint64 nowMs() { return QDateTime::currentMSecsSinceEpoch(); }
double nowSecs() { return nowMs() / 1000.0; }

QString statusText(const QString &s)
{
    if (s == u"open"_s) return u"Ready"_s;
    if (s == u"claimed"_s) return u"In progress"_s;
    if (s == u"closed"_s) return u"Done"_s;
    if (s == u"quarantined"_s) return u"Quarantined"_s;
    if (s == u"parked"_s) return u"Parked"_s;
    if (s == u"cancelled"_s) return u"Cancelled"_s;
    return s.isEmpty() ? u"Unknown"_s : s;
}

// The board's "Hide finished" choice, kept per project beside the tab each project last showed (tabs.ini):
// hide-finished.ini, one small file of its own in the board cache directory, so tests and screenshots keep away
// from the person's own. A missing or unreadable file means "off".
QString hideFinishedFile() { return BoardCache::directory() + u"/hide-finished.ini"_s; }
bool savedHideFinished(const QString &projectId)
{
    if (projectId.isEmpty())
        return false;
    return QSettings(hideFinishedFile(), QSettings::IniFormat).value(u"hide/"_s + projectId, false).toBool();
}
void saveHideFinished(const QString &projectId, bool on)
{
    if (projectId.isEmpty())
        return;
    QDir().mkpath(BoardCache::directory());
    QSettings s(hideFinishedFile(), QSettings::IniFormat);
    s.setValue(u"hide/"_s + projectId, on);
    s.sync();
}

QString activityText(const QString &kind)
{
    static const QHash<QString, QString> t{{u"task.created"_s, u"created the card"_s}, {u"task.claimed"_s, u"started it"_s},
        {u"task.released"_s, u"handed it back"_s}, {u"task.closed"_s, u"closed it"_s}, {u"task.reopened"_s, u"reopened it"_s},
        {u"task.updated"_s, u"edited it"_s}, {u"task.quarantined"_s, u"quarantined it"_s},
        {u"task.unquarantined"_s, u"released it from quarantine"_s}, {u"task.parked"_s, u"parked it"_s},
        {u"checklist.item.created"_s, u"added a checklist item"_s}};
    return t.value(kind, kind);
}
} // namespace

BoardEngine::BoardEngine(QObject *parent) : QObject(parent)
{
    m_rebuildTimer.setSingleShot(true);
    m_rebuildTimer.setInterval(25);
    connect(&m_rebuildTimer, &QTimer::timeout, this, &BoardEngine::rebuild);
    m_clock.setInterval(60000);
    connect(&m_clock, &QTimer::timeout, this, [this] {
        m_ready.touchAges();
        m_progress.touchAges();
        m_done.touchAges();
        m_tray.touchAges();
        m_lanes.touchAges();
    });
    m_retry.setInterval(15000);
    connect(&m_retry, &QTimer::timeout, this, [this] {
        if (m_running && (m_stale || m_state == u"unreachable"_s))
            refresh();
    });
}

BoardEngine::~BoardEngine() = default;

void BoardEngine::registerTypes()
{
    qmlRegisterType<BoardEngine>("Taos.Projects", 1, 0, "BoardEngine");
    qmlRegisterUncreatableType<CardModel>("Taos.Projects", 1, 0, "CardModel", u"owned by BoardEngine"_s);
    qmlRegisterUncreatableType<LaneModel>("Taos.Projects", 1, 0, "LaneModel", u"owned by BoardEngine"_s);
    qmlRegisterUncreatableType<ProjectModel>("Taos.Projects", 1, 0, "ProjectModel", u"owned by BoardEngine"_s);
}

Taos::Client *BoardEngine::client() const { return m_client ? m_client.data() : Taos::defaultClient(); }

void BoardEngine::setRunning(bool on)
{
    if (on == m_running)
        return;
    m_running = on;
    Q_EMIT runningChanged();
    on ? start() : stop();
}

void BoardEngine::setWindowActive(bool on)
{
    if (on == m_active)
        return;
    m_active = on;
    Q_EMIT windowActiveChanged();
    if (on && m_running && !m_projectId.isEmpty()) {
        fetchCounts();
        if (m_stale || m_mine)
            refresh();
    }
}

void BoardEngine::start()
{
    setState(u"loading"_s);   // "signedout" is left from the last person
    m_clock.start();
    m_retry.start();
    if (client())
        connect(client(), &Taos::Client::unauthenticated, this, &BoardEngine::onUnauthenticated, Qt::UniqueConnection);
    loadProjectCache();
}

void BoardEngine::onUnauthenticated()
{
    // signed out or access removed: nothing of this person's stays on the disk
    BoardCache::clear();
    m_cards.clear();
    m_stale = false;
    rebuild();
    setState(u"signedout"_s, u"Sign in to see your projects."_s);
}

void BoardEngine::loadProjectCache()
{
    QJsonArray rows, last;
    double at = 0;
    if (BoardCache::read(u"_projects"_s, &rows, &at) && !rows.isEmpty()) {
        QList<ProjectModel::Row> list;
        for (const QJsonValue &v : rows) {
            const QJsonObject o = v.toObject();
            ProjectModel::Row row;
            row.id = o.value(u"id"_s).toString();
            row.name = o.value(u"name"_s).toString();
            row.slug = o.value(u"slug"_s).toString();
            row.status = o.value(u"status"_s).toString();
            row.lead = o.value(u"lead"_s).toString();
            list << row;
        }
        m_projects.setRows(list);
        QString pick = !m_wantProject.isEmpty() ? m_wantProject : list.first().id;
        if (m_wantProject.isEmpty() && BoardCache::read(u"_last"_s, &last, &at) && !last.isEmpty() && !last.first().toObject().value(u"id"_s).toString().isEmpty())
            pick = last.first().toObject().value(u"id"_s).toString();
        selectProject(pick);
        m_wantProject.clear();
    }
    fetchUser();
    fetchProjects();
}

// The session is over, by sign-out or by a 401: nothing of this person stays, in memory or on the disk.
void BoardEngine::stop()
{
    m_clock.stop();
    m_retry.stop();
    closeStream();
    ++m_session;
    ++m_gen;
    ++m_loadSeq;
    ++m_detailSeq;
    BoardCache::clear();
    m_cards.clear();
    m_pending.clear();
    m_cardRev.clear();
    m_ownTouch.clear();
    m_projects.setRows({});
    for (QString *s : {&m_projectId, &m_lastProject, &m_selected, &m_userId, &m_wantProject, &m_wantCard, &m_editing, &m_actionError, &m_error})
        s->clear();
    for (QVariantList *l : {&m_comments, &m_checklist, &m_activity, &m_ancestry})
        l->clear();
    m_flags.clear();
    m_filters = {};
    m_mine = m_loading = m_loaded = m_stale = false;
    m_detailLoading = m_changedAway = 0;
    m_doneLimit = 50;
    m_cacheTime = 0;
    setState(u"loading"_s);
    rebuild();
    Q_EMIT projectChanged();
    Q_EMIT selectedChanged();
    Q_EMIT detailChanged();
    Q_EMIT filtersChanged();
    Q_EMIT userChanged();
    Q_EMIT editingChanged();
    Q_EMIT actionErrorChanged();
    Q_EMIT changedAwayChanged();
}

void BoardEngine::closeStream()
{
    delete m_stream.data();
    m_stream.clear();
    m_connects = 0;
    if (m_live || m_reconnecting) {
        m_live = false;
        m_reconnecting = false;
        Q_EMIT liveChanged();
    }
}

void BoardEngine::fetchUser()
{
    client()->call(u"auth.me"_s)->then(this, [this, session = m_session](const Taos::Result &r) {
        if (session != m_session || !r.ok())
            return;
        const QString id = r.value.toObject().value(u"id"_s).toString();
        if (id != m_userId) {
            m_userId = id;
            Q_EMIT userChanged();
            scheduleRebuild();
        }
    });
}

QString BoardEngine::display(const QString &actor) const
{
    if (actor.isEmpty())
        return {};
    return !m_userId.isEmpty() && actor == m_userId ? u"You"_s : actor;
}

QString BoardEngine::selectedProjectName() const
{
    return m_mine ? u"My work"_s : m_projects.nameOf(m_projectId);
}

void BoardEngine::fetchProjects()
{
    Taos::Projects(client()).list(u"active"_s)->then(this, [this, session = m_session](const Taos::Result &r) {
        if (session != m_session)
            return;
        if (!r.ok()) {
            if (m_projectId.isEmpty())
                failFetch(r.error);
            return;
        }
        QList<ProjectModel::Row> rows;
        for (const QJsonValue &v : r.value.toArray()) {
            const QJsonObject o = v.toObject();
            ProjectModel::Row row;
            row.id = o.value(u"id"_s).toString();
            row.name = o.value(u"name"_s).toString();
            row.slug = o.value(u"slug"_s).toString();
            row.status = o.value(u"status"_s).toString();
            row.lead = o.value(u"lead_member_id"_s).toString();
            rows << row;
        }
        const QString nameBefore = selectedProjectName();
        m_projects.setRows(rows);
        if (selectedProjectName() != nameBefore)
            Q_EMIT projectChanged();
        QJsonArray cached;
        for (const ProjectModel::Row &row : rows)
            cached.append(QJsonObject{{u"id"_s, row.id}, {u"name"_s, row.name}, {u"slug"_s, row.slug}, {u"status"_s, row.status}, {u"lead"_s, row.lead}});
        BoardCache::write(u"_projects"_s, cached, nowSecs());
        if (!m_wantProject.isEmpty()) {
            selectProject(m_wantProject);
            m_wantProject.clear();
        } else if (m_projectId.isEmpty()) {
            if (rows.isEmpty())
                setState(u"noprojects"_s);
            else
                selectProject(rows.first().id);
        }
        fetchCounts();
    });
}

void BoardEngine::fetchCounts()
{
    auto apply = [this](const QString &key, const Taos::Result &r, QHash<QString, int> *into) {
        Q_UNUSED(key)
        if (!r.ok())
            return false;
        for (const QJsonValue &v : r.value.toArray()) {
            const QJsonObject o = v.toObject();
            into->insert(o.value(u"project_id"_s).toString(), o.value(u"tasks"_s).toArray().size());
        }
        return true;
    };
    Taos::Projects(client()).aggregate(u"open"_s)->then(this, [this, apply, session = m_session](const Taos::Result &r) {
        auto ready = std::make_shared<QHash<QString, int>>();
        if (session != m_session || !apply(u"open"_s, r, ready.get()))
            return;
        Taos::Projects(client()).aggregate(u"claimed"_s)->then(this, [this, apply, ready, session](const Taos::Result &r2) {
            if (session != m_session)
                return;
            QHash<QString, int> prog;
            if (apply(u"claimed"_s, r2, &prog))
                for (const ProjectModel::Row &row : m_projects.rows())
                    if (row.id != m_projectId || m_mine)
                        m_projects.setCounts(row.id, ready->value(row.id), prog.value(row.id));
        });
    });
}

void BoardEngine::selectProject(const QString &wanted)
{
    // "" is leaving My work: back to the project that was open before it, or the first one of the list
    const QString id = !wanted.isEmpty() ? wanted
                       : !m_lastProject.isEmpty() ? m_lastProject
                       : m_projects.rows().isEmpty() ? QString() : m_projects.rows().first().id;
    if (id.isEmpty())
        return;
    if (id == m_projectId && (!m_cards.isEmpty() || m_loading))
        return;
    closeStream();
    m_cards.clear();
    m_pending.clear();
    m_cardRev.clear(); // the reads they stood for are dropped by m_gen
    m_selected.clear();
    m_comments.clear();
    m_checklist.clear();
    m_activity.clear();
    m_ancestry.clear();
    ++m_gen;
    if (!m_editing.isEmpty()) {
        m_editing.clear();
        Q_EMIT editingChanged();
    }
    m_doneLimit = 50;
    m_stale = false;
    m_error.clear();
    m_changedAway = 0;
    m_loaded = false;
    m_mine = id == u"__mine__"_s;
    m_projectId = id;
    showSavedHideFinished();
    if (!m_mine) {
        m_lastProject = id;
        BoardCache::write(u"_last"_s, QJsonArray{QJsonObject{{u"id"_s, id}}}, nowSecs());
    }
    ++m_loadSeq;
    Q_EMIT projectChanged();
    Q_EMIT selectedChanged();
    Q_EMIT detailChanged();
    Q_EMIT changedAwayChanged();
    m_loading = true;
    setState(u"loading"_s);
    loadFromCache();
    rebuild();
    if (m_mine) {
        fetchMine();
    } else {
        fetchBoard(false);
        openStream();
    }
}

void BoardEngine::loadFromCache()
{
    if (m_mine)
        return;
    QJsonArray rows;
    double at = 0;
    if (!BoardCache::read(m_projectId, &rows, &at))
        return;
    for (const QJsonValue &v : rows) {
        const Card c = Card::fromJson(v.toObject());
        if (!c.id.isEmpty())
            m_cards.insert(c.id, c);
    }
    m_cacheTime = at;
    if (!m_cards.isEmpty())
        setState(u"ready"_s);
}

void BoardEngine::fetchBoard(bool reconnect)
{
    const int seq = ++m_loadSeq;
    const QString pid = m_projectId;
    if (m_cards.isEmpty()) {
        m_loading = true;
        Q_EMIT stateChanged();
    }
    const auto asked = m_cardRev;
    Taos::Projects(client()).tasks(pid)->then(this, [this, seq, pid, reconnect, asked](const Taos::Result &r) {
        if (seq != m_loadSeq || pid != m_projectId)
            return;
        if (!r.ok()) {
            failFetch(r.error);
            return;
        }
        applyFetched(r.value.toArray(), reconnect, asked);
    });
}

void BoardEngine::fetchMine()
{
    const int seq = ++m_loadSeq;
    auto rows = std::make_shared<QJsonArray>();
    const auto asked = m_cardRev; // as it was before the first of the two reads
    auto collect = [this](const Taos::Result &r, QJsonArray *into) {
        if (!r.ok())
            return false;
        for (const QJsonValue &p : r.value.toArray())
            for (const QJsonValue &t : p.toObject().value(u"tasks"_s).toArray()) {
                const Card c = Card::fromJson(t.toObject());
                if (!m_userId.isEmpty() && (c.claimedBy == m_userId || c.assignee == m_userId))
                    into->append(t);
            }
        return true;
    };
    Taos::Projects(client()).aggregate(u"open"_s)->then(this, [this, seq, rows, collect, asked](const Taos::Result &r) {
        if (!collect(r, rows.get())) {
            const Taos::Error e = r.error;
            if (seq == m_loadSeq)
                failFetch(e);
            return;
        }
        Taos::Projects(client()).aggregate(u"claimed"_s)->then(this, [this, seq, rows, collect, asked](const Taos::Result &r2) {
            const bool ok = collect(r2, rows.get());
            const Taos::Error e = r2.error;
            const QJsonArray all = *rows;
            if (seq != m_loadSeq)
                return;
            ok ? applyFetched(all, false, asked) : failFetch(e);
        });
    });
}

void BoardEngine::applyFetched(const QJsonArray &rows, bool reconnect, const QHash<QString, int> &asked)
{
    // A card changed since this read was asked, or with a change on its way, stays as it is on screen: the answer
    // may be older than that. One that was removed meanwhile stays removed.
    const auto moved = [this, &asked](const QString &id) { return m_cardRev.value(id) != asked.value(id); };
    QHash<QString, Card> next;
    next.reserve(rows.size());
    QJsonArray saved; // for the disk cache
    for (const QJsonValue &v : rows) {
        const Card c = Card::fromJson(v.toObject());
        if (c.id.isEmpty())
            continue;
        if (m_pending.contains(c.id)) {
            saved.append(v); // what the controller last said, never a change it has not confirmed
        } else if (!moved(c.id)) {
            next.insert(c.id, c);
            saved.append(v);
        }
    }
    QStringList again;
    for (auto it = m_cards.constBegin(); it != m_cards.constEnd(); ++it) {
        if (m_pending.contains(it.key())) {
            next.insert(it.key(), it.value());
        } else if (moved(it.key())) {
            next.insert(it.key(), it.value());
            saved.append(it->toJson());
            again << it.key();
        }
    }
    int changed = 0;
    if ((reconnect || m_stale) && !m_cards.isEmpty())
        for (auto it = next.constBegin(); it != next.constEnd(); ++it) {
            const auto old = m_cards.constFind(it.key());
            // only newer counts: what an event told is stamped a moment after the card's own time
            if (old == m_cards.constEnd() || it->updatedAt > old->updatedAt || old->status != it->status)
                ++changed;
        }
    if (changed > 0) {
        m_changedAway = changed;
        Q_EMIT changedAwayChanged();
    }
    const bool hadEdited = !m_editing.isEmpty() && m_cards.contains(m_editing);
    const Card editedBefore = hadEdited ? m_cards.value(m_editing) : Card();
    m_cards = next;
    if (hadEdited && next.contains(m_editing))
        noteRemoteEdit(editedBefore, next.value(m_editing));
    m_stale = false;
    m_loading = false;
    m_loaded = true;
    m_cacheTime = nowSecs();
    if (!m_mine)
        BoardCache::write(m_projectId, saved, m_cacheTime);
    setState(m_cards.isEmpty() ? u"empty"_s : u"ready"_s);
    rebuild();
    for (const QString &id : std::as_const(again))
        fetchCard(id);
    if (!m_wantCard.isEmpty() && m_cards.contains(m_wantCard)) {
        selectCard(m_wantCard);
        m_wantCard.clear();
    } else if (!m_selected.isEmpty() && !m_cards.contains(m_selected))
        selectCard(QString());
    else if (!m_selected.isEmpty())
        fetchDetail();
}

void BoardEngine::failFetch(const Taos::Error &e)
{
    m_loading = false;
    if (e.kind() == Taos::Error::Unauthenticated) {
        setState(u"signedout"_s, e.userMessage());
        return;
    }
    if (e.kind() == Taos::Error::Forbidden) {
        setState(u"forbidden"_s, u"You are not a member of this project."_s);
        return;
    }
    if (e.kind() == Taos::Error::NotFound) {
        setState(u"forbidden"_s, u"This project is not available to you."_s);
        return;
    }
    if (!m_cards.isEmpty()) {
        m_stale = true;
        setState(u"ready"_s, e.userMessage());
    } else {
        setState(u"unreachable"_s, e.userMessage());
    }
}

void BoardEngine::setState(const QString &s, const QString &err)
{
    m_state = s;
    m_error = err;
    Q_EMIT stateChanged();
}

QString BoardEngine::staleSince() const { return clockStamp(m_cacheTime); }

void BoardEngine::refresh()
{
    if (m_projectId.isEmpty()) {
        fetchProjects();
        return;
    }
    fetchCounts();
    m_mine ? fetchMine() : fetchBoard(true);
}

// ---- the event stream --------------------------------------------------------------------------

void BoardEngine::openStream()
{
    if (m_stream || m_projectId.isEmpty() || !client())
        return;
    m_stream = client()->openStream(u"/api/projects/%1/events"_s.arg(m_projectId), {}, this);
    connect(m_stream, &Taos::EventStream::eventReceived, this,
            [this](const QString &, const QString &, const QJsonValue &data) {
                if (data.isObject() && data.toObject().contains(u"kind"_s))
                    onEvent(data.toObject());
            });
    connect(m_stream, &Taos::EventStream::connected, this, [this] {
        ++m_connects;
        // Events sent while the stream was down are gone (the replay holds 32): ask again. The first
        // connection needs it only when it came after the first fetch finished.
        if (m_connects > 1 || m_loaded)
            fetchBoard(true);
    });
    connect(m_stream, &Taos::EventStream::stateChanged, this, [this] {
        const bool live = m_stream && m_stream->state() == Taos::EventStream::Live;
        const bool re = m_stream && m_stream->state() == Taos::EventStream::Reconnecting;
        if (live != m_live || re != m_reconnecting) {
            m_live = live;
            m_reconnecting = re;
            Q_EMIT liveChanged();
        }
    });
    m_stream->start();
}

void BoardEngine::onEvent(const QJsonObject &ev)
{
    if (m_mine)
        return;
    const EventEffect fx = applyEvent(m_cards, ev, m_pending);
    for (const QString &id : fx.changed + fx.added)
        ++m_cardRev[id];
    for (const QString &id : fx.refetch)
        fetchCard(id);
    if (fx.refetchAll)
        fetchBoard(true);
    if (!fx.changed.isEmpty() || !fx.added.isEmpty())
        scheduleRebuild();
    if (ev.value(u"kind"_s).toString() == u"task.updated"_s) {
        const QString id = ev.value(u"payload"_s).toObject().value(u"id"_s).toString();
        if (!id.isEmpty() && id == m_editing && nowMs() - m_ownTouch.value(id, 0) > 4000 && m_cards.contains(id))
            Q_EMIT editedElsewhere(id, m_cards[id].title, m_cards[id].body);
    }
    if (fx.detailChanged && fx.detailId == m_selected)
        fetchDetail();
    if (fx.changed.contains(m_selected))
        Q_EMIT selectedChanged();
}

void BoardEngine::noteRemoteEdit(const Card &before, const Card &after)
{
    if (after.id.isEmpty() || after.id != m_editing || nowMs() - m_ownTouch.value(after.id, 0) <= 4000)
        return;
    if (before.title != after.title || before.body != after.body)
        Q_EMIT editedElsewhere(after.id, after.title, after.body);
}

void BoardEngine::fetchCard(const QString &id, int refusedStatus, const QString &refusedMessage)
{
    const QString pid = m_cards.contains(id) ? m_cards[id].projectId : m_projectId;
    const int gen = m_gen;
    const int rev = m_cardRev.value(id);
    Taos::Projects(client()).task(pid, id)->then(this, [this, id, refusedStatus, refusedMessage, gen, rev](const Taos::Result &r) {
        if (gen != m_gen)
            return;
        // the card moved on while this was on its way: what it says may be older than what is shown
        if (rev != m_cardRev.value(id)) {
            if (!m_pending.contains(id))
                fetchCard(id);
            return;
        }
        if (!r.ok()) {
            if (r.error.kind() == Taos::Error::NotFound && m_cards.remove(id)) {
                ++m_cardRev[id];
                if (m_selected == id)
                    selectCard(QString());
                scheduleRebuild();
            }
            return;
        }
        Card c = Card::fromJson(r.value.toObject());
        if (c.id.isEmpty() || m_pending.contains(id))
            return;
        if (!m_mine && c.projectId != m_projectId)
            return;
        const Card before = m_cards.value(id);
        // a plain read keeps the words of a refusal that is still on the tile
        c.error = refusedStatus >= 0 ? refusalText(refusedStatus, refusedMessage, display(c.holder())) : before.error;
        ++m_cardRev[id];
        m_cards.insert(id, c);
        if (!before.id.isEmpty())
            noteRemoteEdit(before, c);
        scheduleRebuild();
        if (id == m_selected)
            Q_EMIT selectedChanged();
    });
}

// ---- views -------------------------------------------------------------------------------------

void BoardEngine::scheduleRebuild()
{
    if (!m_rebuildTimer.isActive())
        m_rebuildTimer.start();
}

void BoardEngine::setViewMode(const QString &m)
{
    if (m == m_viewMode || (m != u"kanban"_s && m != u"lanes"_s))
        return;
    m_viewMode = m;
    Q_EMIT viewChanged();
    rebuild();
}

void BoardEngine::setGroupBy(const QString &g)
{
    if (g == m_groupBy)
        return;
    m_groupBy = g;
    Q_EMIT viewChanged();
    rebuild();
}

void BoardEngine::rebuild()
{
    m_rebuildTimer.stop();
    const QList<QString> was[3] = {m_order[0], m_order[1], m_order[2]};
    QList<Card> col[4];
    Filters shown = m_filters;
    shown.hideFinished = false;   // hiding is about what is shown, not about what is counted
    const bool filtering = shown.any();
    int quarantined = 0, parked = 0, readyAll = 0, progAll = 0;
    for (auto it = m_cards.constBegin(); it != m_cards.constEnd(); ++it) {
        const Card &c = it.value();
        const Column k = columnOf(c.status);
        if (k == Column::None)
            continue;
        if (k == Column::Tray)
            (c.status == u"parked"_s ? parked : quarantined)++;
        if (k == Column::Ready) ++readyAll;
        if (k == Column::InProgress) ++progAll;
        if (filtering && !matches(c, shown))
            continue;
        col[int(k)] << c;
    }
    for (int i = 0; i < 4; ++i)
        sortCards(col[i], Column(i));
    m_counts[0] = col[0].size();
    m_counts[1] = col[1].size();
    m_counts[2] = col[2].size();
    m_counts[3] = col[3].size();
    m_quarantined = quarantined;
    m_parked = parked;
    const int doneShown = qMin(m_doneLimit, int(col[2].size()));
    QList<Card> doneWindow = col[2].mid(0, doneShown);
    m_ready.setCards(col[0]);
    m_progress.setCards(col[1]);
    m_done.setCards(doneWindow);
    m_tray.setCards(col[3]);
    for (int i = 0; i < 3; ++i)
        m_order[i].clear();
    for (const Card &c : col[0]) m_order[0] << c.id;
    for (const Card &c : col[1]) m_order[1] << c.id;
    if (!m_filters.hideFinished)   // a hidden Done column is not on the keyboard path
        for (const Card &c : doneWindow) m_order[2] << c.id;

    if (m_viewMode == u"lanes"_s) {
        const GroupBy g = groupFromId(m_groupBy);
        QHash<QString, int> idx;
        QList<LaneModel::Lane> lanes;
        QList<QList<Card>> r, p, d;
        auto laneIndex = [&](const Card &c) {
            const LaneKey k = laneOf(c, g, &m_cards);
            auto f = idx.find(k.key);
            if (f != idx.end())
                return f.value();
            LaneModel::Lane l;
            l.key = k.key;
            l.title = k.title;
            l.subtitle = k.subtitle;
            l.ready = l.progress = l.done = nullptr;
            lanes << l;
            r << QList<Card>();
            p << QList<Card>();
            d << QList<Card>();
            idx.insert(k.key, lanes.size() - 1);
            return int(lanes.size() - 1);
        };
        // a hidden Done column makes no lanes: a lane of only finished cards is not shown empty
        for (int k = 0; k < (m_filters.hideFinished ? 2 : 3); ++k)
            for (const Card &c : col[k]) {
                const int i = laneIndex(c);
                (k == 0 ? r : k == 1 ? p : d)[i] << c;
            }
        QList<int> order(lanes.size());
        for (int i = 0; i < order.size(); ++i)
            order[i] = i;
        std::sort(order.begin(), order.end(), [&](int a, int b) {
            if (lanes[a].key.isEmpty() != lanes[b].key.isEmpty())
                return !lanes[a].key.isEmpty();
            if (g == GroupBy::Priority)
                return lanes[a].key.toInt() > lanes[b].key.toInt();
            return lanes[a].title.compare(lanes[b].title, Qt::CaseInsensitive) < 0;
        });
        QList<LaneModel::Lane> L;
        QList<QList<Card>> R, P, D;
        for (int i : order) {
            LaneModel::Lane l = lanes[i];
            l.doneTotal = d[i].size();
            l.total = r[i].size() + p[i].size() + d[i].size();
            L << l;
            R << r[i];
            P << p[i];
            D << d[i].mid(0, 12);
        }
        m_lanes.setLanes(L, R, P, D);
    } else if (m_lanes.count() > 0) {
        m_lanes.setLanes({}, {}, {}, {});
    }
    if (!m_mine && !m_projectId.isEmpty())
        m_projects.setCounts(m_projectId, readyAll, progAll);
    updateChoices();
    Q_EMIT countsChanged();
    if (m_state == u"ready"_s || m_state == u"empty"_s) {
        const QString want = m_cards.isEmpty() ? u"empty"_s : u"ready"_s;
        if (want != m_state && !m_loading)
            setState(want, m_error);
    }
    keepOffHiddenCards(was);
    if (!m_selected.isEmpty())
        Q_EMIT selectedChanged();
}

// Where a card stands on the keyboard path: its column, with its row, or -1.
static int placeOf(const QList<QString> order[3], const QString &id, int *row)
{
    for (int i = 0; i < 3; ++i) {
        const qsizetype r = order[i].indexOf(id);
        if (r >= 0) {
            *row = int(r);
            return i;
        }
    }
    return -1;
}

// The visible card that takes the place of the one at (col, row) before: the next in its column, else the
// one before it, else the first visible card.
QString BoardEngine::nextVisible(int col, int row) const
{
    if (col >= 0 && col < 2 && !m_order[col].isEmpty())
        return m_order[col][qMin(row, int(m_order[col].size()) - 1)];
    for (int i = 0; i < 2; ++i)
        if (!m_order[i].isEmpty())
            return m_order[i].first();
    return {};
}

void BoardEngine::keepOffHiddenCards(const QList<QString> was[3])
{
    if (!m_filters.hideFinished)
        return;
    auto hidden = [this](const QString &id) {
        return !id.isEmpty() && m_cards.contains(id) && columnOf(m_cards[id].status) == Column::Done;
    };
    if (hidden(m_selected)) {
        int row = 0;
        const int col = placeOf(was, m_selected, &row);
        // only a card that was on the keyboard path before this rebuild: one opened on purpose (search, the
        // palette, --card) is the open detail and stays open
        if (col >= 0)
            selectCard(nextVisible(col, row));
    }
    if (hidden(m_cursor)) {
        int row = 0;
        const int col = placeOf(was, m_cursor, &row);
        const QString before = m_cursor;
        m_cursor = nextVisible(col, row);
        Q_EMIT cursorMoved(before, m_cursor);
    }
}

void BoardEngine::updateChoices()
{
    QHash<QString, int> who, lab;
    for (const Card &c : std::as_const(m_cards)) {
        if (columnOf(c.status) == Column::None || c.status == u"closed"_s)
            continue;
        if (!c.holder().isEmpty())
            who[c.holder()]++;
        for (const QString &l : c.labels)
            lab[l]++;
    }
    auto toList = [](const QHash<QString, int> &h) {
        QList<QPair<QString, int>> v;
        for (auto it = h.constBegin(); it != h.constEnd(); ++it)
            v << qMakePair(it.key(), it.value());
        std::sort(v.begin(), v.end(), [](const auto &a, const auto &b) { return a.second != b.second ? a.second > b.second : a.first < b.first; });
        QVariantList out;
        for (const auto &p : v)
            out << QVariantMap{{u"id"_s, p.first}, {u"count"_s, p.second}};
        return out;
    };
    const QVariantList a = toList(who), l = toList(lab);
    if (a != m_assigneeChoices || l != m_labelChoices) {
        m_assigneeChoices = a;
        m_labelChoices = l;
        Q_EMIT choicesChanged();
    }
}

void BoardEngine::loadMoreDone()
{
    if (m_done.count() >= m_counts[2])
        return;
    m_doneLimit += 50;
    rebuild();
}

QVariantList BoardEngine::columnList() const
{
    return {QVariantMap{{u"id"_s, u"ready"_s}, {u"title"_s, u"Ready"_s}, {u"count"_s, m_counts[0]}},
            QVariantMap{{u"id"_s, u"inprogress"_s}, {u"title"_s, u"In progress"_s}, {u"count"_s, m_counts[1]}},
            QVariantMap{{u"id"_s, u"done"_s}, {u"title"_s, u"Done"_s}, {u"count"_s, m_counts[2]}}};
}

QObject *BoardEngine::modelFor(const QString &c)
{
    if (c == u"ready"_s) return &m_ready;
    if (c == u"inprogress"_s) return &m_progress;
    if (c == u"done"_s) return &m_done;
    if (c == u"tray"_s) return &m_tray;
    return nullptr;
}

int BoardEngine::countFor(const QString &c) const
{
    if (c == u"ready"_s) return m_counts[0];
    if (c == u"inprogress"_s) return m_counts[1];
    if (c == u"done"_s) return m_counts[2];
    return m_counts[3];
}

QString BoardEngine::firstCardId() const
{
    for (int i = 0; i < 3; ++i)
        if (!m_order[i].isEmpty())
            return m_order[i].first();
    return {};
}

QString BoardEngine::neighbor(const QString &id, const QString &dir) const
{
    int c = -1, r = -1;
    for (int i = 0; i < 3 && c < 0; ++i) {
        r = int(m_order[i].indexOf(id));
        if (r >= 0)
            c = i;
    }
    if (c < 0)
        return firstCardId();
    if (dir == u"up"_s)
        return r > 0 ? m_order[c][r - 1] : id;
    if (dir == u"down"_s)
        return r + 1 < m_order[c].size() ? m_order[c][r + 1] : id;
    const int step = dir == u"left"_s ? -1 : 1;
    for (int k = c + step; k >= 0 && k < 3; k += step)
        if (!m_order[k].isEmpty())
            return m_order[k][qMin(r, int(m_order[k].size()) - 1)];
    return id;
}

QVariantList BoardEngine::jumpMatches(const QString &query) const
{
    const QString q = query.trimmed().toLower();
    QVariantList out;
    if (q.isEmpty())
        return out;
    QList<const Card *> hits;
    for (const Card &c : m_cards)
        if (c.id.toLower().contains(q) || c.title.toLower().contains(q))
            hits << &c;
    std::sort(hits.begin(), hits.end(), [&](const Card *a, const Card *b) {
        const bool ap = a->id.toLower().startsWith(q), bp = b->id.toLower().startsWith(q);
        if (ap != bp)
            return ap;
        return a->updatedAt > b->updatedAt;
    });
    for (const Card *c : hits) {
        out << QVariantMap{{u"id"_s, c->id}, {u"title"_s, c->title}, {u"status"_s, statusText(c->status)}};
        if (out.size() >= 12)
            break;
    }
    return out;
}

void BoardEngine::applyArguments(const QStringList &args)
{
    auto val = [&](int &i, const QString &a, const QString &name) -> QString {
        if (a == name && i + 1 < args.size())
            return args[++i];
        if (a.startsWith(name + u'='))
            return a.mid(name.size() + 1);
        return {};
    };
    for (int i = 0; i < args.size(); ++i) {
        const QString a = args[i];
        QString v;
        if (!(v = val(i, a, u"--project"_s)).isEmpty()) m_wantProject = v;
        else if (!(v = val(i, a, u"--card"_s)).isEmpty()) m_wantCard = v;
        else if (!(v = val(i, a, u"--view"_s)).isEmpty()) setViewMode(v);
        else if (!(v = val(i, a, u"--group"_s)).isEmpty()) setGroupBy(v);
        else if (!(v = val(i, a, u"--search"_s)).isEmpty()) setSearch(v);
        else if (!(v = val(i, a, u"--label"_s)).isEmpty()) toggleLabel(v);
        else if (!(v = val(i, a, u"--priority"_s)).isEmpty()) togglePriority(v.toInt());
        else if (a == u"--hide-finished"_s) {
            // for this start only: shown, never saved
            m_launchHide = true;
            m_launchHideProject = m_projectId;   // empty until a project is open: the next one opened
            if (!m_filters.hideFinished) {
                m_filters.hideFinished = true;
                Q_EMIT filtersChanged();
                scheduleRebuild();
            }
        }
        else if (a == u"--tray"_s) m_flags << u"tray"_s;
        else if (a == u"--new"_s) m_flags << u"new"_s;
        else if (a == u"--palette"_s) m_flags << u"palette"_s;
        else if (a == u"--filters"_s) m_flags << u"filters"_s;
        else if (!(v = val(i, a, u"--menu"_s)).isEmpty()) m_flags << u"menu:"_s + v;
    }
    if (m_launchHide && !m_wantProject.isEmpty())
        m_launchHideProject = m_wantProject;   // the flag is about the project the launch opens
    if (!m_wantProject.isEmpty() && !m_projects.rows().isEmpty()) {
        selectProject(m_wantProject);
        m_wantProject.clear();
    }
    if (!m_wantCard.isEmpty() && m_cards.contains(m_wantCard)) {
        selectCard(m_wantCard);
        m_wantCard.clear();
    }
}

QStringList BoardEngine::takeStartupFlags()
{
    const QStringList f = m_flags;
    m_flags.clear();
    return f;
}

QString BoardEngine::markdownHtml(const QString &md) const { return Taos::Messages::markdownToHtml(md); }

QVariantList BoardEngine::moveOptionsFor(const QString &id) const
{
    QVariantList out;
    if (!m_cards.contains(id))
        return out;
    const bool on = actionsEnabled();
    for (const MoveOption &o : moveOptions(m_cards[id], m_userId.isEmpty() ? u"user"_s : m_userId))
        out << QVariantMap{{u"id"_s, o.id}, {u"text"_s, o.text}, {u"glyph"_s, o.glyph}, {u"enabled"_s, o.enabled && on},
                           {u"reason"_s, on ? o.reason : u"Home is not reachable."_s}};
    return out;
}

QVariantMap BoardEngine::cardInfo(const QString &id) const
{
    if (!m_cards.contains(id))
        return {};
    const Card &c = m_cards[id];
    const qint64 now = nowMs();
    return {{u"id"_s, c.id}, {u"projectId"_s, c.projectId}, {u"title"_s, c.title}, {u"body"_s, c.body},
            {u"status"_s, c.status}, {u"statusText"_s, statusText(c.status)}, {u"column"_s, columnId(columnOf(c.status))},
            {u"priority"_s, c.priority}, {u"priorityName"_s, priorityName(c.priority)}, {u"labels"_s, c.labels},
            {u"holder"_s, c.holder()}, {u"holderName"_s, display(c.holder())}, {u"assignee"_s, c.assignee},
            {u"claimedBy"_s, c.claimedBy}, {u"parentId"_s, c.parentId},
            {u"parentTitle"_s, c.parentId.isEmpty() ? QString() : (m_cards.contains(c.parentId) ? m_cards[c.parentId].title : c.parentId)},
            {u"createdBy"_s, display(c.createdBy)}, {u"age"_s, ageText(c.createdAt, now)},
            {u"created"_s, clockStamp(c.createdAt)}, {u"updated"_s, clockStamp(c.updatedAt)},
            {u"held"_s, c.status == u"claimed"_s ? heldText(c.claimedAt, now) : QString()},
            {u"closed"_s, clockStamp(c.closedAt)}, {u"closedBy"_s, display(c.closedBy)}, {u"strikes"_s, c.strikes},
            {u"strikeStep"_s, c.strikeStep}, {u"pending"_s, c.pending}, {u"pendingText"_s, c.pendingText},
            {u"error"_s, c.error}, {u"blocked"_s, c.blocked()}, {u"found"_s, true}};
}

QVariantMap BoardEngine::selected() const { return cardInfo(m_selected); }

QVariantList BoardEngine::filterPriorities() const
{
    QVariantList l;
    for (int p : m_filters.priorities)
        l << p;
    return l;
}

QVariantList BoardEngine::children() const
{
    QVariantList out;
    if (m_selected.isEmpty())
        return out;
    for (const Card &c : m_cards)
        if (c.parentId == m_selected)
            out << QVariantMap{{u"id"_s, c.id}, {u"title"_s, c.title}, {u"status"_s, c.status}, {u"statusText"_s, statusText(c.status)}};
    return out;
}

// ---- detail ------------------------------------------------------------------------------------

void BoardEngine::selectCard(const QString &id)
{
    if (id == m_selected)
        return;
    m_selected = id;
    m_comments.clear();
    m_checklist.clear();
    m_activity.clear();
    m_ancestry.clear();
    ++m_detailSeq;
    m_detailLoading = 0;
    if (!m_editing.isEmpty()) {
        m_editing.clear();
        Q_EMIT editingChanged();
    }
    Q_EMIT selectedChanged();
    Q_EMIT detailChanged();
    if (!id.isEmpty())
        fetchDetail();
}

void BoardEngine::setEditingCardId(const QString &id)
{
    if (id == m_editing)
        return;
    m_editing = id;
    Q_EMIT editingChanged();
}

void BoardEngine::fetchDetail()
{
    if (m_selected.isEmpty() || !m_cards.contains(m_selected) || m_stale)
        return;
    const QString id = m_selected, pid = m_cards[id].projectId;
    const int seq = ++m_detailSeq;
    m_detailLoading = 4;
    Q_EMIT detailChanged();
    auto done = [this, seq] {
        if (seq != m_detailSeq)
            return false;
        --m_detailLoading;
        Q_EMIT detailChanged();
        return true;
    };
    Taos::Projects api(client());
    api.comments(pid, id)->then(this, [this, done](const Taos::Result &r) {
        const int before = m_detailSeq;
        Q_UNUSED(before)
        if (!done())
            return;
        if (!r.ok())
            return;
        m_comments.clear();
        for (const QJsonValue &v : r.value.toArray()) {
            const QJsonObject o = v.toObject();
            m_comments << QVariantMap{{u"id"_s, o.value(u"id"_s).toString()}, {u"author"_s, display(o.value(u"author_id"_s).toString())},
                                      {u"mine"_s, o.value(u"author_id"_s).toString() == m_userId}, {u"body"_s, o.value(u"body"_s).toString()},
                                      {u"time"_s, clockStamp(parseTime(o.value(u"created_at"_s)))}};
        }
        Q_EMIT detailChanged();
    });
    api.checklist(pid, id)->then(this, [this, done](const Taos::Result &r) {
        if (!done() || !r.ok())
            return;
        m_checklist.clear();
        for (const QJsonValue &v : r.value.toArray()) {
            const QJsonObject o = v.toObject();
            m_checklist << QVariantMap{{u"id"_s, o.value(u"id"_s).toString()}, {u"text"_s, o.value(u"text"_s).toString()},
                                       {u"done"_s, o.value(u"done"_s).toBool()}, {u"verified"_s, o.value(u"verified"_s).toBool()}};
        }
        Q_EMIT detailChanged();
    });
    api.activity(pid, 100)->then(this, [this, done, id](const Taos::Result &r) {
        if (!done() || !r.ok())
            return;
        m_activity.clear();
        for (const QJsonValue &v : r.value.toArray()) {
            const QJsonObject o = v.toObject();
            if (o.value(u"payload"_s).toObject().value(u"task_id"_s).toString() != id)
                continue;
            m_activity << QVariantMap{{u"actor"_s, display(o.value(u"actor_id"_s).toString())}, {u"text"_s, activityText(o.value(u"kind"_s).toString())},
                                      {u"time"_s, clockStamp(parseTime(o.value(u"created_at"_s)))}};
        }
        Q_EMIT detailChanged();
    });
    api.context(id)->then(this, [this, done](const Taos::Result &r) {
        if (!done() || !r.ok())
            return;
        m_ancestry.clear();
        for (const QJsonValue &v : r.value.toObject().value(u"goal"_s).toObject().value(u"ancestry"_s).toArray()) {
            const QJsonObject o = v.toObject();
            m_ancestry << QVariantMap{{u"id"_s, o.value(u"id"_s).toString()}, {u"title"_s, o.value(u"title"_s).toString()},
                                      {u"statusText"_s, statusText(o.value(u"status"_s).toString())}};
        }
        Q_EMIT detailChanged();
    });
}

// ---- actions -----------------------------------------------------------------------------------

void BoardEngine::setActionError(const QString &e)
{
    m_actionError = e;
    Q_EMIT actionErrorChanged();
}
void BoardEngine::clearActionError() { setActionError(QString()); }

void BoardEngine::dismissChangedAway()
{
    m_changedAway = 0;
    Q_EMIT changedAwayChanged();
}

void BoardEngine::clearCache() { BoardCache::clear(); }

void BoardEngine::moveCard(const QString &id, const QString &columnId)
{
    if (!m_cards.contains(id))
        return;
    if (!actionsEnabled()) {
        setActionError(u"Cards cannot be changed while your home device is out of reach."_s);
        return;
    }
    const QString me = m_userId.isEmpty() ? u"user"_s : m_userId;
    const Card original = m_cards[id];
    const MoveResult r = moveTable(original, columnFromId(columnId), me);
    if (!r.allowed) {
        if (!r.refusal.isEmpty()) {
            m_cards[id].error = r.refusal;
            Q_EMIT actionRefused(id, r.refusal);
            scheduleRebuild();
            QTimer::singleShot(6000, this, [this, id, text = r.refusal] {
                if (m_cards.contains(id) && m_cards[id].error == text) {
                    m_cards[id].error.clear();
                    scheduleRebuild();
                }
            });
        }
        return;
    }
    m_pending.insert(id);
    ++m_cardRev[id];
    Card &w = m_cards[id];
    w.pending = true;
    w.pendingText = r.pendingText;
    for (const Op &op : r.ops)
        applyOptimistic(w, op.kind, op.actor, nowSecs());
    w.pending = true;
    Q_EMIT announce(u"Moved to %1"_s.arg(columnTitle(r.target)));
    rebuild();
    runOps(id, r.ops, 0, original, m_gen);
}

void BoardEngine::runOps(const QString &id, const QList<Op> &ops, int at, const Card &confirmed, int gen)
{
    const Op op = ops[at];
    Taos::Projects api(client());
    const QString pid = confirmed.projectId;
    Taos::Reply *rep = nullptr;
    switch (op.kind) {
    case Op::Claim: rep = api.claim(pid, id, op.actor); break;
    case Op::Release: rep = api.release(pid, id, op.actor, false); break;
    case Op::Close: rep = api.close(pid, id, op.actor); break;
    case Op::Reopen: rep = api.reopen(pid, id, op.actor); break;
    case Op::Unquarantine: rep = api.unquarantine(pid, id); break;
    }
    rep->then(this, [this, id, ops, at, confirmed, gen](const Taos::Result &r) {
        if (gen != m_gen)
            return; // another project is open now: its board is not touched
        if (!r.ok()) {
            rollback(id, confirmed, r.error);
            if (at > 0 && r.error.httpStatus() <= 0)
                fetchCard(id); // an earlier step went through: learn the real state
            return;
        }
        Card now = Card::fromJson(r.value.toObject());
        if (now.id.isEmpty())
            now = confirmed;
        if (at + 1 < ops.size()) {
            runOps(id, ops, at + 1, now, gen); // a failure of the next step rolls back to THIS confirmed state
            return;
        }
        m_pending.remove(id);
        ++m_cardRev[id]; // a read asked while this was on its way is out of date too
        Card c = now;
        c.pending = false;
        c.pendingText.clear();
        m_cards.insert(id, c);
        scheduleRebuild();
        if (id == m_selected) {
            Q_EMIT selectedChanged();
            fetchDetail();
        }
    });
}

void BoardEngine::rollback(const QString &id, const Card &original, const Taos::Error &e)
{
    m_pending.remove(id);
    ++m_cardRev[id];
    Card c = original;
    c.pending = false;
    c.pendingText.clear();
    c.error = refusalText(e.kind() == Taos::Error::Network ? 0 : e.httpStatus(), e.message(), display(original.holder()));
    m_cards.insert(id, c);
    rebuild();
    Q_EMIT actionRefused(id, c.error);
    // learn what really happened (someone else holds it now, it was closed, ...)
    if (e.httpStatus() > 0)
        fetchCard(id, e.httpStatus(), e.message());
    const QString text = c.error;
    QTimer::singleShot(8000, this, [this, id, text] {
        if (m_cards.contains(id) && !m_cards[id].error.isEmpty() && !m_pending.contains(id)) {
            m_cards[id].error.clear();
            scheduleRebuild();
        }
    });
}

void BoardEngine::createCard(const QString &title, const QString &body, const QStringList &labels, int priority)
{
    if (title.trimmed().isEmpty() || m_mine || m_projectId.isEmpty())
        return;
    if (!actionsEnabled()) {
        setActionError(u"Cards cannot be created while your home device is out of reach."_s);
        return;
    }
    QJsonObject f{{u"title"_s, title.trimmed()}, {u"body"_s, body}, {u"priority"_s, priority},
                  {u"labels"_s, QJsonArray::fromStringList(labels)}};
    const int gen = m_gen;
    Taos::Projects(client()).create(m_projectId, f)->then(this, [this, gen](const Taos::Result &r) {
        if (gen != m_gen)
            return;
        if (!r.ok()) {
            setActionError(refusalText(r.error.kind() == Taos::Error::Network ? 0 : r.error.httpStatus(), r.error.message()));
            return;
        }
        Card c = Card::fromJson(r.value.toObject());
        if (c.id.isEmpty())
            return;
        c.isNew = true;
        ++m_cardRev[c.id];
        m_cards.insert(c.id, c);
        rebuild();
        Q_EMIT cardCreated(c.id);
    });
}

void BoardEngine::updateCard(const QString &id, const QVariantMap &patch)
{
    if (!m_cards.contains(id) || patch.isEmpty())
        return;
    if (!actionsEnabled()) {
        setActionError(u"Cards cannot be changed while your home device is out of reach."_s);
        return;
    }
    if (m_pending.contains(id)) {
        setActionError(u"Wait for the last change to this card to finish."_s);
        return;
    }
    const Card original = m_cards[id];
    const int gen = m_gen;
    Card &w = m_cards[id];
    QJsonObject body;
    for (auto it = patch.constBegin(); it != patch.constEnd(); ++it) {
        const QString k = it.key();
        if (k == u"title"_s) { w.title = it->toString(); body.insert(k, w.title); }
        else if (k == u"body"_s) { w.body = it->toString(); body.insert(k, w.body); }
        else if (k == u"priority"_s) { w.priority = it->toInt(); body.insert(k, w.priority); }
        else if (k == u"labels"_s) { w.labels = it->toStringList(); body.insert(k, QJsonArray::fromStringList(w.labels)); }
        else if (k == u"assignee_id"_s) { w.assignee = it->toString(); body.insert(k, it->toString().isEmpty() ? QJsonValue(QJsonValue::Null) : QJsonValue(it->toString())); }
    }
    m_pending.insert(id);
    ++m_cardRev[id];
    m_ownTouch[id] = nowMs();
    rebuild();
    if (id == m_selected)
        Q_EMIT selectedChanged();
    Taos::Projects(client()).update(original.projectId, id, body)->then(this, [this, id, original, gen](const Taos::Result &r) {
        if (gen != m_gen)
            return;
        m_pending.remove(id);
        ++m_cardRev[id];
        m_ownTouch[id] = nowMs();
        if (!r.ok()) {
            m_cards.insert(id, original);
            setActionError(refusalText(r.error.kind() == Taos::Error::Network ? 0 : r.error.httpStatus(), r.error.message()));
        } else {
            const Card c = Card::fromJson(r.value.toObject());
            if (!c.id.isEmpty())
                m_cards.insert(id, c);
        }
        rebuild();
        if (id == m_selected)
            Q_EMIT selectedChanged();
    });
}

void BoardEngine::addComment(const QString &text)
{
    if (m_selected.isEmpty() || text.trimmed().isEmpty() || !m_cards.contains(m_selected))
        return;
    if (!actionsEnabled()) {
        setActionError(u"Comments cannot be added while your home device is out of reach."_s);
        return;
    }
    const QString id = m_selected;
    Taos::Projects(client()).addComment(m_cards[id].projectId, id, m_userId.isEmpty() ? u"user"_s : m_userId, text.trimmed())
        ->then(this, [this, id, session = m_session](const Taos::Result &r) {
            if (session != m_session)
                return;
            if (!r.ok()) {
                setActionError(refusalText(r.error.kind() == Taos::Error::Network ? 0 : r.error.httpStatus(), r.error.message()));
                return;
            }
            if (id == m_selected)
                fetchDetail();
        });
}

void BoardEngine::addChecklistItem(const QString &text)
{
    if (m_selected.isEmpty() || text.trimmed().isEmpty() || !m_cards.contains(m_selected))
        return;
    if (!actionsEnabled()) {
        setActionError(u"The checklist cannot change while your home device is out of reach."_s);
        return;
    }
    const QString id = m_selected;
    Taos::Projects(client()).addChecklistItem(m_cards[id].projectId, id, text.trimmed())->then(this, [this, id, session = m_session](const Taos::Result &r) {
        if (session != m_session)
            return;
        if (!r.ok()) {
            setActionError(refusalText(r.error.kind() == Taos::Error::Network ? 0 : r.error.httpStatus(), r.error.message()));
            return;
        }
        if (id == m_selected)
            fetchDetail();
    });
}

// ---- filters -----------------------------------------------------------------------------------

void BoardEngine::setSearch(const QString &text)
{
    if (text == m_filters.search)
        return;
    m_filters.search = text;
    Q_EMIT filtersChanged();
    scheduleRebuild();
}
static void toggle(QStringList &l, const QString &v)
{
    if (!l.removeOne(v))
        l << v;
}
void BoardEngine::toggleAssignee(const QString &id)
{
    toggle(m_filters.assignees, id);
    Q_EMIT filtersChanged();
    rebuild();
}
void BoardEngine::toggleLabel(const QString &id)
{
    toggle(m_filters.labels, id);
    Q_EMIT filtersChanged();
    rebuild();
}
void BoardEngine::togglePriority(int p)
{
    if (!m_filters.priorities.removeOne(p))
        m_filters.priorities << p;
    Q_EMIT filtersChanged();
    rebuild();
}
void BoardEngine::setCursorCard(const QString &id)
{
    m_cursor = id;
}

void BoardEngine::showSavedHideFinished()
{
    bool on = savedHideFinished(m_projectId);
    if (m_launchHide) {
        if (m_launchHideProject.isEmpty())
            m_launchHideProject = m_projectId;
        if (m_launchHideProject == m_projectId)
            on = true;
    }
    if (on == m_filters.hideFinished)
        return;
    m_filters.hideFinished = on;
    Q_EMIT filtersChanged();
}

void BoardEngine::setHideFinished(bool on)
{
    if (on == m_filters.hideFinished)
        return;
    m_filters.hideFinished = on;
    if (m_launchHide && m_launchHideProject == m_projectId)
        m_launchHide = false;   // the person chose for this project now
    saveHideFinished(m_projectId, on);
    Q_EMIT filtersChanged();
    scheduleRebuild();
}

void BoardEngine::toggleHideFinished()
{
    setHideFinished(!m_filters.hideFinished);
}

void BoardEngine::clearFilters()
{
    if (m_filters.hideFinished || savedHideFinished(m_projectId)) {
        if (m_launchHide && m_launchHideProject == m_projectId)
            m_launchHide = false;
        saveHideFinished(m_projectId, false);
    }
    m_filters = {};
    Q_EMIT filtersChanged();
    rebuild();
}

QString BoardEngine::projectOf(const QString &cardId) const
{
    return m_cards.contains(cardId) ? m_cards[cardId].projectId : m_projectId;
}

} // namespace Taos::ProjectsApp

namespace {
void registerProjectsTypes() { Taos::ProjectsApp::BoardEngine::registerTypes(); }
}
Q_COREAPP_STARTUP_FUNCTION(registerProjectsTypes)
