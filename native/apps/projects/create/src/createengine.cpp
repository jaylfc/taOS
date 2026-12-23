// SPDX-License-Identifier: AGPL-3.0-or-later
#include "createengine.h"

#include <QCoreApplication>
#include <QJsonArray>
#include <QQmlEngine>
#include <QRegularExpression>

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

namespace {
constexpr int kSlugMax = 63;

QString tr(const char *s) { return QCoreApplication::translate("CreateEngine", s); }

QStringList strings(const QJsonValue &v)
{
    QStringList out;
    for (const QJsonValue &item : v.toArray())
        out << item.toString();
    return out;
}
} // namespace

CreateEngine::CreateEngine(QObject *parent) : QObject(parent) {}

void CreateEngine::registerTypes() { qmlRegisterType<CreateEngine>("Taos.Projects", 1, 0, "CreateEngine"); }

Taos::Client *CreateEngine::client() const { return m_client ? m_client.data() : Taos::defaultClient(); }

QString CreateEngine::slugFor(const QString &name)
{
    QString out;
    bool gap = false;
    // Decomposed, an accented letter is its plain letter and a mark: the mark is left out.
    for (const QChar c : name.normalized(QString::NormalizationForm_KD).toLower()) {
        if ((c >= u'a' && c <= u'z') || (c >= u'0' && c <= u'9')) {
            if (gap && !out.isEmpty())
                out += u'-';
            out += c;
            gap = false;
        } else if (!c.isMark() && c != u'\'' && c != QChar(0x2019)) {
            gap = true;
        }
    }
    out.truncate(kSlugMax);
    while (out.endsWith(u'-'))
        out.chop(1);
    return out;
}

void CreateEngine::clearNameRefusal()
{
    m_nameError.clear();
    m_nameSuggestions.clear();
}

void CreateEngine::clearSlugRefusal()
{
    m_slugError.clear();
    m_slugSuggestions.clear();
}

void CreateEngine::setName(const QString &name)
{
    if (name == m_name || m_busy)
        return;
    m_name = name;
    clearNameRefusal();
    m_formError.clear();
    Q_EMIT nameChanged();
    if (!m_slugTyped && slugFor(name) != m_slug) {
        m_slug = slugFor(name);
        clearSlugRefusal();
        Q_EMIT slugChanged();
    }
    Q_EMIT stateChanged();
}

void CreateEngine::setSlug(const QString &slug)
{
    if (m_busy)
        return;
    QString tidy = slug.toLower();
    tidy.replace(u' ', u'-');
    tidy.truncate(kSlugMax);
    m_slugTyped = !tidy.isEmpty();
    if (tidy.isEmpty())
        tidy = slugFor(m_name);
    const bool changed = tidy != m_slug;
    m_slug = tidy;
    if (changed || tidy != slug) {
        if (changed) {
            clearSlugRefusal();
            m_formError.clear();
        }
        Q_EMIT slugChanged();
        Q_EMIT stateChanged();
    }
}

void CreateEngine::setDescription(const QString &text)
{
    // also while a request is out: the field stays editable, and a second try must send what it shows
    if (text == m_description)
        return;
    m_description = text;
    Q_EMIT descriptionChanged();
}

void CreateEngine::reset()
{
    ++m_gen;
    m_busy = false;
    m_slugTyped = false;
    m_name.clear();
    m_slug.clear();
    m_description.clear();
    m_formError.clear();
    clearNameRefusal();
    clearSlugRefusal();
    Q_EMIT nameChanged();
    Q_EMIT slugChanged();
    Q_EMIT descriptionChanged();
    Q_EMIT stateChanged();
}

void CreateEngine::submit()
{
    if (!canSubmit() || !client())
        return;
    clearNameRefusal();
    clearSlugRefusal();
    m_formError.clear();
    // the controller's own rule (CreateProjectIn._check_slug), asked here so a typo costs no request
    static const QRegularExpression rule(u"^[a-z0-9][a-z0-9_-]{0,62}$"_s);
    if (!rule.match(m_slug).hasMatch()) {
        m_slugError = m_slug.isEmpty()
            ? tr("Type a short name: lowercase letters, numbers and dashes.")
            : tr("Use lowercase letters, numbers, dashes and underscores, starting with a letter or a number.");
        Q_EMIT stateChanged();
        return;
    }
    m_busy = true;
    Q_EMIT stateChanged();
    const QJsonObject body{{u"name"_s, m_name.trimmed()}, {u"slug"_s, m_slug}, {u"description"_s, m_description.trimmed()}};
    client()->http(u"POST"_s, u"/api/projects"_s, {}, body)->then(this, [this, gen = m_gen](const Taos::Result &r) {
        if (gen != m_gen)
            return;
        m_busy = false;
        const QJsonObject row = r.value.toObject();
        if (!r.ok())
            refused(r.error);
        else if (row.value(u"id"_s).toString().isEmpty())
            m_formError = tr("Your home device sent an answer this app does not understand. Check the list of projects before trying again.");
        Q_EMIT stateChanged();
        if (r.ok() && m_formError.isEmpty())
            Q_EMIT created(row.toVariantMap());
    });
}

void CreateEngine::refused(const Taos::Error &e)
{
    const QJsonObject said = e.fields().toObject();
    const QString field = said.value(u"field"_s).toString();
    switch (e.kind()) {
    case Taos::Error::Conflict:
        if (field == u"name"_s) {
            m_nameError = tr("Another project already has this name.");
            m_nameSuggestions = strings(said.value(u"suggestions"_s));
        } else if (field == u"slug"_s) {
            m_slugError = tr("Another project already has this short name.");
            m_slugSuggestions = strings(said.value(u"suggestions"_s));
        } else {
            m_formError = tr("That name or short name is already in use. Change one and try again.");
        }
        break;
    case Taos::Error::Forbidden:
        m_formError = tr("You are not allowed to create projects here.");
        break;
    case Taos::Error::Validation:
    case Taos::Error::BadRequest:
        m_formError = tr("Your home device did not accept these details. Check them and try again.");
        break;
    case Taos::Error::Network:
        m_formError = tr("No answer from your home device. Check the connection and try again.");
        break;
    case Taos::Error::Server:
        m_formError = tr("Your home device had a problem. Try again in a moment.");
        break;
    default:
        m_formError = e.userMessage();
    }
}

} // namespace Taos::ProjectsApp

namespace {
void registerCreateTypes() { Taos::ProjectsApp::CreateEngine::registerTypes(); }
}
Q_COREAPP_STARTUP_FUNCTION(registerCreateTypes)
