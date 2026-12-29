// SPDX-License-Identifier: AGPL-3.0-or-later
// What the pages say: the list of pages, the overview, the agents, the service,
// the memory model and the settings form. A number the controller did not send is
// "Not reported" or "Not known", never 0.
#include <QDateTime>
#include <QHostAddress>
#include <QJsonArray>
#include <QTimeZone>
#include <QUrl>

#include "memoryengine.h"
#include "memorywords.h"

using namespace Qt::StringLiterals;

namespace Taos::Apps {

namespace {
const QStringList kLayers{u"archive"_s, u"catalog"_s, u"vector"_s, u"kg"_s, u"crystal"_s};

QVariantMap item(const QString &id, const QString &title, const QString &glyph, const QString &color,
                 const QString &line)
{
    return {{u"id"_s, id}, {u"title"_s, title}, {u"glyph"_s, glyph}, {u"color"_s, color}, {u"line"_s, line}};
}

QVariantMap problem(const QString &id, const QString &title, const QString &detail, const QString &page,
                    const QString &tone = u"warning"_s)
{
    return {{u"id"_s, id}, {u"title"_s, title}, {u"detail"_s, detail}, {u"page"_s, page}, {u"tone"_s, tone}};
}
} // namespace

QVariantList MemoryEngine::pages() const
{
    const QVariantMap o = overview();
    const QJsonValue sessions = m_catalog.object().value(u"total_sessions"_s);
    QVariantList out;
    out << item(u"overview"_s, tr("Overview"), u"sparkles"_s, u"blue"_s, o.value(u"headline"_s).toString());
    if (has(u"catalog"_s))
        out << item(u"sessions"_s, tr("Sessions"), u"calendar"_s, u"purple"_s,
                    sessions.isDouble() ? Words::plural(sessions.toInteger(), tr("session"), tr("sessions"))
                                        : tr("Search and read by day"));
    if (has(u"pipeline"_s))
        out << item(u"how"_s, tr("How it works"), u"repeat"_s, u"teal"_s,
                    m_sorting.isEmpty() ? tr("Sorting into sessions") : tr("Sorting now"));
    const QJsonArray agents = m_agentList.value.toArray();
    out << item(u"agents"_s, tr("Agents"), u"bot"_s, u"orange"_s,
                m_agentList.loaded ? Words::plural(agents.size(), tr("agent"), tr("agents"))
                                   : tr("What each one keeps"));
    out << item(u"settings"_s, tr("Settings"), u"sliders"_s, u"grey"_s,
                m_endpoint.loaded ? service().value(u"where"_s).toString() : tr("Model and service"));
    return out;
}

QVariantMap MemoryEngine::overview() const
{
    const bool isAdmin = admin();
    const QDate now = Words::today();
    const QJsonObject stats = m_stats.object(), catalog = m_catalog.object();
    const QJsonObject kg = stats.value(u"kg"_s).toObject(), archive = stats.value(u"archive"_s).toObject();
    const QString unknown = tr("Not known"), unreported = tr("Not reported");
    const QDate sorted = Words::date(catalog.value(u"last_split_date"_s).toString());

    auto figure = [](const QString &id, const QString &label, const QString &value, const QString &note,
                     const QString &glyph, const QString &color) {
        return QVariantMap{{u"id"_s, id},       {u"label"_s, label}, {u"value"_s, value},
                           {u"note"_s, note},   {u"glyph"_s, glyph}, {u"color"_s, color}};
    };
    auto number = [&](const QJsonValue &v) { return v.isDouble() ? Words::count(v.toInteger()) : unknown; };

    QVariantList figures;
    if (isAdmin) {
        const QJsonValue mb = archive.value(u"disk_usage_mb"_s);
        figures << figure(u"events"_s, tr("Events kept"), number(archive.value(u"total_events"_s)),
                          mb.isDouble() ? tr("%1 MB on disk").arg(mb.toDouble(), 0, 'f', 1) : tr("Everything said and done"),
                          u"inbox"_s, u"blue"_s);
    }
    const QJsonValue days = catalog.value(u"days_cataloged"_s);
    figures << figure(u"sessions"_s, tr("Sessions"), number(catalog.value(u"total_sessions"_s)),
                      days.isDouble() ? tr("from %1").arg(Words::plural(days.toInteger(), tr("day"), tr("days")))
                                      : tr("Sorted conversations"),
                      u"calendar"_s, u"purple"_s);
    figures << figure(u"sorted"_s, tr("Last sorted day"),
                      !m_catalog.loaded ? unknown : sorted.isValid() ? Words::day(sorted, now) : tr("Never"),
                      tr("Days are counted in UTC"), u"history"_s, u"teal"_s);
    if (isAdmin) {
        const QJsonValue things = kg.value(u"entities"_s);
        figures << figure(u"facts"_s, tr("Facts it knows"), number(kg.value(u"triples"_s)),
                          things.isDouble() ? tr("about %1").arg(Words::plural(things.toInteger(), tr("thing"), tr("things")))
                                            : tr("Connected facts"),
                          u"link"_s, u"orange"_s);
        // the controller gives the memory service no search index or summary store to count: {}
        figures << figure(u"index"_s, tr("Search index"),
                          !m_stats.loaded ? unknown : stats.value(u"vector"_s).isObject() ? tr("Present") : unreported,
                          tr("Finds by meaning"), u"search"_s, u"grey"_s);
        figures << figure(u"summaries"_s, tr("Session summaries"),
                          !m_stats.loaded ? unknown : stats.value(u"crystals"_s).isObject() ? tr("Present") : unreported,
                          tr("Short stories of sessions"), u"file"_s, u"grey"_s);
    }

    QVariantList attention;
    if (isAdmin) {
        if (m_endpoint.loaded && !m_endpoint.object().value(u"reachable"_s).toBool())
            attention << problem(u"service"_s, tr("The memory service is not answering"),
                                 tr("Nothing new can be remembered or searched until it does."), u"settings"_s,
                                 u"danger"_s);
        else if (!m_endpoint.error.isEmpty())
            attention << problem(u"service"_s, tr("Whether the memory service answers is not known"),
                                 m_endpoint.error, u"settings"_s);
        if (!m_stats.error.isEmpty())
            attention << problem(u"stats"_s, tr("The numbers could not be read"),
                                 m_stats.loaded ? tr("These are the last ones that could.") : m_stats.error,
                                 u"overview"_s);
    }
    if (!m_catalog.error.isEmpty())
        attention << problem(u"catalog"_s, tr("The sessions could not be counted"), m_catalog.error, u"sessions"_s);
    const double newest = archive.value(u"newest_event"_s).toDouble();
    const QDate newestDay = newest > 0 ? QDateTime::fromSecsSinceEpoch(qint64(newest), QTimeZone::UTC).date() : QDate();
    if (isAdmin && m_catalog.loaded && archive.value(u"total_events"_s).toInteger() > 0) {
        if (!sorted.isValid())
            attention << problem(u"unsorted"_s, tr("Nothing has been sorted into sessions yet"),
                                 tr("Events are kept. Sort them to search and read them by day."), u"how"_s);
        else if (sorted < now.addDays(-1) && newestDay > sorted)
            attention << problem(u"behind"_s, tr("Some days are waiting to be sorted"),
                                 tr("The last sorted day is %1.").arg(Words::day(sorted, now)), u"how"_s);
    }

    QString verdict, headline, line;
    const bool asked = m_catalog.loaded || !m_catalog.error.isEmpty();
    const bool adminAsked = (m_stats.loaded || !m_stats.error.isEmpty()) && (m_endpoint.loaded || !m_endpoint.error.isEmpty());
    if (!asked || (isAdmin && !adminAsked)) {
        verdict = u"loading"_s;
        headline = tr("Looking...");
    } else if (!isAdmin) {
        verdict = u"limited"_s;
        headline = tr("You can read the sessions");
        line = tr("Only an administrator sees how the memory service is doing.");
    } else if (!m_stats.loaded && !m_catalog.loaded) {
        verdict = u"unknown"_s;
        headline = tr("Memory could not be asked");
        line = tr("Nothing here says whether it works.");
    } else if (!attention.isEmpty()) {
        verdict = u"attention"_s;
        headline = tr("Needs attention");
        line = attention.size() == 1 ? tr("One thing to look at.") : tr("%1 things to look at.").arg(attention.size());
    } else {
        verdict = u"ok"_s;
        headline = tr("Memory is working");
        line = archive.value(u"total_events"_s).toInteger() > 0 || catalog.value(u"total_sessions"_s).toInteger() > 0
                   ? tr("The service answers and there is nothing to do.")
                   : tr("Nothing is kept yet. It fills as you and your agents talk and work.");
    }
    return {{u"verdict"_s, verdict},
            {u"headline"_s, headline},
            {u"line"_s, line},
            {u"attention"_s, attention},
            {u"figures"_s, figures},
            {u"agents"_s, agents().value(u"rows"_s)},
            {u"agentsError"_s, m_agentList.error}};
}

QJsonObject MemoryEngine::agentObject(const QString &name) const
{
    for (const QJsonValue &v : m_agentList.value.toArray())
        if (v.toObject().value(u"name"_s).toString() == name)
            return v.toObject();
    return {{u"name"_s, name}};
}

QVariantMap MemoryEngine::agentRow(const QJsonObject &a) const
{
    const QString name = a.value(u"name"_s).toString();
    QString title = a.value(u"display_name"_s).toString();
    if (title.isEmpty())
        title = name;
    const QString mode = a.value(u"memory_mode"_s).toString();
    QString line = mode.isEmpty() ? QString() : tr("%1 memory").arg(Words::title(mode));
    const auto config = m_configs.constFind(name);
    if (config != m_configs.cend() && config->loaded) {
        const QString strategy = config->object().value(u"strategy"_s).toString();
        if (!strategy.isEmpty())
            line = tr("%1 strategy").arg(Words::title(strategy));
    }
    return {{u"name"_s, name}, {u"title"_s, title}, {u"line"_s, line}, // the colour the person gave the agent
            {u"color"_s, a.value(u"color"_s).toString()}};
}

QVariantMap MemoryEngine::agents() const
{
    QVariantList rows;
    for (const QJsonValue &v : m_agentList.value.toArray())
        rows << agentRow(v.toObject());
    return {{u"loaded"_s, m_agentList.loaded},
            {u"loading"_s, m_agentList.loading},
            {u"error"_s, m_agentList.error},
            {u"rows"_s, rows}};
}

QVariantMap MemoryEngine::agent() const
{
    if (m_agentName.isEmpty())
        return {};
    const Read config = m_configs.value(m_agentName);
    const QJsonObject o = config.object();
    const QString strategy = o.value(u"strategy"_s).toString();
    QStringList set;
    for (const QJsonValue &v : o.value(u"layers"_s).toArray())
        set << v.toString();
    // the choices are the service's own; the stored one is kept on the list even if it is not among them
    QStringList ids;
    for (const QJsonValue &v : m_schema.object().value(u"properties"_s).toObject().value(u"default_strategy"_s)
                                   .toObject().value(u"enum"_s).toArray())
        ids << v.toString();
    if (!strategy.isEmpty() && !ids.contains(strategy))
        ids << strategy;
    QVariantList choices;
    for (const QString &id : ids)
        choices << QVariantMap{{u"id"_s, id}, {u"title"_s, Words::title(id)}};
    const QList<QPair<QString, QString>> words{{tr("Kept events"), tr("Everything said and done")},
                                               {tr("Sessions"), tr("Events sorted by day and subject")},
                                               {tr("Search index"), tr("Finding by meaning")},
                                               {tr("Facts"), tr("Who, what and how they connect")},
                                               {tr("Summaries"), tr("Short stories of sessions")}};
    QVariantList layers;
    for (int i = 0; i < kLayers.size(); ++i)
        layers << QVariantMap{{u"id"_s, kLayers[i]}, {u"title"_s, words[i].first}, {u"detail"_s, words[i].second},
                              {u"on"_s, set.contains(kLayers[i])}};
    QVariantMap out = agentRow(agentObject(m_agentName));
    const QString mode = agentObject(m_agentName).value(u"memory_mode"_s).toString();
    out.insert(u"loaded"_s, config.loaded);
    out.insert(u"loading"_s, config.loading);
    out.insert(u"error"_s, config.error);
    out.insert(u"strategy"_s, strategy);
    out.insert(u"choices"_s, choices);
    out.insert(u"layers"_s, layers);
    out.insert(u"layersSet"_s, !set.isEmpty());
    out.insert(u"memory"_s, mode.isEmpty() ? QString() : Words::title(mode));
    return out;
}

QVariantMap MemoryEngine::service() const
{
    const QJsonObject e = m_endpoint.object(), caps = m_caps.object();
    const bool local = e.value(u"is_local"_s).toBool();
    QString backend = caps.value(u"name"_s).toString();
    if (!backend.isEmpty())
        backend += u' ' + caps.value(u"version"_s).toString();
    // computers by their names, never an address: a host that is only an address stays unnamed
    const QString host = QUrl(e.value(u"url"_s).toString()).host();
    const bool named = !host.isEmpty() && QHostAddress(host).isNull();
    return {{u"known"_s, m_endpoint.loaded},
            {u"loading"_s, m_endpoint.loading},
            {u"error"_s, m_endpoint.error},
            {u"local"_s, local},
            {u"where"_s, !m_endpoint.loaded ? QString() : local ? tr("On this controller")
                                                                   : named ? tr("On %1").arg(host)
                                                                           : tr("On another computer")},
            {u"reachable"_s, e.value(u"reachable"_s).toBool()},
            {u"tier"_s, e.value(u"tier"_s).toString()},
            {u"backend"_s, backend}};
}

QVariantMap MemoryEngine::modelView() const
{
    const QJsonObject o = m_memoryModel.object();
    const QString model = o.value(u"model"_s).toString();
    QStringList choices;
    for (const QJsonValue &p : m_choices.value.toArray())
        for (const QJsonValue &m : p.toObject().value(u"models"_s).toArray()) {
            const QString id = m.toObject().value(u"id"_s).toString();
            if (!id.isEmpty() && !choices.contains(id))
                choices << id;
        }
    choices.sort(Qt::CaseInsensitive);
    return {{u"known"_s, m_memoryModel.loaded},
            {u"loading"_s, m_memoryModel.loading},
            {u"error"_s, m_memoryModel.error},
            {u"supported"_s, o.value(u"supported"_s).toBool()},
            {u"builtIn"_s, model.isEmpty()},
            {u"name"_s, model.isEmpty() ? tr("Built-in default") : model},
            {u"choices"_s, choices},
            {u"choicesLoading"_s, m_choices.loading},
            {u"choicesError"_s, m_choices.error}};
}

QString MemoryEngine::problemWith(const QString &key, const QVariant &value) const
{
    const QJsonObject p = m_schema.object().value(u"properties"_s).toObject().value(key).toObject();
    const QString type = p.value(u"type"_s).toString();
    if (type != u"number"_s && type != u"integer"_s)
        return {};
    bool ok = false;
    const double n = value.toString().trimmed().toDouble(&ok);
    if (!ok)
        return tr("Type a number.");
    if (type == u"integer"_s && n != double(qint64(n)))
        return tr("Type a whole number.");
    const QJsonValue lo = p.value(u"minimum"_s), hi = p.value(u"maximum"_s);
    const bool low = lo.isDouble() && n < lo.toDouble(), high = hi.isDouble() && n > hi.toDouble();
    if ((low || high) && lo.isDouble() && hi.isDouble())
        return tr("Between %1 and %2.").arg(lo.toDouble()).arg(hi.toDouble());
    if (low)
        return tr("At least %1.").arg(lo.toDouble());
    if (high)
        return tr("At most %1.").arg(hi.toDouble());
    return {};
}

QVariantList MemoryEngine::fields() const
{
    const QJsonObject props = m_schema.object().value(u"properties"_s).toObject();
    QStringList keys{u"default_strategy"_s, u"processing_schedule"_s, u"enricher_model"_s, u"crystallize_enabled"_s,
                     u"secret_filter_mode"_s, u"retention_hot_threshold"_s, u"retention_warm_threshold"_s,
                     u"retention_cold_threshold"_s, u"archive_compress_days"_s};
    keys.removeIf([&](const QString &k) { return !props.contains(k); });
    for (const QString &k : props.keys())
        if (!keys.contains(k))
            keys << k;
    QVariantList out;
    for (const QString &key : keys) {
        const QJsonObject p = props.value(key).toObject();
        const QString type = p.value(u"type"_s).toString();
        const bool secret = Words::secretKey(key);
        QJsonValue stored = m_settings.object().value(key);
        if (stored.isUndefined())
            stored = p.value(u"default"_s);
        QVariant value = m_edits.contains(key) ? m_edits.value(key) : secret ? QVariant(QString()) : stored.toVariant();
        const QString kind = type == u"boolean"_s ? u"bool"_s
                             : p.contains(u"enum"_s) ? u"choice"_s
                             : type == u"number"_s || type == u"integer"_s ? u"number"_s
                                                                            : u"text"_s;
        if (kind == u"number"_s || kind == u"text"_s)
            value = value.toString();
        out << QVariantMap{
            {u"key"_s, key},
            {u"title"_s, p.value(u"title"_s).toString(Words::title(key))},
            {u"help"_s, p.value(u"description"_s).toString()},
            {u"kind"_s, kind},
            {u"value"_s, value},
            {u"choices"_s, p.value(u"enum"_s).toArray().toVariantList()},
            {u"secret"_s, secret},
            {u"hint"_s, key == u"processing_schedule"_s ? Words::cron(value.toString()) : QString()},
            {u"problem"_s, m_edits.contains(key) ? problemWith(key, m_edits.value(key)) : QString()}};
    }
    return out;
}

QVariantMap MemoryEngine::form() const
{
    bool sound = true;
    for (auto it = m_edits.cbegin(); it != m_edits.cend(); ++it)
        sound &= problemWith(it.key(), it.value()).isEmpty();
    const bool loaded = m_settings.loaded && m_schema.loaded;
    return {{u"loaded"_s, loaded},
            {u"loading"_s, m_settings.loading || m_schema.loading},
            {u"error"_s, m_settings.error.isEmpty() ? m_schema.error : m_settings.error},
            {u"fields"_s, loaded ? fields() : QVariantList()},
            {u"dirty"_s, !m_edits.isEmpty()},
            {u"canSave"_s, loaded && !m_edits.isEmpty() && sound && m_busy.isEmpty() && admin()}};
}

} // namespace Taos::Apps
