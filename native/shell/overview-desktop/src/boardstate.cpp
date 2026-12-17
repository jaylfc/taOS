// SPDX-License-Identifier: AGPL-3.0-or-later
#include "boardstate.h"

#include <QDateTime>
#include <QDir>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSaveFile>
#include <cstdio>

#include "appsfeed.h"
#include "controllerfeed.h"
#include "gpus.h"
#include "localstats.h"
#include "pools.h"
#include "weathermodel.h"
#include "widgetconfig.h"

BoardState::BoardState(const Sources &s, const QString &file, QObject *parent) : QObject(parent), m_s(s), m_file(file) {
    m_throttle.setSingleShot(true);
    m_throttle.setInterval(1000);
    connect(&m_throttle, &QTimer::timeout, this, [this] { rebuild(); write(); });
    if (s.local) { connect(s.local, &LocalStats::changed, this, &BoardState::schedule); connect(s.local, &LocalStats::disksChanged, this, &BoardState::schedule); }
    if (s.gpus) connect(s.gpus, &Gpus::changed, this, &BoardState::schedule);
    if (s.feed) {
        connect(s.feed, &ControllerFeed::agentsChanged, this, &BoardState::schedule);
        connect(s.feed, &ControllerFeed::workersChanged, this, &BoardState::schedule);
        connect(s.feed, &ControllerFeed::attentionChanged, this, &BoardState::schedule);
        connect(s.feed, &ControllerFeed::backupChanged, this, &BoardState::schedule);
        connect(s.feed, &ControllerFeed::stateChanged, this, &BoardState::schedule);
    }
    if (s.apps) connect(s.apps, &AppsFeed::changed, this, &BoardState::schedule);
    if (s.pools) connect(s.pools, &Pools::changed, this, &BoardState::schedule);
    if (s.weather) connect(s.weather, &WeatherModel::changed, this, &BoardState::schedule);
    if (s.widgets) connect(s.widgets, &WidgetConfigWatch::changed, this, &BoardState::schedule);
}

QString BoardState::filePath(const QString &runtimeDir) { return runtimeDir + QStringLiteral("/taos/overview-board.json"); }

QString BoardState::bytes(double b) {
    if (b < 0) return tr("Not available");
    const char *units[] = {"B", "KB", "MB", "GB", "TB", "PB"};
    int i = 0;
    while (b >= 1000 && i < 5) { b /= 1000; ++i; }
    return QString::number(b, 'f', b < 10 && i > 0 ? 1 : 0) + QLatin1Char(' ') + QLatin1String(units[i]);
}

void BoardState::setActive(bool on) {
    m_active = on;
    if (on) { rebuild(); write(); }
    else { m_throttle.stop(); write(); }
}

void BoardState::schedule() {
    if (!m_active) return;
    if (!m_throttle.isActive()) m_throttle.start();
}

static QString pct(double v) { return v < 0 ? QObject::tr("not available") : QString::number(qRound(v)) + QStringLiteral(" percent"); }

