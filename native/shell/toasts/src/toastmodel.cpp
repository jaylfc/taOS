// SPDX-License-Identifier: AGPL-3.0-or-later
#include "toastmodel.h"

#include <QDateTime>
#include <algorithm>

#include "toastsettings.h"

using namespace Qt::StringLiterals;

constexpr qint64 kMinAfterHover = 1500; // after the pointer leaves, at least this long to move back or read on

ToastModel::ToastModel(ToastSettings *settings, QObject *parent)
    : QAbstractListModel(parent), m_settings(settings), m_clock([] { return QDateTime::currentMSecsSinceEpoch(); })
{
    m_timer.setInterval(250);
    connect(&m_timer, &QTimer::timeout, this, [this] { tick(now()); });
    if (m_settings)
        connect(m_settings, &ToastSettings::changed, this, &ToastModel::rebuild);
}

int ToastModel::rowCount(const QModelIndex &parent) const { return parent.isValid() ? 0 : int(m_rows.size()); }

QHash<int, QByteArray> ToastModel::roleNames() const
{
    return {{KeyRole, "key"}, {SourceRole, "source"}, {AppRole, "app"}, {AppKeyRole, "appKey"}, {IconRole, "icon"},
            {SummaryRole, "summary"}, {BodyRole, "body"}, {LocationRole, "location"}, {UrgencyRole, "urgency"},
            {CriticalRole, "critical"}, {ActionsRole, "actions"}, {HasDefaultRole, "hasDefault"},
            {InlineReplyRole, "inlineReply"}, {ReplyPlaceholderRole, "replyPlaceholder"}, {StackCountRole, "stackCount"},
            {OpenReplyRole, "replyOpen"}, {BusyRole, "busy"}, {ApproveKeyRole, "approveKey"}, {RejectKeyRole, "rejectKey"}, {DecisionRole, "decision"}, {ErrorRole, "error"},
            {PostedAtRole, "postedAt"}};
}

int ToastModel::indexOf(const QString &key) const
{
    for (int i = 0; i < m_held.size(); ++i)
        if (m_held[i].t.key == key)
            return i;
    return -1;
}

QVariant ToastModel::data(const QModelIndex &index, int role) const
{
    if (!index.isValid() || index.row() >= m_rows.size())
        return {};
    const QString key = m_rows.at(index.row());
    const int i = indexOf(key);
    if (i < 0)
        return {};
    const Toast &t = m_held[i].t;
    switch (role) {
    case KeyRole: return t.key;
    case SourceRole: return t.source;
    case AppRole: return t.app;
    case AppKeyRole: return t.appKey;
    case IconRole: return t.icon;
    case SummaryRole: return t.summary;
    case BodyRole: return t.body;
    case LocationRole: return t.location;
    case UrgencyRole: return t.urgency;
    case CriticalRole: return t.critical();
    case ActionsRole: {
        QVariantList out;
        for (const ToastAction &a : t.actions.mid(0, kMaxButtons))
            out << QVariantMap{{u"key"_s, a.key}, {u"label"_s, a.label}, {u"style"_s, a.style}};
        return out;
    }
    case HasDefaultRole: return t.hasDefault;
    case InlineReplyRole: return t.inlineReply;
    case ReplyPlaceholderRole: return t.replyPlaceholder;
    case StackCountRole: return m_stack.value(key, 1);
    case OpenReplyRole: return m_held[i].openReply;
    case BusyRole: return m_held[i].busy;
    case ApproveKeyRole: return approvalPair(t).approve;
    case RejectKeyRole: return approvalPair(t).reject;
    case DecisionRole: return t.awaitsAnswer && !t.actions.isEmpty(); // its buttons answer the controller
    case ErrorRole: return t.error;
    case PostedAtRole: return t.postedAt;
    }
    return {};
}

QString ToastModel::age(qint64 postedAt) const
{
    const qint64 s = postedAt > 0 ? now() / 1000 - postedAt : 0;
    if (s < 60)
        return tr("now");
    if (s < 3600)
        return tr("%1 min").arg(s / 60);
    return s < 86400 ? tr("%1 h").arg(s / 3600) : tr("%1 d").arg(s / 86400);
}

