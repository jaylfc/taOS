// SPDX-License-Identifier: AGPL-3.0-or-later
#include "createelements.h"

#include <QCoreApplication>
#include <QJsonObject>
#include <QSet>
#include <QUrl>
#include <QtQml/qqml.h>

#include "createengine.h"

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

namespace {
QString tr(const char *s) { return QCoreApplication::translate("CreateElements", s); }

QString noSlug() { return tr("Use at least one Latin letter or number."); }

QString refusal(const Taos::Error &e)
{
    switch (e.kind()) {
    case Taos::Error::Conflict: return tr("The project already has an element with this short name.");
    case Taos::Error::Network: return tr("No answer from your home device.");
    case Taos::Error::Server: return tr("Your home device had a problem.");
    case Taos::Error::Forbidden: return tr("You are not allowed to add elements here.");
    default: return e.userMessage();
    }
}
} // namespace

QHash<int, QByteArray> CreateElements::roleNames() const
{
    return {{NameRole, "name"}, {KindRole, "kind"}, {SlugRole, "slug"}, {ProblemRole, "problem"}, {SentRole, "sent"}};
}

QVariant CreateElements::data(const QModelIndex &index, int role) const
{
    if (index.row() < 0 || index.row() >= m_rows.size())
        return {};
    const Row &r = m_rows.at(index.row());
    switch (role) {
    case NameRole: return r.name;
    case KindRole: return r.kind;
    case SlugRole: return r.slug;
    case ProblemRole: return r.problem;
    case SentRole: return r.sent;
    }
    return {};
}

bool CreateElements::canSend() const
{
    bool any = false;
    for (const Row &r : m_rows) {
        if (r.name.trimmed().isEmpty())
            continue;
        if (r.slug.isEmpty())
            return false;
        any = true;
    }
    return any;
}

void CreateElements::touch(int row) { Q_EMIT dataChanged(index(row), index(row)); }

// Each named row's short name; two rows of one name get -2, -3.
void CreateElements::makeSlugs()
{
    QSet<QString> used;
    for (int i = 0; i < m_rows.size(); ++i) {
        Row &r = m_rows[i];
        const QString base = CreateEngine::slugFor(r.name);
        QString slug = base;
        for (int n = 2; !slug.isEmpty() && used.contains(slug); ++n) {
            const QString suffix = u"-%1"_s.arg(n);
            slug = base.left(63 - suffix.size()) + suffix;
        }
        used.insert(slug);
        const QString problem = !r.name.trimmed().isEmpty() && slug.isEmpty() ? noSlug() : QString();
        if (slug != r.slug || problem != r.problem) {
            r.slug = slug;
            r.problem = problem;
            touch(i);
        }
    }
}

void CreateElements::add(const QString &name)
{
    if (m_busy || !m_projectId.isEmpty())
        return;
    beginInsertRows({}, count(), count());
    m_rows.append({name, u"generic"_s, {}, {}, false});
    endInsertRows();
    makeSlugs();
    Q_EMIT changed();
}

void CreateElements::remove(int row)
{
    if (m_busy || !m_projectId.isEmpty() || row < 0 || row >= m_rows.size())
        return;
    beginRemoveRows({}, row, row);
    m_rows.removeAt(row);
    endRemoveRows();
    makeSlugs();
    Q_EMIT changed();
}

void CreateElements::setName(int row, const QString &name)
{
    if (m_busy || !m_projectId.isEmpty() || row < 0 || row >= m_rows.size() || m_rows.at(row).name == name)
        return;
    m_rows[row].name = name;
    touch(row);
    makeSlugs();
    Q_EMIT changed();
}

void CreateElements::setKind(int row, const QString &kind)
{
    if (m_busy || !m_projectId.isEmpty() || row < 0 || row >= m_rows.size() || kind.isEmpty())
        return;
    m_rows[row].kind = kind;
    touch(row);
}

void CreateElements::send(const QString &projectId)
{
    if (m_busy || projectId.isEmpty() || !client())
        return;
    m_projectId = projectId;
    m_busy = true;
    for (int i = 0; i < m_rows.size(); ++i) {
        if (!m_rows.at(i).sent && !m_rows.at(i).problem.isEmpty()) {
            m_rows[i].problem.clear();
            touch(i);
        }
    }
    Q_EMIT changed();
    sendFrom(0);
}

void CreateElements::sendFrom(int row)
{
    while (row < m_rows.size() && (m_rows.at(row).sent || m_rows.at(row).name.trimmed().isEmpty()))
        ++row;
    if (row >= m_rows.size()) {
        m_busy = false;
        Q_EMIT changed();
        for (const Row &r : std::as_const(m_rows))
            if (!r.sent && !r.name.trimmed().isEmpty())
                return;
        Q_EMIT allSent();
        return;
    }
    const Row &r = m_rows.at(row);
    const QJsonObject body{{u"name"_s, r.name.trimmed()}, {u"slug"_s, r.slug}, {u"type"_s, r.kind}};
    const QString path = u"/api/projects/%1/elements"_s.arg(QString::fromLatin1(QUrl::toPercentEncoding(m_projectId)));
    client()->http(u"POST"_s, path, {}, body)->then(this, [this, row, gen = m_gen](const Taos::Result &res) {
        if (gen != m_gen)
            return;
        m_rows[row].sent = res.ok();
        m_rows[row].problem = res.ok() ? QString() : refusal(res.error);
        touch(row);
        sendFrom(row + 1);
    });
}

void CreateElements::reset()
{
    ++m_gen;
    beginResetModel();
    m_rows.clear();
    endResetModel();
    m_projectId.clear();
    m_busy = false;
    Q_EMIT changed();
}

} // namespace Taos::ProjectsApp

namespace {
void registerCreateElementsTypes()
{
    qmlRegisterType<Taos::ProjectsApp::CreateElements>("Taos.Projects", 1, 0, "CreateElements");
}
Q_COREAPP_STARTUP_FUNCTION(registerCreateElementsTypes)
}
