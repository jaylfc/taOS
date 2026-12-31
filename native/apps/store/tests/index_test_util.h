// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// A made-up computer with catalogues in a temporary folder. SysIndex starts the real build program on them.
#include "systemapps/sysindex.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QtTest>

#include <memory>

namespace IndexTest {

using namespace Qt::StringLiterals;
using Taos::Store::SysApp;
using Taos::Store::SysIndex;

inline QByteArray read(const QString &path)
{
    QFile f(path);
    return f.open(QIODevice::ReadOnly) ? f.readAll() : QByteArray();
}

inline void write(const QString &path, const QByteArray &data)
{
    QDir().mkpath(QFileInfo(path).absolutePath());
    QFile f(path);
    if (!f.open(QIODevice::WriteOnly | QIODevice::Truncate) || f.write(data) != data.size()) qFatal("cannot write %s", qPrintable(path));
}

inline QByteArray data(const QString &name) { return read(QStringLiteral(TAOS_STORE_DIR "/tests/data/") + name); }

inline void script(const QString &path, const QByteArray &body)
{
    write(path, "#!/bin/sh\n" + body);
    QFile::setPermissions(path, QFile::ReadOwner | QFile::WriteOwner | QFile::ExeOwner);
}

inline QByteArray component(const QByteArray &id, const QByteArray &name, const QByteArray &more = {})
{
    return "<component type=\"desktop-application\"><id>" + id + "</id><name>" + name + "</name>" + more + "</component>\n";
}

inline QByteArray catalogue(const QByteArray &components)
{
    return "<?xml version=\"1.0\" encoding=\"utf-8\"?>\n<components version=\"0.8\">\n" + components + "</components>\n";
}

struct Computer {
    QTemporaryDir dir;

    QString flatpak() const { return dir.filePath(u"flatpak"_s); }
    QString lists() const { return dir.filePath(u"lists"_s); }
    QString flathubFile() const { return flatpak() + u"/appstream/flathub/x86_64/active/appstream.xml"_s; }
    QString debianFile() const { return lists() + u"/x_main_dep11_Components-amd64.yml"_s; }
    QString index() const { return dir.filePath(u"cache/store/index-v1.sqlite"_s); }

    void setUp(SysIndex &idx, const QString &indexer = QStringLiteral(TAOS_STORE_INDEXER)) const
    {
        idx.setIndexPath(index());
        idx.setRoots({flatpak()}, {lists()});
        idx.setIndexer(indexer);
    }

    // An indexer that notes each start, then does `then`.
    QString countingIndexer(const QByteArray &then) const
    {
        const QString path = dir.filePath(u"indexer.sh"_s);
        script(path, "echo start >> '" + QFile::encodeName(dir.filePath(u"starts"_s)) + "'\n" + then + "\n");
        return path;
    }
    int starts() const { return int(read(dir.filePath(u"starts"_s)).count('\n')); }
};

inline bool building(const SysIndex &idx)
{
    return idx.state(u"flathub"_s) == SysIndex::Building || idx.state(u"debian"_s) == SysIndex::Building;
}

// One refresh, until nothing is being built any more.
inline bool refreshed(SysIndex &idx)
{
    QSignalSpy changed(&idx, &SysIndex::stateChanged);
    idx.refresh();
    return QTest::qWaitFor([&] { return !changed.isEmpty() && !building(idx); }, 20000);
}

inline QList<SysApp> search(SysIndex &idx, const QString &text, const QString &category = {}, int limit = 100, int offset = 0)
{
    QSignalSpy answers(&idx, &SysIndex::found);
    const quint64 number = idx.search(text, category, limit, offset);
    if (!QTest::qWaitFor([&] { return !answers.isEmpty(); }, 10000)) qFatal("a search got no answer");
    if (answers.size() != 1 || answers.first().at(0).toULongLong() != number) qFatal("the answer belongs to another search");
    return answers.first().at(1).value<QList<SysApp>>();
}

inline SysApp byId(SysIndex &idx, const QString &id)
{
    QSignalSpy answers(&idx, &SysIndex::appFound);
    idx.byId(id);
    if (!QTest::qWaitFor([&] { return !answers.isEmpty(); }, 10000)) qFatal("byId got no answer");
    return answers.first().at(1).value<SysApp>();
}

inline QStringList names(const QList<SysApp> &apps)
{
    QStringList out;
    for (const SysApp &a : apps) out << a.name;
    return out;
}

} // namespace IndexTest
