// SPDX-License-Identifier: AGPL-3.0-or-later
#include "createelements.h"

#include <QCoreApplication>
#include <QJsonArray>
#include <QJsonObject>
#include <QQmlEngine>

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

CreateElements::CreateElements(QObject *parent) : QObject(parent) {}

void CreateElements::addRow(const QString &n)
{
    Row row{n, "generic", generateSlug(n), false};
    m_rows.append(row);
    Q_EMIT rowsChanged();
}

void CreateElements::removeRow(int i)
{
    if (i < 0 || i >= m_rows.size()) return;
    m_rows.removeAt(i);
    Q_EMIT rowsChanged();
}

int CreateElements::rowCount() const { return m_rows.size(); }

QStringList CreateElements::rowNames() const
{
    QStringList o;
    for (const auto &r : m_rows) o << r.name;
    return o;
}

QStringList CreateElements::rowKinds() const
{
    QStringList o;
    for (const auto &r : m_rows) o << r.kind;
    return o;
}

QStringList CreateElements::rowSlugs() const
{
    QStringList o;
    for (const auto &r : m_rows) o << r.slug;
    return o;
}

QString CreateElements::generateSlug(const QString &n)
{
    QString o; bool g = false;
    for (const QChar c : n.normalized(QString::NormalizationForm_KD).toLower()) {
        if ((c >= u'a' && c <= u'z') || (c >= u'0' && c <= u'9')) {
            if (g && !o.isEmpty()) o += u'-';
            o += c; g = false;
        } else if (!c.isMark() && c != u'\'' && c != QChar(0x2019)) g = true;
    }
    o.truncate(63); while (o.endsWith(u'-')) o.chop(1);
    return o.isEmpty() ? {} : o;
}

QStringList CreateElements::usedBaseSlugs() const
{
    QStringList o; QSet<QString> s;
    for (const auto &r : m_rows)
        if (!r.slug.isEmpty() && !s.contains(r.slug)) o << r.slug, s.insert(r.slug);
    return o;
}

bool CreateElements::slugExists(const QString &s) const
{
    for (const auto &r : m_rows)
        if (r.slug == s) return true;
    return false;
}

QStringList createelements_strings(const QJsonValue &v)
{
    QStringList o;
    for (const QJsonValue &i : v.toArray()) o << i.toString();
    return o;
}

void CreateElements::submit(const QString &n, const QString &s, const QString &d)
{
    QList<Row> nr; QSet<QString> us;
    for (const auto &r : m_rows) {
        if (r.name.trimmed().isEmpty()) continue;
        QString b = generateSlug(r.name);
        if (b.isEmpty()) { Row rw = r; rw.failed = true; nr.append(rw); continue; }
        QString sl = b; int su = 2;
        while (us.contains(sl)) sl = b + QString("-%1").arg(su++);
        Row rw = r; rw.slug = sl; nr.append(rw); us.insert(sl);
    }
    if (nr.isEmpty()) { m_formError = tr("At least one element name is required."); m_busy = false; m_gen++; Q_EMIT stateChanged(); Q_EMIT formErrorChanged(); return; }
    m_gen++; m_busy = true; m_formError.clear(); m_projectId.clear(); Q_EMIT busyChanged(); Q_EMIT stateChanged(); Q_EMIT formErrorChanged();
    auto *c = this->client();
    if (!c) { m_busy = false; m_formError = tr("No client available."); m_gen++; Q_EMIT stateChanged(); Q_EMIT formErrorChanged(); return; }
    QJsonObject pb{{u"name"_s, n.trimmed()}, {u"slug"_s, s}, {u"description"_s, d.trimmed()}};
    c->http(u"POST"_s, u"/api/projects"_s, {}, pb)->then(this, [this, gen = m_gen](const Taos::Result &r) {
        if (gen != m_gen) return;
        m_busy = false; m_gen++; Q_EMIT stateChanged(); Q_EMIT formErrorChanged();
        if (!r.ok()) { refused(r.error); Q_EMIT projectRefused(); return; }
        QJsonObject ro = r.value.toObject();
        m_projectId = ro.value(u"id"_s).toString();
        if (m_projectId.isEmpty()) { m_formError = tr("Your home device sent an answer this app does not understand."); Q_EMIT stateChanged(); Q_EMIT formErrorChanged(); return; }
        sendElements(m_projectId, nr);
    });
}

void CreateElements::sendElements(const QString &pid, const QList<Row> &nr)
{
    int i = -1;
    for (int j = 0; j < nr.size(); ++j) if (!nr[j].failed) { i = j; break; }
    if (i == -1) { m_gen++; Q_EMIT stateChanged(); Q_EMIT formErrorChanged(); Q_EMIT allElementsSent(QVariantMap()); return; }
    const Row &r = nr[i]; const QString &nme = r.name, &sl = r.slug;
    m_failedRow = i;
    cfhttp(pid, nme, sl, r.kind, i, nr);
}

