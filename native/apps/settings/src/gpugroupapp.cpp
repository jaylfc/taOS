// SPDX-License-Identifier: AGPL-3.0-or-later
#include "gpugroupapp.h"

#include <QCoreApplication>
#include <QJsonArray>
#include <QRegularExpression>

using namespace Qt::StringLiterals;

namespace TaosSettings::GpuPlacement {

namespace {
QString tr(const char *s) { return QCoreApplication::translate("GpuPlacement", s); }

QString memorySentence(int ramLimitMib)
{
    return ramLimitMib > 0 ? u' ' + tr("Its app group may use up to %1 of memory.").arg(sizeGb(ramLimitMib)) : QString();
}
} // namespace

QHash<QString, QString> parseLocalCards(const QJsonObject &doc)
{
    QHash<QString, QString> out;
    for (const QJsonValue &v : doc.value(u"cards"_s).toArray()) {
        const QString uuid = v.toObject().value(u"uuid"_s).toString(), pci = v.toObject().value(u"pci"_s).toString();
        if (!uuid.isEmpty() && !pci.isEmpty())
            out.insert(uuid, pci);
    }
    return out;
}

int memoryLimitMib(const QString &limit)
{
    static const QRegularExpression re(u"\\A([1-9][0-9]{0,6})(MiB|GiB)\\z"_s);
    const QRegularExpressionMatch m = re.match(limit);
    if (!m.hasMatch())
        return -1;
    return m.captured(2) == u"GiB"_s ? m.captured(1).toInt() * 1024 : m.captured(1).toInt();
}

int defaultRamMib(const QString &manifestLimit, const QString &groupDefault)
{
    return memoryLimitMib(manifestLimit.isEmpty() ? groupDefault : manifestLimit);
}

Choice parseGroupAppPlacement(const QJsonObject &o, const QHash<QString, QString> &pciByUuid)
{
    Choice c;
    for (const QJsonValue &v : o.value(u"gpus"_s).toArray()) {
        const QString pci = v.toString();
        const QString uuid = pciByUuid.key(pci);
        c.gpus << (uuid.isEmpty() ? pci : uuid);
    }
    c.anyCard = c.gpus.isEmpty();
    const QString memory = o.value(u"memory"_s).toString();
    c.ramLimitMib = memory == u"none"_s ? kNoLimit : memoryLimitMib(memory);
    return c;
}

QStringList groupAppArgs(const QString &appId, const Choice &c, bool withCards, const QHash<QString, QString> &pciByUuid,
                         QStringList *missing)
{
    QStringList a{u"placement"_s, u"set"_s, appId};
    if (withCards) {
        if (c.anyCard || c.gpus.isEmpty()) {
            a << u"--gpu"_s << u"auto"_s;
        } else {
            for (const QString &uuid : c.gpus) {
                const QString pci = pciByUuid.value(uuid);
                if (pci.isEmpty())
                    *missing << uuid;
                else
                    a << u"--gpu"_s << pci;
            }
        }
    }
    if (!missing->isEmpty())
        return {};
    a << u"--memory"_s << (c.ramLimitMib > 0 ? u"%1MiB"_s.arg(c.ramLimitMib)
                                       : c.ramLimitMib == kNoLimit ? u"none"_s : u"default"_s) << u"--json"_s;
    return a;
}

QStringList groupAppResetArgs(const QString &appId) { return {u"placement"_s, u"clear"_s, appId, u"--json"_s}; }

QString groupAppEffect(const QString &name, const Choice &c, const Devices &d)
{
    QString out;
    if (c.anyCard || c.gpus.isEmpty()) {
        out = tr("%1 uses the graphics card on this computer with the most graphics memory.").arg(name);
    } else {
        QStringList labels;
        for (const QString &t : c.gpus)
            for (const Card &card : d.cards)
                if (card.uuid == t && card.connected)
                    labels << tr("the %1").arg(cardLabel(card, d.cards));
        if (labels.isEmpty())
            out = tr("%1 is set to a card that is not connected. It gets no graphics card until you choose another.").arg(name);
        else if (labels.size() == 1)
            out = tr("%1 can use %2 only.").arg(name, labels.first());
        else
            out = tr("%1 can use %2.").arg(name, labels.join(tr(" and ")));
        if (!labels.isEmpty() && labels.size() < c.gpus.size())
            out += u' ' + tr("A chosen card is not connected.");
    }
    return out + memorySentence(c.ramLimitMib);
}

QString unknownCardEffect(const QString &name, int ramLimitMib)
{
    return tr("taOS cannot tell which graphics card %1 gets on this computer: its graphics driver did not name one.").arg(name)
        + memorySentence(ramLimitMib);
}

QString memoryOnlyEffect(const QString &name, int ramLimitMib)
{
    const QString out = tr("%1 does not use a graphics card for its own work, so only its memory can be limited.").arg(name);
    return ramLimitMib > 0 ? out + memorySentence(ramLimitMib) : out + u' ' + tr("There is no memory limit.");
}

} // namespace TaosSettings::GpuPlacement
