// SPDX-License-Identifier: AGPL-3.0-or-later
#include "limitspanel.h"

#include <QDateTime>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>

#include "ailimits_pace.h"
#include "dockcontroller.h"
#include "dockmetrics.h"
#include "panelgate.h"

using namespace Qt::StringLiterals;

namespace {
QString sentence(const QString &state) {
    if (state == u"loading"_s) return LimitsPanel::tr("Reading your AI limits.");
    if (state == u"signedout"_s) return LimitsPanel::tr("You are not signed in, so your AI limits cannot be read.");
    if (state == u"unreachable"_s) return LimitsPanel::tr("The controller cannot be reached, so your AI limits cannot be read.");
    if (state == u"forbidden"_s) return LimitsPanel::tr("You are not allowed to see AI limits on this controller.");
    if (state == u"missing"_s) return LimitsPanel::tr("This controller does not report AI limits yet.");
    if (state == u"off"_s) return LimitsPanel::tr("AI limits are switched off on your controller.");
    if (state == u"empty"_s) return LimitsPanel::tr("AI limits are on, but no plan has a current figure yet.");
    return state == u"ready"_s ? QString() : LimitsPanel::tr("Your AI limits could not be read.");
}

// When a window comes back: soon as a length of time, else the day and the time.
QString resetWords(qint64 at, qint64 now, const QLocale &locale) {
    const qint64 s = at - now;
    if (s < 3600) {
        const qint64 m = qMax<qint64>(1, s / 60);
        return m == 1 ? LimitsPanel::tr("resets in 1 minute") : LimitsPanel::tr("resets in %1 minutes").arg(m);
    }
    if (s < 12 * 3600) return s < 7200 ? LimitsPanel::tr("resets in 1 hour") : LimitsPanel::tr("resets in %1 hours").arg(s / 3600);
    const QDateTime t = QDateTime::fromSecsSinceEpoch(at);
    const QString time = locale.toString(t.time(), QLocale::ShortFormat);
    if (t.date() == QDateTime::fromSecsSinceEpoch(now).date()) return LimitsPanel::tr("resets at %1").arg(time);
    return LimitsPanel::tr("resets %1 %2").arg(locale.dayName(t.date().dayOfWeek(), QLocale::LongFormat), time);
}

QString ageWords(qint64 seenAt, qint64 now) {
    if (seenAt <= 0) return LimitsPanel::tr("age not known");
    const qint64 s = now - seenAt;
    if (s < 60) return LimitsPanel::tr("seen just now");
    if (s < 120) return LimitsPanel::tr("seen 1 minute ago");
    return AiLimits::ago(s);
}
}  // namespace

LimitsPanel::LimitsPanel(DockController *dock, DockMetrics *metrics, const QDBusConnection &bus, QObject *parent)
    : QObject(parent), m_dock(dock), m_metrics(metrics), m_lock(bus) {
    connect(&m_lock, &Taos::Pairing::LockWatch::lockedChanged, this, &LimitsPanel::leaveIfNotAllowed);
    m_lock.start();
    connect(dock->engine(), &WindowEngine::windowsChanged, this, &LimitsPanel::leaveIfNotAllowed);
    connect(metrics, &DockMetrics::limitsRead, this, &LimitsPanel::rebuild);
}

bool LimitsPanel::canOpen() const { return dockPanelAllowed(m_lock, m_dock); }

void LimitsPanel::leaveIfNotAllowed() {
    if (!m_views || canOpen()) return;
    m_views = 0;
    m_dock->setHeld(false);
    publish(u"closed"_s, {}, {});
    m_dock->closeMenu();
}

void LimitsPanel::opened() {
    if (!canOpen()) { m_dock->closeMenu(); return; }
    ++m_views;
    m_dock->setHeld(true);   // an auto-hidden dock comes out, and with it the poll
    rebuild();
    m_metrics->pollController();
}

void LimitsPanel::closed() {
    if (m_views > 0 && --m_views > 0) return;
    m_views = 0;
    m_dock->setHeld(false);
    publish(u"closed"_s, {}, {});
}

void LimitsPanel::retry() {
    if (m_views) m_metrics->pollController();
}

void LimitsPanel::publish(const QString &status, const QString &notice, const QVariantList &plans) {
    if (status == m_status && notice == m_notice && plans == m_plans) return;
    m_status = status;
    m_notice = notice;
    m_plans = plans;
    emit changed();
}

void LimitsPanel::rebuild() {
    if (!m_views) return;
    const QVariantList all = rows();
    QString state = m_metrics->limitsState();
    if (state == u"ready"_s && all.isEmpty()) state = u"empty"_s;
    publish(state, sentence(state), all);
}

