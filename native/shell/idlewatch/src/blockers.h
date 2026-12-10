// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The idle-blocker model of the session: who is keeping the screen awake, and the
// two switches the person has over it. Source-agnostic: the Wayland idle-inhibitor
// feed, the logind inhibitor list and the synthetic-input feed all land here, and
// the JSON status (the CLI, D-Bus, Settings and the bar) is rendered from this.
#include <QDateTime>
#include <QJsonArray>
#include <QJsonObject>
#include <QMetaType>
#include <QObject>
#include <QString>
#include <QStringList>
#include <QVariantList>
#include <QVariantMap>

namespace Taos::IdleWatch {

/// What keeps the screen awake. `kind` picks the wording in the report strings.
enum class BlockerKind {
    WaylandInhibitor,  // a client holds zwp_idle_inhibitor_v1 on a surface (video, wake lock)
    LogindInhibitor,   // a systemd-inhibit handle (loginctl / systemd-inhibit --list)
    SyntheticInput,    // the compositor reports synthetic input activity
};

QString kindName(BlockerKind k);
QVariantMap kindMap(BlockerKind k);

/// One thing keeping the screen awake. `appKey` is the lower-case app id the way
/// the Settings ignore list names it (a desktop entry or app name, ".desktop" optional).
struct Blocker {
    QString id;            // stable per source: inhibitor owner window id, logind who, input device id
    QString appId;         // the app that holds it (empty for logind/synthetic entries without one)
    QString appGroup;      // the app-group label the owner report wants ("Chromium (Internet apps)")
    QString title;         // window title or inhibitor reason text, for the person to recognise it
    BlockerKind kind = BlockerKind::WaylandInhibitor;
    qint64 sinceMs = 0;    // epoch ms when it started holding (0: unknown)
    bool operator==(const Blocker &o) const {
        return id == o.id && appId == o.appId && appGroup == o.appGroup && title == o.title
               && kind == o.kind && sinceMs == o.sinceMs;
    }
    QVariantMap toJson() const;
};

/// The two the person can switch: per-app ignores and the master allow.
struct IgnoreSettings {
    bool appsAllowed = true;        // master: "Allow apps to keep the screen on"
    QStringList ignoredApps;        // lower-case app keys, ".desktop" optional
    bool isIgnored(const QString &appId) const;
    QJsonObject toJson() const;
    static IgnoreSettings fromJson(const QJsonObject &o);
};

/// The model the whole component reads from. One instance per process; the D-Bus
/// service, the CLI and the UI all render from `reportJson()`.
class BlockerList : public QObject
{
    Q_OBJECT
public:
    explicit BlockerList(QObject *parent = nullptr);

    /// Replace the Wayland inhibitor set (the compositor-side feed). Entries keep
    /// their position in the report; the list is rebuilt on every feed.
    void setWaylandInhibitors(QVariantList inhibitors);
    /// Replace the logind inhibitor list (parsed from `systemd-inhibit --list` / logind D-Bus).
    void setLogindInhibitors(QVariantList inhibitors);
    /// Replace the synthetic-input sources the compositor reports (device name + reason).
    void setSyntheticInputs(QVariantList inputs);

    /// Everything that is holding the screen awake right now, ignores applied.
    QVariantList blockers() const;
    /// The same, but ignores are still LISTED (Settings shows them struck through).
    QVariantList allBlockers() const;
    bool screenStaysOn() const { return !blockers().isEmpty(); }

    /// "Screen stays on: kept awake by Chromium (Internet apps) playing video"
    /// (the owner-report wording), or "Screen can sleep." when nothing holds it.
    QString staysOnSummary() const;

    /// The full status object: idle state, timers, blockers (effective), the
    /// ignored ones, the ignore settings, and the last refresh. One shape for
    /// `taos-idle-watch status --json`, D-Bus, Settings and the bar.
    QJsonObject reportJson() const;

    IgnoreSettings ignoreSettings() const { return m_ignore; }
    /// Master switch: "Allow apps to keep the screen on".
    void setAppsAllowed(bool on);
    /// Per-app ignore toggle. Returns false when the app key is empty.
    bool setAppIgnored(const QString &appId, bool ignored);

    /// Idle state of the session, fed by the ext_idle_notifier_v1 client (or a test).
    void setIdle(bool idle);
    bool idle() const { return m_idle; }

    /// The lock-after / screen-off timers, in seconds (0: never). Read from the
    /// idle chain's own config by the daemon; the model only renders them.
    void setTimers(qint64 lockAfterS, qint64 screenOffAfterS);
    qint64 lockAfterS() const { return m_lockAfterS; }
    qint64 screenOffAfterS() const { return m_screenOffAfterS; }

    /// The daily health-check line (tsk-6q742s card item 4): when the session never
    /// went idle overnight because something held an inhibitor, "screen did not sleep
    /// last night: kept awake by X" (X = the owner-report wording); otherwise empty.
    /// Pure and testable: takes the effective blockers and the idle flag, no daemon.
    static QString overnightReportLine(const QVariantList &effectiveBlockers, bool wentIdle);

Q_SIGNALS:
    void blockersChanged();
    void ignoreSettingsChanged();
    void idleChanged();
    void timersChanged();

private:
    QVariantList renderBlockers(bool applyIgnores) const;

    QVariantList m_wayland;
    QVariantList m_logind;
    QVariantList m_synthetic;
    IgnoreSettings m_ignore;
    bool m_idle = false;
    qint64 m_lockAfterS = 0;
    qint64 m_screenOffAfterS = 0;
    qint64 m_lastRefreshMs = 0;
};

}  // namespace Taos::IdleWatch

Q_DECLARE_METATYPE(Taos::IdleWatch::Blocker)
