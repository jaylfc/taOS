// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QByteArray>
#include <QHash>
#include <QList>
#include <QRegularExpression>
#include <QSet>
#include <QString>
#include <QStringList>
#include <QUrl>

namespace Taos::Store::Indexer {

struct Ver { QString source, package, version, licence; bool proprietary = false; bool verified = false; };
struct Entry {
    QString id;
    QString name, summary, description, category, icon, homepage, ageRating;
    QString keywords;
    bool fitsPhone = false;
    QList<Ver> versions;
    QString origin;
};
struct ParseResult { QList<Entry> entries; int broken = 0; bool fatal = false; };

QString stripMarkup(QString s);   // HTML (Debian's descriptions) to plain text
QString foldForMatch(const QString &text);   // for searching: small letters, no accents, "ss" for sharp s
QString limitStr(const QString &s, int max);
bool isProprietaryLicence(const QString &lic);
QString canonicalId(QString id);
QString mapCategory(const QStringList &cats);
QByteArray gunzipFile(const QString &path, QString *error);   // also reads a file that is not compressed
QString sanitizeHttpUrl(const QString &url);
QString pickBestIcon(const QString &iconRoot, const QString &iconName);
// fatal: the text breaks off or is damaged, so nothing of it may be used
ParseResult parseFlathubXml(const QByteArray &xml, const QString &iconRoot);
ParseResult parseDebianYaml(const QByteArray &data);
QSet<QString> loadOwnIds(const QString &path);
QHash<QString, QString> loadSameApp(const QString &path);
void mergeEntries(QList<Entry> &entries, const QHash<QString, QString> &sameApp);
QString writeIndex(const QString &path, const QList<Entry> &entries, const QHash<QString, QString> &meta);   // the error, or ""

} // namespace Taos::Store::Indexer
