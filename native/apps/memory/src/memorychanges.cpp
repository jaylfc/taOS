// SPDX-License-Identifier: AGPL-3.0-or-later
// Every change. Rules that hold throughout:
//  - nothing here deletes a kept record;
//  - agent settings are saved only over settings that were read, merged into them;
//  - only the settings that were changed are sent;
//  - the server's error text is never shown.
#include <QDateTime>
#include <QJsonArray>
#include <QUrl>

#include "memoryengine.h"
#include "memorywords.h"
#include "taosqt/api.h"
#include "taosqt/error.h"

using namespace Qt::StringLiterals;

namespace Taos::Apps {

namespace {
/// The controller may or may not have done it.
bool unsure(const Taos::Error &e)
{
    return e.kind() == Taos::Error::Network || e.kind() == Taos::Error::Server || e.kind() == Taos::Error::Decode;
}

constexpr int kRunsKept = 20;
} // namespace

bool MemoryEngine::begin(const QString &op)
{
    if (!client() || !admin() || !m_busy.isEmpty())
        return false;
    m_busy = op;
    m_actionError.clear();
    m_notice.clear();
    Q_EMIT changed();
    return true;
}

void MemoryEngine::succeed(const QString &notice)
{
    const QString op = std::exchange(m_busy, {});
    m_notice = notice;
    Q_EMIT changed();
    Q_EMIT done(op, true);
}

void MemoryEngine::fail(const QString &why)
{
    const QString op = std::exchange(m_busy, {});
    m_actionError = why;
    Q_EMIT changed();
    refresh(); // something may have changed on the way
    Q_EMIT done(op, false);
}

bool MemoryEngine::refused(const Taos::Error &e)
{
    if (e.kind() != Taos::Error::Forbidden)
        return false;
    m_forbidden = true; // read only from here on
    m_edits.clear();
    return true;
}

void MemoryEngine::change(const QString &op, Taos::Reply *reply, const After &after)
{
    Q_UNUSED(op)
    on(reply, [this, after](const Taos::Result &r) {
        if (r.ok())
            return succeed(after(r.value));
        if (refused(r.error))
            return fail(tr("Only an administrator can change this."));
        fail(unsure(r.error) ? tr("The controller did not answer. Look again before trying once more.")
                             : tr("The controller did not accept this change."));
    });
}

// ---- sorting --------------------------------------------------------------

void MemoryEngine::sortYesterday() { sortDay(Words::today().addDays(-1).toString(Qt::ISODate)); }

void MemoryEngine::sortDay(const QString &date)
{
    const QDate d = Words::date(date);
    if (!d.isValid() || d > Words::today()) {
        m_actionError = tr("Type a day as year-month-day, not later than today.");
        Q_EMIT changed();
        return;
    }
    sort(u"sort"_s, tr("Sort %1").arg(date), {{u"date"_s, date}});
}

void MemoryEngine::sortRange(const QString &from, const QString &to)
{
    const QDate a = Words::date(from), b = to.isEmpty() ? Words::today() : Words::date(to);
    if (!a.isValid() || !b.isValid() || a > b || b > Words::today()) {
        m_actionError = tr("Type both days as year-month-day, the first before the last and not later than today.");
        Q_EMIT changed();
        return;
    }
    const QString end = b.toString(Qt::ISODate);
    sort(u"sort"_s, tr("Sort %1 to %2").arg(from, end), {{u"start_date"_s, from}, {u"end_date"_s, end}});
}

void MemoryEngine::rebuild() { sort(u"rebuild"_s, tr("Rebuild every day"), {}); }

void MemoryEngine::sort(const QString &op, const QString &title, const QJsonObject &args)
{
    if (!client() || !admin() || !m_sorting.isEmpty())
        return;
    m_sorting = title;
    m_actionError.clear();
    m_notice.clear();
    m_runs.prepend(QVariantMap{{u"title"_s, title}, {u"state"_s, u"running"_s},
                               {u"detail"_s, tr("This can take some minutes.")},
                               {u"at"_s, QDateTime::currentDateTime().toString(u"HH:mm"_s)}});
    if (m_runs.size() > kRunsKept)
        m_runs.removeLast();
    Q_EMIT changed();
    const Taos::Memory memory(client());
    on(op == u"rebuild"_s ? memory.rebuild() : memory.index(args), [this, op](const Taos::Result &r) {
        m_sorting.clear();
        QVariantMap run = m_runs.value(0).toMap();
        QString state = u"done"_s, detail;
        if (!r.ok()) {
            if (refused(r.error)) {
                state = u"failed"_s;
                detail = tr("Only an administrator can sort.");
                m_actionError = detail;
            } else if (unsure(r.error)) {
                state = u"unsure"_s;
                detail = tr("No answer yet. The controller may still be sorting; look at the sessions later.");
            } else {
                state = u"failed"_s;
                detail = tr("The controller did not accept this.");
            }
        } else {
            qint64 days = 0, sessions = 0, empty = 0, kept = 0, failed = 0;
            QString model, skipped;
            for (const QJsonValue &v : r.value.toArray()) {
                const QJsonObject d = v.toObject();
                const QJsonObject split = d.value(u"split"_s).toObject(), enrich = d.value(u"enrich"_s).toObject();
                const QJsonObject crystal = d.value(u"crystallize"_s).toObject();
                const QString error = split.value(u"error"_s).toString();
                ++days;
                sessions += split.value(u"sessions_created"_s).toInteger();
                kept += split.value(u"skipped"_s).toBool();
                if (error == u"no archive file"_s || error == u"empty archive"_s)
                    ++empty;
                else if (!error.isEmpty() || !enrich.value(u"errors"_s).toArray().isEmpty()
                         || !crystal.value(u"errors"_s).toArray().isEmpty())
                    ++failed;
                if (model.isEmpty())
                    model = enrich.value(u"model"_s).toString();
                if (skipped.isEmpty() && crystal.value(u"skipped"_s).toBool())
                    skipped = crystal.value(u"reason"_s).toString();
            }
            QStringList words{Words::plural(days, tr("day"), tr("days")),
                              Words::plural(sessions, tr("session"), tr("sessions"))};
            if (days == 0) { // an answer that names no day is not a day sorted
                state = u"failed"_s;
                words = {tr("The controller reported no day")};
            }
            if (kept > 0)
                words << tr("%1 already sorted and left alone").arg(kept);
            if (empty > 0)
                words << tr("%1 with nothing kept").arg(empty);
            if (failed > 0) {
                state = u"failed"_s;
                words << tr("%1 with a failed step").arg(failed);
            }
            detail = words.join(u", "_s) + u'.';
            if (!model.isEmpty())
                detail += u' ' + tr("Titles by %1.").arg(model);
            if (!skipped.isEmpty())
                detail += u' ' + (skipped == u"tier < 2"_s ? tr("No summaries: this controller is too small for them.")
                                                         : tr("Summaries were skipped."));
        }
        run.insert(u"state"_s, state);
        run.insert(u"detail"_s, detail);
        if (!m_runs.isEmpty())
            m_runs.replace(0, run);
        Q_EMIT changed();
        refresh();
        Q_EMIT done(op, state == u"done"_s);
    });
}

QVariantMap MemoryEngine::sorting() const
{
    return {{u"busy"_s, !m_sorting.isEmpty()},
            {u"label"_s, m_sorting},
            {u"yesterday"_s, Words::today().addDays(-1).toString(Qt::ISODate)},
            {u"today"_s, Words::today().toString(Qt::ISODate)},
            {u"runs"_s, m_runs}};
}

// ---- agents ---------------------------------------------------------------

void MemoryEngine::readConfig(const QString &name)
{
    Read &read = m_configs[name];
    const int seq = ++read.seq;
    read.loading = true;
    on(Taos::Memory(client()).agentConfig(name), [this, name, seq](const Taos::Result &r) {
        Read &into = m_configs[name];
        if (seq != into.seq)
            return;
        into.loading = false;
        if (r.ok()) {
            into.value = r.value;
            into.loaded = true;
            into.error.clear();
        } else {
            into.error = Words::why(r.error);
        }
        Q_EMIT changed();
    });
}

void MemoryEngine::chooseAgent(const QString &name)
{
    if (m_agentName == name)
        return;
    m_agentName = name;
    m_actionError.clear();
    m_notice.clear();
    if (client() && admin() && !name.isEmpty())
        readConfig(name);
    Q_EMIT changed();
}

void MemoryEngine::saveAgent(const QString &name, const QString &key, const QJsonValue &value)
{
    const Read read = m_configs.value(name);
    if (!read.loaded || !read.error.isEmpty() || !begin(u"agent"_s))
        return; // never write over settings that were not read
    QJsonObject config = read.object();
    config.insert(key, value);
    change(u"agent"_s, Taos::Memory(client()).setAgentConfig(name, config), [this, name](const QJsonValue &v) {
        m_configs[name].value = v;
        return tr("Saved.");
    });
}

void MemoryEngine::setStrategy(const QString &name, const QString &strategy)
{
    if (strategy.isEmpty() || m_configs.value(name).object().value(u"strategy"_s).toString() == strategy)
        return;
    saveAgent(name, u"strategy"_s, strategy);
}

void MemoryEngine::setLayer(const QString &name, const QString &layer, bool on)
{
    const QStringList order{u"archive"_s, u"catalog"_s, u"vector"_s, u"kg"_s, u"crystal"_s};
    QStringList set;
    for (const QJsonValue &v : m_configs.value(name).object().value(u"layers"_s).toArray())
        set << v.toString();
    if (set.contains(layer) == on || !order.contains(layer))
        return;
    if (on)
        set << layer;
    else
        set.removeAll(layer);
    std::stable_sort(set.begin(), set.end(), [&](const QString &a, const QString &b) {
        const auto at = [&](const QString &x) { return order.contains(x) ? order.indexOf(x) : order.size(); };
        return at(a) < at(b);
    });
    saveAgent(name, u"layers"_s, QJsonArray::fromStringList(set));
}

// ---- model and service ----------------------------------------------------

void MemoryEngine::loadModelChoices()
{
    if (!client())
        return;
    load(m_choices, u"providers.list"_s);
    Q_EMIT changed();
}

void MemoryEngine::setModel(const QString &model)
{
    if (!begin(u"model"_s))
        return;
    change(u"model"_s, Taos::Memory(client()).setModel(model), [this, model](const QJsonValue &) {
        QJsonObject o = m_memoryModel.object();
        o.insert(u"model"_s, model.isEmpty() ? QJsonValue(QJsonValue::Null) : QJsonValue(model));
        m_memoryModel.value = o;
        return model.isEmpty() ? tr("Using the built-in default.") : tr("Memory now uses %1.").arg(model);
    });
}

void MemoryEngine::useBuiltInModel() { setModel(QString()); }

void MemoryEngine::connectService(const QString &url)
{
    const QUrl u(url.trimmed(), QUrl::StrictMode);
    if ((u.scheme() != u"http"_s && u.scheme() != u"https"_s) || u.host().isEmpty()) {
        m_actionError = tr("Type a whole address, beginning with http:// or https://.");
        Q_EMIT changed();
        return;
    }
    if (!begin(u"service"_s))
        return;
    change(u"service"_s, Taos::Memory(client()).setEndpoint(url.trimmed()), [this](const QJsonValue &v) {
        m_endpoint.value = v;
        m_endpoint.loaded = true;
        m_endpoint.error.clear();
        load(m_stats, u"memory.stats"_s);
        return v.toObject().value(u"reachable"_s).toBool()
                   ? tr("Connected.")
                   : tr("Saved, but nothing answers there. Use the controller's own service to go back.");
    });
}

void MemoryEngine::useLocalService() { connectService(u"http://localhost:7900"_s); }

// ---- settings -------------------------------------------------------------

void MemoryEngine::edit(const QString &key, const QVariant &value)
{
    if (!admin() || !m_settings.loaded)
        return;
    const QJsonValue stored = m_settings.object().value(key);
    const bool secret = Words::secretKey(key);
    const bool same = secret ? value.toString().isEmpty()
                      : value.typeId() == QMetaType::Bool ? stored.isBool() && stored.toBool() == value.toBool()
                                                          : stored.toVariant().toString() == value.toString();
    if (same)
        m_edits.remove(key);
    else
        m_edits.insert(key, value);
    m_notice.clear();
    m_actionError.clear();
    Q_EMIT changed();
}

void MemoryEngine::discardEdits()
{
    m_edits.clear();
    m_actionError.clear();
    Q_EMIT changed();
}

void MemoryEngine::saveSettings()
{
    if (!form().value(u"canSave"_s).toBool() || !begin(u"settings"_s))
        return;
    const QJsonObject props = m_schema.object().value(u"properties"_s).toObject();
    QJsonObject changes;
    for (auto it = m_edits.cbegin(); it != m_edits.cend(); ++it) {
        const QString type = props.value(it.key()).toObject().value(u"type"_s).toString();
        if (type == u"integer"_s)
            changes.insert(it.key(), it.value().toString().trimmed().toLongLong());
        else if (type == u"number"_s)
            changes.insert(it.key(), it.value().toString().trimmed().toDouble());
        else
            changes.insert(it.key(), QJsonValue::fromVariant(it.value()));
    }
    change(u"settings"_s, Taos::Memory(client()).setSettings(changes), [this](const QJsonValue &v) {
        m_settings.value = v;
        m_edits.clear();
        return tr("Settings saved.");
    });
}

} // namespace Taos::Apps
