// SPDX-License-Identifier: AGPL-3.0-or-later
// taos-store-index: reads the catalogues of Flathub and Debian and writes the Store's search index.
// A catalogue that cannot be read to its end stops the run: the index of before stays.
#include "cataloguefiles.h"
#include "indexer.h"

#include <QCommandLineParser>
#include <QCoreApplication>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QLockFile>
#include <QSet>

#include <cstdio>
#include <sys/stat.h>
#include <unistd.h>

using namespace Qt::StringLiterals;
using namespace Taos::Store;
using namespace Taos::Store::Indexer;

namespace {

constexpr int kWaitForOtherMs = 120000;

int stop(int code, const QString &what)
{
    fprintf(stderr, "taos-store-index: %s\n", qPrintable(what));
    return code;
}

QString read(const CatalogueFiles &files, QList<Entry> &entries, int &broken)
{
    for (const QString &path : files.flathub + files.debian) {
        QString error;
        const QByteArray data = gunzipFile(path, &error);
        if (!error.isEmpty()) return path + u": "_s + error;
        const ParseResult r = files.flathub.contains(path)
            ? parseFlathubXml(data, QFileInfo(path).absolutePath() + u"/icons"_s)
            : parseDebianYaml(data);
        if (r.fatal) return path + u": not a whole catalogue"_s;
        entries += r.entries;
        broken += r.broken;
    }
    return entries.isEmpty() ? u"no program found in the catalogues"_s : QString();
}

} // namespace

int main(int argc, char *argv[])
{
    umask(077);
    QCoreApplication app(argc, argv);
    QCommandLineParser p;
    p.addOptions({{u"flatpak"_s, u"A Flatpak folder"_s, u"folder"_s},
                  {u"debian"_s, u"A folder with Debian's catalogue files"_s, u"folder"_s},
                  {u"flathub-file"_s, u"One Flathub catalogue"_s, u"file"_s},
                  {u"debian-file"_s, u"One Debian catalogue"_s, u"file"_s},
                  {u"out"_s, u"The index to write"_s, u"file"_s},
                  {u"same-app"_s, u"Pairs of ids that are one program"_s, u"file"_s, u":/taos-store-index/same-app.json"_s},
                  {u"own-ids"_s, u"Programs that taOS offers itself"_s, u"file"_s, u":/taos-store-index/own-ids.json"_s}});
    p.addHelpOption();
    p.process(app);
    const QString out = p.value(u"out"_s);
    if (out.isEmpty()) return stop(2, u"--out is missing"_s);

    CatalogueFiles files = findCatalogues(p.values(u"flatpak"_s), p.values(u"debian"_s));
    files.flathub += p.values(u"flathub-file"_s);
    files.debian += p.values(u"debian-file"_s);
    const QDir folder = QFileInfo(out).absoluteDir();
    if (!folder.mkpath(u"."_s)) return stop(3, u"cannot create "_s + folder.path());

    // Two Stores may start at once: the second waits and then builds from what is there by then.
    QLockFile lock(out + u".lock"_s);
    lock.setStaleLockTime(kWaitForOtherMs * 5);
    if (!lock.tryLock(kWaitForOtherMs)) return stop(3, u"another run holds the index"_s);
    const QString half = out + u".new"_s;
    QFile::remove(half);   // of a run that was cut off

    const QByteArray inputs = fingerprint(files);   // before reading: a file that changes now is seen by the next look
    QList<Entry> entries;
    int broken = 0;
    if (const QString error = read(files, entries, broken); !error.isEmpty()) return stop(3, error);

    const QSet<QString> own = loadOwnIds(p.value(u"own-ids"_s));
    entries.removeIf([&own](const Entry &e) { return own.contains(e.id.toLower()); });
    mergeEntries(entries, loadSameApp(p.value(u"same-app"_s)));

    QString error = writeIndex(half, entries, {{u"inputs"_s, QString::fromLatin1(inputs.toHex())},
                                               {u"broken"_s, QString::number(broken)}});
    if (error.isEmpty() && ::rename(QFile::encodeName(half).constData(), QFile::encodeName(out).constData()) != 0)
        error = u"cannot replace "_s + out;
    if (error.isEmpty()) return 0;
    QFile::remove(half);
    return stop(3, error);
}
