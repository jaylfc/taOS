// SPDX-License-Identifier: AGPL-3.0-or-later
// What each row and page says. "Answering" is never said to mean that the key
// works: the controller's probe carries no key.
#include "providersengine.h"

#include <QDateTime>
#include <QLocale>

#include "providerkinds.h"

using namespace Qt::StringLiterals;

namespace Taos::Apps {

namespace {

QString text(const QJsonObject &o, QLatin1String key) { return o.value(key).toString(); }

bool fromWorker(const QJsonObject &p)
{
    return text(p, "source"_L1).startsWith(u"worker:"_s) || text(p, "category"_L1) == u"network"_s;
}

QStringList modelIds(const QJsonObject &p, bool names)
{
    QStringList out;
    for (const QJsonValue &v : p.value("models"_L1).toArray()) {
        const QJsonObject m = v.toObject();
        const QString id = text(m, "id"_L1), name = text(m, "name"_L1);
        if (names) {
            if (!name.isEmpty() || !id.isEmpty())
                out << (name.isEmpty() ? id : name);
        } else {
            out << id << name;
        }
    }
    return out;
}

} // namespace

QString ProvidersEngine::usedByWords(const QJsonObject &p, QStringList *names) const
{
    if (m_agentsFailed)
        return tr("Could not read the agents");
    if (!m_agentsKnown)
        return tr("Checking");
    QStringList ids = modelIds(p, false);
    ids << text(p, "model"_L1);
    ids.removeAll(QString());
    if (ids.isEmpty())
        return tr("Not known while it lists no models");
    const QSet<QString> mine(ids.cbegin(), ids.cend());
    for (const QJsonValue &v : m_agents) {
        const QJsonObject a = v.toObject();
        bool uses = mine.contains(text(a, "model"_L1));
        for (const QJsonValue &m : a.value("permitted_models"_L1).toArray())
            uses = uses || mine.contains(m.toString());
        if (uses) {
            const QString shown = text(a, "display_name"_L1);
            *names << (shown.isEmpty() ? text(a, "name"_L1) : shown);
        }
    }
    switch (names->size()) {
    case 0: return admin() ? tr("No agent") : tr("None of your agents");
    case 1: return names->first();
    case 2: return tr("%1 and %2").arg(names->at(0), names->at(1));
    default: return tr("%1, %2 and %3 more").arg(names->at(0), names->at(1)).arg(names->size() - 2);
    }
}

QVariantMap ProvidersEngine::row(const QString &name) const
{
    const QJsonObject p = provider(name);
    if (p.isEmpty())
        return {};
    const bool worker = fromWorker(p);
    const QString type = text(p, "type"_L1), status = text(p, "status"_L1);
    const bool enabled = p.value("enabled"_L1).toBool(true);
    const bool cloud = !worker && text(p, "category"_L1) == u"cloud"_s;
    const bool autoManage = p.value("auto_manage"_L1).toBool();
    const bool managed = !worker && !cloud && p.value("auto_manage"_L1).isBool();
    const QString lifecycle = text(p, "lifecycle_state"_L1);
    const QStringList models = modelIds(p, true);
    const QString modelWords = models.isEmpty() ? tr("No models listed")
        : models.size() == 1 ? tr("1 model") : tr("%1 models").arg(models.size());

    const QJsonObject checked = m_checked.value(name);
    const bool hasCheck = !checked.isEmpty();
    const bool answered = hasCheck ? checked.value("reachable"_L1).toBool()
                                   : status == u"ok"_s || status == u"online"_s || status == u"slow"_s;
    QString state = u"unknown"_s, words = tr("Not checked"), line = tr("Not checked yet");
    if (!enabled) {
        state = u"off"_s;
        words = line = tr("Switched off");
    } else if (!hasCheck && managed && autoManage && lifecycle == u"stopped"_s) {
        state = u"idle"_s;
        words = line = tr("Stopped, starts when needed");
    } else if (answered) {
        state = !hasCheck && status == u"slow"_s ? u"slow"_s : u"ok"_s;
        words = state == u"slow"_s ? tr("Slow to answer") : modelWords;
        const double ms = hasCheck ? checked.value("response_ms"_L1).toDouble()
                                   : p.value("response_ms"_L1).toDouble();
        line = ms >= 100 ? tr("Answered in %1 s").arg(QLocale().toString(ms / 1000.0, 'f', 1)) : tr("Answered");
    } else if (hasCheck || status == u"error"_s || status == u"offline"_s) {
        state = u"bad"_s;
        words = line = tr("Not answering");
        if (hasCheck && managed) {
            if (lifecycle == u"stopping"_s || lifecycle == u"draining"_s)
                line = tr("Provider is shutting down. Wait for it to stop before testing.");
            else if (lifecycle == u"starting"_s || (lifecycle == u"stopped"_s && autoManage))
                line = tr("Starting service...");
            else if (lifecycle == u"stopped"_s)
                line = tr("Service is stopped. Start it manually or enable Auto manage.");
        }
    }
    if (state == u"ok"_s || state == u"slow"_s || state == u"bad"_s) {
        const qint64 at = hasCheck ? qint64(checked.value("at"_L1).toDouble()) : m_listedAt;
        const qint64 minutes = (QDateTime::currentMSecsSinceEpoch() - at) / 60000;
        const QString ago = minutes < 1 ? tr("just now")
            : minutes == 1 ? tr("1 minute ago") : tr("%1 minutes ago").arg(minutes);
        line = state == u"bad"_s ? tr("%1, checked %2").arg(line, ago) : tr("%1, %2").arg(line, ago);
    }

    const QString secret = text(p, "api_key_secret"_L1);
    QString keyState = u"none"_s;
    QString keyWords = (!cloud && !worker) ? tr("Not required") : tr("No key");
    if (!secret.isEmpty()) {
        keyState = u"stored"_s;
        keyWords = tr("Saved on the controller, never shown");
    } else if (p.value("has_inline_key"_L1).toBool()) {
        keyState = u"inline"_s;
        keyWords = tr("Key saved in the settings file");
    } else if (!admin()) {
        keyState = u"unknown"_s; // a member is not sent an inline key at all
        keyWords = tr("Only an administrator can see this");
    }

    const QString machine = worker ? (text(p, "worker_name"_L1).isEmpty()
                                          ? text(p, "source"_L1).mid(7) : text(p, "worker_name"_L1))
                                   : QString();
    QVariantMap mark = kinds::mark(type);
    if (worker)
        mark = {{u"logo"_s, QString()}, {u"letter"_s, QString()}, {u"hue"_s, u"grey"_s}};
    mark.insert(u"glyph"_s, worker || !cloud ? u"cpu"_s : u"plug"_s);

    QStringList users;
    const QString usedBy = usedByWords(p, &users);
    const bool usedByKnown = m_agentsKnown && !modelIds(p, false).join(QString()).isEmpty();
    QString uses;
    if (!usedByKnown)
        uses = tr("Which agents use it is not known.");
    else if (users.isEmpty())
        uses = admin() ? tr("No agent uses it.") : tr("None of your agents uses it.");
    else
        uses = users.size() == 1 ? tr("%1 uses it.").arg(usedBy) : tr("%1 use it.").arg(usedBy);
    return {
        {u"removeWords"_s, tr("%1 Its models leave the list you choose from.").arg(uses)},
        {u"name"_s, name},
        {u"title"_s, worker ? machine : name},
        {u"type"_s, type},
        {u"kindLabel"_s, kinds::label(type)},
        {u"group"_s, worker ? 2 : cloud ? 0 : 1},
        {u"state"_s, state},
        {u"words"_s, worker && state == u"ok"_s ? tr("%1, %2").arg(kinds::label(type), modelWords) : words},
        {u"statusLine"_s, line},
        {u"enabled"_s, enabled},
        {u"keyState"_s, keyState},
        {u"keyWords"_s, keyWords},
        {u"keyShared"_s, othersWithSecret(secret, name).join(u", "_s)},
        {u"url"_s, text(p, "url"_L1)},
        {u"address"_s, kinds::shortUrl(text(p, "url"_L1))},
        {u"priority"_s, p.value("priority"_L1).toInt(99)},
        {u"models"_s, models},
        {u"mark"_s, mark},
        {u"machine"_s, machine},
        {u"editable"_s, admin() && !worker},
        {u"managed"_s, managed},
        {u"autoManage"_s, autoManage},
        {u"keepAlive"_s, p.value("keep_alive_minutes"_L1).toInt(10)},
        {u"lifecycle"_s, lifecycle},
        {u"usedBy"_s, usedBy},
        {u"usedByNames"_s, users},
        {u"usedByKnown"_s, usedByKnown},
        {u"unused"_s, usedByKnown && users.isEmpty() && state == u"bad"_s && admin() && !worker},
    };
}

QVariantList ProvidersEngine::groups() const
{
    const QStringList titles{tr("Online services"), tr("On the controller"), tr("On other machines")};
    QList<QVariantList> rows{{}, {}, {}};
    const QString q = m_query.trimmed();
    for (const QJsonValue &v : m_providers) {
        const QVariantMap r = row(v.toObject().value("name"_L1).toString());
        if (r.isEmpty())
            continue;
        if (!q.isEmpty() && !r.value(u"title"_s).toString().contains(q, Qt::CaseInsensitive)
            && !r.value(u"kindLabel"_s).toString().contains(q, Qt::CaseInsensitive))
            continue;
        rows[r.value(u"group"_s).toInt()] << r;
    }
    QVariantList out;
    for (int i = 0; i < 3; ++i)
        if (!rows[i].isEmpty())
            out << QVariantMap{{u"title"_s, titles.at(i)}, {u"rows"_s, rows[i]}};
    return out;
}

QVariantList ProvidersEngine::cloudGroups() const
{
    QVariantList rows;
    const QString q = m_query.trimmed();
    for (const QJsonValue &v : m_providers) {
        const QVariantMap r = row(v.toObject().value("name"_L1).toString());
        if (r.isEmpty() || r.value(u"group"_s).toInt() != 0)
            continue;
        if (!q.isEmpty() && !r.value(u"title"_s).toString().contains(q, Qt::CaseInsensitive)
            && !r.value(u"kindLabel"_s).toString().contains(q, Qt::CaseInsensitive))
            continue;
        rows << r;
    }
    if (rows.isEmpty())
        return {};
    return {QVariantMap{{u"title"_s, tr("Cloud services")}, {u"rows"_s, rows}}};
}

QVariantList ProvidersEngine::computerGroups() const
{
    const QString ctrlTitle = m_machines
        ? tr("On %1").arg(m_machines->label(m_machines->controller()))
        : tr("On the controller");
    const QStringList titles{ctrlTitle, tr("On other computers")};
    QList<QVariantList> rows{{}, {}};
    const QString q = m_query.trimmed();
    for (const QJsonValue &v : m_providers) {
        const QVariantMap r = row(v.toObject().value("name"_L1).toString());
        const int g = r.value(u"group"_s).toInt();
        if (r.isEmpty() || g == 0)
            continue;
        if (!q.isEmpty() && !r.value(u"title"_s).toString().contains(q, Qt::CaseInsensitive)
            && !r.value(u"kindLabel"_s).toString().contains(q, Qt::CaseInsensitive))
            continue;
        rows[g - 1] << r;
    }
    QVariantList out;
    for (int i = 0; i < 2; ++i)
        if (!rows[i].isEmpty())
            out << QVariantMap{{u"title"_s, titles.at(i)}, {u"rows"_s, rows[i]}};
    return out;
}

QStringList ProvidersEngine::othersWithSecret(const QString &secret, const QString &name) const
{
    QStringList out;
    if (secret.isEmpty())
        return out;
    for (const QJsonValue &v : m_providers) {
        const QJsonObject p = v.toObject();
        if (text(p, "name"_L1) != name && text(p, "api_key_secret"_L1) == secret)
            out << text(p, "name"_L1);
    }
    return out;
}

QVariantMap ProvidersEngine::choices() const
{
    auto list = [this](QLatin1String key, const QStringList &fallback) {
        QStringList out;
        for (const QJsonValue &v : m_types.value(key).toArray())
            out << v.toString();
        return out.isEmpty() ? fallback : out;
    };
    auto choice = [this](const QString &type, const QString &title) {
        QString name = title;
        for (int i = 2; !provider(name).isEmpty(); ++i)
            name = u"%1 %2"_s.arg(title).arg(i);
        QVariantMap mark = kinds::mark(type);
        mark.insert(u"glyph"_s, u"plug"_s);
        return QVariantMap{{u"type"_s, type},        {u"title"_s, title}, {u"detail"_s, kinds::blurb(type)},
                           {u"name"_s, name},        {u"url"_s, kinds::defaultUrl(type)}, {u"mark"_s, mark}};
    };
    const QStringList known{u"openrouter"_s, u"openai"_s, u"anthropic"_s, u"deepseek"_s, u"kilocode"_s, u"nous"_s};
    const QStringList cloud = list("cloud"_L1, known);
    QVariantList services, programs;
    for (const QString &t : known)
        if (cloud.contains(t))
            services << choice(t, kinds::label(t));
    for (const QString &t : cloud)
        if (!known.contains(t) && t != u"openai-compatible"_s)
            services << choice(t, kinds::label(t));
    for (const QString &t : list("local"_L1, {u"ollama"_s, u"llama-cpp"_s, u"vllm"_s, u"rkllama"_s}))
        programs << choice(t, kinds::label(t));
    return {{u"services"_s, services},
            {u"other"_s, choice(u"openai-compatible"_s, tr("Online service"))},
            {u"programs"_s, programs}};
}

} // namespace Taos::Apps
