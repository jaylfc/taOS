// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The logind inhibitor source: the handles that hold a session (or the system) away
// from sleeping, as logind itself reports them. Parsed from `systemd-inhibit --list`
// (the shape the owner report quotes) and, when a bus is reachable, from logind's
// own ListInhibitors so a headless session still sees them.
#include <QObject>
#include <QVariantList>

namespace Taos::IdleWatch {

class LogindSource : public QObject
{
    Q_OBJECT
public:
    explicit LogindSource(QObject *parent = nullptr);

    /// Parse `systemd-inhibit --list --no-pager` output into inhibitor rows
    /// {id, appId, appGroup, title, since?}. `text` is the whole output.
    static QVariantList parseInhibitList(const QString &text);

    /// Run `systemd-inhibit --list --no-pager` and parse it. Returns false (and
    /// leaves `error` set) when the binary is missing or fails.
    bool refresh(QString *error);

    /// Read logind's ListInhibitors over the system bus. Returns false when no
    /// bus or the call fails (the systemd-inhibit path still works).
    bool refreshFromLogind(QString *error);

    QVariantList inhibitors() const { return m_rows; }

Q_SIGNALS:
    void inhibitorsChanged();

private:
    QVariantList m_rows;
};

}  // namespace Taos::IdleWatch
