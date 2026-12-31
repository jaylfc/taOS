// SPDX-License-Identifier: AGPL-3.0-or-later
#include "indexer.h"

#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSqlDatabase>
#include <QSqlError>
#include <QSqlQuery>

using namespace Qt::StringLiterals;

namespace Taos::Store::Indexer {

namespace {

QByteArray versionsJson(const QList<Ver> &versions)
{
    QJsonArray out;
    for (const Ver &v : versions) {
        out.append(QJsonObject{{u"source"_s, v.source}, {u"package"_s, v.package}, {u"version"_s, v.version},
                               {u"licence"_s, v.licence}, {u"proprietary"_s, v.proprietary}, {u"verified"_s, v.verified}});
    }
    return QJsonDocument(out).toJson(QJsonDocument::Compact);
}

bool run(QSqlQuery &q, const QVariantList &values)
{
    for (int i = 0; i < values.size(); ++i) q.bindValue(i, values.at(i));
    return q.exec();
}

QString fill(QSqlDatabase &db, const QList<Entry> &entries, const QHash<QString, QString> &meta)
{
    QSqlQuery q(db);
    // The search table holds folded text (no accents, "ss" for sharp s); a search is folded the same way.
    for (const QString &sql : {
             u"CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)"_s,
             u"CREATE TABLE apps(id TEXT PRIMARY KEY, name TEXT, sort_name TEXT, summary TEXT, description TEXT, category TEXT, "
             "icon TEXT, homepage TEXT, age_rating TEXT, fits_phone INTEGER, keywords TEXT, versions TEXT)"_s,
             u"CREATE INDEX apps_by_category ON apps(category, sort_name)"_s,
             u"CREATE INDEX apps_by_name ON apps(sort_name)"_s,
             u"CREATE VIRTUAL TABLE apps_fts USING fts5(name, keywords, summary, content='')"_s}) {
        if (!q.exec(sql)) return q.lastError().text();
    }
    if (!db.transaction()) return db.lastError().text();
    QSqlQuery app(db), words(db), info(db);
    if (!app.prepare(u"INSERT INTO apps VALUES(?,?,?,?,?,?,?,?,?,?,?,?)"_s)
        || !words.prepare(u"INSERT INTO apps_fts(rowid,name,keywords,summary) VALUES(?,?,?,?)"_s)
        || !info.prepare(u"INSERT INTO meta VALUES(?,?)"_s))
        return db.lastError().text();
    for (const Entry &e : entries) {
        const QString name = foldForMatch(e.name);
        if (!run(app, {e.id, e.name, name, e.summary, e.description, e.category, e.icon, e.homepage, e.ageRating,
                       e.fitsPhone, e.keywords, QString::fromUtf8(versionsJson(e.versions))}))
            return app.lastError().text();
        if (!run(words, {app.lastInsertId(), name, foldForMatch(e.keywords), foldForMatch(e.summary)}))
            return words.lastError().text();
    }
    for (auto it = meta.begin(); it != meta.end(); ++it)
        if (!run(info, {it.key(), it.value()})) return info.lastError().text();
    return db.commit() ? QString() : db.lastError().text();
}

} // namespace

QString writeIndex(const QString &path, const QList<Entry> &entries, const QHash<QString, QString> &meta)
{
    const QString connection = u"taos-store-index-writer"_s;
    QString error;
    {
        QSqlDatabase db = QSqlDatabase::addDatabase(u"QSQLITE"_s, connection);
        db.setDatabaseName(path);
        error = db.open() ? fill(db, entries, meta) : db.lastError().text();
    }
    QSqlDatabase::removeDatabase(connection);
    return error;
}

} // namespace Taos::Store::Indexer
