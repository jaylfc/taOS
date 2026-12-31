// SPDX-License-Identifier: AGPL-3.0-or-later
#include "defaultapps.h"

#include <QCollator>
#include <QDir>
#include <QFileInfo>
#include <QProcess>
#include <QSaveFile>

#include "desktopentry.h"
#include "mimeapps.h"

using namespace Qt::StringLiterals;

namespace TaosSettings {
namespace {

struct Row { QString id; QStringList types; };   // the first type is the main one

const QList<Row> &table()
{
    static const QList<Row> rows{
        {u"browser"_s, {u"x-scheme-handler/https"_s, u"x-scheme-handler/http"_s, u"text/html"_s, u"application/xhtml+xml"_s}},
        {u"mail"_s, {u"x-scheme-handler/mailto"_s, u"message/rfc822"_s}},
        {u"folders"_s, {u"inode/directory"_s}},
        {u"text"_s, {u"text/plain"_s, u"text/markdown"_s}},
        {u"pictures"_s, {u"image/png"_s, u"image/jpeg"_s, u"image/gif"_s, u"image/webp"_s, u"image/bmp"_s, u"image/tiff"_s,
                         u"image/svg+xml"_s, u"image/heic"_s, u"image/avif"_s}},
        {u"pdf"_s, {u"application/pdf"_s}},
        {u"videos"_s, {u"video/mp4"_s, u"video/webm"_s, u"video/x-matroska"_s, u"video/x-msvideo"_s, u"video/quicktime"_s,
                       u"video/mpeg"_s, u"video/ogg"_s}},
        {u"music"_s, {u"audio/mpeg"_s, u"audio/flac"_s, u"audio/ogg"_s, u"audio/wav"_s, u"audio/x-wav"_s, u"audio/mp4"_s,
                      u"audio/aac"_s, u"audio/opus"_s}},
    };
    return rows;
}

QString opens(const QString &type)
{
    const QVector<MimeApp> apps = MimeApps::forExactType(type);
    return apps.isEmpty() ? QString() : apps.first().id;
}

// Where a link in the person's folder leads, also when nothing is there yet: the link itself stays.
QString behindLinks(QString path)
{
    for (int i = 0; i < 16 && QFileInfo(path).isSymLink(); ++i)
        path = QFileInfo(path).symLinkTarget();
    return path;
}

QByteArray withoutEol(QByteArray line)
{
    while (line.endsWith('\n') || line.endsWith('\r'))
        line.chop(1);
    return line;
}

}  // namespace

QByteArray DefaultApps::withDefault(const QByteArray &text, const QByteArrayList &types, const QByteArray &app, bool onlyListed)
{
    QByteArrayList lines;                       // each with its own line end, as it stands in the file
    for (qsizetype at = 0; at < text.size();) {
        const qsizetype nl = text.indexOf('\n', at);
        const qsizetype end = nl < 0 ? text.size() : nl + 1;
        lines << text.mid(at, end - at);
        at = end;
    }
    const QByteArray eol = !lines.isEmpty() && lines.first().endsWith("\r\n") ? "\r\n" : "\n";
    const auto insertAfter = [&](qsizetype i, const QByteArray &words) {
        const bool open = i >= 0 && !lines.at(i).endsWith('\n');   // the file's last line, without a line end
        if (open)
            lines[i] += eol;
        lines.insert(i + 1, open ? words : words + eol);
    };
    for (const QByteArray &type : types) {
        QByteArray section;
        QByteArrayList ids{app};
        qsizetype line = -1, last = -1;         // this type's line, and the last used line of the section
        for (qsizetype i = 0; i < lines.size(); ++i) {
            const QByteArray words = lines.at(i).trimmed();
            const bool defaults = section == "[Default Applications]";
            if (words.startsWith('[')) {
                section = words;
                if (section == "[Default Applications]" && last < 0)
                    last = i;
                continue;
            }
            if (words.isEmpty())
                continue;
            const qsizetype eq = words.indexOf('=');
            const bool mine = !words.startsWith('#') && eq > 0 && words.left(eq).trimmed() == type;
            if (mine && (defaults || section == "[Removed Associations]")) {
                QByteArrayList named;
                for (const QByteArray &id : words.mid(eq + 1).split(';'))
                    if (const QByteArray one = id.trimmed(); !one.isEmpty() && one != app)
                        named << one;
                if (!defaults && !named.isEmpty())
                    lines[i] = type + '=' + named.join(';') + ';' + lines.at(i).mid(withoutEol(lines.at(i)).size());
                if (defaults)
                    for (const QByteArray &id : std::as_const(named))
                        if (!ids.contains(id))
                            ids << id;
                if (defaults ? line >= 0 : named.isEmpty()) {
                    lines.removeAt(i--);        // a second line of this type, or a removal that is empty now
                    continue;
                }
                if (defaults)
                    line = i;
            }
            if (defaults)
                last = i;
        }
        const QByteArray words = type + '=' + ids.join(';') + ';';
        if (line >= 0) {
            lines[line] = words + lines.at(line).mid(withoutEol(lines.at(line)).size());
        } else if (!onlyListed) {
            if (last < 0) {
                if (!lines.isEmpty() && !lines.last().trimmed().isEmpty())
                    insertAfter(lines.size() - 1, QByteArray());
                insertAfter(lines.size() - 1, "[Default Applications]");
                last = lines.size() - 1;
            }
            insertAfter(last, words);
        }
    }
    return lines.join();
}

DefaultApps::DefaultApps(bool watch, QObject *parent) : QObject(parent)
{
    m_quiet.setSingleShot(true);
    m_quiet.setInterval(300);
    if (watch) {
        connect(&m_quiet, &QTimer::timeout, this, [this] { rewatch(); reload(); });
        connect(&m_watcher, &QFileSystemWatcher::fileChanged, &m_quiet, qOverload<>(&QTimer::start));
        connect(&m_watcher, &QFileSystemWatcher::directoryChanged, &m_quiet, qOverload<>(&QTimer::start));
        rewatch();
    }
    reload();
}

void DefaultApps::rewatch()
{
    QStringList want;
    const auto add = [&](const QString &path) {
        if (!want.contains(path))
            want << path;
    };
    QStringList folders = Desktop::defaultDirs();
    for (const QString &list : MimeApps::lists()) {
        folders << QFileInfo(list).path();
        if (QFileInfo::exists(list))
            add(list);
    }
    for (QString folder : std::as_const(folders)) {
        while (!QFileInfo::exists(folder) && folder != QFileInfo(folder).path())
            folder = QFileInfo(folder).path();  // not there yet: the folder it will appear in
        add(folder);
    }
    const QStringList had = m_watcher.files() + m_watcher.directories();
    if (!had.isEmpty())
        m_watcher.removePaths(had);
    m_watcher.addPaths(want);
}

void DefaultApps::reload()
{
    DesktopIndex installed;
    installed.scan(Desktop::defaultDirs());
    QCollator order;
    order.setCaseSensitivity(Qt::CaseInsensitive);
    m_rows.clear();
    for (const Row &row : table()) {
        const QString id = opens(row.types.first());
        const DesktopEntry *now = id.isEmpty() ? nullptr : installed.byId(id.chopped(8));
        bool mixed = false;
        if (now)
            for (const QString &type : row.types) {
                const QString other = opens(type);
                mixed = mixed || (now->mimeTypes.contains(type) && !other.isEmpty() && other != id);
            }
        QList<const DesktopEntry *> apps;
        for (const DesktopEntry &e : installed.all())
            if (!e.hidden && !e.noDisplay && e.mimeTypes.contains(row.types.first()))
                apps << &e;
        std::sort(apps.begin(), apps.end(), [&](auto *a, auto *b) { return order.compare(a->name, b->name) < 0; });
        QVariantList choices;
        for (const DesktopEntry *e : std::as_const(apps))
            choices << QVariantMap{{u"id"_s, QString(e->id + u".desktop"_s)}, {u"name"_s, e->name}};
        m_rows << QVariantMap{{u"id"_s, row.id}, {u"currentId"_s, now ? id : QString()},
                              {u"currentName"_s, now ? now->name : QString()}, {u"mixed"_s, mixed}, {u"choices"_s, choices}};
    }
    emit changed();
}

bool DefaultApps::choose(const QString &rowId, const QString &appId)
{
    m_error.clear();
    DesktopIndex installed;
    installed.scan(Desktop::defaultDirs());
    const DesktopEntry *app = appId.endsWith(u".desktop") ? installed.byId(appId.chopped(8)) : nullptr;
    QByteArrayList types;
    for (const Row &row : table())
        if (row.id == rowId && app)
            for (const QString &type : row.types)
                if (app->mimeTypes.contains(type))
                    types << type.toUtf8();
    if (types.isEmpty())
        m_error = tr("That app is not installed any more.");
    const QString home = QFileInfo(MimeApps::lists().first()).path();   // the person's own folder comes first
    const QStringList desktops = MimeApps::desktopNames();
    for (qsizetype i = 0; i <= desktops.size() && m_error.isEmpty(); ++i) {
        // the list of the desktop itself wins over the common one: a line there has to follow the choice too
        const bool common = i == desktops.size();
        const QString path = behindLinks(home + u'/' + (common ? QString() : desktops.at(i) + u'-') + u"mimeapps.list"_s);
        QFile old(path);
        const bool there = old.exists();
        if (!there && !common)
            continue;
        QByteArray before;
        bool ok = !there || old.open(QIODevice::ReadOnly);
        if (ok && there) {
            before = old.readAll();
            ok = old.error() == QFileDevice::NoError;
        }
        const QByteArray after = withDefault(before, types, appId.toUtf8(), !common);
        if (ok && after == before)
            continue;
        if (ok) {
            QDir().mkpath(QFileInfo(path).path());
            QSaveFile out(path);
            ok = out.open(QIODevice::WriteOnly) && out.write(after) == after.size() && out.commit();
        }
        if (!ok)
            m_error = tr("The choice could not be saved in %1.").arg(path);
    }
    reload();
    return m_error.isEmpty();
}

void DefaultApps::openStore()
{
    m_error = QProcess::startDetached(u"taos-store"_s, {}) ? QString() : tr("The Store could not be opened.");
    emit changed();
}

}  // namespace TaosSettings
