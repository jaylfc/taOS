// SPDX-License-Identifier: AGPL-3.0-or-later
#include "navigator.h"

#include <QJsonDocument>
#include <QJsonObject>
#include <QString>

using namespace Qt::StringLiterals;

namespace TaosSettings {

Navigator::Navigator(const Catalog *catalog, QObject *parent) : QObject(parent), m_catalog(catalog)
{
    if (!m_catalog->sectionList().isEmpty())
        m_section = m_catalog->sectionList().first().id;
}

void Navigator::setQuery(const QString &q)
{
    if (q == m_query)
        return;
    m_query = q;
    emit queryChanged();
}

QJsonObject Navigator::taosAppState() const
{
    QJsonObject state;
    if (!m_section.isEmpty())
        state.insert(u"section"_s, m_section);
    if (!m_setting.isEmpty())
        state.insert(u"setting"_s, m_setting);
    return state;
}

bool Navigator::applyTaosAppState(const QJsonObject &state)
{
    const QString section = state.value(u"section"_s).toString();
    const QString setting = state.value(u"setting"_s).toString();
    if (section.isEmpty() && setting.isEmpty())
        return false;
    return navigate(section, setting);
}

bool Navigator::navigate(const QString &section, const QString &setting)
{
    QString sec = section;
    if (!setting.isEmpty()) {
        const QString owner = m_catalog->sectionOf(setting);
        if (owner.isEmpty())
            return false;
        if (sec.isEmpty())
            sec = owner;
        else if (sec != owner)
            return false;
    }
    if (!m_catalog->hasSection(sec))
        return false;
    m_section = sec;
    m_setting = setting;
    if (!m_query.isEmpty()) {
        m_query.clear();
        emit queryChanged();
    }
    emit changed();
    if (!setting.isEmpty())
        emit revealRequested(setting);
    return true;
}

void Navigator::clearSetting()
{
    if (m_setting.isEmpty())
        return;
    m_setting.clear();
    emit changed();
}

bool Navigator::applyArguments(const QStringList &args)
{
    QString section, setting, search, subject;
    for (int i = 0; i < args.size(); ++i) {
        const QString &a = args.at(i);
        const auto value = [&](const QString &name, QString *out) {
            if (a == name && i + 1 < args.size()) { *out = args.at(++i); return true; }
            if (a.startsWith(name + u'=')) { *out = a.mid(name.size() + 1); return true; }
            return false;
        };
        if (value(u"--section"_s, &section) || value(u"--setting"_s, &setting) || value(u"--search"_s, &search)
            || value(u"--subject"_s, &subject))
            continue;
    }
    bool moved = false;
    if (!subject.isEmpty() && section.isEmpty() && setting.isEmpty())
        section = u"gpu"_s;
    if (!section.isEmpty() || !setting.isEmpty())
        moved = navigate(section, setting);
    if (!subject.isEmpty() && m_section == u"gpu"_s) {
        emit subjectRequested(subject);
        moved = true;
    }
    if (!search.isEmpty()) {
        setQuery(search);
        moved = true;
    }
    return moved;
}

} // namespace TaosSettings
