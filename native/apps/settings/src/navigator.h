// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QJsonObject>
#include <QObject>
#include <QStringList>

#include "catalog.h"

namespace TaosSettings {

// Where the window is: the section shown and the setting asked for (a deep link highlights it).
// The only state of the app that is not the engines' own.
class Navigator : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString section READ section NOTIFY changed)
    Q_PROPERTY(QString setting READ setting NOTIFY changed)
    Q_PROPERTY(QString query READ query WRITE setQuery NOTIFY queryChanged)
public:
    explicit Navigator(const Catalog *catalog, QObject *parent = nullptr);
    QString section() const { return m_section; }
    QString setting() const { return m_setting; }
    QString query() const { return m_query; }
    void setQuery(const QString &q);

    // The app's resume value as taos-app-state: an opaque JSON document (4 KB cap,
    // UTF-8 JSON, untrusted by the receiver). Empty when there is nothing to resume.
    Q_INVOKABLE QJsonObject taosAppState() const;
    // Resume from a taos-app-state value produced by this app: navigate to the
    // section and setting it records. False (and no change) for an unknown section
    // or setting.
    bool applyTaosAppState(const QJsonObject &state);

    // False (and no change) for an unknown section or setting. A setting alone implies its section.
    Q_INVOKABLE bool navigate(const QString &section, const QString &setting = QString());
    // `--section <id>`, `--section=<id>`, `--setting <id>`, `--search <text>`, `--subject <kind>:<id>` (opens one
    // app, engine, model or app group on Graphics cards & memory). Returns true when it moved.
    bool applyArguments(const QStringList &args);
    Q_INVOKABLE void clearSetting();

signals:
    void changed();
    void queryChanged();
    // The app should come to the front and show `setting` (a deep link from outside).
    void revealRequested(const QString &setting);
    // `--subject <kind>:<id>`: Graphics cards & memory should open that subject.
    void subjectRequested(const QString &token);

private:
    const Catalog *m_catalog;
    QString m_section, m_setting, m_query;
};

} // namespace TaosSettings
