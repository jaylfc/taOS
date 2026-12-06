// SPDX-License-Identifier: AGPL-3.0-or-later
#include "assets.h"

#include <QDateTime>
#include <QDir>
#include <QHash>
#include <QFile>
#include <QFileInfo>

#include <algorithm>

using namespace Qt::StringLiterals;

namespace Taos::Game {

namespace {
const QString kRecord = u".provenance.json"_s;
struct Lic { const char *id; const char *label; const char *cls; };
const Lic kLicences[] = {
    {"own", "Your own work", "free"},
    {"CC0-1.0", "CC0", "free"},
    {"CC-BY-4.0", "CC BY 4.0", "free"},
    {"MIT", "MIT", "free"},
    {"Apache-2.0", "Apache 2.0", "free"},
    {"CC-BY-SA-4.0", "CC BY-SA 4.0", "share-alike"},
    {"GPL-3.0-or-later", "GPL 3.0 or later", "share-alike"},
    {"CC-BY-NC-4.0", "CC BY-NC 4.0", "non-commercial"},
    {"CC-BY-NC-SA-4.0", "CC BY-NC-SA 4.0", "non-commercial"},
    {"unknown", "No licence stated", "unknown"},
};
const Lic *find(const QString &licence)
{
    for (const Lic &l : kLicences)
        if (licence.compare(QLatin1String(l.id), Qt::CaseInsensitive) == 0)
            return &l;
    return nullptr;
}
// The file name an asset gets in the project: the slug of its base name plus its extension, lower case.
QString storedName(const QString &fileName)
{
    const QFileInfo fi(fileName);
    const QString ext = fi.suffix().toLower();
    return slugify(fi.completeBaseName()) + (ext.isEmpty() ? QString() : u'.' + ext);
}
QString numbered(const QString &name, int n)
{
    const int dot = name.lastIndexOf(u'.');
    return dot < 0 ? u"%1-%2"_s.arg(name).arg(n) : u"%1-%2%3"_s.arg(name.left(dot)).arg(n).arg(name.mid(dot));
}
} // namespace

QString licenceClass(const QString &licence)
{
    const Lic *l = find(licence);
    return l ? QString::fromLatin1(l->cls) : u"unknown"_s;
}

QString licenceLabel(const QString &licence)
{
    const Lic *l = find(licence);
    return l ? QString::fromLatin1(l->label) : (licence.isEmpty() ? u"No licence stated"_s : licence);
}

QString licenceMeaning(const QString &cls)
{
    if (cls == u"free"_s) return u"You can use this anywhere, including in games you share."_s;
    if (cls == u"share-alike"_s) return u"You can use this. A game you share with it must carry the same terms for its art."_s;
    if (cls == u"non-commercial"_s) return u"You can use this in free games only."_s;
    return u"Fine for your own use. Before you share the game, say what its licence is."_s;
}

QString assetKind(const QString &fileName)
{
    const QString e = QFileInfo(fileName).suffix().toLower();
    static const QStringList image = {u"png"_s, u"jpg"_s, u"jpeg"_s, u"webp"_s, u"svg"_s, u"bmp"_s, u"tga"_s, u"exr"_s, u"hdr"_s};
    static const QStringList model = {u"glb"_s, u"gltf"_s, u"obj"_s, u"fbx"_s, u"blend"_s, u"dae"_s};
    static const QStringList audio = {u"ogg"_s, u"wav"_s, u"mp3"_s, u"flac"_s};
    if (image.contains(e)) return u"image"_s;
    if (model.contains(e)) return u"model"_s;
    if (audio.contains(e)) return u"audio"_s;
    return u"other"_s;
}

QJsonArray knownLicences()
{
    QJsonArray out;
    for (const Lic &l : kLicences)
        out.append(QJsonObject{{u"id"_s, QString::fromLatin1(l.id)}, {u"label"_s, QString::fromLatin1(l.label)},
                               {u"class"_s, QString::fromLatin1(l.cls)}});
    return out;
}

QJsonArray AssetStore::list(const QString &projectId) const
{
    const QDir dir(m_projects->projectDir(projectId) + u"/assets"_s);
    QList<QJsonObject> rows;
    for (const QFileInfo &fi : dir.entryInfoList(QDir::Files, QDir::Name)) {
        if (fi.fileName().endsWith(kRecord))
            continue;
        const Outcome r = get(projectId, fi.fileName());
        if (r.ok)
            rows << r.value;
    }
    std::stable_sort(rows.begin(), rows.end(), [](const QJsonObject &a, const QJsonObject &b) {
        return a.value(u"added"_s).toString() > b.value(u"added"_s).toString();
    });
    QJsonArray out;
    for (const QJsonObject &o : std::as_const(rows))
        out.append(o);
    return out;
}

Outcome AssetStore::get(const QString &projectId, const QString &assetId) const
{
    if (assetId.isEmpty() || assetId.contains(u'/') || assetId.contains(u'\\') || assetId.startsWith(u'.') || assetId.endsWith(kRecord))
        return Outcome::fail(u"There is no asset called %1."_s.arg(assetId));
    const QString path = m_projects->projectDir(projectId) + u"/assets/"_s + assetId;
    const QFileInfo fi(path);
    if (!fi.isFile())
        return Outcome::fail(u"There is no asset called %1."_s.arg(assetId));
    bool ok = false;
    QJsonObject o = readJsonFile(path + kRecord, &ok, nullptr);
    o.insert(u"recorded"_s, ok);
    o.insert(u"id"_s, assetId);
    o.insert(u"file"_s, path);
    o.insert(u"kind"_s, assetKind(assetId));
    o.insert(u"bytes"_s, fi.size());
    if (!o.contains(u"name"_s))
        o.insert(u"name"_s, fi.completeBaseName());
    if (!ok) {
        // no record: said as unknown, with the file's own time, never a guess at a licence
        o.insert(u"licence"_s, u"unknown"_s);
        o.insert(u"source"_s, u"unknown"_s);
        o.insert(u"added"_s, fi.lastModified().toUTC().toString(Qt::ISODate));
    }
    const QString lic = o.value(u"licence"_s).toString();
    const QString cls = licenceClass(lic);
    o.insert(u"licenceClass"_s, cls);
    o.insert(u"licenceLabel"_s, licenceLabel(lic));
    o.insert(u"licenceMeaning"_s, licenceMeaning(cls));
    return Outcome::good(o);
}

Outcome AssetStore::import(const QString &projectId, const QString &filePath, const QJsonObject &provenance) const
{
    const Outcome proj = m_projects->get(projectId);
    if (!proj.ok)
        return proj;
    const QFileInfo src(filePath);
    if (!src.isFile())
        return Outcome::fail(u"The file %1 is not there."_s.arg(src.fileName()));
    const QString dir = m_projects->projectDir(projectId) + u"/assets"_s;
    if (!QDir().mkpath(dir))
        return Outcome::fail(u"The assets folder could not be made."_s);
    const QString base = storedName(src.fileName());
    QString id = base;
    for (int n = 2; QFile::exists(dir + u'/' + id); ++n)
        id = numbered(base, n);
    const QString dest = dir + u'/' + id;
    if (!QFile::copy(filePath, dest))
        return Outcome::fail(u"%1 could not be copied into the project."_s.arg(src.fileName()));
    // the pictures that show the asset (a turntable) are kept beside it
    QJsonArray pictures;
    int n = 0;
    for (const QJsonValue &v : provenance.value(u"pictures"_s).toArray()) {
        const QFileInfo pic(v.toString());
        const QString picDir = dir + u"/.pictures/"_s + id;
        const QString to = picDir + u"/%1.%2"_s.arg(n++).arg(pic.suffix().isEmpty() ? u"png"_s : pic.suffix().toLower());
        if (pic.isFile() && QDir().mkpath(picDir) && QFile::copy(pic.absoluteFilePath(), to))
            pictures.append(to);
    }
    QString licence = provenance.value(u"licence"_s).toString();
    if (licence.isEmpty())
        licence = u"unknown"_s;
    QJsonObject rec{{u"version"_s, 1}, {u"name"_s, provenance.value(u"name"_s).toString(src.completeBaseName())},
                    {u"original"_s, src.fileName()}, {u"licence"_s, licence},
                    {u"source"_s, provenance.value(u"source"_s).toString(u"imported"_s)}, {u"added"_s, isoNow()}};
    for (const QString &k : {u"author"_s, u"credit"_s, u"recipe"_s})
        if (provenance.contains(k))
            rec.insert(k, provenance.value(k));
    if (!pictures.isEmpty())
        rec.insert(u"pictures"_s, pictures);
    QString err;
    if (!writeJsonAtomic(dest + kRecord, rec, &err)) {
        // an asset with no record would read as "unknown licence": take the copy back and say what happened
        QFile::remove(dest);
        return Outcome::fail(u"The record for %1 could not be written (%2), so it was not added."_s.arg(src.fileName(), err));
    }
    return get(projectId, id);
}

QJsonObject AssetStore::licenceReport(const QString &projectId) const
{
    int total = 0;
    QHash<QString, int> by;
    QJsonArray blocking;
    for (const QJsonValue &v : list(projectId)) {
        const QJsonObject a = v.toObject();
        const QString cls = a.value(u"licenceClass"_s).toString();
        ++total;
        ++by[cls];
        if (cls == u"unknown"_s)
            blocking.append(a.value(u"name"_s));
    }
    return {{u"total"_s, total}, {u"free"_s, by.value(u"free"_s)}, {u"share-alike"_s, by.value(u"share-alike"_s)},
            {u"non-commercial"_s, by.value(u"non-commercial"_s)}, {u"unknown"_s, by.value(u"unknown"_s)},
            {u"blocking"_s, blocking}, {u"canShare"_s, blocking.isEmpty()}};
}

} // namespace Taos::Game
