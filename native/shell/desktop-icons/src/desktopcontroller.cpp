// SPDX-License-Identifier: AGPL-3.0-or-later
#include "desktopcontroller.h"

#include <QClipboard>
#include <QDateTime>
#include <QDir>
#include <QFileInfo>
#include <QGuiApplication>
#include <QLocale>
#include <QMimeData>
#include <QUrl>

#include "desktopmenu.h"
#include "desktopmodel.h"
#include "fileops.h"

DesktopController::DesktopController(const Options &o, QObject *parent)
    : QObject(parent), m_settings(o.settingsPath, o.watch), m_view(o.viewPath, o.watch) {
    // the shared desktop view (icons or overview board): the overview hides this layer entirely
    connect(&m_view, &DesktopView::modeChanged, this, &DesktopController::settingsChanged);
    m_debounce.setSingleShot(true);
    m_debounce.setInterval(150);   // a burst of file events (a copy, an unpack) becomes one refresh
    connect(&m_debounce, &QTimer::timeout, this, &DesktopController::refresh);
    connect(&m_settings, &LiveIconSettings::changed, this, [this] {
        m_items = DesktopItems::scan(settings());   // Home/Trash visibility and the sort live in the settings
        emit itemsChanged();
        emit settingsChanged();
    });
    if (o.watch) {
        auto *icons = new taos::IconWatch({}, this);
        connect(icons, &taos::IconWatch::changed, this, [this] {
            for (DesktopModel *m : std::as_const(m_models)) m->refreshIcons();
            emit iconsChanged();
        });
        connect(&m_watch, &QFileSystemWatcher::directoryChanged, this, [this] { m_debounce.start(); });
        connect(&m_watch, &QFileSystemWatcher::fileChanged, this, [this] { m_debounce.start(); });
    }
    m_items = DesktopItems::scan(settings());
    if (o.watch) rewatch();
}

void DesktopController::rewatch() {
    const QStringList want{DesktopItems::desktopDir(), DesktopItems::trashDir(), DesktopItems::trashDir() + QStringLiteral("/files")};
    for (const QString &d : want)
        if (QFileInfo(d).isDir() && !m_watch.directories().contains(d)) m_watch.addPath(d);
}

void DesktopController::refresh() {
    rewatch();   // the trash folder may have appeared with the first trashed file
    m_items = DesktopItems::scan(settings());
    emit itemsChanged();
}

void DesktopController::addModel(DesktopModel *m) { if (!m_models.contains(m)) m_models << m; }
void DesktopController::removeModel(DesktopModel *m) { m_models.removeAll(m); }

DesktopModel *DesktopController::primaryModel() const {
    for (DesktopModel *m : m_models) if (m->primary()) return m;
    return m_models.isEmpty() ? nullptr : m_models.first();
}

bool DesktopController::savePositions(const QString &output, const QHash<QString, QPoint> &cells, QString *error) {
    return m_settings.update([&](IconSettings *s) { s->positions.insert(output, cells); }, error);
}

QVariantList DesktopController::menuRows(const QStringList &keys) const {
    return DesktopMenu::rows(m_items, keys, settings(), pasteCount()).toVariantList();
}

QStringList DesktopController::pastePaths() const {
    QStringList out;
    if (!qobject_cast<QGuiApplication *>(QCoreApplication::instance())) return out;
    const QMimeData *md = QGuiApplication::clipboard()->mimeData();
    if (!md || !md->hasUrls()) return out;
    for (const QUrl &u : md->urls()) if (u.isLocalFile() && QFileInfo::exists(u.toLocalFile())) out << u.toLocalFile();
    return out;
}

int DesktopController::pasteCount() const { return pastePaths().size(); }

void DesktopController::runRow(const QString &id, const QStringList &keys) {
    const DesktopMenu::Result r = DesktopMenu::run(id, keys, m_items, &m_settings, pastePaths());
    if (!r.ok) { emit errorRaised(r.error); return; }
    if (!r.created.isEmpty()) {
        if (DesktopModel *m = primaryModel()) {
            if (m->output() == m_menuOutput) m->reserveCell(r.created, m_menuPoint.x(), m_menuPoint.y());
        }
        refresh();   // show it now, not after the watcher's debounce, so renaming can start on it
        emit selectRequested(r.created);
        emit renameRequested(r.created);
        return;
    }
    if (r.ui.startsWith(u"rename:")) emit renameRequested(r.ui.mid(7));
    else if (r.ui.startsWith(u"properties:")) emit propertiesRequested(m_menuOutput, r.ui.mid(11));
    else if (r.ui == u"copy") copy(keys);
    else if (!r.ui.isEmpty()) emit errorRaised(tr("The clipboard has no files to paste."));
    refresh();
}

