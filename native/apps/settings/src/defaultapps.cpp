// SPDX-License-Identifier: AGPL-3.0-or-later
#include "defaultapps.h"

#include <QJsonArray>
#include <QJsonObject>
#include <QProcess>

#include "appgroups.h"

using namespace Qt::StringLiterals;
using namespace TaosAppGroups;

namespace TaosSettings {

namespace {
DefaultsOptions person()
{
    DefaultsOptions o;
    o.trusted = true;   // this window is the person's own UI
    return o;
}
}

DefaultApps::DefaultApps(QObject *parent) : QObject(parent) {}

void DefaultApps::fail(const QString &why)
{
    m_error = why;
    emit changed();
}

void DefaultApps::refresh()
{
    Engine e;
    const Result r = e.defaultsList();
    if (!r.ok) {
        fail(r.error);
        return;
    }
    m_error.clear();
    m_kinds.clear();
    m_schemes.clear();
    m_groupBrowsers.clear();
    m_anyChosen = false;
    QJsonArray browserCands;
    QJsonObject groupsOf;
    for (const QJsonValue &v : r.data.value(u"kinds"_s).toArray()) {
        const QJsonObject k = v.toObject();
        m_kinds << k.toVariantMap();
        m_anyChosen = m_anyChosen || k.value(u"mode"_s).toString() != u"unset"_s;
        if (k.value(u"kind"_s).toString() == u"browser"_s) {
            browserCands = k.value(u"candidates"_s).toArray();
            groupsOf = k.value(u"groups"_s).toObject();
        }
    }
    for (const QJsonValue &v : r.data.value(u"schemes"_s).toArray()) {
        m_schemes << v.toObject().toVariantMap();
        m_anyChosen = m_anyChosen || v.toObject().value(u"mode"_s).toString() != u"unset"_s;
    }
    // every app group that holds an app gets a row of its own, so a work group can keep its own browser
    const Result apps = e.list(false);
    QMap<QString, QString> labels;
    for (const QJsonValue &v : apps.data.value(u"apps"_s).toArray()) {
        const QString g = v.toObject().value(u"group"_s).toString();
        labels[g] = g == QLatin1String(kDefaultGroup) ? QString::fromLatin1(kDefaultDisplayName) : g;
    }
    for (auto it = labels.begin(); it != labels.end(); ++it)
        m_groupBrowsers << QVariantMap{{u"group"_s, it.key()}, {u"label"_s, it.value()}, {u"current"_s, groupsOf.value(it.key()).toString()},
                                       {u"candidates"_s, browserCands.toVariantList()}};
    emit changed();
}

bool DefaultApps::set(const QString &kind, const QString &value, const QString &group)
{
    Engine e;
    const Result r = value.isEmpty() ? e.defaultReset(kind, group, person()) : e.defaultSet(kind, value, group, person());
    if (!r.ok) {
        fail(r.error);
        return false;
    }
    refresh();
    return true;
}

bool DefaultApps::setScheme(const QString &scheme, const QString &value)
{
    if (value.isEmpty())
        return resetScheme(scheme);
    Engine e;
    const Result r = e.schemeSet(scheme, value, person());
    if (!r.ok) {
        fail(r.error);
        return false;
    }
    refresh();
    return true;
}

bool DefaultApps::reset(const QString &kind, const QString &group) { return set(kind, QString(), group); }

bool DefaultApps::resetScheme(const QString &scheme)
{
    // a scheme with one app needs no stored choice: "automatic" is what a reset means
    Engine e;
    const Result r = e.schemeReset(scheme, person());
    if (!r.ok) {
        fail(r.error);
        return false;
    }
    refresh();
    return true;
}

bool DefaultApps::resetAll()
{
    Engine e;
    const Result r = e.defaultReset(QString(), QString(), person());
    if (!r.ok) {
        fail(r.error);
        return false;
    }
    refresh();
    return true;
}

bool DefaultApps::openStore() { return QProcess::startDetached(u"taos-store"_s, {u"--section"_s, u"apps"_s}); }

} // namespace TaosSettings
