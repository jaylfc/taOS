// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// One document of a place's files being read. Its text is written by agents and is not trusted:
//  * it is parsed with raw HTML off, in a document nothing lays out, and every picture is taken out before
//    anything reaches the view, so no document can make the app load anything;
//  * a link opens only when the view asks after a click, and only http or https;
//  * a download goes into one folder under a cleaned name and never over a file.
#include <QColor>
#include <QPointer>
#include <QQuickTextDocument>
#include <QTemporaryDir>
#include <QVariantList>
#include <memory>

#include "taosqt/client.h"

namespace Taos::FileParts {

class DocEngine : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString location MEMBER m_location NOTIFY locationChanged)
    /// idle | loading | ready | empty | toobig | unsupported | error
    Q_PROPERTY(QString state READ state NOTIFY stateChanged)
    Q_PROPERTY(QString errorText READ errorText NOTIFY stateChanged)
    Q_PROPERTY(QString name READ name NOTIFY stateChanged)
    Q_PROPERTY(bool markdown READ markdown NOTIFY stateChanged)
    /// [{text, level, position}] of the document in the view.
    Q_PROPERTY(QVariantList headings READ headings NOTIFY rendered)
    /// Something to say: where a download went, why a link did not open.
    Q_PROPERTY(QString message READ message NOTIFY messageChanged)
    Q_PROPERTY(bool saving READ saving NOTIFY messageChanged)
    /// The colours of the theme: {text, secondary, link, codeGround, line}.
    Q_PROPERTY(QVariantMap colours READ colours WRITE setColours NOTIFY coloursChanged)
    Q_PROPERTY(QString monoFamily MEMBER m_mono)
    Q_PROPERTY(QQuickTextDocument *view READ view WRITE setView NOTIFY viewChanged)
    /// Where Download saves (the person's Downloads folder).
    Q_PROPERTY(QString downloadDir MEMBER m_downloadDir)
    /// Opens links: an object with `open(url)`. None set: the desktop's own opener.
    Q_PROPERTY(QObject *launcher MEMBER m_launcher)
public:
    static constexpr qint64 kLimit = 2 * 1024 * 1024;

    explicit DocEngine(QObject *parent = nullptr);
    static void registerTypes();
    /// For tests: use this client instead of the default one.
    void setClient(Taos::Client *c) { m_client = c; }

    QString state() const { return m_state; }
    QString errorText() const { return m_error; }
    QString name() const { return m_name; }
    bool markdown() const { return m_markdown; }
    QVariantList headings() const { return m_headings; }
    QString message() const { return m_message; }
    bool saving() const { return m_saving; }
    QVariantMap colours() const { return m_colours; }
    void setColours(const QVariantMap &c);
    QQuickTextDocument *view() const { return m_view; }
    void setView(QQuickTextDocument *v);

    /// True for a file this reader takes (a document or text, by its name).
    Q_INVOKABLE static bool reads(const QString &name);
    /// Read `path` of the place; `size` is the listing's (over the limit nothing is fetched).
    Q_INVOKABLE void load(const QString &path, const QString &name, double size);
    Q_INVOKABLE void close();
    Q_INVOKABLE void retry();
    Q_INVOKABLE void openLink(const QString &link);
    Q_INVOKABLE void download();

    /// A file name safe to create in a folder.
    static QString safeName(const QString &name);

Q_SIGNALS:
    void locationChanged();
    void stateChanged();
    void rendered();
    void messageChanged();
    void coloursChanged();
    void viewChanged();

private:
    Taos::Client *client() const;
    void setState(const QString &s, const QString &err = {});
    void say(const QString &text, bool saving = false);
    void render();

    QPointer<Taos::Client> m_client;
    QPointer<QQuickTextDocument> m_view;
    QPointer<QObject> m_launcher;
    std::unique_ptr<QTemporaryDir> m_tmp;   ///< private; goes with the page, so with the sign-out
    QString m_location, m_path, m_name, m_source, m_error, m_message, m_downloadDir;
    QString m_mono = QStringLiteral("monospace");
    QString m_state = QStringLiteral("idle");
    QVariantList m_headings;
    QVariantMap m_colours;
    double m_size = 0;
    bool m_markdown = false, m_saving = false;
    int m_gen = 0;
};

} // namespace Taos::FileParts