Verdict ToastModel::add(const Toast &t)
{
    if (t.key.isEmpty())
        return Verdict::Muted;
    Q_EMIT appSeen(t.appKey, t.app);
    const QStringList mutedList = m_settings ? m_settings->muted() : QStringList();
    const Verdict v = decide(t, m_settings && m_settings->dnd(), QSet<QString>(mutedList.begin(), mutedList.end()));
    if (v != Verdict::Show) {
        ++m_suppressed;
        Q_EMIT suppressedChanged();
        if (indexOf(t.key) >= 0) { // a replace of a toast that may no longer show
            take(t.key);
            rebuild();
        }
        return v;
    }
    const int i = indexOf(t.key);
    if (i >= 0) {
        Held &h = m_held[i]; // a replace: same place, fresh time (and answerable again: an answer was refused)
        // A controller question that comes back with the same key (its answer was refused) keeps the note the
        // person typed and opens its field again, so it can be given again. An app's message is not touched:
        // its reply was the answer and nothing is kept.
        const bool keepNote = t.awaitsAnswer && !t.actions.isEmpty() && !h.draft.isEmpty();
        h.t = t;
        h.busy = false;
        h.deadline = 0;
        h.remaining = -1;
        h.armed = false;
        if (keepNote)
            h.openReply = true;
    } else {
        Held h;
        h.t = t;
        h.seq = ++m_seq;
        m_held.append(h);
    }
    rebuild();
    return v;
}

void ToastModel::take(const QString &key)
{
    const int i = indexOf(key);
    if (i >= 0)
        m_held.removeAt(i);
    if (!m_pinnedKey.isEmpty() && m_pinnedKey == key) {
        const QString closed = m_pinnedKey;
        m_pinnedKey.clear();
        Q_EMIT pinnedCardClosed(closed);
    }
}

void ToastModel::remove(const QString &key)
{
    if (indexOf(key) < 0)
        return;
    take(key);
    rebuild();
}

void ToastModel::clearSource(const QString &source)
{
    m_held.erase(std::remove_if(m_held.begin(), m_held.end(), [&](const Held &h) { return h.t.source == source; }), m_held.end());
    if (!m_pinnedKey.isEmpty() && indexOf(m_pinnedKey) < 0) {
        const QString closed = m_pinnedKey;
        m_pinnedKey.clear();
        Q_EMIT pinnedCardClosed(closed);
    }
    rebuild();
}

bool ToastModel::pinCard(quint32 notifyId, QString *pinnedKey)
{
    const QString fdKey = u"fd:%1"_s.arg(notifyId);
    const QString bareKey = QString::number(notifyId);
    int idx = indexOf(fdKey);
    if (idx < 0) idx = indexOf(bareKey);
    if (idx < 0) return false;
    Held &h = m_held[idx];
    if (!m_pinnedKey.isEmpty() && m_pinnedKey != h.t.key) {
        const QString oldPinned = m_pinnedKey;
        m_pinnedKey.clear();
        Q_EMIT pinnedCardClosed(oldPinned);
    }
    m_pinnedKey = h.t.key;
    h.deadline = 0;
    h.remaining = -1;
    h.armed = false;
    if (pinnedKey) *pinnedKey = m_pinnedKey;
    rebuild();
    return true;
}

bool ToastModel::contains(const QString &key) const { return indexOf(key) >= 0; }

Toast ToastModel::toast(const QString &key) const
{
    const int i = indexOf(key);
    return i < 0 ? Toast() : m_held[i].t;
}

QStringList ToastModel::keys() const
{
    QStringList out;
    for (const Held &h : m_held)
        out << h.t.key;
    return out;
}

int ToastModel::hiddenCount() const { return m_hidden; }

