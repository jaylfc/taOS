// SPDX-License-Identifier: AGPL-3.0-or-later
// Settings > Default apps: the face over the app groups engine (native/shell/appgroups). The page keeps nothing of its
// own: every read and write goes through the engine, the same one `taos-appgroups defaults ...` and the agent use.
// This process is the person's own UI, so a press here is the person's confirmation (DefaultsOptions::trusted); an
// agent on the command line needs a confirmation from the Store's gate instead.
#pragma once
#include <QObject>
#include <QVariantList>

namespace TaosSettings {

class DefaultApps : public QObject {
    Q_OBJECT
    // [{kind, label, mode (unset|ask|app|missing), current, current_name, candidates:[{id, name, group, group_name, icon, host}]}]
    Q_PROPERTY(QVariantList kinds READ kinds NOTIFY changed)
    // [{scheme, mode, current, candidates}]: sign-in and other custom links (claude://, antigravity://, ...)
    Q_PROPERTY(QVariantList schemes READ schemes NOTIFY changed)
    // [{group, label, current, candidates}]: one web browser per app group ("" current: the same as everywhere)
    Q_PROPERTY(QVariantList groupBrowsers READ groupBrowsers NOTIFY changed)
    Q_PROPERTY(QString error READ error NOTIFY changed)
    Q_PROPERTY(bool anyChosen READ anyChosen NOTIFY changed)
public:
    explicit DefaultApps(QObject *parent = nullptr);
    QVariantList kinds() const { return m_kinds; }
    QVariantList schemes() const { return m_schemes; }
    QVariantList groupBrowsers() const { return m_groupBrowsers; }
    QString error() const { return m_error; }
    bool anyChosen() const { return m_anyChosen; }

    Q_INVOKABLE void refresh();
    // value: an app id, "host:<id>", or "ask". group: only for kind "browser" ("" is everywhere).
    Q_INVOKABLE bool set(const QString &kind, const QString &value, const QString &group = QString());
    Q_INVOKABLE bool setScheme(const QString &scheme, const QString &value);
    Q_INVOKABLE bool reset(const QString &kind, const QString &group = QString());
    Q_INVOKABLE bool resetScheme(const QString &scheme);
    Q_INVOKABLE bool resetAll();
    Q_INVOKABLE bool openStore();   // the Store, to find an app for a kind that has none

signals:
    void changed();

private:
    void fail(const QString &why);
    QVariantList m_kinds, m_schemes, m_groupBrowsers;
    QString m_error;
    bool m_anyChosen = false;
};

} // namespace TaosSettings
