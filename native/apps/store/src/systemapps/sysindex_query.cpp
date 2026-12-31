// SPDX-License-Identifier: AGPL-3.0-or-later
#include "indexer.h"
#include "sysindex_worker.h"

#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSqlQuery>

#include <algorithm>
#include <tuple>
#include <sys/stat.h>

using namespace Qt::StringLiterals;

namespace Taos::Store {

using Indexer::foldForMatch;

namespace {

SysApp toApp(const QSqlQuery &q)
{
    SysApp a;
    a.id = q.value(0).toString();
    a.name = q.value(1).toString();
    a.summary = q.value(2).toString();
    a.description = q.value(3).toString();
    a.categoryKey = q.value(4).toString();
    a.iconPath = q.value(5).toString();
    a.homepage = q.value(6).toString();
    a.ageRating = q.value(7).toString();
    a.fitsPhone = q.value(8).toBool();
    a.keywords = q.value(9).toString();
    const QJsonArray versions = QJsonDocument::fromJson(q.value(10).toByteArray()).array();
    for (const QJsonValue &v : versions) {
        AppVersion version;
        version.source = v["source"_L1].toString();
        version.package = v["package"_L1].toString();
        version.version = v["version"_L1].toString();
        version.licence = v["licence"_L1].toString();
        version.proprietary = v["proprietary"_L1].toBool();
        version.verified = v["verified"_L1].toBool();
        a.versions.append(version);
    }
    return a;
}

// Each word as the beginning of a word in the index. Quoted, so nothing in it is read as search syntax.
QString wordsQuery(const QString &folded)
{
    QStringList words;
    for (QString word : folded.split(u' ', Qt::SkipEmptyParts)) {
        if (std::none_of(word.cbegin(), word.cend(), [](QChar c) { return c.isLetterOrNumber(); })) continue;
        words << u"\"%1\"*"_s.arg(word.replace(u'"', u' '));
    }
    return words.join(u' ');
}

int rank(const QString &name, const QString &keywords, const QString &summary, const QString &text)
{
    if (name == text) return 0;
    if (name.startsWith(text)) return 1;
    if (name.contains(u' ' + text)) return 2;
    if (foldForMatch(keywords).contains(text)) return 3;
    return foldForMatch(summary).contains(text) ? 4 : 5;
}

} // namespace

SysIndexWorker::SysIndexWorker(std::shared_ptr<std::atomic<quint64>> newestSearch)
    : m_connection(u"taos-store-index-%1"_s.arg(quintptr(this), 0, 16)), m_newestSearch(std::move(newestSearch))
{
}

SysIndexWorker::~SysIndexWorker() { close(); }

void SysIndexWorker::setIndexPath(const QString &path)
{
    close();
    m_path = path;
}

void SysIndexWorker::close()
{
    if (QSqlDatabase::contains(m_connection)) QSqlDatabase::removeDatabase(m_connection);
}

bool SysIndexWorker::open()
{
    struct stat file;
    if (m_path.isEmpty() || ::stat(QFile::encodeName(m_path).constData(), &file) != 0) {
        close();
        return false;
    }
    const qint64 changed = qint64(file.st_mtim.tv_sec) * 1000000000 + file.st_mtim.tv_nsec;
    if (QSqlDatabase::contains(m_connection) && file.st_ino == m_inode && changed == m_changed) return true;
    close();
    {
        QSqlDatabase db = QSqlDatabase::addDatabase(u"QSQLITE"_s, m_connection);
        db.setDatabaseName(m_path);
        db.setConnectOptions(u"QSQLITE_OPEN_READONLY"_s);
        db.open();
    }
    m_inode = file.st_ino;
    m_changed = changed;
    if (!meta(u"inputs"_s).isEmpty()) return true;
    close();   // not an index, or a damaged one
    return false;
}

QString SysIndexWorker::meta(const QString &key)
{
    QSqlQuery q(QSqlDatabase::database(m_connection, false));
    q.prepare(u"SELECT value FROM meta WHERE key=?"_s);
    q.addBindValue(key);
    return q.exec() && q.next() ? q.value(0).toString() : QString();
}

void SysIndexWorker::scan(const QStringList &flatpakRoots, const QStringList &debianRoots)
{
    ScanResult result;
    result.files = findCatalogues(flatpakRoots, debianRoots);
    result.fingerprint = fingerprint(result.files);
    result.readable = open();
    if (result.readable) {
        result.indexFingerprint = QByteArray::fromHex(meta(u"inputs"_s).toLatin1());
        result.broken = meta(u"broken"_s).toInt();
    }
    Q_EMIT scanned(result);
}

QList<SysApp> SysIndexWorker::apps(const QString &where, const QVariantList &values)
{
    QSqlQuery q(QSqlDatabase::database(m_connection, false));
    q.prepare(u"SELECT id,name,summary,description,category,icon,homepage,age_rating,fits_phone,keywords,versions FROM apps "_s
              + where);
    for (const QVariant &v : values) q.addBindValue(v);
    QList<SysApp> out;
    if (q.exec())
        while (q.next()) out << toApp(q);
    return out;
}

// The rows that hold the words, best first: the name, then the keywords, then the summary.
QList<qint64> SysIndexWorker::ranked(const QString &text, const QString &category)
{
    const QString words = wordsQuery(text);
    if (words.isEmpty()) return {};
    QSqlQuery q(QSqlDatabase::database(m_connection, false));
    q.prepare(u"SELECT a.rowid,a.name,a.keywords,a.summary FROM apps_fts JOIN apps a ON a.rowid=apps_fts.rowid "
              "WHERE apps_fts MATCH ? AND (?='' OR a.category=?)"_s);
    q.addBindValue(words);
    q.addBindValue(category.isNull() ? u""_s : category);
    q.addBindValue(category);
    struct Hit { int rank; QString name; qint64 row; };
    QList<Hit> hits;
    if (q.exec()) {
        while (q.next()) {
            const QString name = foldForMatch(q.value(1).toString());
            hits.append({rank(name, q.value(2).toString(), q.value(3).toString(), text), name, q.value(0).toLongLong()});
        }
    }
    std::sort(hits.begin(), hits.end(), [](const Hit &a, const Hit &b) {
        return std::tie(a.rank, a.name, a.row) < std::tie(b.rank, b.name, b.row);
    });
    QList<qint64> rows;
    for (const Hit &hit : hits) rows << hit.row;
    return rows;
}

void SysIndexWorker::search(quint64 number, const QString &text, const QString &category, int limit, int offset)
{
    if (number != m_newestSearch->load()) return;
    QList<SysApp> out;
    const QString folded = foldForMatch(text.simplified());
    if (!open()) {
        // nothing to search in: an empty answer
    } else if (folded.isEmpty()) {
        const QString where = category.isEmpty() ? QString() : u"WHERE category=? "_s;
        QVariantList values = category.isEmpty() ? QVariantList{} : QVariantList{category};
        out = apps(where + u"ORDER BY sort_name, id LIMIT ? OFFSET ?"_s, values << limit << offset);
    } else {
        const QList<qint64> rows = ranked(folded, category).mid(std::max(0, offset), std::max(0, limit));
        for (const qint64 row : rows) out += apps(u"WHERE rowid=?"_s, {row});
    }
    Q_EMIT found(number, out);
}

void SysIndexWorker::byId(quint64 number, const QString &id)
{
    Q_EMIT appFound(number, open() ? apps(u"WHERE id=?"_s, {id}).value(0) : SysApp());
}

void SysIndexWorker::categories(quint64 number)
{
    QStringList out;
    if (open()) {
        QSqlQuery q(QSqlDatabase::database(m_connection, false));
        if (q.exec(u"SELECT DISTINCT category FROM apps ORDER BY category"_s))
            while (q.next()) out << q.value(0).toString();
    }
    Q_EMIT categoriesFound(number, out);
}

} // namespace Taos::Store
