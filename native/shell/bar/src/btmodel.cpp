// SPDX-License-Identifier: AGPL-3.0-or-later
// BtEntry, BtModel and BtFilterModel: the device rows the BlueZ client keeps and the menus show.
#include "bluezclient.h"

// ---- models --------------------------------------------------------------

namespace {
// Audio sink, headset and hands-free service classes (the 16-bit Bluetooth SIG numbers).
bool hasAudioUuid(const QStringList &uuids) {
    for (const QString &u : uuids) {
        const QString s = u.left(8).toLower();
        if (s == QLatin1String("0000110b") || s == QLatin1String("0000110d") || s == QLatin1String("00001108")
            || s == QLatin1String("0000111e") || s == QLatin1String("00001131"))
            return true;
    }
    return false;
}
}  // namespace

bool BtEntry::isAudio() const {
    if (icon.startsWith(QLatin1String("audio-"))) return true;
    return hasAudioUuid(uuids);
}

static QString stateWords(const BtEntry &e) {
    if (e.busy) return QObject::tr("working");
    if (e.paired) return e.connected ? QObject::tr("connected") : QObject::tr("not connected");
    return QObject::tr("nearby, not paired");
}

QString BtModel::describe(const BtEntry &e) {
    QStringList p{e.name, stateWords(e)};
    if (e.battery >= 0) p << QObject::tr("battery %1 percent").arg(e.battery);
    return p.join(QStringLiteral(", "));
}

QString BtModel::detail(const BtEntry &e) {
    QString s = stateWords(e);
    if (!s.isEmpty()) s[0] = s.at(0).toUpper();
    if (e.battery >= 0) s += QStringLiteral(", ") + QObject::tr("battery %1 %").arg(e.battery);
    return s;
}

QHash<int, QByteArray> BtModel::roleNames() const {
    return {{PathRole, "path"}, {NameRole, "name"}, {PairedRole, "paired"}, {ConnectedRole, "connected"},
            {BatteryRole, "battery"}, {BusyRole, "busy"}, {RssiRole, "rssi"}, {DescriptionRole, "description"},
            {IconRole, "icon"}, {AddressRole, "address"}, {AudioRole, "audio"}, {UuidsRole, "uuids"}, {ModaliasRole, "modalias"}, {DetailRole, "detail"}};
}

QVariant BtModel::data(const QModelIndex &i, int role) const {
    if (!i.isValid() || i.row() < 0 || i.row() >= m_rows.size()) return {};
    const BtEntry &e = m_rows.at(i.row());
    switch (role) {
    case PathRole: return e.path;
    case NameRole: case Qt::DisplayRole: return e.name;
    case PairedRole: return e.paired;
    case ConnectedRole: return e.connected;
    case BatteryRole: return e.battery;
    case BusyRole: return e.busy;
    case RssiRole: return e.rssi;
    case DescriptionRole: return describe(e);
    case DetailRole: return detail(e);
    case IconRole: return e.icon;
    case AddressRole: return e.address;
    case AudioRole: return e.isAudio();
    case UuidsRole: return e.uuids;
    case ModaliasRole: return e.modalias;
    case Qt::UserRole + 100: return e.hasName;
    }
    return {};
}

int BtModel::find(const QString &path) const {
    for (int i = 0; i < m_rows.size(); ++i)
        if (m_rows.at(i).path == path) return i;
    return -1;
}

const BtEntry *BtModel::entry(const QString &path) const {
    const int i = find(path);
    return i < 0 ? nullptr : &m_rows.at(i);
}

void BtModel::upsert(const BtEntry &e) {
    const int i = find(e.path);
    if (i < 0) {
        beginInsertRows({}, int(m_rows.size()), int(m_rows.size()));
        m_rows.append(e);
        endInsertRows();
    } else {
        m_rows[i] = e;
        emit dataChanged(index(i), index(i));
    }
}

void BtModel::remove(const QString &path) {
    const int i = find(path);
    if (i < 0) return;
    beginRemoveRows({}, i, i);
    m_rows.removeAt(i);
    endRemoveRows();
}

void BtModel::clear() {
    beginResetModel();
    m_rows.clear();
    endResetModel();
}

bool BtFilterModel::filterAcceptsRow(int row, const QModelIndex &parent) const {
    const QModelIndex i = sourceModel()->index(row, 0, parent);
    const bool paired = i.data(BtModel::PairedRole).toBool();
    if (m_paired) return paired && (!m_audio || i.data(BtModel::AudioRole).toBool());
    return !paired && i.data(Qt::UserRole + 100).toBool();  // nearby: only devices that gave a name
}

bool BtFilterModel::lessThan(const QModelIndex &a, const QModelIndex &b) const {
    if (m_paired) {
        const bool ca = a.data(BtModel::ConnectedRole).toBool(), cb = b.data(BtModel::ConnectedRole).toBool();
        if (ca != cb) return ca;
    } else {
        const int ra = a.data(BtModel::RssiRole).toInt() / 10, rb = b.data(BtModel::RssiRole).toInt() / 10;
        if (ra != rb) return ra > rb;
    }
    return a.data(BtModel::NameRole).toString().compare(b.data(BtModel::NameRole).toString(), Qt::CaseInsensitive) < 0;
}
