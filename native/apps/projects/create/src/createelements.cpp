// SPDX-License-Identifier: AGPL-3.0-or-later
#include "createelements.h"

#include <QCoreApplication>
#include <QJsonArray>
#include <QJsonObject>
#include <QQmlEngine>

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

CreateElements::CreateElements(QObject *parent) : QObject(parent) {}

void CreateElements::addRow(const QString &name)
{
    Row row;
    row.name = name;
    row.kind = "generic";
    row.slug = generateSlug(name);
    row.failed = false;
    m_rows.append(row);
    Q_EMIT rowsChanged();
}

void CreateElements::removeRow(int index)
{
    if (index < 0 || index >= m_rows.size())
        return;
    m_rows.removeAt(index);
    Q_EMIT rowsChanged();
}

int CreateElements::rowCount() const
{
    return m_rows.size();
}

QStringList CreateElements::rowNames() const
{
    QStringList out;
    for (const auto &row : m_rows)
        out << row.name;
    return out;
}

QStringList CreateElements::rowKinds() const
{
    QStringList out;
    for (const auto &row : m_rows)
        out << row.kind;
    return out;
}

QStringList CreateElements::rowSlugs() const
{
    QStringList out;
    for (const auto &row : m_rows)
        out << row.slug;
    return out;
}

QString CreateElements::generateSlug(const QString &name)
{
    QString out;
    bool gap = false;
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
    out.truncate(63);
    while (out.endsWith(u'-'))
        out.chop(1);
    if (out.isEmpty())
        return {};
    return out;
}

QStringList CreateElements::usedBaseSlugs() const
{
    QStringList out;
    QSet<QString> seen;
    for (const auto &row : m_rows) {
        if (!row.slug.isEmpty() && !seen.contains(row.slug)) {
            out << row.slug;
            seen.insert(row.slug);
        }
    }
    return out;
}

bool CreateElements::slugExists(const QString &slug) const
{
    for (const auto &row : m_rows) {
        if (row.slug == slug)
            return true;
    }
    return false;
}

QStringList createelements_strings(const QJsonValue &v)
{
    QStringList out;
    for (const QJsonValue &item : v.toArray())
        out << item.toString();
    return out;
}

void CreateElements::submit(const QString &projectName, const QString &projectSlug, const QString &projectDescription)
{
    // Collect named rows with unique slugs
    QList<Row> namedRows;
    QSet<QString> usedBaseSlugs;

    for (const auto &row : m_rows) {
        if (row.name.trimmed().isEmpty())
            continue;

        QString base = generateSlug(row.name);
        if (base.isEmpty()) {
            // Name gives empty slug - mark as failed
            Row r = row;
            r.failed = true;
            namedRows.append(r);
            continue;
        }

        QString slug = base;
        int suffix = 2;
        // Check against used base slugs to avoid duplicates
        while (usedBaseSlugs.contains(slug)) {
            slug = base + QString("-%1").arg(suffix);
            suffix++;
        }
        Row r = row;
        r.slug = slug;
        namedRows.append(r);
        usedBaseSlugs.insert(slug);
    }

    if (namedRows.isEmpty()) {
        m_formError = tr("At least one element name is required.");
        m_busy = false;
        m_gen++;
        Q_EMIT stateChanged();
        Q_EMIT formErrorChanged();
        return;
    }

    // Send the project first
    m_gen++;
    m_busy = true;
    m_formError.clear();
    m_projectId.clear();
    Q_EMIT busyChanged();
    Q_EMIT stateChanged();
    Q_EMIT formErrorChanged();

    auto *client = this->client();
    if (!client) {
        m_busy = false;
        m_formError = tr("No client available.");
        m_gen++;
        Q_EMIT stateChanged();
        Q_EMIT formErrorChanged();
        return;
    }

    QJsonObject projectBody{
        {u"name"_s, projectName.trimmed()},
        {u"slug"_s, projectSlug},
        {u"description"_s, projectDescription.trimmed()},
    };

    client->http(u"POST"_s, u"/api/projects"_s, {}, projectBody)->then(this, [this, gen = m_gen](const Taos::Result &r) {
        if (gen != m_gen)
            return;
        m_busy = false;
        m_gen++;
        Q_EMIT stateChanged();
        Q_EMIT formErrorChanged();

        if (!r.ok()) {
            refused(r.error);
            Q_EMIT projectRefused();
            return;
        }

        QJsonObject row = r.value.toObject();
        m_projectId = row.value(u"id"_s).toString();
        if (m_projectId.isEmpty()) {
            m_formError = tr("Your home device sent an answer this app does not understand.");
            Q_EMIT stateChanged();
            Q_EMIT formErrorChanged();
            return;
        }

        // Project created successfully, now send elements one by one
        sendElements(projectId, namedRows);
    });
}

