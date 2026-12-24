// SPDX-License-Identifier: AGPL-3.0-or-later
#include "owner.h"

#include <QFile>

#include <sys/stat.h>
#include <unistd.h>

using namespace Qt::StringLiterals;

namespace TaosAppGroups {

QString ownerDir()
{
    // The account's own runtime directory, from the system. A caller cannot choose another one.
    const uid_t uid = ::geteuid();
    const QString parent = u"/run/user/%1"_s.arg(uid);
    struct stat st{};
    const QByteArray p = QFile::encodeName(parent);
    // lstat: a symlink is not a directory. No rights for group or others.
    if (::lstat(p.constData(), &st) != 0 || !S_ISDIR(st.st_mode) || st.st_uid != uid || (st.st_mode & 077) != 0)
        return {};
    return parent + u"/taos"_s;
}

} // namespace TaosAppGroups
