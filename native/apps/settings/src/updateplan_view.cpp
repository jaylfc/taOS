// SPDX-License-Identifier: AGPL-3.0-or-later
// The words of the card "Update for all machines".
#include "updateplan.h"

#include <QDateTime>
#include <QLocale>

#include <algorithm>

using namespace Qt::StringLiterals;

namespace TaosSettings {

namespace {

QString text(const QJsonObject &o, QLatin1StringView key) { return o.value(key).toString(); }

QString day(const QString &iso)
{
    const QDateTime t = QDateTime::fromString(iso, Qt::ISODate);
    return t.isValid() ? QLocale().toString(t.toLocalTime().date(), u"d MMMM") : QString();
}

QString version(const QJsonObject &device)
{
    const QString running = text(device, "running"_L1);
    if (running.isEmpty())
        return UpdatePlan::tr("Version not known");
    const QString date = day(text(device, "running_date"_L1));
    return date.isEmpty() ? UpdatePlan::tr("Version %1").arg(running.left(7)) : UpdatePlan::tr("Version of %1").arg(date);
}

// null: the controller cannot tell, so the machine is updated to be sure
bool needed(const QJsonObject &device) { return device.value("needed"_L1).toBool(true); }
bool settled(const QString &state) { return state == "done"_L1 || state == "left out"_L1; }
bool inHand(const QString &state) { return state == "updating"_L1 || state == "checking"_L1 || state == "finishing its work"_L1; }
bool needsPerson(const QString &state) { return state == "failed"_L1 || state == "waits for a person"_L1; }

struct Shown { QString word, glyph, tone, note; };

Shown shown(const QJsonObject &d)
{
    const QString state = text(d, "state"_L1), reason = text(d, "reason"_L1);
    const bool wentBack = d.value("went_back"_L1).toBool();
    if (state == "waiting"_L1)
        return {UpdatePlan::tr("Waiting"), u"clock"_s, {}, version(d)};
    if (state == "finishing its work"_L1)
        return {UpdatePlan::tr("Working"), u"refresh"_s, u"accent"_s, reason.isEmpty() ? UpdatePlan::tr("Finishing its work first") : reason};
    if (state == "updating"_L1)
        return {UpdatePlan::tr("Updating"), u"refresh"_s, u"accent"_s, version(d)};
    if (state == "checking"_L1)
        return {UpdatePlan::tr("Checking"), u"refresh"_s, u"accent"_s, version(d)};
    if (state == "done"_L1)
        return {UpdatePlan::tr("Done"), u"check"_s, u"success"_s, version(d)};
    if (state == "waits until it is on"_L1)
        return {UpdatePlan::tr("Off"), u"clock"_s, {}, UpdatePlan::tr("Follows when it is back on")};
    if (state == "left out"_L1)
        return {UpdatePlan::tr("Left out"), u"minus"_s, {}, version(d)};
    if (!needsPerson(state))
        return {state, u"clock"_s, {}, reason};
    QStringList note;
    if (wentBack)
        note << UpdatePlan::tr("It did not come back healthy, so it runs its earlier version again.");
    else if (state == "failed"_L1 && d.value("went_back"_L1).isNull())
        note << UpdatePlan::tr("It is not known which version it runs.");
    if (!reason.isEmpty())
        note << reason;
    return {state != "failed"_L1 ? UpdatePlan::tr("Needs you") : wentBack ? UpdatePlan::tr("Went back") : UpdatePlan::tr("Failed"),
            u"alert"_s, u"warning"_s, note.join(u'\n')};
}

QVariantMap row(const QString &name, const QString &note, const QString &glyph)
{
    return {{u"name"_s, name}, {u"note"_s, note}, {u"glyph"_s, glyph}, {u"word"_s, QString()}, {u"wordGlyph"_s, QString()},
            {u"tone"_s, QString()}, {u"device"_s, QString()}, {u"canRetry"_s, false}, {u"canLeaveOut"_s, false}};
}

} // namespace

QJsonArray UpdatePlan::devices() const { return (going() ? m_plan : m_preview).value("devices"_L1).toArray(); }

QJsonObject UpdatePlan::troubled() const
{
    if (going())
        for (const QJsonValue &v : devices())
            if (needsPerson(text(v.toObject(), "state"_L1)))
                return v.toObject();
    return {};
}

bool UpdatePlan::paused() const { return text(m_plan, "status"_L1) == "paused"_L1 && !troubled().isEmpty(); }

bool UpdatePlan::anyNeeded() const
{
    const QJsonArray all = devices();
    return !going() && std::any_of(all.begin(), all.end(), [](const QJsonValue &v) { return needed(v.toObject()); });
}

double UpdatePlan::progress() const
{
    const QJsonArray all = devices();
    if (!going() || all.isEmpty())
        return 0;
    double done = 0;
    for (const QJsonValue &v : all) {
        const QString state = text(v.toObject(), "state"_L1);
        done += settled(state) ? 1 : inHand(state) ? 0.5 : 0;
    }
    return done / double(all.size());
}

QString UpdatePlan::title() const
{
    const QJsonArray all = devices();
    if (going()) {
        if (paused())
            return tr("Paused at %1").arg(text(troubled(), "name"_L1));
        if (text(m_plan, "status"_L1) == "waiting"_L1)
            return tr("Waiting for devices");
        const auto done = std::count_if(all.begin(), all.end(), [](const QJsonValue &v) { return settled(text(v.toObject(), "state"_L1)); });
        return tr("Updating, %1 of %2 done").arg(done).arg(all.size());
    }
    if (all.isEmpty())
        return tr("Could not check for updates");
    if (!anyNeeded())
        return tr("Everything is up to date");
    return all.size() == 1 ? tr("Update for this computer") : tr("Update for %1 machines").arg(all.size());
}

QString UpdatePlan::hint() const
{
    if (paused())
        return tr("Nothing else is touched until you choose.");
    if (going())
        return tr("You can close this page. It goes on by itself.");
    if (!anyNeeded())
        return {};
    QStringList running;
    for (const QJsonValue &v : devices())
        if (const QString d = text(v.toObject(), "running_date"_L1); !d.isEmpty())
            running << d;
    const QString from = running.isEmpty() ? QString() : day(*std::min_element(running.cbegin(), running.cend()));
    const QString to = day(text(m_preview.value("target"_L1).toObject(), "date"_L1));
    const QString about = tr("One after the other, the controller first; it is away for about a minute.");
    if (to.isEmpty())
        return about;
    return (from.isEmpty() || from == to ? tr("To version of %1.").arg(to) : tr("From %1 to %2.").arg(from, to)) + u' ' + about;
}

QVariantList UpdatePlan::rows() const
{
    QVariantList out;
    const QJsonArray all = devices();
    for (qsizetype i = 0; i < all.size(); ++i) {
        const QJsonObject d = all.at(i).toObject();
        const bool controller = text(d, "kind"_L1) == "controller"_L1;
        QVariantMap r = row(text(d, "name"_L1), needed(d) ? version(d) : tr("Up to date"), controller ? u"server"_s : u"monitor"_s);
        r[u"device"_s] = text(d, "device"_L1);
        if (going()) {
            const Shown s = shown(d);
            r[u"note"_s] = s.note;
            r[u"word"_s] = s.word;
            r[u"wordGlyph"_s] = s.glyph;
            r[u"tone"_s] = s.tone;
            r[u"canRetry"_s] = needsPerson(text(d, "state"_L1));
            r[u"canLeaveOut"_s] = r.value(u"canRetry"_s).toBool() && !controller;
        } else if (all.size() > 1) {
            r[u"word"_s] = i == 0 ? tr("First") : i == all.size() - 1 ? tr("Last") : tr("Then");
        }
        out << r;
    }
    QStringList strangers;
    if (!going())
        for (const QJsonValue &v : m_preview.value("not_paired"_L1).toArray())
            strangers << v.toString();
    if (!strangers.isEmpty())
        out << row(tr("Other workers"), tr("Not paired yet: %1").arg(strangers.join(u", "_s)), u"plug"_s);
    if (!all.isEmpty())
        out << row(tr("Your phone"), tr("Updates through its own updater, not from here."), u"smartphone"_s);
    return out;
}

} // namespace TaosSettings