void CreateElements::sendElements(const QString &projectId, const QList<Row> &namedRows)
{
    // Find the first non-failed row index
    int index = -1;
    for (int i = 0; i < namedRows.size(); ++i) {
        if (!namedRows[i].failed) {
            index = i;
            break;
        }
    }

    if (index == -1) {
        // All rows failed or have empty slugs - project stays, elements done
        m_gen++;
        Q_EMIT stateChanged();
        Q_EMIT formErrorChanged();
        Q_EMIT allElementsSent(QVariantMap());
        return;
    }

    const Row &row = namedRows[index];
    const QString &slug = row.slug;
    const QString &name = row.name;

    m_failedRow = index;

    client()->http(u"POST"_s, u"/api/projects/%1/elements"_s.arg(projectId), {}, QJsonObject{
        {u"name"_s, name},
        {u"slug"_s, slug},
        {u"type"_s, row.kind},
    })->then(this, [this, gen = m_gen, projectId, namedRows, index](const Taos::Result &r) {
        if (gen != m_gen)
            return;

        bool ok = r.ok;
        if (!ok) {
            refused(r.error);
            // Mark this row as failed
            for (auto &r : m_rows) {
                if (r.name == name && r.slug == slug) {
                    r.failed = true;
                    break;
                }
            }
        }

        // Send next element
        sendElementsNext(projectId, namedRows);
    });
}

void CreateElements::sendElementsNext(const QString &projectId, const QList<Row> &namedRows)
{
    // Find the next non-failed row index
    int index = -1;
    for (int i = 0; i < namedRows.size(); ++i) {
        if (!namedRows[i].failed) {
            index = i;
            break;
        }
    }

    if (index == -1) {
        // All done
        m_gen++;
        Q_EMIT stateChanged();
        Q_EMIT formErrorChanged();
        Q_EMIT allElementsSent(QVariantMap());
        return;
    }

    const Row &row = namedRows[index];
    const QString &slug = row.slug;
    const QString &name = row.name;

    client()->http(u"POST"_s, u"/api/projects/%1/elements"_s.arg(projectId), {}, QJsonObject{
        {u"name"_s, name},
        {u"slug"_s, slug},
        {u"type"_s, row.kind},
    })->then(this, [this, gen = m_gen, projectId, namedRows](const Taos::Result &r) {
        if (gen != m_gen)
            return;

        bool ok = r.ok;
        if (!ok) {
            refused(r.error);
        }

        // Send next element (recursive)
        sendElementsNext(projectId, namedRows);
    });
}

void CreateElements::refused(const Taos::Error &e)
{
    const QJsonObject said = e.fields().toObject();
    const QString field = said.value(u"field"_s).toString();
    switch (e.kind()) {
    case Taos::Error::Conflict:
        if (field == u"name"_s) {
            m_nameError = tr("Another project already has this name.");
            m_nameSuggestions = createelements_strings(said.value(u"suggestions"_s));
        } else if (field == u"slug"_s) {
            m_slugError = tr("Another project already has this short name.");
            m_slugSuggestions = createelements_strings(said.value(u"suggestions"_s));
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
    m_busy = false;
    m_gen++;
    Q_EMIT stateChanged();
    Q_EMIT formErrorChanged();
}

void CreateElements::reset()
{
    m_rows.clear();
    m_busy = false;
    m_gen++;
    m_projectId.clear();
    Q_EMIT rowsChanged();
    Q_EMIT stateChanged();
    Q_EMIT formErrorChanged();
}

void CreateElements::tryAgain()
{
    // Send only the failed rows, never the project again
    // The project is assumed to already exist
    QList<Row> failedRows;
    for (const auto &row : m_rows) {
        if (row.failed)
            failedRows.append(row);
    }

    if (failedRows.isEmpty()) {
        m_gen++;
        Q_EMIT stateChanged();
        Q_EMIT formErrorChanged();
        Q_EMIT allElementsSent(QVariantMap());
        return;
    }

    // Send only the failed rows
    sendFailedElements(failedRows);
}

void CreateElements::sendFailedElements(const QList<Row> &failedRows)
{
    if (failedRows.isEmpty()) {
        m_gen++;
        Q_EMIT stateChanged();
        Q_EMIT formErrorChanged();
        Q_EMIT allElementsSent(QVariantMap());
        return;
    }

    const Row &row = failedRows.first();
    const QString &slug = row.slug;
    const QString &name = row.name;

    if (m_projectId.isEmpty()) {
        m_formError = tr("Project must be created first.");
        m_gen++;
        Q_EMIT stateChanged();
        Q_EMIT formErrorChanged();
        return;
    }

    client()->http(u"POST"_s, u"/api/projects/%1/elements"_s.arg(m_projectId), {}, QJsonObject{
        {u"name"_s, name},
        {u"slug"_s, slug},
        {u"type"_s, row.kind},
    })->then(this, [this, gen = m_gen, failedRows](const Taos::Result &r) {
        if (gen != m_gen)
            return;

        bool ok = r.ok;
        if (!ok) {
            refused(r.error);
        }

        // Send remaining failed rows
        QList<Row> remaining;
        for (int i = 1; i < failedRows.size(); ++i)
            remaining.append(failedRows[i]);

        sendFailedElements(remaining);
    });
}

} // namespace Taos::ProjectsApp