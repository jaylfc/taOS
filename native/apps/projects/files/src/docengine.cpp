// SPDX-License-Identifier: AGPL-3.0-or-later
#include "docengine.h"

#include <QCoreApplication>
#include <QDesktopServices>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QStandardPaths>
#include <QStringDecoder>
#include <QUrl>
#include <QtQml/qqml.h>

#include "docstyle.h"
#include "taosqt/api.h"

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

namespace {
const QStringList kMarkdown{u"md"_s, u"markdown"_s, u"mdown"_s};
const QStringList kText{u"txt"_s, u"text"_s, u"log"_s, u"csv"_s, u"tsv"_s, u"json"_s, u"jsonl"_s, u"yaml"_s, u"yml"_s,
                        u"toml"_s, u"ini"_s, u"conf"_s, u"cfg"_s, u"env"_s, u"xml"_s, u"html"_s, u"htm"_s, u"css"_s,
                        u"js"_s, u"ts"_s, u"tsx"_s, u"jsx"_s, u"py"_s, u"sh"_s, u"rs"_s, u"c"_s, u"h"_s, u"cpp"_s,
                        u"hpp"_s, u"qml"_s, u"cmake"_s, u"sql"_s, u"diff"_s, u"patch"_s, u"mmd"_s};

QString suffixOf(const QString &name)
{
    const int dot = int(name.lastIndexOf(u'.'));
    return dot <= 0 ? QString() : name.mid(dot + 1).toLower();
}
} // namespace

DocEngine::DocEngine(QObject *parent) : QObject(parent)
{
    m_downloadDir = QStandardPaths::writableLocation(QStandardPaths::DownloadLocation);
}

void DocEngine::registerTypes()
{
    qmlRegisterType<DocEngine>("Taos.Projects", 1, 0, "DocEngine");
}

Taos::Client *DocEngine::client() const { return m_client ? m_client.data() : Taos::defaultClient(); }

bool DocEngine::reads(const QString &name)
{
    const QString s = suffixOf(name);
    return s.isEmpty() || kMarkdown.contains(s) || kText.contains(s);
}

void DocEngine::setState(const QString &s, const QString &err)
{
    m_state = s;
    m_error = err;
    Q_EMIT stateChanged();
}

void DocEngine::say(const QString &text, bool saving)
{
    m_message = text;
    m_saving = saving;
    Q_EMIT messageChanged();
}

void DocEngine::setColours(const QVariantMap &c)
{
    if (c == m_colours)
        return;
    m_colours = c;
    Q_EMIT coloursChanged();
    if (m_state == u"ready"_s)
        render();   // a theme switch restyles the open document
}

void DocEngine::setView(QQuickTextDocument *v)
{
    if (v == m_view)
        return;
    m_view = v;
    Q_EMIT viewChanged();
    if (m_state == u"ready"_s)
        render();
}

void DocEngine::render()
{
    if (!m_view || !m_view->textDocument())
        return;
    const DocStyle style{m_colours.value(u"text"_s).value<QColor>(), m_colours.value(u"secondary"_s).value<QColor>(),
                         m_colours.value(u"link"_s).value<QColor>(), m_colours.value(u"codeGround"_s).value<QColor>(),
                         m_colours.value(u"line"_s).value<QColor>(), m_mono};
    m_headings = renderDocument(m_view->textDocument(), m_source, m_markdown, style);
    Q_EMIT rendered();
}

void DocEngine::close()
{
    ++m_gen;
    m_path.clear();
    m_name.clear();
    m_source.clear();
    m_headings.clear();
    if (m_view && m_view->textDocument())
        m_view->textDocument()->clear();
    say({});
    setState(u"idle"_s);
    Q_EMIT rendered();
}

