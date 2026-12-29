// SPDX-License-Identifier: AGPL-3.0-or-later
#include "filesengine.h"

#include <QCollator>
#include <QCoreApplication>
#include <QDateTime>
#include <QJsonObject>
#include <QLocale>
#include <QtQml/qqml.h>
#include <algorithm>

#include "taosqt/api.h"

using namespace Qt::StringLiterals;

namespace Taos::FileParts {

namespace {
// A name the app will use: one path segment, nothing that climbs.
bool plainName(const QString &n)
{
    return !n.isEmpty() && n != "."_L1 && n != ".."_L1 && !n.contains(u'/') && !n.contains(QChar(0));
}

QString parentOf(const QString &path)
{
    const int slash = int(path.lastIndexOf(u'/'));
    return slash < 0 ? QString() : path.left(slash);
}

QString leafOf(const QString &path) { return path.mid(path.lastIndexOf(u'/') + 1); }

QString sizeText(double bytes)
{
    return bytes < 0 ? u"Unknown"_s : QLocale().formattedDataSize(qint64(bytes), 1, QLocale::DataSizeSIFormat);
}

QString dateText(double secs)
{
    if (secs <= 0)
        return u"Unknown"_s;
    const QDateTime when = QDateTime::fromSecsSinceEpoch(qint64(secs));
    const QDate today = QDate::currentDate();
    if (when.date() == today)
        return u"Today, "_s + QLocale().toString(when.time(), u"HH:mm"_s);
    return QLocale().toString(when.date(), when.date().year() == today.year() ? u"d MMM"_s : u"d MMM yyyy"_s);
}

QString glyphFor(const QString &name, bool dir)
{
    if (dir)
        return u"folder"_s;
    static const QStringList pictures{u"png"_s, u"jpg"_s, u"jpeg"_s, u"gif"_s, u"webp"_s, u"svg"_s, u"bmp"_s};
    return pictures.contains(name.section(u'.', -1).toLower()) ? u"image"_s : u"file"_s;
}
} // namespace

FilesEngine::FilesEngine(QObject *parent)
    : QObject(parent),
      m_rows({u"name"_s, u"path"_s, u"isDir"_s, u"size"_s, u"modified"_s, u"sizeText"_s, u"dateText"_s, u"glyph"_s,
              u"isLink"_s, u"hidden"_s}, u"path"_s)
{
}

void FilesEngine::registerTypes()
{
    qmlRegisterType<FilesEngine>("Taos.FileParts", 1, 0, "FilesEngine");
}

Taos::Client *FilesEngine::client() const { return m_client ? m_client.data() : Taos::defaultClient(); }

void FilesEngine::setState(const QString &s, const QString &err)
{
    if (s == m_state && err == m_error)
        return;
    m_state = s;
    m_error = err;
    Q_EMIT stateChanged();
}

void FilesEngine::setLive(bool on)
{
    if (on == m_live)
        return;
    m_live = on;
    Q_EMIT liveChanged();
}

void FilesEngine::setStats(const QString &s)
{
    if (s == m_stats)
        return;
    m_stats = s;
    Q_EMIT statsChanged();
}

void FilesEngine::say(const QString &text)
{
    m_notice = text;
    Q_EMIT noticeChanged();   // also when the words are the same: they are announced again
}

void FilesEngine::setLocation(const QString &location)
{
    if (location == m_location)
        return;
    const bool another = !m_location.isEmpty();
    m_location = location;
    if (another) {   // nothing of the last place follows
        m_pending.clear();
        m_args.clear();
    }
    setStats({});
    say({});
    Q_EMIT locationChanged();
    enter(another ? QString() : m_path, {});
}

void FilesEngine::setActive(bool on)
{
    if (on == m_active)
        return;
    m_active = on;
    Q_EMIT activeChanged();
    if (on)
        load();
    else
        unwatch();
}

/// Show `path`, forgetting the rows of the folder before.
void FilesEngine::enter(const QString &path, const QString &select)
{
    ++m_gen;
    unwatch();
    m_path = path;
    m_entries = {};
    m_selected = select;
    m_framed = false;
    m_rows.setRows({});
    Q_EMIT pathChanged();
    Q_EMIT rowsChanged();
    Q_EMIT selectionChanged();
    setState(u"loading"_s);
    load();
}

void FilesEngine::openFolder(const QString &path)
{
    QStringList parts;
    for (const QString &p : path.split(u'/', Qt::SkipEmptyParts)) {
        if (!plainName(p))
            return;
        parts << p;
    }
    m_args.clear();
    say({});
    enter(parts.join(u'/'), {});
}

void FilesEngine::up()
{
    if (m_path.isEmpty())
        return;
    m_args.clear();
    say({});
    // the folder just left is selected: the person is back where they were
    enter(parentOf(m_path), leafOf(m_path));
}

void FilesEngine::refresh()
{
    if (m_rows.rowCount() == 0)
        setState(u"loading"_s);
    unwatch();
    m_framed = false;
    load();
}

void FilesEngine::load()
{
    if (!m_active || m_location.isEmpty() || !client())
        return;
    m_framed = false;
    watch();
    list();
    fetchStats();
}

void FilesEngine::list()
{
    const int gen = m_gen;
    Taos::Files(client()).list(m_location, m_path)->then(this, [this, gen](const Taos::Result &r) {
        if (gen != m_gen || !m_active)
            return;
        if (r.ok()) {
            if (!m_framed)
                apply(r.value.toArray());
            return;
        }
        if (r.error.kind() == Taos::Error::Forbidden || (r.error.kind() == Taos::Error::NotFound && m_path.isEmpty())) {
            unwatch();
            m_entries = {};
            showRows();
            setState(u"refused"_s, u"You do not have access to these files."_s);
        } else if (r.error.kind() == Taos::Error::NotFound) {
            vanished();
        } else if (m_state != u"ready"_s) {
            setState(u"error"_s, r.error.userMessage());
        } else {
            say(u"The folder could not be listed again. What you see may be out of date."_s);
        }
    });
}

void FilesEngine::watch()
{
    unwatch();
    QJsonObject query;
    if (!m_path.isEmpty())
        query.insert(u"path"_s, m_path);
    const int gen = m_gen;
    m_stream = client()->openStream(Taos::Files::watchPath(m_location), query, this);
    connect(m_stream, &Taos::EventStream::eventReceived, this,
            [this, gen](const QString &event, const QString &, const QJsonValue &data) {
                if (gen != m_gen)
                    return;
                if (event == "error"_L1) {
                    // stop first: the stream would reconnect and hear it again
                    unwatch();
                    if (m_path.isEmpty())
                        list();
                    else
                        vanished();
                } else if (data.isArray()) {
                    m_framed = true;
                    setLive(true);
                    apply(data.toArray());
                }
            });
    connect(m_stream, &Taos::EventStream::stateChanged, this, [this, gen](Taos::EventStream::State s) {
        if (gen != m_gen)
            return;
        if (s == Taos::EventStream::Reconnecting) {
            m_dropped = true;
            setLive(false);
        } else if (s == Taos::EventStream::Live) {
            setLive(true);
            if (m_dropped) {
                m_dropped = false;
                m_framed = false;
                list();
            }
        }
    });
    m_stream->start();
}

void FilesEngine::unwatch()
{
    if (m_stream) {
        m_stream->disconnect(this);
        m_stream->stop();
        m_stream->deleteLater();   // it may be the sender of the frame being handled
        m_stream = nullptr;
    }
    m_dropped = false;
    setLive(false);
}

void FilesEngine::vanished()
{
    if (m_gone.isEmpty())   // the folder the person was in, not one of its parents
        m_gone = leafOf(m_path);
    const QString parent = parentOf(m_path);
    say(u"The folder \u201c%1\u201d is no longer there."_s.arg(m_gone));
    enter(parent, {});   // if the parent is gone too, this goes up again
}

void FilesEngine::apply(const QJsonArray &rows)
{
    QJsonArray out;
    for (const QJsonValue &v : rows) {
        const QJsonObject o = v.toObject();
        const QString name = o.value(u"name"_s).toString();
        if (!plainName(name))
            continue;
        const bool dir = o.value(u"is_dir"_s).toBool();
        const double size = o.value(u"size"_s).toDouble(-1);
        const double modified = o.value(u"modified"_s).toDouble(0);
        out.append(QJsonObject{{u"name"_s, name},
                               {u"path"_s, m_path.isEmpty() ? name : m_path + u'/' + name},
                               {u"isDir"_s, dir},
                               {u"size"_s, size},
                               {u"modified"_s, modified},
                               {u"sizeText"_s, dir ? QString() : sizeText(size)},
                               {u"dateText"_s, dateText(modified)},
                               {u"glyph"_s, glyphFor(name, dir)},
                               {u"isLink"_s, o.value(u"is_link"_s).toBool()},
                               {u"hidden"_s, name.startsWith(u'.')}});
    }
    const bool changed = out != m_entries;
    m_entries = out;
    showRows();
    m_gone.clear();
    setState(u"ready"_s);
    if (changed)
        fetchStats();
    openPending();
}

void FilesEngine::showRows()
{
    QList<QJsonObject> sorted;
    for (const QJsonValue &v : std::as_const(m_entries))
        sorted << v.toObject();
    QCollator words;
    words.setNumericMode(true);
    words.setCaseSensitivity(Qt::CaseInsensitive);
    std::stable_sort(sorted.begin(), sorted.end(), [&](const QJsonObject &a, const QJsonObject &b) {
        const bool da = a.value(u"isDir"_s).toBool(), db = b.value(u"isDir"_s).toBool();
        if (da != db)
            return da;
        // size and date run largest and newest first while `ascending`: what people look for
        if (m_sortKey != u"name"_s) {
            const QString k = m_sortKey == u"size"_s ? u"size"_s : u"modified"_s;
            const double x = a.value(k).toDouble(), y = b.value(k).toDouble();
            if (x != y)
                return m_ascending ? x > y : x < y;
        }
        const int c = words.compare(a.value(u"name"_s).toString(), b.value(u"name"_s).toString());
        return m_sortKey == u"name"_s && !m_ascending ? c > 0 : c < 0;
    });
    QJsonArray out;
    for (const QJsonObject &o : std::as_const(sorted))
        out.append(o);
    m_rows.setRows(out);
    Q_EMIT rowsChanged();
    // a selected file that is gone is not selected any more
    if (!m_selected.isEmpty() && selectedRow() < 0 && !m_entries.isEmpty())
        m_selected.clear();
    Q_EMIT selectionChanged();
}

QStringList FilesEngine::names() const
{
    QStringList out;
    for (int i = 0; i < m_rows.rowCount(); ++i)
        out << m_rows.row(i).value(u"name"_s).toString();
    return out;
}

int FilesEngine::selectedRow() const
{
    for (int i = 0; i < m_rows.rowCount(); ++i)
        if (m_rows.row(i).value(u"name"_s).toString() == m_selected)
            return i;
    return -1;
}

QVariantMap FilesEngine::selected() const { return m_rows.get(selectedRow()); }

void FilesEngine::select(const QString &name)
{
    if (name == m_selected)
        return;
    m_selected = name;
    Q_EMIT selectionChanged();
}

void FilesEngine::moveSelection(int by)
{
    const int n = m_rows.rowCount();
    if (n == 0)
        return;
    const int at = selectedRow();
    const int next = at < 0 ? (by > 0 ? 0 : n - 1) : int(std::clamp<qint64>(qint64(at) + by, 0, n - 1));
    select(m_rows.row(next).value(u"name"_s).toString());
}

void FilesEngine::sortBy(const QString &key)
{
    if (key != u"name"_s && key != u"size"_s && key != u"date"_s)
        return;
    m_ascending = key == m_sortKey ? !m_ascending : true;
    m_sortKey = key;
    Q_EMIT sortChanged();
    showRows();
}

QVariantList FilesEngine::crumbs() const
{
    QVariantList out{QVariantMap{{u"name"_s, u"Files"_s}, {u"path"_s, QString()}}};
    QString at;
    for (const QString &p : m_path.split(u'/', Qt::SkipEmptyParts)) {
        at = at.isEmpty() ? p : at + u'/' + p;
        out << QVariantMap{{u"name"_s, p}, {u"path"_s, at}};
    }
    return out;
}

void FilesEngine::fetchStats()
{
    if (!m_active || m_location.isEmpty() || !client())
        return;
    const QString location = m_location;
    Taos::Files(client()).stats(location)->then(this, [this, location](const Taos::Result &r) {
        if (location != m_location)
            return;
        const QJsonObject o = r.value.toObject();
        if (!r.ok() || !o.value(u"total_files"_s).isDouble() || !o.value(u"total_size"_s).isDouble()) {
            QString noun = m_placeName.section(u' ', -1);   // "this project" -> "Project size unknown"
            if (!noun.isEmpty())
                noun[0] = noun.at(0).toUpper();
            setStats(u"%1 size unknown"_s.arg(noun));
            return;
        }
        const int n = o.value(u"total_files"_s).toInt();
        setStats(u"%1 in %2, %3"_s.arg(n == 1 ? u"1 file"_s : u"%1 files"_s.arg(n), m_placeName,
                                       sizeText(o.value(u"total_size"_s).toDouble())));
    });
}

void FilesEngine::takeArguments(const QStringList &args)
{
    if (args == m_args)
        return;
    m_args = args;
    QString file;
    for (int i = 0; i < args.size(); ++i) {
        if (args.at(i) == "--file"_L1 && i + 1 < args.size())
            file = args.at(i + 1);
        else if (args.at(i).startsWith("--file="_L1))
            file = args.at(i).mid(7);
    }
    QStringList parts;
    for (const QString &p : file.split(u'/', Qt::SkipEmptyParts)) {
        if (!plainName(p))
            return;
        parts << p;
    }
    if (parts.isEmpty())
        return;
    m_pending = parts.join(u'/');
    if (parentOf(m_pending) == m_path && m_state == u"ready"_s)
        openPending();
    else
        enter(parentOf(m_pending), leafOf(m_pending));
}

void FilesEngine::openPending()
{
    if (m_pending.isEmpty() || parentOf(m_pending) != m_path)
        return;
    const QString name = leafOf(m_pending);
    m_pending.clear();
    m_selected = name;
    if (selectedRow() < 0) {
        m_selected.clear();
        say(u"There is no file called \u201c%1\u201d here."_s.arg(name));
    } else {
        Q_EMIT openWanted(selected());
    }
    Q_EMIT selectionChanged();
}

} // namespace Taos::FileParts

namespace {
void registerFilesTypes() { Taos::FileParts::FilesEngine::registerTypes(); }
}
Q_COREAPP_STARTUP_FUNCTION(registerFilesTypes)