void CreateElements::sendElementsNext(const QString &pid, const QList<Row> &nr)
{
    int i = -1;
    for (int j = 0; j < nr.size(); ++j) if (!nr[j].failed) { i = j; break; }
    if (i == -1) { m_gen++; Q_EMIT stateChanged(); Q_EMIT formErrorChanged(); Q_EMIT allElementsSent(QVariantMap()); return; }
    const Row &r = nr[i]; const QString &nme = r.name, &sl = r.slug;
    cfhttp(pid, nme, sl, r.kind, i, nr);
}

void CreateElements::cfhttp(const QString &pid, const QString &n, const QString &s, const QString &t, int i, const QList<Row> &nr)
{
    client()->http(u"POST"_s, u"/api/projects/%1/elements"_s.arg(pid), {}, QJsonObject{{u"name"_s, n}, {u"slug"_s, s}, {u"type"_s, t}})->then(this, [this, gen = m_gen, pid, nr, i](const Taos::Result &r) {
        if (gen != m_gen) return;
        if (r.ok) sendElementsNext(pid, nr);
        else { refused(r.error); for (auto &r : m_rows) if (r.name == n && r.slug == s) { r.failed = true; break; } Q_EMIT elementFailed(i, n); sendElementsNext(pid, nr); }
    });
}

void CreateElements::refused(const Taos::Error &e)
{
    const QJsonObject said = e.fields().toObject(); const QString f = said.value(u"field"_s).toString();
    switch (e.kind()) {
    case Taos::Error::Conflict:
        if (f == u"name"_s) { m_nameError = tr("Another project already has this name."); m_nameSuggestions = createelements_strings(said.value(u"suggestions"_s)); }
        else if (f == u"slug"_s) { m_slugError = tr("Another project already has this short name."); m_slugSuggestions = createelements_strings(said.value(u"suggestions"_s)); }
        else { m_formError = tr("That name or short name is already in use. Change one and try again."); }
        break;
    case Taos::Error::Forbidden: m_formError = tr("You are not allowed to create projects here."); break;
    case Taos::Error::Validation:
    case Taos::Error::BadRequest: m_formError = tr("Your home device did not accept these details. Check them and try again."); break;
    case Taos::Error::Network: m_formError = tr("No answer from your home device. Check the connection and try again."); break;
    case Taos::Error::Server: m_formError = tr("Your home device had a problem. Try again in a moment."); break;
    default: m_formError = e.userMessage();
    }
    m_busy = false; m_gen++; Q_EMIT stateChanged(); Q_EMIT formErrorChanged();
}

void CreateElements::reset()
{
    m_rows.clear(); m_busy = false; m_gen++; m_projectId.clear();
    Q_EMIT rowsChanged(); Q_EMIT stateChanged(); Q_EMIT formErrorChanged();
}

void CreateElements::tryAgain()
{
    for (auto &r : m_rows) if (r.failed) r.failed = false;
    QList<Row> fr; for (const auto &r : m_rows) if (r.failed) fr.append(r);
    if (fr.isEmpty()) { m_gen++; Q_EMIT stateChanged(); Q_EMIT formErrorChanged(); Q_EMIT allElementsSent(QVariantMap()); return; }
    sendFailedElements(fr);
}

void CreateElements::sendFailedElements(const QList<Row> &fr)
{
    if (fr.isEmpty()) { m_gen++; Q_EMIT stateChanged(); Q_EMIT formErrorChanged(); Q_EMIT allElementsSent(QVariantMap()); return; }
    const Row &r = fr.first(); const QString &n = r.name, &s = r.slug;
    if (m_projectId.isEmpty()) { m_formError = tr("Project must be created first."); m_gen++; Q_EMIT stateChanged(); Q_EMIT formErrorChanged(); return; }
    client()->http(u"POST"_s, u"/api/projects/%1/elements"_s.arg(m_projectId), {}, QJsonObject{{u"name"_s, n}, {u"slug"_s, s}, {u"type"_s, r.kind}})->then(this, [this, gen = m_gen, fr](const Taos::Result &r) {
        if (gen != m_gen) return;
        if (!r.ok) { refused(r.error); for (auto &r : m_rows) if (r.name == n && r.slug == s) r.failed = false; }
        QList<Row> remaining; for (int i = 1; i < fr.size(); ++i) remaining.append(fr[i]);
        sendFailedElements(remaining);
    });
}

Taos::Client *CreateElements::client() const { return Taos::defaultClient(); }
} // namespace Taos::ProjectsApp