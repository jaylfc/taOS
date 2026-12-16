// SPDX-License-Identifier: AGPL-3.0-or-later
#include "gpuplacement.h"

#include <QCoreApplication>
#include <QJsonArray>
#include <QUrl>

using namespace Qt::StringLiterals;

namespace TaosSettings::GpuPlacement {

namespace {
QString tr(const char *s) { return QCoreApplication::translate("GpuPlacement", s); }

qint64 mb(const QJsonObject &o, const QString &key)
{
    const QJsonValue v = o.value(key);
    return v.isDouble() ? qint64(v.toDouble()) : -1;
}

// 8192 -> "8 GB", 6656 -> "6.5 GB"
QString gb(qint64 mib)
{
    const double g = double(mib) / 1024.0;
    const double rounded = qRound(g * 10.0) / 10.0;
    if (qFuzzyCompare(rounded, double(qRound(rounded))))
        return tr("%1 GB").arg(qRound(rounded));
    return tr("%1 GB").arg(rounded, 0, 'f', 1);
}

const Card *findCard(const QString &token, const QList<Card> &cards)
{
    for (const Card &c : cards)
        if (c.uuid == token || QString::number(c.index) == token)
            return &c;
    return nullptr;
}

// "the A", "the A or the B", "the A, the B or the C"
QString joinCards(const QStringList &labels)
{
    QStringList the;
    for (const QString &l : labels)
        the << tr("the %1").arg(l);
    if (the.size() <= 1)
        return the.value(0);
    const QString last = the.takeLast();
    return tr("%1 or %2").arg(the.join(u", "_s), last);
}
} // namespace

Devices parseDevices(const QJsonObject &doc)
{
    Devices d;
    const QJsonArray arr = doc.value(u"devices"_s).toArray();
    for (const QJsonValue &v : arr) {
        const QJsonObject o = v.toObject();
        Card c;
        c.uuid = o.value(u"uuid"_s).toString();
        c.index = o.value(u"index"_s).toInt(-1);
        if (c.uuid.isEmpty() && c.index >= 0)
            c.uuid = QString::number(c.index);
        c.name = o.value(u"name"_s).toString().trimmed();
        if (c.name.isEmpty())
            c.name = tr("Graphics card %1").arg(c.index + 1);
        c.totalMb = mb(o, u"total_mb"_s);
        c.usedMb = mb(o, u"used_mb"_s);
        c.memoryKnown = o.value(u"memory_known"_s).toBool(c.totalMb > 0) && c.totalMb > 0;
        c.connected = o.value(u"connected"_s).toBool(true);
        d.cards << c;
    }
    // A reading without the flag counts as read only when it named cards: unknown is never "no cards".
    d.probeAvailable = doc.value(u"probe_available"_s).toBool(!arr.isEmpty());
    return d;
}

Choice parsePlacement(const QJsonObject &row)
{
    Choice c;
    const QJsonValue g = row.value(u"gpus"_s);
    if (g.isArray()) {
        for (const QJsonValue &t : g.toArray()) {
            if (t.isString())
                c.gpus << t.toString();
            else if (t.isDouble())
                c.gpus << QString::number(qRound(t.toDouble()));
        }
        c.anyCard = c.gpus.isEmpty();
    }
    const QJsonValue r = row.value(u"ram_limit_mib"_s);
    c.ramLimitMib = r.isDouble() && r.toInt() > 0 ? r.toInt() : -1;
    return c;
}

QString apiPath(const QString &kind, const QString &id)
{
    return u"/api/gpu/placement/%1/%2"_s.arg(QString::fromUtf8(QUrl::toPercentEncoding(kind)),
                                             QString::fromUtf8(QUrl::toPercentEncoding(id)));
}

QJsonObject apiPayload(const QString &kind, const Choice &c)
{
    QJsonObject body;
    if (c.anyCard || c.gpus.isEmpty()) {
        body.insert(u"gpus"_s, u"any"_s);
    } else {
        QJsonArray arr;
        for (const QString &g : c.gpus)
            arr.append(g);
        body.insert(u"gpus"_s, arr);
    }
    body.insert(u"ram_limit_mib"_s, ramCapApplies(kind) && c.ramLimitMib > 0 ? QJsonValue(c.ramLimitMib) : QJsonValue(QJsonValue::Null));
    return body;
}

QStringList appGroupArgs(const QString &group, const Choice &c)
{
    const bool any = c.anyCard || c.gpus.isEmpty();
    return {u"placement"_s, u"set"_s, u"--group"_s, group,
            u"--gpu"_s, any ? u"any"_s : c.gpus.join(u','),
            u"--memory"_s, c.ramLimitMib > 0 ? u"%1MiB"_s.arg(c.ramLimitMib) : u"none"_s,
            u"--json"_s};
}

bool ramCapApplies(const QString &kind)
{
    // The controller enforces a model's cap (gpu_broker/placement_resolve.py); an app group's is its container's
    // memory limit. An app's or an engine's cap is stored but not applied yet, so the page does not offer it.
    return kind == kModel || kind == kAppGroup;
}

QString cardLabel(const Card &card, const QList<Card> &all)
{
    int same = 0;
    for (const Card &c : all)
        if (c.name == card.name)
            ++same;
    if (same <= 1)
        return card.name;
    return tr("%1 (slot %2)").arg(card.name).arg(card.index + 1);
}

QString memoryLine(const Card &card)
{
    if (!card.memoryKnown)
        return tr("Memory use unknown");
    if (card.usedMb < 0)
        return tr("%1 of graphics memory").arg(gb(card.totalMb));
    return tr("%1, %2 in use").arg(gb(card.totalMb), gb(card.usedMb));
}

QStringList canonicalGpus(const QStringList &tokens, const Devices &d)
{
    QStringList out;
    for (const QString &t : tokens) {
        const Card *card = d.probeAvailable ? findCard(t, d.cards) : nullptr;
        out << (card && !card->uuid.isEmpty() ? card->uuid : t);
    }
    out.removeDuplicates();
    return out;
}

QVariantMap cardView(const Card &card, const QList<Card> &all)
{
    const double used = card.memoryKnown && card.usedMb >= 0 && card.totalMb > 0
                            ? qBound(0.0, double(card.usedMb) / double(card.totalMb), 1.0) : -1.0;
    return {{u"uuid"_s, card.uuid}, {u"index"_s, card.index}, {u"label"_s, cardLabel(card, all)},
            {u"memoryLine"_s, memoryLine(card)}, {u"usedFraction"_s, used},
            {u"memoryKnown"_s, card.memoryKnown}, {u"connected"_s, card.connected}};
}

QString effectSentence(const QString &subjectName, const QString &kind, const Choice &c, const Devices &d)
{
    const QString name = subjectName.isEmpty() ? tr("This") : subjectName;
    if (!d.probeAvailable)
        return tr("taOS could not read the graphics cards just now, so it cannot say where %1 will run. "
                  "Your choice is kept and used once the cards can be read.").arg(name);
    if (d.cards.isEmpty())
        return tr("%1 runs on the processor: this computer has no graphics card taOS can use.").arg(name);

    QString out;
    if (c.anyCard || c.gpus.isEmpty()) {
        out = tr("%1 can use any graphics card. taOS picks one with room.").arg(name);
    } else {
        QStringList labels;
        int missing = 0;
        for (const QString &t : c.gpus) {
            const Card *card = findCard(t, d.cards);
            if (card && card->connected)
                labels << cardLabel(*card, d.cards);
            else
                ++missing;
        }
        if (labels.isEmpty())
            out = tr("%1 is set to a card that is not connected. Its work will not run until you choose another card.").arg(name);
        else if (labels.size() == 1)
            out = tr("%1 will use %2 only. If it is busy, its work waits.").arg(name, joinCards(labels));
        else
            out = tr("%1 can use %2, whichever has room first.").arg(name, joinCards(labels));
        if (missing == 1 && !labels.isEmpty())
            out += u' ' + tr("One chosen card is not connected.");
        else if (missing > 1 && !labels.isEmpty())
            out += u' ' + tr("%1 chosen cards are not connected.").arg(missing);
    }
    if (ramCapApplies(kind) && c.ramLimitMib > 0)
        out += u' ' + tr("It may use up to %1 of memory.").arg(gb(c.ramLimitMib));
    return out;
}

QString resetSentence(const QString &subjectName, const QString &kind, const Choice &current, const Devices &d)
{
    QString out = effectSentence(subjectName, kind, Choice{}, d);
    if (ramCapApplies(kind) && current.ramLimitMib > 0)
        out += u' ' + tr("Its memory limit of %1 is removed.").arg(gb(current.ramLimitMib));
    return out;
}

QString restartNote(const QString &subjectName, const QString &kind)
{
    const QString name = subjectName.isEmpty() ? tr("this") : subjectName;
    if (kind == kAppGroup)
        return tr("Apps in %1 use the new setting the next time they open. Nothing is closed for you: "
                  "close and reopen them when it suits you.").arg(name);
    return tr("Work that is already running finishes where it is. New work for %1 follows the new setting. "
              "Nothing is restarted for you.").arg(name);
}

QString shortSummary(const Choice &c, const Devices &d)
{
    if (d.probeAvailable && d.cards.isEmpty())
        return tr("Processor");
    if (c.anyCard || c.gpus.isEmpty())
        return tr("Any card");
    QStringList labels;
    for (const QString &t : c.gpus)
        if (const Card *card = findCard(t, d.cards))
            labels << cardLabel(*card, d.cards);
    if (labels.isEmpty())
        return d.probeAvailable ? tr("Card not connected") : tr("Chosen cards");
    return labels.join(tr(" and "));
}

} // namespace TaosSettings::GpuPlacement
