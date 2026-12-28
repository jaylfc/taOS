// SPDX-License-Identifier: AGPL-3.0-or-later
// WifiModel: the network rows the NetworkManager client keeps and the menu shows.
#include "nmclient.h"

// ---- model ---------------------------------------------------------------

QString WifiModel::strengthWord(int s) {
    if (s >= 67) return tr("strong");
    if (s >= 34) return tr("fair");
    return tr("weak");
}

QString WifiModel::describe(const WifiEntry &e) {
    return e.ssid + QStringLiteral(", ") + parts(e).join(QStringLiteral(", "));
}

QString WifiModel::detail(const WifiEntry &e) {
    QString s = parts(e).join(QStringLiteral(", "));
    if (!s.isEmpty()) s[0] = s.at(0).toUpper();
    return s;
}

QStringList WifiModel::parts(const WifiEntry &e) {
    QStringList p;
    if (e.active) p << tr("connected");
    else if (e.connecting) p << tr("connecting");
    else if (e.known) p << tr("saved");
    p << tr("signal %1").arg(strengthWord(e.strength));
    if (e.secured) p << tr("secured");
    if (!e.supported) p << tr("needs a work or school sign-in, not supported here");
    return p;
}

QHash<int, QByteArray> WifiModel::roleNames() const {
    return {{SsidRole, "ssid"}, {StrengthRole, "strength"}, {SecuredRole, "secured"}, {ActiveRole, "active"},
            {KnownRole, "known"}, {ConnectingRole, "connecting"}, {SupportedRole, "supported"},
            {DescriptionRole, "description"}, {DetailRole, "detail"}};
}

QVariant WifiModel::data(const QModelIndex &i, int role) const {
    if (!i.isValid() || i.row() < 0 || i.row() >= m_rows.size()) return {};
    const WifiEntry &e = m_rows.at(i.row());
    switch (role) {
    case SsidRole: case Qt::DisplayRole: return e.ssid;
    case StrengthRole: return e.strength;
    case SecuredRole: return e.secured;
    case ActiveRole: return e.active;
    case KnownRole: return e.known;
    case ConnectingRole: return e.connecting;
    case SupportedRole: return e.supported;
    case DescriptionRole: return describe(e);
    case DetailRole: return detail(e);
    }
    return {};
}

void WifiModel::setRows(const QList<WifiEntry> &rows) {
    bool same = rows.size() == m_rows.size();
    for (int i = 0; same && i < rows.size(); ++i) same = rows.at(i).ssid == m_rows.at(i).ssid;
    if (!same) {
        beginResetModel();
        m_rows = rows;
        endResetModel();
        return;
    }
    // Same networks in the same order: update in place so focus and hover survive.
    for (int i = 0; i < rows.size(); ++i) {
        const WifiEntry &a = m_rows.at(i), &b = rows.at(i);
        if (a.strength != b.strength || a.secured != b.secured || a.active != b.active || a.known != b.known
            || a.connecting != b.connecting || a.supported != b.supported) {
            m_rows[i] = b;
            emit dataChanged(index(i), index(i));
        } else {
            m_rows[i].apPath = b.apPath;
        }
    }
}
