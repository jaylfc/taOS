// SPDX-License-Identifier: AGPL-3.0-or-later
#include "chipcheck.h"
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <QFileInfo>
#include <QOffscreenSurface>
#include <QOpenGLContext>
#include <sys/stat.h>
#include <sys/sysmacros.h>

namespace ChipCheck {
namespace {

// The hardware behind a device node: its PCI (or platform) device in sysfs.
QString hardware(const QString &node) {
    struct stat st;
    if (node.isEmpty() || stat(QFile::encodeName(node).constData(), &st) != 0 || !S_ISCHR(st.st_mode)) return {};
    const QString entry = QStringLiteral("/sys/dev/char/%1:%2").arg(major(st.st_rdev)).arg(minor(st.st_rdev));
    const QString device = QFileInfo(entry + QStringLiteral("/device")).canonicalFilePath();
    // /dev/null and its like have no hardware behind them: the node itself then.
    return device.isEmpty() ? QFileInfo(entry).canonicalFilePath() : device;
}

QString openGlNode() {
    QOpenGLContext context;
    if (!context.create()) return {};
    QOffscreenSurface surface;
    surface.setFormat(context.format());
    surface.create();
    if (!context.makeCurrent(&surface)) return {};
    const EGLDisplay display = eglGetCurrentDisplay();
    const auto queryDisplay = reinterpret_cast<PFNEGLQUERYDISPLAYATTRIBEXTPROC>(eglGetProcAddress("eglQueryDisplayAttribEXT"));
    const auto queryDevice = reinterpret_cast<PFNEGLQUERYDEVICESTRINGEXTPROC>(eglGetProcAddress("eglQueryDeviceStringEXT"));
    EGLAttrib device = 0;
    QString node;
    if (display != EGL_NO_DISPLAY && queryDisplay && queryDevice && queryDisplay(display, EGL_DEVICE_EXT, &device)) {
        const auto egl = reinterpret_cast<EGLDeviceEXT>(device);
        const char *file = queryDevice(egl, EGL_DRM_DEVICE_FILE_EXT);
        if (!file) file = queryDevice(egl, EGL_DRM_RENDER_NODE_FILE_EXT);
        node = QString::fromLocal8Bit(file);
    }
    context.doneCurrent();
    return node;
}

}

bool sameChip(const QString &a, const QString &b) {
    const QString first = hardware(a);
    return !first.isEmpty() && first == hardware(b);
}

bool openGlIsOn(const QString &link) {
    const QFileInfo info(link);
    if (!info.exists() && !info.isSymLink()) return true;
    return sameChip(link, openGlNode());
}

}