void ToastModel::rebuild()
{
    // Group per app; the newest toast of an app stands for the group; the newest groups are shown first.
    // A toast whose reply field is open stands for its group instead, so a new toast of the same app cannot
    // replace the one a person is typing into -- and a group with an open reply is always shown, never pushed
    // into the overflow line by newer toasts of other apps.
    struct Group { QString app; QString head; qint64 newest = 0; int size = 0; bool openReply = false; bool pinned = false; };
    QList<Group> groups;
    for (const Held &h : std::as_const(m_held)) {
        const bool isPinned = !m_pinnedKey.isEmpty() && h.t.key == m_pinnedKey;
        auto g = std::find_if(groups.begin(), groups.end(), [&](const Group &x) { return x.app == h.t.appKey; });
        if (g == groups.end()) {
            groups.append({h.t.appKey, h.t.key, h.seq, 1, h.openReply || !h.draft.isEmpty(), isPinned});
            continue;
        }
        ++g->size;
        if (h.seq > g->newest)
            g->newest = h.seq; // always: the group's place in the order follows its newest toast
        if (isPinned) {
            g->pinned = true;
            g->head = h.t.key; // a card explicitly opened from the pill stands for its group
        } else if (!g->pinned && (h.openReply || !h.draft.isEmpty())) {
            g->openReply = true;
            g->head = h.t.key; // the card with the open reply (or a typed draft) stands for the group
        } else if (!g->pinned && !g->openReply && h.seq == g->newest) {
            g->head = h.t.key;
        }
    }
    std::sort(groups.begin(), groups.end(), [](const Group &a, const Group &b) { return a.newest > b.newest; });
    const int max = m_settings ? m_settings->maxVisible() : 4;
    QStringList rows;
    QHash<QString, int> stack;
    int hidden = 0;
    // First the pinned card opened from the pill, then open-reply groups, then the newest groups for the rest.
    for (const Group &g : std::as_const(groups)) {
        if (g.pinned && rows.size() < max) {
            rows << g.head;
            stack.insert(g.head, g.size);
        }
    }
    for (const Group &g : std::as_const(groups)) {
        if (g.openReply && !rows.contains(g.head) && rows.size() < max) {
            rows << g.head;
            stack.insert(g.head, g.size);
        }
    }
    for (const Group &g : std::as_const(groups)) {
        if (rows.size() >= max)
            break;
        if (rows.contains(g.head))
            continue;
        rows << g.head;
        stack.insert(g.head, g.size);
    }
    for (const Group &g : std::as_const(groups)) {
        if (!rows.contains(g.head))
            hidden += g.size;
    }

    // Apply the change as removes, moves and inserts, so the view animates rows instead of rebuilding them.
    for (int i = int(m_rows.size()) - 1; i >= 0; --i) {
        if (!rows.contains(m_rows[i])) {
            beginRemoveRows({}, i, i);
            m_rows.removeAt(i);
            endRemoveRows();
        }
    }
    for (int i = 0; i < rows.size(); ++i) {
        const int at = int(m_rows.indexOf(rows[i]));
        if (at == i)
            continue;
        if (at > i) {
            beginMoveRows({}, at, at, {}, i);
            m_rows.move(at, i);
            endMoveRows();
        } else {
            beginInsertRows({}, i, i);
            m_rows.insert(i, rows[i]);
            endInsertRows();
        }
    }
    m_stack = stack;
    if (!m_rows.isEmpty())
        Q_EMIT dataChanged(index(0), index(int(m_rows.size()) - 1));
    m_hidden = hidden;
    Q_EMIT countChanged();

    const qint64 t = now();
    for (Held &h : m_held)
        if (m_rows.contains(h.t.key) && !h.armed && !h.hovered)
            arm(h, t);
    schedule();
}

void ToastModel::arm(Held &h, qint64 now)
{
    const int life = lifetimeMs(h.t, m_settings ? m_settings->timeout() : 6);
    h.deadline = life > 0 ? now + life : 0;
    h.armed = true;
}

void ToastModel::schedule()
{
    const bool any = std::any_of(m_held.cbegin(), m_held.cend(), [](const Held &h) { return h.deadline > 0; });
    if (any && !m_timer.isActive())
        m_timer.start();
    else if (!any)
        m_timer.stop();
}

void ToastModel::tick(qint64 at)
{
    QStringList due;
    for (const Held &h : std::as_const(m_held))
        if (h.deadline > 0 && h.deadline <= at && !h.hovered)
            due << h.t.key;
    if (due.isEmpty())
        return;
    for (const QString &k : due)
        take(k);
    rebuild();
    for (const QString &k : due)
        Q_EMIT dismissRequested(k, 1);
}

