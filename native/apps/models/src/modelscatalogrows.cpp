// SPDX-License-Identifier: AGPL-3.0-or-later
// Row projections for ModelsCatalogEngine: computer names, downloaded models,
// active downloads, and available models from the shared catalogue.
#include "modelscatalogengine.h"

#include <QSet>

#include <algorithm>
#include <tuple>

using namespace Qt::StringLiterals;

namespace Taos::Apps {

namespace {

QString formatMb(double mb)
{
    if (mb <= 0)
        return {};
    if (mb >= 1024.0)
        return QStringLiteral("%1 GB").arg(mb / 1024.0, 0, 'f', 1);
    return QStringLiteral("%1 MB").arg(qRound(mb));
}

QString realComputerName(const QJsonObject &w)
{
    for (const auto key : {"display_name"_L1, "name"_L1, "hostname"_L1}) {
        const QString v = w.value(key).toString().trimmed();
        if (!v.isEmpty())
            return v;
    }
    return QObject::tr("Other computer");
}

QString compatLabel(const QString &compat)
{
    if (compat == u"yellow"_s)
        return QObject::tr("May be slow");
    if (compat == u"red"_s)
        return QObject::tr("Too large");
    return QObject::tr("Recommended");
}

} // namespace

QString ModelsCatalogEngine::controllerName() const
{
    if (m_machines)
        return m_machines->label(m_machines->controller());
    return tr("Controller");
}

QStringList ModelsCatalogEngine::computerNames() const
{
    QStringList names;
    QSet<QString> seen;
    for (const QJsonValue &v : m_workers) {
        const QString name = realComputerName(v.toObject());
        if (!seen.contains(name)) {
            seen.insert(name);
            names << name;
        }
    }
    return names;
}

int ModelsCatalogEngine::downloadedCount() const
{
    int n = m_controllerFiles.size();
    for (const QJsonValue &v : m_workers) {
        const QJsonObject w = v.toObject();
        for (const QJsonValue &b : w.value("backends"_L1).toArray())
            n += b.toObject().value("models"_L1).toArray().size();
        n += w.value("models"_L1).toArray().size();
    }
    return n;
}

QVariantList ModelsCatalogEngine::downloadedModels() const
{
    const QString needle = m_query.trimmed().toLower();
    QVariantList out;

    if (m_sourceFilter != u"workers"_s && m_computerFilter.isEmpty()) {
        for (const QJsonValue &v : m_controllerFiles) {
            const QJsonObject f = v.toObject();
            const QString filename = f.value("filename"_L1).toString(u"unknown"_s);
            if (!needle.isEmpty() && !filename.toLower().contains(needle))
                continue;
            const QString modelId = f.value("model_id"_L1).toString();
            out << QVariantMap{
                {u"id"_s, u"local:"_s + filename},
                {u"filename"_s, filename},
                {u"size"_s, formatMb(f.value("size_mb"_L1).toDouble())},
                {u"format"_s, f.value("format"_L1).toString().toUpper()},
                {u"computer"_s, controllerName()},
                {u"hostKind"_s, u"controller"_s},
                {u"modelId"_s, modelId},
                {u"canDelete"_s, admin() && !modelId.isEmpty()},
                {u"deleting"_s, !modelId.isEmpty() && m_deletingModelId == modelId},
                {u"deleteError"_s, m_deleteErrors.value(modelId)},
            };
        }
    }

    if (m_sourceFilter != u"local"_s) {
        for (const QJsonValue &wv : m_workers) {
            const QJsonObject w = wv.toObject();
            const QString comp = realComputerName(w);
            if (!m_computerFilter.isEmpty() && comp != m_computerFilter)
                continue;
            auto appendModel = [&](const QJsonValue &mv, const QString &backend) {
                const QString name = mv.isString()
                    ? mv.toString()
                    : mv.toObject().value("name"_L1).toString(mv.toObject().value("id"_L1).toString());
                if (name.isEmpty())
                    return;
                if (!needle.isEmpty() && !name.toLower().contains(needle) && !comp.toLower().contains(needle))
                    return;
                out << QVariantMap{
                    {u"id"_s, u"worker:"_s + comp + u":"_s + name},
                    {u"filename"_s, name},
                    {u"size"_s, formatMb(mv.toObject().value("size_mb"_L1).toDouble())},
                    {u"format"_s, backend.toUpper()},
                    {u"computer"_s, comp},
                    {u"hostKind"_s, u"worker"_s},
                    {u"canDelete"_s, false},
                    {u"deleting"_s, false},
                    {u"deleteError"_s, QString()},
                };
            };
            for (const QJsonValue &bv : w.value("backends"_L1).toArray()) {
                const QJsonObject b = bv.toObject();
                const QString bName = b.value("type"_L1).toString(b.value("name"_L1).toString());
                for (const QJsonValue &mv : b.value("models"_L1).toArray())
                    appendModel(mv, bName);
            }
            for (const QJsonValue &mv : w.value("models"_L1).toArray())
                appendModel(mv, QString());
        }
    }
    return out;
}

QVariantList ModelsCatalogEngine::activeDownloads() const
{
    // the hash has no order of its own: start order, then name
    QList<DownloadItem> items = m_downloads.values();
    std::sort(items.begin(), items.end(), [](const DownloadItem &a, const DownloadItem &b) {
        return std::tie(a.started, a.turn, a.name, a.downloadId) < std::tie(b.started, b.turn, b.name, b.downloadId);
    });
    // Retry asks the catalogue for the model: without one there it could only fail
    QSet<QString> known;
    for (const QJsonValue &v : m_catalogModels) {
        const QJsonObject m = v.toObject();
        if (!m.value("variants"_L1).toArray().isEmpty())
            known.insert(m.value("id"_L1).toString());
    }
    QVariantList out;
    for (const DownloadItem &it : std::as_const(items)) {
        out << QVariantMap{
            {u"downloadId"_s, it.downloadId},
            {u"modelId"_s, it.modelId},
            {u"name"_s, it.name},
            {u"percent"_s, it.percent},
            {u"status"_s, it.status},
            {u"error"_s, it.error},
            {u"canRetry"_s, !it.modelId.isEmpty() && known.contains(it.modelId)},
        };
    }
    return out;
}

QVariantList ModelsCatalogEngine::availableModels() const
{
    const QString needle = m_query.trimmed().toLower();
    QVariantList out;
    for (const QJsonValue &v : m_catalogModels) {
        const QJsonObject m = v.toObject();
        const QString id = m.value("id"_L1).toString();
        const QString name = m.value("name"_L1).toString(id);
        const QString desc = m.value("description"_L1).toString();
        if (!needle.isEmpty() && !name.toLower().contains(needle) && !desc.toLower().contains(needle))
            continue;
        QString variantId;
        double smallestMb = 0;
        for (const QJsonValue &vv : m.value("variants"_L1).toArray()) {
            const QJsonObject vo = vv.toObject();
            const double sz = vo.value("size_mb"_L1).toDouble();
            if (variantId.isEmpty() || (sz > 0 && (smallestMb <= 0 || sz < smallestMb))) {
                variantId = vo.value("id"_L1).toString();
                if (sz > 0)
                    smallestMb = sz;
            }
        }
        QStringList caps;
        for (const QJsonValue &cv : m.value("capabilities"_L1).toArray())
            caps << cv.toString();
        const QString compat = m.value("compatibility"_L1).toString(u"green"_s);
        const auto dl = m_downloads.value(id);
        const bool isDownloading = dl.status == u"starting"_s || dl.status == u"downloading"_s;
        const bool isErrored = dl.status == u"error"_s;
        out << QVariantMap{
            {u"id"_s, id},
            {u"name"_s, name},
            {u"description"_s, desc},
            {u"compatibility"_s, compat},
            {u"compatLabel"_s, compatLabel(compat)},
            {u"capabilities"_s, caps},
            {u"size"_s, formatMb(smallestMb)},
            {u"variantId"_s, variantId},
            {u"installed"_s, m.value("has_downloaded_variant"_L1).toBool()},
            {u"downloading"_s, isDownloading},
            {u"downloadError"_s, isErrored ? dl.error : QString()},
        };
    }
    return out;
}

} // namespace Taos::Apps
