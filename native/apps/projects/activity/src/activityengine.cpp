// SPDX-License-Identifier: AGPL-3.0-or-later
#include "activityengine.h"

#include <QJsonArray>
#include <QJsonObject>
#include <QSet>

#include "activitywords.h"
#include "taosqt/api.h"
#include "taosqt/client.h"

using namespace Qt::StringLiterals;
using namespace Taos::ProjectsApp::Activity;

namespace {

/// Rounds a limit up to the nearest step: 20, 50, 100, 250, 500 (smallest step >= limit).
int ceilStep(int limit)
{
    if (limit <= 20) return 20;
    if (limit <= 50) return 50;
    if (limit <= 100) return 100;
    if (limit <= 250) return 250;
    return ActivityEngine::MaxLimit;
}

/// Steps the page limit to the next step (smallest step strictly greater than current).
int nextStep(int current)
{
    if (current < 50) return 50;
    if (current < 100) return 100;
    if (current < 250) return 250;
    return ActivityEngine::MaxLimit;
}

/// Turn unknown kind dots into spaces (shared fallback; plain words, never raw data).
QString kindFallback(QStringView kind)
{
    QString s = kind.toString();
    s.replace(QLatin1String("."), QLatin1String(" "));
    QString result;
    bool lastWasSpace = false;
    for (const QChar &ch : s) {
        if (ch == QLatin1Char(' ')) {
            if (!lastWasSpace) {
                result.append(QLatin1Char(' '));
                lastWasSpace = true;
            }
        } else {
            result.append(ch);
            lastWasSpace = false;
        }
    }
    int start = 0;
    while (start < result.size() && result[start] == QLatin1Char(' ')) ++start;
    int end = result.size() - 1;
    while (end >= start && result[end] == QLatin1Char(' ')) --end;
    if (start > end) return {};
    return result.mid(start, end - start + 1);
}

} // anonymous namespace

ActivityEngine::ActivityEngine(QObject *parent) : QObject(parent)
{
    m_pollTimer.setInterval(2000);  // at most every two seconds
    m_pollTimer.setSingleShot(false);
    connect(&m_pollTimer, &QTimer::timeout, this, &ActivityEngine::onTimeout);
    m_kindModel = buildKindModel();
    Q_EMIT kindModelChanged();
}

ActivityEngine::~ActivityEngine() = default;

QVariantList ActivityEngine::buildKindModel()
{
    QVariantList out;
    const QMap<QString, QString> &map = kindMap();
    for (auto it = map.constBegin(); it != map.constEnd(); ++it) {
        QVariantMap pair;
        pair[QString::fromLatin1("kind")] = it.key();
        pair[QString::fromLatin1("word")] = it.value();
        out.append(pair);
    }
    return out;
}

void ActivityEngine::setActive(bool on)
{
    if (m_active == on)
        return;
    m_active = on;
    if (on) {
        m_pollTimer.start();
        fetch();
    } else {
        m_pollTimer.stop();
    }
    Q_EMIT activeChanged();
}

void ActivityEngine::setLimit(int limit)
{
    int newLimit = ceilStep(limit);
    if (newLimit == m_limit)
        return;
    m_limit = newLimit;
    Q_EMIT limitChanged();
}

void ActivityEngine::setFilterPerson(const QString &id)
{
    if (m_filterPerson == id)
        return;
    m_filterPerson = id;
    Q_EMIT filterPersonChanged();
    groupByDay(m_cachedEntries);
}

void ActivityEngine::setFilterKind(const QString &kind)
{
    if (m_filterKind == kind)
        return;
    m_filterKind = kind;
    Q_EMIT filterKindChanged();
    groupByDay(m_cachedEntries);
}

void ActivityEngine::setProjectId(const QString &id)
{
    if (m_projectId == id)
        return;
    m_projectId = id;
    clear();
    if (m_active)
        fetch();
}

void ActivityEngine::clear()
{
    m_rows.clear();
    m_cachedEntries.clear();
    m_personModel.clear();
    Q_EMIT rowsChanged();
    Q_EMIT limitChanged();
    Q_EMIT personModelChanged();
    m_filterPerson.clear();
    m_filterKind.clear();
    Q_EMIT filterPersonChanged();
    Q_EMIT filterKindChanged();
}

void ActivityEngine::setErrorText(const QString &text)
{
    if (m_errorText == text)
        return;
    m_errorText = text;
    Q_EMIT errorTextChanged();
}

void ActivityEngine::fetch()
{
    if (!m_active)
        return;                 // the page does no work while another tab shows
    if (m_projectId.isEmpty())
        return;
    if (m_inFlight)
        return;                 // one fetch at a time

    setErrorText({});
    m_inFlight = true;
    Q_EMIT loadingChanged();

    Client *c = m_client ? m_client.data() : defaultClient();
    if (!c) {
        m_inFlight = false;
        Q_EMIT loadingChanged();
        return;
    }

    Taos::Projects projects(c);
    projects.activity(m_projectId, m_limit)->then(this, [this](const Taos::Result &r) {
        m_inFlight = false;
        Q_EMIT loadingChanged();
        if (!r.ok()) {
            setErrorText(r.error.userMessage());
            return; // refused / offline / error: the QML shows "Try again"
        }
        setErrorText({});
        if (r.value.isNull() || !r.value.isObject())
            return;
        QJsonObject obj = r.value.toObject();
        QVariantList items;
        if (obj.contains(QString::fromLatin1("items")))
            items = obj.value(QString::fromLatin1("items")).toArray().toVariantList();
        onReply({{QString::fromLatin1("items"), items}});
    });
}

