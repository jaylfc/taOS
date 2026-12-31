// SPDX-License-Identifier: AGPL-3.0-or-later
#include "indexer.h"

using namespace Qt::StringLiterals;

namespace Taos::Store::Indexer {

QString foldForMatch(const QString &text)
{
    const QString parts = text.normalized(QString::NormalizationForm_KD).toLower();
    QString out;
    out.reserve(parts.size());
    for (const QChar c : parts) {
        switch (c.unicode()) {
        case 0x00DF: out += "ss"_L1; break;
        case 0x00E6: out += "ae"_L1; break;
        case 0x0153: out += "oe"_L1; break;
        case 0x00FE: out += "th"_L1; break;
        case 0x00F8: out += u'o'; break;
        case 0x00F0:
        case 0x0111: out += u'd'; break;
        case 0x0142: out += u'l'; break;
        case 0x0131: out += u'i'; break;
        default:
            if (c.category() != QChar::Mark_NonSpacing) out += c;
        }
    }
    return out;
}

} // namespace Taos::Store::Indexer
