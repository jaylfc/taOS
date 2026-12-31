// SPDX-License-Identifier: AGPL-3.0-or-later
#include "indexer.h"

#include <QDir>
#include <QSet>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>

#include <zlib.h>

using namespace Qt::StringLiterals;

namespace Taos::Store::Indexer {

QByteArray gunzipFile(const QString &path, QString *error)
{
    QFile f(path);
    if (!f.open(QIODevice::ReadOnly)) {
        if (error) *error = f.errorString();
        return {};
    }
    const QByteArray head = f.peek(2);
    if (head.size() != 2 || (unsigned char)head[0] != 0x1f || (unsigned char)head[1] != 0x8b) {
        return f.readAll();
    }
    f.close();
    gzFile gz = gzopen(QFile::encodeName(path).constData(), "rb");
    if (!gz) {
        if (error) *error = QStringLiteral("gzopen failed");
        return {};
    }
    QByteArray out;
    char buf[65536];
    qint64 total = 0;
    const qint64 maxBytes = qint64(400) * 1024 * 1024;
    for (;;) {
        const int n = gzread(gz, buf, sizeof(buf));
        if (n < 0) {
            int errnum = 0;
            const char *msg = gzerror(gz, &errnum);
            if (error) *error = QString::fromLocal8Bit(msg ? msg : "gzip read error");
            gzclose(gz);
            return {};
        }
        if (n == 0) {
            int state = Z_OK;
            gzerror(gz, &state);
            if (state == Z_OK || state == Z_STREAM_END) break;
            if (error) *error = QStringLiteral("the compressed file breaks off");
            gzclose(gz);
            return {};
        }
        total += n;
        if (total > maxBytes) {
            if (error) *error = QStringLiteral("uncompressed data too large");
            gzclose(gz);
            return {};
        }
        out.append(buf, n);
    }
    gzclose(gz);
    return out;
}

QString pickBestIcon(const QString &iconRoot, const QString &iconName)
{
    if (iconName.isEmpty() || iconRoot.isEmpty()) return {};
    if (iconName.contains(QStringLiteral("..")) || iconName.contains(QLatin1Char('/'))) return {};
    const QString cleanRoot = QDir::cleanPath(QDir(iconRoot).absolutePath());
    const auto underRoot = [&](const QString &rel) {
        const QString clean = QDir::cleanPath(QDir(iconRoot).absoluteFilePath(rel));
        return clean.startsWith(cleanRoot + QLatin1Char('/'));
    };
    const QStringList sizes = {QStringLiteral("128x128"), QStringLiteral("64x64")};
    for (const QString &sz : sizes) {
        const QString rel = sz + QLatin1Char('/') + iconName;
        if (!underRoot(rel)) continue;
        const QString abs = QDir(iconRoot).absoluteFilePath(rel);
        if (QFileInfo::exists(abs)) return abs;
    }
    const QString direct = QDir(iconRoot).absoluteFilePath(iconName);
    if (underRoot(iconName) && QFileInfo::exists(direct)) return direct;
    return {};
}

QSet<QString> loadOwnIds(const QString &path)
{
    QSet<QString> out;
    QFile f(path);
    if (!f.open(QIODevice::ReadOnly)) return out;
    const QJsonObject o = QJsonDocument::fromJson(f.readAll()).object();
    for (const QJsonValue &ids : o)
        for (const QJsonValue &id : ids.toArray()) out.insert(canonicalId(id.toString()).toLower());
    return out;
}

QHash<QString, QString> loadSameApp(const QString &path)
{
    QHash<QString, QString> out;
    QFile f(path);
    if (!f.open(QIODevice::ReadOnly)) return out;
    const QJsonArray a = QJsonDocument::fromJson(f.readAll()).array();
    for (const QJsonValue &v : a) {
        const QJsonArray pair = v.toArray();
        if (pair.size() != 2) continue;
        out.insert(canonicalId(pair.at(0).toString()) + QStringLiteral("|") + canonicalId(pair.at(1).toString()), QStringLiteral("1"));
        out.insert(canonicalId(pair.at(1).toString()) + QStringLiteral("|") + canonicalId(pair.at(0).toString()), QStringLiteral("1"));
    }
    return out;
}

static void joinEntry(Entry &dst, const Entry &src)
{
    for (const Ver &v : src.versions) {
        bool have = false;
        for (const Ver &dv : dst.versions) if (dv.source == v.source && dv.package == v.package) { have = true; break; }
        if (!have) dst.versions.append(v);
    }
    if (dst.name.isEmpty()) dst.name = src.name;
    if (dst.summary.isEmpty()) dst.summary = src.summary;
    if (dst.description.isEmpty()) dst.description = src.description;
    if (dst.icon.isEmpty()) dst.icon = src.icon;
    if (dst.homepage.isEmpty()) dst.homepage = src.homepage;
    if (dst.ageRating.isEmpty()) dst.ageRating = src.ageRating;
    if (dst.category == QStringLiteral("tools") && src.category != QStringLiteral("tools")) dst.category = src.category;
    dst.fitsPhone = dst.fitsPhone || src.fitsPhone;
}

void mergeEntries(QList<Entry> &entries, const QHash<QString, QString> &sameApp)
{
    QHash<QString, int> byId;
    QList<Entry> merged;
    for (const Entry &e : entries) {
        const QString key = e.id.toLower();
        if (byId.contains(key)) {
            joinEntry(merged[byId.value(key)], e);
        } else {
            byId.insert(key, merged.size());
            merged.append(e);
        }
    }
    if (!sameApp.isEmpty()) {
        QSet<QString> seen;
        bool changed = true;
        while (changed) {
            changed = false;
            QHash<QString, int> idx;
            for (int i = 0; i < merged.size(); ++i) idx.insert(merged[i].id.toLower(), i);
            for (auto it = sameApp.constBegin(); it != sameApp.constEnd(); ++it) {
                const QString key = it.key();
                const int sep = key.indexOf(QLatin1Char('|'));
                if (sep < 0) continue;
                const QString a = key.left(sep).toLower();
                const QString b = key.mid(sep + 1).toLower();
                const QString norm = a < b ? a + QStringLiteral("|") + b : b + QStringLiteral("|") + a;
                if (seen.contains(norm)) continue;
                if (!idx.contains(a) || !idx.contains(b)) continue;
                const int ia = idx.value(a);
                const int ib = idx.value(b);
                if (ia == ib) continue;
                seen.insert(norm);
                joinEntry(merged[ia], merged[ib]);
                merged.removeAt(ib);
                changed = true;
                break;
            }
        }
    }
    for (Entry &e : merged) {
        std::stable_sort(e.versions.begin(), e.versions.end(), [](const Ver &a, const Ver &b) {
            if (a.source == b.source) return false;
            return a.source == QStringLiteral("flathub");
        });
    }
    entries = merged;
}

} // namespace Taos::Store::Indexer