void ActivityEngine::onReply(const QVariantMap &reply)
{
    // { ok: true, items: [{id, actor_id, kind, payload, created_at}, ...] }
    QVariantList items = reply.value(QString::fromLatin1("items")).toList();

    QList<Entry> entries;
    entries.reserve(items.size());
    for (const QVariant &v : items) {
        QVariantMap m = v.toMap();
        Entry e;
        double ts = m.value(QString::fromLatin1("created_at")).toDouble();
        e.day = QDateTime::fromSecsSinceEpoch(qint64(ts));
        e.day = e.day.addSecs(-(e.day.time().msecsSinceStartOfDay() / 1000)); // local midnight

        e.person = personName(m);
        e.kindWord = kindToWord(QStringView(m.value(QString::fromLatin1("kind")).toString()));
        e.maybeId = plainIdFromPayload(m.value(QString::fromLatin1("payload")).toMap());
        e.cardId = m.value(QString::fromLatin1("id")).toString();
        entries.append(e);
    }

    m_cachedEntries = entries;
    buildPersonModel(entries);
    groupByDay(entries);
}

void ActivityEngine::buildPersonModel(const QList<Entry> &entries)
{
    QSet<QString> seen;
    QVariantList out;
    for (const Entry &e : entries) {
        if (e.person.isEmpty() || seen.contains(e.person))
            continue;
        seen.insert(e.person);
        QVariantMap pair;
        pair[QString::fromLatin1("id")] = e.person;
        pair[QString::fromLatin1("name")] = e.person;
        out.append(pair);
    }
    m_personModel = out;
    Q_EMIT personModelChanged();
}

void ActivityEngine::loadMore()
{
    if (m_limit >= MaxLimit)
        return;                 // 500 reached: nothing more to say
    setLimit(nextStep(m_limit));
    fetch();
}

void ActivityEngine::onTimeout()
{
    if (m_active && !m_inFlight)
        fetch();
}

QString ActivityEngine::personName(const QVariantMap &entry) const
{
    QString id = entry.value(QString::fromLatin1("actor_id")).toString();
    if (id.isEmpty())
        return tr("unknown");
    return id; // names from the registry when the registry is exposed to this slice
}

QString ActivityEngine::kindToWord(QStringView kind) const
{
    return Taos::ProjectsApp::Activity::kindToWord(kind);
}

QString ActivityEngine::plainIdFromPayload(const QVariantMap &payload) const
{
    if (payload.contains(QString::fromLatin1("task_id")))
        return payload.value(QString::fromLatin1("task_id")).toString();
    if (payload.contains(QString::fromLatin1("element_id")))
        return payload.value(QString::fromLatin1("element_id")).toString();
    if (payload.contains(QString::fromLatin1("member_id")))
        return payload.value(QString::fromLatin1("member_id")).toString();
    if (payload.contains(QString::fromLatin1("note_id")))
        return payload.value(QString::fromLatin1("note_id")).toString();
    if (payload.contains(QString::fromLatin1("item_id")))
        return payload.value(QString::fromLatin1("item_id")).toString();
    if (payload.contains(QString::fromLatin1("entry_id")))
        return payload.value(QString::fromLatin1("entry_id")).toString();
    return {};
}

void ActivityEngine::groupByDay(const QList<Entry> &entries)
{
    QList<Entry> filtered;
    for (const Entry &e : entries) {
        if (!m_filterPerson.isEmpty() && e.person != m_filterPerson)
            continue;
        if (!m_filterKind.isEmpty() && e.kindWord != m_filterKind)
            continue;
        filtered.append(e);
    }

    // Newest day first; within a day, keep fetch order (newest items first from the controller).
    std::sort(filtered.begin(), filtered.end(), [](const Entry &a, const Entry &b) {
        return a.day > b.day;
    });

    m_rows.clear();
    if (filtered.isEmpty()) {
        QVariantMap emptyRow;
        emptyRow[QString::fromLatin1("day")] = QString{};
        emptyRow[QString::fromLatin1("person")] = QString{};
        emptyRow[QString::fromLatin1("kindWord")] = tr("No activity yet");
        emptyRow[QString::fromLatin1("maybeId")] = QString{};
        emptyRow[QString::fromLatin1("cardId")] = QString{};
        m_rows.append(emptyRow);
        Q_EMIT rowsChanged();
        Q_EMIT emptyChanged();
        return;
    }

    QMap<QDateTime, QList<Entry>> byDay; // ascending; iterate reverse for newest first
    for (const Entry &e : filtered)
        byDay[e.day].append(e);

    auto it = byDay.constEnd();
    while (it != byDay.constBegin()) {
        --it;
        const QDateTime &day = it.key();
        const QList<Entry> &dayEntries = it.value();

        QVariantMap dayRow;
        dayRow[QString::fromLatin1("day")] = day.toString(QLatin1String("MMM d"));
        dayRow[QString::fromLatin1("person")] = QString{};
        dayRow[QString::fromLatin1("kindWord")] = QString{};
        dayRow[QString::fromLatin1("maybeId")] = QString{};
        dayRow[QString::fromLatin1("cardId")] = QString{};
        m_rows.append(dayRow);

        for (const Entry &e : dayEntries) {
            QVariantMap row;
            row[QString::fromLatin1("day")] = QString{};
            row[QString::fromLatin1("person")] = e.person;
            row[QString::fromLatin1("kindWord")] = e.kindWord;
            row[QString::fromLatin1("maybeId")] = e.maybeId.isEmpty() ? e.cardId : e.maybeId;
            row[QString::fromLatin1("cardId")] = e.cardId;
            m_rows.append(row);
        }
    }

    Q_EMIT rowsChanged();
    Q_EMIT emptyChanged();
}