void BoardState::rebuild() {
    QVariantMap sum, rows;
    if (m_s.weather) {
        const QString w = m_s.weather->available() ? tr("%1, %2 in %3").arg(m_s.weather->condition(), m_s.weather->temperature(), m_s.weather->place())
                                                   : tr("Weather not available");
        sum.insert(QStringLiteral("clock"), QDateTime::currentDateTime().toString(QStringLiteral("dddd d MMMM, HH:mm")) + QStringLiteral(". ") + w);
    }
    if (m_s.feed) {
        const auto *f = m_s.feed;
        QStringList r;
        if (f->state() == ControllerFeed::SignedOut) sum.insert(QStringLiteral("attention"), tr("Sign in to taOS to see decisions and notifications"));
        else if (f->state() == ControllerFeed::Unreachable) sum.insert(QStringLiteral("attention"), tr("Cannot reach the taOS controller"));
        else {
            sum.insert(QStringLiteral("attention"), tr("%n decision(s) waiting", nullptr, int(f->decisions().size())) + QStringLiteral(", ")
                                                        + tr("%n unread notification(s)", nullptr, f->unreadCount()));
            for (const QVariant &d : f->decisions()) r << tr("Decision: %1").arg(d.toMap().value(QStringLiteral("question")).toString());
            int n = 0;
            for (const QVariant &x : f->notifications()) {
                if (++n > 5) break;
                const QVariantMap m = x.toMap();
                r << QStringLiteral("%1: %2").arg(m.value(QStringLiteral("level")).toString(), m.value(QStringLiteral("title")).toString());
            }
        }
        rows.insert(QStringLiteral("attention"), r);
        QStringList ar;
        int running = 0;
        for (const QVariant &a : f->agents()) {
            const QVariantMap m = a.toMap();
            if (m.value(QStringLiteral("status")) == QLatin1String("running")) ++running;
            ar << QStringLiteral("%1: %2 (%3, %4)").arg(m.value(QStringLiteral("name")).toString(), m.value(QStringLiteral("status")).toString(),
                                                        m.value(QStringLiteral("framework")).toString(), m.value(QStringLiteral("model")).toString());
        }
        sum.insert(QStringLiteral("agents"), f->agents().isEmpty() ? tr("No agents") : tr("%1 of %2 agents running").arg(running).arg(f->agents().size()));
        rows.insert(QStringLiteral("agents"), ar);
        QStringList cr;
        int online = 0;
        for (const QVariant &w : f->workers()) {
            const QVariantMap m = w.toMap();
            const bool on = m.value(QStringLiteral("online")).toBool();
            online += on;
            cr << QStringLiteral("%1%2: %3").arg(m.value(QStringLiteral("name")).toString(),
                                                 m.value(QStringLiteral("self")).toBool() ? tr(" (this computer)") : QString(),
                                                 on ? tr("online") : tr("offline"));
        }
        sum.insert(QStringLiteral("cluster"), tr("%1 of %2 devices online").arg(online).arg(f->workers().size()));
        rows.insert(QStringLiteral("cluster"), cr);
        const QString freq = f->backup().value(QStringLiteral("frequency")).toString();
        rows.insert(QStringLiteral("backup"), freq.isEmpty() ? tr("Backup schedule not available") : freq == QLatin1String("off") ? tr("Automatic backup is off") : tr("Automatic backup: %1").arg(freq));
    }
    if (m_s.local) {
        const auto *l = m_s.local;
        QString s = tr("CPU %1, memory %2 of %3").arg(pct(l->cpuPercent()), bytes(l->memUsedBytes()), bytes(l->memTotalBytes()));
        QStringList r;
        if (m_s.gpus) {
            const QVariantList cards = m_s.gpus->cards();
            s += QStringLiteral(", ") + tr("%n graphics card(s)", nullptr, int(cards.size()));
            for (const QVariant &c : cards) {
                const QVariantMap m = c.toMap();
                r << tr("%1: busy %2, memory %3 of %4").arg(m.value(QStringLiteral("name")).toString(), pct(m.value(QStringLiteral("busy")).toDouble()),
                                                           bytes(m.value(QStringLiteral("vramUsed")).toDouble()), bytes(m.value(QStringLiteral("vramTotal")).toDouble()));
            }
        }
        sum.insert(QStringLiteral("machine"), l->hostname() + QStringLiteral(": ") + s);
        rows.insert(QStringLiteral("machine"), r);
        QStringList dr;
        for (const QVariant &d : l->disks()) {
            const QVariantMap m = d.toMap();
            dr << tr("%1: %2 of %3 used").arg(m.value(QStringLiteral("path")).toString(), bytes(m.value(QStringLiteral("used")).toDouble()), bytes(m.value(QStringLiteral("total")).toDouble()));
        }
        if (m_s.pools)
            for (const QVariant &p : m_s.pools->pools()) {
                const QVariantMap m = p.toMap();
                dr << tr("Pool %1 (%2): %3").arg(m.value(QStringLiteral("name")).toString(), m.value(QStringLiteral("driver")).toString(), m.value(QStringLiteral("state")).toString().toLower());
            }
        sum.insert(QStringLiteral("storage"), tr("%n disk(s)", nullptr, int(l->disks().size())) + QStringLiteral(". ") + rows.value(QStringLiteral("backup")).toString());
        rows.insert(QStringLiteral("storage"), dr);
    }
    if (m_s.apps) {
        QStringList r;
        for (const QVariant &g : m_s.apps->groups()) {
            const QVariantMap m = g.toMap();
            QStringList names;
            for (const QVariant &a : m.value(QStringLiteral("apps")).toList()) names << a.toMap().value(QStringLiteral("name")).toString();
            r << QStringLiteral("%1: %2").arg(m.value(QStringLiteral("label")).toString(), names.join(QStringLiteral(", ")));
        }
        sum.insert(QStringLiteral("apps"), tr("%n window(s) open", nullptr, m_s.apps->windowCount()));
        rows.insert(QStringLiteral("apps"), r);
    }
    sum.insert(QStringLiteral("actions"), tr("Launcher, Activity, Settings, Decisions, Lock screen, Show icons"));
    if (sum == m_summaries && rows == m_rows) return;
    m_summaries = sum;
    m_rows = rows;
    emit changed();
}

void BoardState::write() {
    if (m_file.isEmpty()) return;
    QJsonArray widgets;
    const QStringList ids = m_s.widgets ? m_s.widgets->visible() : WidgetConfig::builtins();
    for (const QString &id : ids) {
        widgets.append(QJsonObject{{QStringLiteral("id"), id}, {QStringLiteral("title"), WidgetConfig::title(id)},
                                   {QStringLiteral("summary"), m_summaries.value(id).toString()},
                                   {QStringLiteral("rows"), QJsonArray::fromStringList(m_rows.value(id).toStringList())}});
    }
    const QJsonObject o{{QStringLiteral("visible"), m_active}, {QStringLiteral("updated"), QDateTime::currentSecsSinceEpoch()},
                        {QStringLiteral("widgets"), widgets}};
    QDir().mkpath(QFileInfo(m_file).absolutePath());
    QSaveFile f(m_file);
    f.setDirectWriteFallback(false);
    if (!f.open(QIODevice::WriteOnly) || f.write(QJsonDocument(o).toJson(QJsonDocument::Indented)) < 0 || !f.commit())
        fprintf(stderr, "taos-overview-desktop: cannot write %s\n", qPrintable(m_file));
}