void DesktopController::open(const QStringList &keys) { runRow(QStringLiteral("file.open"), keys); }
void DesktopController::trash(const QStringList &keys) {
    QStringList k;
    for (const QString &key : keys) if (key != u"home" && key != u"trash") k << key;   // Delete on Home/Trash does nothing
    if (!k.isEmpty()) runRow(QStringLiteral("file.trash"), k);
}

QString DesktopController::rename(const QString &key, const QString &newName) {
    const int i = DesktopItems::find(m_items, key);
    if (i < 0) return tr("That item is no longer on the desktop.");
    const DesktopItem it = m_items.at(i);
    if (it.kind == u"home" || it.kind == u"trash") return tr("%1 cannot be renamed.").arg(it.name);
    QString newPath, err;
    if (!FileOps::rename(it.path, newName, &newPath, &err)) return err;
    const QString newKey = QStringLiteral("file:") + QFileInfo(newPath).fileName();
    if (newKey != key) {   // the item keeps its cell on every output
        QString e;
        m_settings.update([&](IconSettings *s) {
            for (auto o = s->positions.begin(); o != s->positions.end(); ++o)
                if (o.value().contains(key)) o.value().insert(newKey, o.value().take(key));
        }, &e);
        if (!e.isEmpty()) emit errorRaised(e);
    }
    refresh();
    emit selectRequested(newKey);
    return QString();
}

bool DesktopController::canDropOn(const QString &targetKey) const {
    const int i = DesktopItems::find(m_items, targetKey);
    if (i < 0) return false;
    const QString &k = m_items.at(i).kind;
    return k == u"folder" || k == u"home" || k == u"trash" || k == u"launcher";
}

void DesktopController::dropOn(const QString &targetKey, const QStringList &keys) {
    const int t = DesktopItems::find(m_items, targetKey);
    if (t < 0 || keys.contains(targetKey)) return;
    const DesktopItem target = m_items.at(t);
    QStringList paths;
    for (const QString &k : keys) {
        const int i = DesktopItems::find(m_items, k);
        if (i < 0 || m_items.at(i).kind == u"home" || m_items.at(i).kind == u"trash") continue;
        paths << m_items.at(i).path;
    }
    if (paths.isEmpty()) return;
    QString err;
    bool ok = true;
    if (target.kind == u"trash") { for (const QString &p : paths) if (!(ok = FileOps::trash(p, &err))) break; }
    else if (target.kind == u"launcher") ok = FileOps::openWith(target.path, paths, &err);
    else if (target.kind == u"folder" || target.kind == u"home") ok = FileOps::moveInto(paths, target.path, &err);
    if (!ok) emit errorRaised(err);
    refresh();
}

void DesktopController::requestMenu(const QString &output, qreal x, qreal y, const QStringList &keys) {
    m_menuOutput = output;
    m_menuPoint = QPointF(x, y);
    emit menuRequested(output, x, y, keys);
}

void DesktopController::copy(const QStringList &keys) {
    QList<QUrl> urls;
    QByteArray gnome = "copy";
    for (const QString &k : keys) {
        const int i = DesktopItems::find(m_items, k);
        if (i < 0 || m_items.at(i).kind == u"trash") continue;
        urls << QUrl::fromLocalFile(m_items.at(i).path);
        gnome += '\n' + urls.last().toEncoded();
    }
    if (urls.isEmpty()) return;
    auto *md = new QMimeData;
    md->setUrls(urls);
    md->setData(QStringLiteral("x-special/gnome-copied-files"), gnome);   // file managers read this as "copy"
    QGuiApplication::clipboard()->setMimeData(md);
}

namespace {
// "Today at 05:24", "Yesterday at 18:02", else "17 Dec 2026 at 05:24": the short form people read at a glance.
QString whenText(const QDateTime &t, const QLocale &loc) {
    const QDate d = t.date(), today = QDate::currentDate();
    const QString time = loc.toString(t.time(), QLocale::ShortFormat);
    if (d == today) return QObject::tr("Today at %1").arg(time);
    if (d == today.addDays(-1)) return QObject::tr("Yesterday at %1").arg(time);
    return QObject::tr("%1 at %2").arg(loc.toString(d, QStringLiteral("d MMM yyyy")), time);
}
}  // namespace

