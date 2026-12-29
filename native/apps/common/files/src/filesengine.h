// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The files of one place (the workspace, an agent's or a project's) with no UI in it: the folder shown, its rows,
// the live watch, sorting and selection.
// The routes are the web Files view's, built by Taos::Files from the place (a project is named by its SLUG).
// File names come from agents: a row's path is built here from the folder and a name that is checked, never taken
// from the answer.
#include <QJsonArray>
#include <QPointer>
#include <QStringList>
#include <QVariantList>
#include <QVariantMap>

#include "taosqt/client.h"
#include "taosqt/eventstream.h"
#include "taosqt/jsonmodel.h"

namespace Taos::FileParts {

class FilesEngine : public QObject
{
    Q_OBJECT
    /// What Taos::Files takes: workspace, agent:<name> or project:<slug>. Empty asks nothing.
    Q_PROPERTY(QString location READ location WRITE setLocation NOTIFY locationChanged)
    /// What the person reads for the place, as "this ..."; the words about its size use it.
    Q_PROPERTY(QString placeName MEMBER m_placeName NOTIFY placeNameChanged)
    /// The page is on screen: only then is anything asked or watched.
    Q_PROPERTY(bool active READ active WRITE setActive NOTIFY activeChanged)
    /// loading | ready | refused | error
    Q_PROPERTY(QString state READ state NOTIFY stateChanged)
    Q_PROPERTY(QString errorText READ errorText NOTIFY stateChanged)
    /// The watch is connected; false while it retries.
    Q_PROPERTY(bool live READ live NOTIFY liveChanged)
    /// The folder shown, "" for the root.
    Q_PROPERTY(QString path READ path NOTIFY pathChanged)
    /// Rows {name, path, isDir, size, modified, sizeText, dateText, glyph, isLink, hidden}, folders first.
    Q_PROPERTY(Taos::JsonListModel *rows READ rows CONSTANT)
    Q_PROPERTY(QStringList names READ names NOTIFY rowsChanged)
    Q_PROPERTY(int count READ count NOTIFY rowsChanged)
    Q_PROPERTY(QString selectedName READ selectedName NOTIFY selectionChanged)
    Q_PROPERTY(QVariantMap selected READ selected NOTIFY selectionChanged)
    Q_PROPERTY(int selectedRow READ selectedRow NOTIFY selectionChanged)
    /// name | size | date
    Q_PROPERTY(QString sortKey READ sortKey NOTIFY sortChanged)
    Q_PROPERTY(bool ascending READ ascending NOTIFY sortChanged)
    /// [{name, path}] from the root down to the folder shown (the root's name is "Files").
    Q_PROPERTY(QVariantList crumbs READ crumbs NOTIFY pathChanged)
    /// Something that happened and needs saying (a folder that vanished, opening that comes later).
    Q_PROPERTY(QString notice READ notice NOTIFY noticeChanged)
    /// Files and size of the whole place, or that they are not known.
    Q_PROPERTY(QString statsText READ statsText NOTIFY statsChanged)
public:
    explicit FilesEngine(QObject *parent = nullptr);
    static void registerTypes();
    /// For tests: use this client instead of the default one.
    void setClient(Taos::Client *c) { m_client = c; }

    QString location() const { return m_location; }
    void setLocation(const QString &location);
    bool active() const { return m_active; }
    void setActive(bool on);
    QString state() const { return m_state; }
    QString errorText() const { return m_error; }
    bool live() const { return m_live; }
    QString path() const { return m_path; }
    Taos::JsonListModel *rows() { return &m_rows; }
    QStringList names() const;
    int count() const { return m_rows.rowCount(); }
    QString selectedName() const { return m_selected; }
    QVariantMap selected() const;
    int selectedRow() const;
    QString sortKey() const { return m_sortKey; }
    bool ascending() const { return m_ascending; }
    QVariantList crumbs() const;
    QString notice() const { return m_notice; }
    QString statsText() const { return m_stats; }

    Q_INVOKABLE void openFolder(const QString &path);
    Q_INVOKABLE void up();
    Q_INVOKABLE void refresh();
    Q_INVOKABLE void select(const QString &name);
    Q_INVOKABLE void moveSelection(int by);
    /// Sort by name, size or date; the same key again turns the order round.
    Q_INVOKABLE void sortBy(const QString &key);
    Q_INVOKABLE void say(const QString &text);
    /// Read `--file <path>`: the folder of that file is shown, the file selected, and `openWanted` says so.
    Q_INVOKABLE void takeArguments(const QStringList &args);
    /// The launch's file was read and left: the same launch again opens it again.
    Q_INVOKABLE void forgetArguments() { m_args.clear(); }

Q_SIGNALS:
    void locationChanged();
    void placeNameChanged();
    void activeChanged();
    void stateChanged();
    void liveChanged();
    void pathChanged();
    void rowsChanged();
    void selectionChanged();
    void sortChanged();
    void noticeChanged();
    void statsChanged();
    void openWanted(const QVariantMap &entry);

protected:
    // A place the controller's three routes do not describe (the Files app: this computer, pictures, shared
    // folders) is a subclass that replaces how the folder is read, watched and counted. Everything else, the
    // rows, the order, the selection, the breadcrumb and the dropping of late answers, stays here.
    Taos::Client *client() const;
    virtual void setState(const QString &s, const QString &err = {});
    void setLive(bool on);
    void setStats(const QString &s);
    virtual void load();
    virtual void list();
    virtual void watch();
    virtual void unwatch();
    void apply(const QJsonArray &rows);
    void adopt(const QJsonArray &entries, const QJsonArray *ordered = nullptr);
    void showRows();
    void present(const QJsonArray &ordered);
    void vanished();
    virtual void fetchStats();
    void openPending();
    void enter(const QString &path, const QString &select);

    QPointer<Taos::Client> m_client;
    QPointer<Taos::EventStream> m_stream;
    Taos::JsonListModel m_rows;
    QJsonArray m_entries;      ///< the folder's rows, unsorted
    QString m_placeName = QStringLiteral("this folder");
    QString m_location, m_path, m_selected, m_error, m_notice, m_stats, m_pending, m_sortKey = QStringLiteral("name");
    QString m_state = QStringLiteral("loading");
    QString m_gone;            ///< the folder that vanished, while walking up to one that exists
    QStringList m_args;
    bool m_active = false, m_live = false, m_ascending = true;
    bool m_framed = false;     ///< the watch has delivered this folder: a slower GET is older and is dropped
    bool m_dropped = false;    ///< the watch lost its connection: list again when it returns
    int m_gen = 0;             ///< bumped on every folder and place change: older answers are dropped
};

} // namespace Taos::FileParts