QVariantList LimitsPanel::rows() const {
    QVariantList out;
    QHash<QString, int> seen;
    const qint64 now = m_metrics->clockNow();
    for (const AiLimits::Live &l : AiLimits::live(m_metrics->limitPlans(), now)) {
        const bool old = AiLimits::old(l.plan, now);
        const AiLimits::Pace tight = AiLimits::pace(l.plan, {l.plan.tightIsWeek, l.tight.left, l.tight.resetsAt}, now);
        bool runsOut = false;
        QVariantList windows;
        QStringList said;
        for (const AiLimits::Window &w : l.plan.windows) {
            const AiLimits::Pace p = AiLimits::pace(l.plan, w, now);
            runsOut = runsOut || p.runsOutAt > 0;
            const QString label = w.week ? tr("Week") : tr("5 hours");
            const QString reset = resetWords(w.resetsAt, now, m_locale);
            const QString text = tr("%1: %2 % left, %3").arg(label).arg(w.left).arg(reset);
            windows << QVariantMap{{u"kind"_s, w.week ? u"week"_s : u"5h"_s}, {u"label"_s, label}, {u"left"_s, w.left},
                                   {u"even"_s, p.even}, {u"level"_s, old ? u"old"_s : AiLimits::level(w.left, p.runsOutAt > 0)},
                                   {u"reset"_s, reset}, {u"resetsAt"_s, w.resetsAt}, {u"text"_s, text},
                                   {u"tight"_s, w.week == l.plan.tightIsWeek}};
            said << tr("%1, even use would leave %2 %").arg(text).arg(p.even);
        }
        // the pace line: only what the figure can carry (ailimits_pace.h)
        QString pace;
        if (l.left <= 0) pace = tr("Used up");
        else if (old) pace = l.plan.seenAt > 0 ? tr("Old figure") : QString();
        else if (tight.runsOutAt > 0)
            pace = tr("Runs out about %1").arg(AiLimits::when(tight.runsOutAt, now, m_locale));
        else if (tight.known) pace = tr("Lasts at this pace");
        const QString age = ageWords(l.plan.seenAt, now);
        const QString status = pace.isEmpty() ? age : tr("%1 \u00b7 %2").arg(pace, age);
        const QString base = l.plan.tool + u'-' + l.plan.bucket;
        const int n = ++seen[base];
        out << QVariantMap{
            {u"id"_s, n == 1 ? base : base + u'-' + QString::number(n)}, {u"name"_s, l.plan.name}, {u"left"_s, l.left},
            {u"level"_s, old ? u"old"_s : AiLimits::level(l.left, runsOut)}, {u"old"_s, old}, {u"pace"_s, pace}, {u"age"_s, age},
            {u"status"_s, status}, {u"reset"_s, resetWords(l.tight.resetsAt, now, m_locale)},
            {u"resetsAt"_s, l.tight.resetsAt}, {u"seenAt"_s, l.plan.seenAt}, {u"windows"_s, windows},
            {u"spoken"_s, tr("%1, %2 % left. %3. %4.").arg(l.plan.name).arg(l.left).arg(status, said.join(u". "_s))}};
    }
    return out;
}

QString LimitsPanel::report(bool json, bool *ok) const {
    if (ok) *ok = false;
    if (!canOpen()) return tr("Nothing is shown while the screen is locked or a full-screen window is in front.");
    // Not on screen, not read: whatever was last seen is not passed off as current.
    const bool read = m_metrics->active();
    const QVariantList all = read ? rows() : QVariantList();
    QString state = read ? m_metrics->limitsState() : u"paused"_s;
    if (state == u"ready"_s && all.isEmpty()) state = u"empty"_s;
    const QString notice = read ? sentence(state) : tr("The dock is not on screen, so AI limits are not being read.");
    if (ok) *ok = true;
    if (json) {
        QJsonArray plans;
        for (const QVariant &v : all) {
            QJsonObject o = QJsonObject::fromVariantMap(v.toMap());
            o.remove(u"spoken"_s);
            plans << o;
        }
        return QString::fromUtf8(QJsonDocument(QJsonObject{{u"state"_s, state}, {u"notice"_s, notice}, {u"plans"_s, plans}})
                                     .toJson(QJsonDocument::Compact)) + u'\n';
    }
    if (all.isEmpty()) return notice + u'\n';
    QString out;
    for (const QVariant &v : all) {
        const QVariantMap p = v.toMap();
        out += tr("%1: %2 % left, %3. %4.\n").arg(p.value(u"name"_s).toString()).arg(p.value(u"left"_s).toInt())
                   .arg(p.value(u"reset"_s).toString(), p.value(u"status"_s).toString());
        for (const QVariant &w : p.value(u"windows"_s).toList()) out += u"  "_s + w.toMap().value(u"text"_s).toString() + u'\n';
    }
    return out;
}