QVariantMap DesktopController::properties(const QString &key) const {
    const int i = DesktopItems::find(m_items, key);
    if (i < 0) return {};
    const DesktopItem &it = m_items.at(i);
    const QFileInfo fi(it.path);
    const QLocale loc;
    QString size;
    if (it.kind == u"folder" || it.kind == u"home") size = tr("%n item(s)", nullptr, int(QDir(it.path).entryList(QDir::AllEntries | QDir::NoDotAndDotDot).size()));
    else if (it.kind == u"trash") size = it.size < 0 ? tr("Unknown") : tr("%n item(s)", nullptr, int(it.size));
    else size = loc.formattedDataSize(fi.size(), fi.size() < 1000 * 1000 ? 0 : 1, QLocale::DataSizeSIFormat);   // "348 kB", "2.4 MB"
    return QVariantMap{{QStringLiteral("name"), it.name}, {QStringLiteral("kind"), it.description},
                       {QStringLiteral("size"), size}, {QStringLiteral("where"), QDir::toNativeSeparators(fi.absolutePath())},
                       {QStringLiteral("modified"), fi.exists() ? whenText(fi.lastModified(), loc) : QString()},
                       {QStringLiteral("iconSource"), taos::IconWatch::url(QStringLiteral("image://desktopicon/") + QString::fromLatin1(QUrl::toPercentEncoding(it.iconName)))},
                       {QStringLiteral("thumbnail"), it.thumbnail.isEmpty() ? QString() : QUrl::fromLocalFile(it.thumbnail).toString()},
                       {QStringLiteral("key"), it.key}};
}

bool DesktopController::handleCommand(const QString &line, QString *reply) {
    const QString verb = line.section(u' ', 0, 0), arg = line.section(u' ', 1).trimmed();
    if (verb == u"ping") { *reply = QStringLiteral("ok"); return true; }
    if (verb == u"state") {   // "layer=shown mode=icons surfaces=1/1"
        *reply = QStringLiteral("layer=%1 mode=%2 surfaces=%3/%4")
                     .arg(active() ? u"shown" : u"hidden", m_view.mode()).arg(m_mapped).arg(m_surfaces);
        return true;
    }
    if (verb == u"reload") { m_settings.reload(); refresh(); *reply = QStringLiteral("ok"); return true; }
    const int i = arg.isEmpty() || arg == u"-" ? -1 : DesktopItems::find(m_items, arg);
    if (!arg.isEmpty() && arg != u"-" && i < 0) { *reply = QStringLiteral("error: nothing on the desktop is called \"%1\"").arg(arg); return false; }
    const QString key = i >= 0 ? m_items.at(i).key : QString();
    DesktopModel *m = primaryModel();
    if (verb == u"select") {
        if (key.isEmpty()) { if (m) m->clearSelection(); }
        else emit selectRequested(key);
        *reply = QStringLiteral("ok");
        return true;
    }
    if (verb == u"menu") {
        if (!m) { *reply = QStringLiteral("error: no desktop is showing"); return false; }
        QPointF p(m->grid().cellRect(QPoint(m->grid().columns() / 2, m->grid().rows() / 2)).center());
        if (!key.isEmpty()) {
            emit selectRequested(key);
            // beside the tile, never over it: to its right when the menu fits there, else ending at its left edge
            // (the menu opens leftwards from an anchor too close to the right edge)
            const QRectF cell(m->positionOf(key), QSizeF(cellWidth(), cellHeight()));
            const bool roomRight = cell.right() + 320 < m->grid().area().width();
            p = QPointF(roomRight ? cell.right() - 2 : cell.left() + 2, cell.top() + iconSize() * 0.5);
        }
        requestMenu(m->output(), p.x(), p.y(), key.isEmpty() ? QStringList() : QStringList{key});
        *reply = QStringLiteral("ok");
        return true;
    }
    if (verb == u"rename" || verb == u"properties") {
        if (key.isEmpty()) { *reply = QStringLiteral("error: name an item"); return false; }
        emit selectRequested(key);
        if (verb == u"rename") emit renameRequested(key);
        else emit propertiesRequested(m ? m->output() : QString(), key);
        *reply = QStringLiteral("ok");
        return true;
    }
    *reply = QStringLiteral("error: unknown command \"%1\" (ping, select, menu, rename, properties, reload)").arg(verb);
    return false;
}
