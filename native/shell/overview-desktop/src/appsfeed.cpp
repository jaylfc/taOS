// SPDX-License-Identifier: AGPL-3.0-or-later
#include "appsfeed.h"

#include <QMap>
#include <QVariantMap>

#include "cliengine.h"
#include "location.h"

AppsFeed::AppsFeed(QObject *parent) : QObject(parent) {}

AppsFeed::~AppsFeed() { delete m_engine; }

void AppsFeed::setActive(bool on) {
    if (on == bool(m_engine)) return;
    if (!on) {
        delete m_engine;
        return;
    }
    m_idx = DesktopIndex();
    m_idx.scan(Desktop::defaultDirs());
    m_engine = new CliEngine(qEnvironmentVariable("TAOS_OVD_WINDOW_ENGINE", QStringLiteral("taos-window")), this);
    connect(m_engine, &WindowEngine::windowsChanged, this, &AppsFeed::rebuild);
    m_engine->start();
}

void AppsFeed::focus(int id) {
    if (m_engine) m_engine->focus(id);
}

QVariantList AppsFeed::group(const QVector<WindowInfo> &windows, const DesktopIndex &idx) {
    struct App { QString name, icon; int windows = 0; int firstId = 0; bool focused = false; };
    struct Group { QString raw; taos::LocationInfo info; QMap<QString, App> apps; };
    QMap<QString, Group> groups;
    for (const WindowInfo &w : windows) {
        const DesktopEntry *e = idx.matchWindowWithSandbox(w.appId, w.location);
        if (e && e->noDisplay && w.appId.isEmpty()) continue;
        // No launcher and no reported place: unknown, which the location model has no value for and which is
        // never shown as this computer.
        const bool unknown = !e && w.location.isEmpty();
        const taos::LocationInfo loc = e ? taos::locationFrom(e->location, e->appGroup, e->containerApp, e->webApp)
                                         : taos::locationFromRaw(w.location);
        const QString key = unknown ? QStringLiteral("unknown:")
                                    : QString::fromLatin1(taos::locationKindName(loc.kind)) + QLatin1Char(':') + loc.label;
        Group &g = groups[key];
        g.raw = key;
        g.info = loc;
        const QString appKey = e ? e->id : w.appId.toLower();
        App &a = g.apps[appKey];
        if (a.windows == 0) {
            a.name = e ? e->name : (w.appId.isEmpty() ? w.title : w.appId);
            a.icon = e ? e->icon : QString();
            a.firstId = w.id;
        }
        ++a.windows;
        a.focused |= w.focused;
    }
    QVariantList out;
    QList<Group> sorted = groups.values();
    std::stable_sort(sorted.begin(), sorted.end(), [](const Group &x, const Group &y) {
        const auto here = [](const Group &g) { return g.raw.startsWith(QLatin1String("host:")); };
        if (here(x) != here(y)) return here(x);
        if ((x.raw == QLatin1String("unknown:")) != (y.raw == QLatin1String("unknown:"))) return y.raw == QLatin1String("unknown:");
        return x.info.label.localeAwareCompare(y.info.label) < 0;
    });
    for (const Group &g : sorted) {
        QVariantList apps;
        QList<App> as = g.apps.values();
        std::stable_sort(as.begin(), as.end(), [](const App &x, const App &y) { return x.name.localeAwareCompare(y.name) < 0; });
        for (const App &a : as) {
            QVariantMap m;
            m.insert(QStringLiteral("name"), a.name);
            m.insert(QStringLiteral("icon"), a.icon);
            m.insert(QStringLiteral("windows"), a.windows);
            m.insert(QStringLiteral("firstId"), a.firstId);
            m.insert(QStringLiteral("focused"), a.focused);
            apps << m;
        }
        QVariantMap gm;
        gm.insert(QStringLiteral("location"), g.raw);
        const bool unknown = g.raw == QLatin1String("unknown:");
        gm.insert(QStringLiteral("kind"), unknown ? QStringLiteral("unknown") : QString::fromLatin1(taos::locationKindName(g.info.kind)));
        gm.insert(QStringLiteral("label"), unknown ? QString() : g.info.label);
        gm.insert(QStringLiteral("apps"), apps);
        out << gm;
    }
    return out;
}

void AppsFeed::rebuild() {
    if (!m_engine) return;
    const QVector<WindowInfo> w = m_engine->windows();
    const QVariantList g = group(w, m_idx);
    if (g == m_groups && w.size() == m_count) return;
    m_groups = g;
    m_count = w.size();
    emit changed();
}