void ToastModel::setHovered(const QString &key, bool on)
{
    const int i = indexOf(key);
    if (i < 0)
        return;
    Held &h = m_held[i];
    if (h.hovered == on)
        return;
    h.hovered = on;
    const qint64 t = now();
    if (on) {
        if (h.deadline > 0) {
            h.remaining = h.deadline - t;
            h.deadline = 0;
        }
    } else if (h.remaining >= 0) {
        h.deadline = t + qMax(h.remaining, kMinAfterHover);
        h.remaining = -1;
    } else if (!h.armed && m_rows.contains(key)) {
        arm(h, t);
    }
    schedule();
}

void ToastModel::invoke(const QString &key, const QString &actionKey)
{
    const int i = indexOf(key);
    if (i < 0)
        return;
    const auto &acts = m_held[i].t.actions;
    if (std::none_of(acts.cbegin(), acts.cend(), [&](const ToastAction &a) { return a.key == actionKey; }))
        return; // only what the toast offered
    if (markBusy(key))
        Q_EMIT actionRequested(key, actionKey);
}

bool ToastModel::markBusy(const QString &key)
{
    const int i = indexOf(key);
    if (i < 0 || m_held[i].busy)
        return false;
    Held &h = m_held[i];
    if (!h.t.awaitsAnswer)
        return true; // an app's toast: notifyd closes it, or it stays answerable (resident)
    h.busy = true;
    h.deadline = 0;   // its clock stops until the answer is taken (hidden) or refused (shown again, re-armed)
    h.remaining = -1;
    h.armed = true;
    schedule();
    const int row = int(m_rows.indexOf(key));
    if (row >= 0)
        Q_EMIT dataChanged(index(row), index(row), {BusyRole});
    return true;
}


void ToastModel::activate(const QString &key)
{
    const int i = indexOf(key);
    if (i >= 0 && m_held[i].t.hasDefault && markBusy(key))
        Q_EMIT actionRequested(key, u"default"_s);
}

QString ToastModel::draft(const QString &key) const
{
    const int i = indexOf(key);
    return i < 0 ? QString() : m_held[i].draft;
}

void ToastModel::setDraft(const QString &key, const QString &text)
{
    const int i = indexOf(key);
    if (i < 0)
        return;
    if (m_held[i].draft == text)
        return;
    m_held[i].draft = text;
    // A draft keeps its toast on screen (see rebuild): re-group so the row that shows flips to it when needed.
    rebuild();
}

bool ToastModel::replyOpen(const QString &key) const
{
    const int i = indexOf(key);
    return i < 0 ? false : m_held[i].openReply;
}

bool ToastModel::anyReplyOpen() const
{
    for (const Held &h : std::as_const(m_held))
        if (h.openReply)
            return true;
    return false;
}

void ToastModel::setReplyOpen(const QString &key, bool on)
{
    const int i = indexOf(key);
    if (i < 0 || m_held[i].openReply == on)
        return;
    m_held[i].openReply = on;
    // Whether the field is open keeps its card on screen (see rebuild), the same as a typed draft does.
    rebuild();
}

void ToastModel::reply(const QString &key, const QString &text)
{
    const int i = indexOf(key);
    if (i < 0 || !m_held[i].t.inlineReply || text.trimmed().isEmpty())
        return;
    // Marked answered before the signal goes out: a controller item stops its clock and refuses a second
    // answer while notifyd works on it. The signal still goes out first, so a listener can read the model as
    // it was (the QML handler runs in the row); clearing before the emit could take the row away mid-call.
    // The draft is kept for a question (a controller answer carries its note), and its field opens again when
    // the controller shows the same question back (see add): a refused answer comes with the note still in it.
    // An app's message (and a plain reply) is not kept: its text was the answer.
    if (markBusy(key))
        Q_EMIT replyRequested(key, text);
    if (m_held[i].t.actions.isEmpty() || !m_held[i].t.awaitsAnswer)
        m_held[i].draft.clear();
    m_held[i].openReply = false;
    rebuild();
}

void ToastModel::dismiss(const QString &key)
{
    if (indexOf(key) < 0)
        return;
    take(key);
    rebuild();
    Q_EMIT dismissRequested(key, 2);
}
