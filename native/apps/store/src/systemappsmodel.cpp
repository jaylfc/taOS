// SPDX-License-Identifier: AGPL-3.0-or-later
#include "systemappsmodel.h"

#include <QDir>
#include <QStandardPaths>
#include <QUrl>

using namespace Qt::StringLiterals;

namespace Taos::Store {

namespace {
constexpr int kPage = 60;   // full rows in one, two, three and four columns

const AppVersion &first(const SysApp &a)
{
    static const AppVersion none;
    return a.versions.isEmpty() ? none : a.versions.constFirst();
}

// Where Get would take it from.
QString sourceLine(const SysApp &a)
{
    const AppVersion &v = first(a);
    if (v.source == "flathub"_L1)
        return v.verified ? SystemAppsModel::tr("Flathub, published by its maker") : u"Flathub"_s;
    return v.source == "debian"_L1 ? u"Debian"_s : v.source;
}

QVariantMap toEntry(const SysApp &a)
{
    const AppVersion &v = first(a);
    QString category = a.categoryKey;
    category.replace(u'-', u' ');
    return {{u"id"_s, a.id}, {u"kind"_s, u"sysapp"_s}, {u"section"_s, u"apps"_s}, {u"name"_s, a.name}, {u"tagline"_s, a.summary},
            {u"description"_s, a.description}, {u"category"_s, a.categoryKey}, {u"categoryLabel"_s, category},
            {u"iconUrl"_s, a.iconPath.isEmpty() ? QString() : QUrl::fromLocalFile(a.iconPath).toString()},
            {u"letter"_s, a.name.left(1).toUpper()}, {u"homepage"_s, a.homepage}, {u"license"_s, v.licence},
            {u"version"_s, v.version}, {u"sourceLabel"_s, sourceLine(a)}, {u"installed"_s, false}};
}

bool sameRow(const SysApp &a, const SysApp &b)
{
    return a.id == b.id && a.name == b.name && a.summary == b.summary && a.iconPath == b.iconPath && sourceLine(a) == sourceLine(b)
           && first(a).version == first(b).version;
}
} // namespace

SystemAppsModel::SystemAppsModel(const Places &places, QObject *parent) : QAbstractListModel(parent)
{
    const QString cache = QStandardPaths::writableLocation(QStandardPaths::GenericCacheLocation) + u"/taos/store/"_s;
    m_index.setIndexPath(places.given ? places.index : cache + u"index-v1.sqlite"_s);
    m_catalogues.setStampPath(places.given ? places.stamp : cache + u"flathub-refreshed"_s);
    m_hasApt = places.given ? !places.debianRoots.isEmpty() : QDir(u"/var/lib/apt/lists"_s).exists();
    if (places.given) {
        m_index.setRoots(places.flatpakRoots, places.debianRoots);
        m_index.setIndexer(places.indexer);
        m_catalogues.setFlatpakRoots(places.flatpakRoots);
        m_catalogues.setDebianRoots(places.debianRoots);
    }
    connect(&m_catalogues, &StoreCatalogues::stateChanged, this, [this](const QString &source, const QString &state) {
        if (source != "flathub"_L1) return;
        m_fetching = state == "building"_L1;
        Q_EMIT stateChanged();
    });
    connect(&m_catalogues, &StoreCatalogues::finished, &m_index, &SysIndex::refresh);
    connect(&m_index, &SysIndex::stateChanged, this, [this] {
        m_looked = true;
        Q_EMIT stateChanged();
        if (usable()) ask(SamePlace);
    });
    connect(&m_index, &SysIndex::found, this, [this](quint64 number, const QList<SysApp> &apps) {
        if (number == m_number) answered(apps);
    });
    connect(&m_index, &SysIndex::appFound, this, [this](quint64, const SysApp &app) {
        if (!app.id.isEmpty()) Q_EMIT lookedUp(toEntry(app));
    });
}

QVariant SystemAppsModel::data(const QModelIndex &index, int role) const
{
    if (!index.isValid() || index.row() >= m_apps.size() || role != EntryRole) return {};
    return toEntry(m_apps.at(index.row()));
}

QVariantMap SystemAppsModel::find(const QString &id) const
{
    for (const SysApp &a : m_apps)
        if (a.id == id) return toEntry(a);
    return {};
}

bool SystemAppsModel::preparing() const
{
    return !m_looked || m_fetching || m_index.state(u"flathub"_s) == SysIndex::Building || m_index.state(u"debian"_s) == SysIndex::Building;
}

QString SystemAppsModel::notice() const
{
    if (preparing()) return {};
    if (m_index.state(u"flathub"_s) == SysIndex::Missing)
        return tr("The list of apps from Flathub is not here yet. taOS tries again by itself.");
    if (m_hasApt && m_index.state(u"debian"_s) == SysIndex::Missing)
        return tr("The list of apps from Debian is not here yet. It comes the next time this computer looks for updates.");
    return {};
}

void SystemAppsModel::setQuery(const QString &query)
{
    const QString q = query.simplified();
    if (q == m_query) return;
    m_query = q;
    Q_EMIT queryChanged();
    ask(FromTop);
}

void SystemAppsModel::setCategory(const QString &category)
{
    const QString c = category == "all"_L1 ? QString() : category;
    if (c == m_category) return;
    m_category = c;
    Q_EMIT categoryChanged();
    ask(FromTop);
}

void SystemAppsModel::refresh()
{
    m_index.refresh();
    m_catalogues.prepare();
}

void SystemAppsModel::retry()
{
    m_index.refresh();
    m_catalogues.retry();
}

void SystemAppsModel::more()
{
    if (m_hasMore && !m_busy) ask(NextPage);
}

// The newest question counts: SysIndex gives no answer to one that was overtaken.
void SystemAppsModel::ask(Ask what)
{
    // a list still waiting for the top of a new search must not be asked for the length of the old one
    if (what == SamePlace && m_busy && m_asked == FromTop) what = FromTop;
    m_asked = what;
    m_limit = what == SamePlace ? qMax(kPage, count()) : kPage;
    setBusy(true);
    m_number = m_index.search(m_query, m_category, m_limit, what == NextPage ? count() : 0);
}

void SystemAppsModel::answered(const QList<SysApp> &apps)
{
    m_hasMore = apps.size() >= m_limit;
    if (m_asked == NextPage) {
        if (!apps.isEmpty()) {
            beginInsertRows({}, count(), count() + int(apps.size()) - 1);
            m_apps += apps;
            endInsertRows();
        }
    } else if (!std::equal(apps.cbegin(), apps.cend(), m_apps.cbegin(), m_apps.cend(), sameRow)) {
        beginResetModel();
        m_apps = apps;
        endResetModel();
    }
    setBusy(false);
    Q_EMIT countChanged();
}

void SystemAppsModel::setBusy(bool busy)
{
    if (busy == m_busy) return;
    m_busy = busy;
    Q_EMIT busyChanged();
}

} // namespace Taos::Store
