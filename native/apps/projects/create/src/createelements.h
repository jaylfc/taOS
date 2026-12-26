// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QJsonArray>
#include <QObject>
#include <QVariantMap>
#include <QStringList>

#include "taosqt/client.h"

namespace Taos::ProjectsApp {

class CreateElements : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QStringList rowNames READ rowNames NOTIFY rowsChanged)
    Q_PROPERTY(QStringList rowKinds READ rowKinds NOTIFY rowsChanged)
    Q_PROPERTY(QStringList rowSlugs READ rowSlugs NOTIFY rowsChanged)
    Q_PROPERTY(bool busy NOTIFY stateChanged)
    Q_PROPERTY(QString formError NOTIFY stateChanged)
    bool busy() const { return m_busy; }
    QString formError() const { return m_formError; }

public:
    explicit CreateElements(QObject *parent = nullptr);

    void addRow(const QString &name);
    void removeRow(int index);
    int rowCount() const;

    QStringList rowNames() const;
    QStringList rowKinds() const;
    QStringList rowSlugs() const;

    Q_INVOKABLE void submit(const QString &projectName, const QString &projectSlug, const QString &projectDescription);
    Q_INVOKABLE void reset();
    Q_INVOKABLE void tryAgain();

Q_SIGNALS:
    void rowsChanged();
    void stateChanged();
    void formErrorChanged();
    void projectRefused();
    void elementFailed(int index, const QString &name);
    void allElementsSent(const QVariantMap &project);

private:
    Taos::Client *client() const;
    static QString generateSlug(const QString &name);
    bool slugExists(const QString &slug) const;
    struct Row { QString name; QString kind; QString slug; bool failed = false; };
    QList<Row> m_rows;
    bool m_busy = false;
    QString m_formError;
    int m_gen = 0;
    QString m_projectId;
};

} // namespace Taos::ProjectsApp