void DocEngine::load(const QString &path, const QString &name, double size)
{
    close();
    const int gen = m_gen;
    m_path = path;
    m_name = name;
    m_size = size;
    m_markdown = kMarkdown.contains(suffixOf(name));
    if (size > double(kLimit)) {
        setState(u"toobig"_s);
        return;
    }
    setState(u"loading"_s);
    if (!m_tmp)
        m_tmp = std::make_unique<QTemporaryDir>();
    if (!m_tmp->isValid() || !client() || m_slug.isEmpty()) {
        setState(u"error"_s, u"There is no room to fetch the document into."_s);
        return;
    }
    // a name of this app's own: nothing of the file's name becomes a local path
    const QString dest = m_tmp->filePath(u"doc-%1"_s.arg(gen));
    Taos::Files(client()).download(u"project:"_s + m_slug, path, dest)->then(this, [this, gen, dest](const Taos::Result &r) {
        QFile f(dest);
        QByteArray bytes;
        const bool read = r.ok() && f.open(QIODevice::ReadOnly);
        if (read)
            bytes = f.read(kLimit + 1);
        f.remove();
        if (gen != m_gen)
            return;
        if (!r.ok()) {
            setState(u"error"_s, r.error.kind() == Taos::Error::NotFound ? u"The file is no longer there."_s
                                                                         : r.error.userMessage());
            return;
        }
        if (!read) {
            setState(u"error"_s, u"The fetched document could not be read."_s);
            return;
        }
        if (bytes.size() > kLimit) {   // the listing said less than the file is
            setState(u"toobig"_s);
            return;
        }
        QStringDecoder utf8(QStringDecoder::Utf8);
        const QString text = utf8(bytes);
        if (utf8.hasError() || text.contains(QChar(0))) {
            setState(u"unsupported"_s);
            return;
        }
        m_source = text;
        if (m_source.trimmed().isEmpty()) {
            setState(u"empty"_s);
            return;
        }
        setState(u"ready"_s);
        render();
    });
}

void DocEngine::retry()
{
    if (!m_path.isEmpty())
        load(QString(m_path), QString(m_name), m_size);
}

void DocEngine::openLink(const QString &link)
{
    const QUrl url(link.trimmed(), QUrl::StrictMode);
    const QString scheme = url.scheme().toLower();
    if (!url.isValid() || (scheme != u"http"_s && scheme != u"https"_s) || url.host().isEmpty()) {
        say(u"Only web links open from a document."_s);
        return;
    }
    const QString clean = url.toString(QUrl::FullyEncoded);
    if (m_launcher)
        QMetaObject::invokeMethod(m_launcher, "open", Q_ARG(QString, clean));
    else
        QDesktopServices::openUrl(url);
}

QString DocEngine::safeName(const QString &name)
{
    QString out;
    for (const QChar c : name.mid(name.lastIndexOf(u'/') + 1)) {
        if (c.category() == QChar::Other_Control || c.category() == QChar::Other_Format || c == u'\\')
            continue;   // also the marks that turn text round, which disguise an ending
        out += c;
    }
    while (out.startsWith(u'.') || out.startsWith(u' '))
        out.remove(0, 1);
    // too long: the ending stays and the rest is cut, unless the ending is what is too long
    QString ending = suffixOf(out).isEmpty() ? QString() : out.mid(out.lastIndexOf(u'.'));
    if (ending.size() > 16)
        ending.clear();
    QString stem = out.left(out.size() - ending.size());
    while ((stem + ending).toUtf8().size() > 200)
        stem.chop(stem.size() > 1 && stem.back().isLowSurrogate() ? 2 : 1);
    out = stem + ending;
    return out.isEmpty() ? u"file"_s : out;
}

void DocEngine::download()
{
    if (m_path.isEmpty() || m_saving || !client())
        return;
    if (m_downloadDir.isEmpty() || !QDir().mkpath(m_downloadDir)) {
        say(u"There is no Downloads folder to save into."_s);
        return;
    }
    const QString name = safeName(m_name);
    const QString suffix = suffixOf(name);
    const QString stem = suffix.isEmpty() ? name : name.left(name.size() - suffix.size() - 1);
    const QDir dir(m_downloadDir);
    QString free = name;
    for (int n = 2; n < 1000 && QFileInfo::exists(dir.filePath(free)); ++n)
        free = suffix.isEmpty() ? u"%1 (%2)"_s.arg(stem).arg(n)
                                : u"%1 (%2).%3"_s.arg(stem).arg(n).arg(name.right(suffix.size()));
    say(u"Saving %1\u2026"_s.arg(free), true);
    const int gen = m_gen;
    Taos::Files(client())
        .download(u"project:"_s + m_slug, m_path, dir.absoluteFilePath(free))
        ->then(this, [this, gen, free](const Taos::Result &r) {
            if (gen != m_gen)
                return;
            say(r.ok() ? u"Saved to Downloads as %1"_s.arg(free) : u"Not saved: %1"_s.arg(r.error.userMessage()));
        });
}

} // namespace Taos::ProjectsApp

namespace {
void registerDocTypes() { Taos::ProjectsApp::DocEngine::registerTypes(); }
}
Q_COREAPP_STARTUP_FUNCTION(registerDocTypes)
