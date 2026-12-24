// SPDX-License-Identifier: AGPL-3.0-or-later
#include "toastcontroller.h"

#include <QFileInfo>
#include <QIcon>
#include <QPainter>
#include <QUrl>
#include <cmath>
#include <cstdio>

#include "applaunch.h"
#include "toastmodel.h"
#include "toastsettings.h"

using namespace Qt::StringLiterals;

ToastController::ToastController(ToastModel *model, ToastSettings *settings, QObject *parent)
    : QObject(parent), m_model(model), m_settings(settings)
{
    auto *icons = new taos::IconWatch({}, this);
    connect(icons, &taos::IconWatch::changed, this, &ToastController::iconsChanged);
    m_launch = [](const QString &program) {
        QString err;
        if (taos::launchApp(program, {}, &err))
            return true;
        fprintf(stderr, "taos-toasts: cannot start %s: %s\n", qPrintable(program), qPrintable(err));
        return false;
    };
}

QObject *ToastController::modelObject() const { return m_model; }
QObject *ToastController::settingsObject() const { return m_settings; }

void ToastController::requestKeyboard(bool on)
{
    if (m_keyboard == on)
        return;
    m_keyboard = on;
    Q_EMIT keyboardChanged();
}

void ToastController::requestFocus()
{
    if (!m_model->rowCount())
        return; // nothing to focus
    requestKeyboard(true);
    Q_EMIT focusRequested();
}

void ToastController::openHistory() { m_launch(u"taos-notifications"_s); }

namespace {
// Every picture on a toast is round. A tile (a photo, or an app icon on a filled square, rounded or not) is cut to the
// largest circle inside it. Told by its pixels: that circle lies wholly on filled ones. Anything with a shape of its
// own is left as it is (null).
QPixmap roundTile(const QImage &img, const QSize &want)
{
    int l = img.width(), t = img.height(), r = -1, b = -1;
    for (int y = 0; y < img.height(); ++y)
        for (int x = 0; x < img.width(); ++x)
            if (img.pixelColor(x, y).alpha() >= 128) {
                l = qMin(l, x); r = qMax(r, x);
                t = qMin(t, y); b = qMax(b, y);
            }
    const int w = r - l + 1, h = b - t + 1;
    if (w < 8 || w * 10 < img.width() * 6 || qAbs(w - h) * 25 > w)
        return {};
    const QPointF mid(l + w / 2.0, t + h / 2.0);
    const double rad = qMin(w, h) / 2.0;
    for (int i = 0; i < 72; ++i) {
        const double a = i * M_PI / 36;
        const QPoint at(int(mid.x() + (rad - 1.5) * std::cos(a)), int(mid.y() + (rad - 1.5) * std::sin(a)));
        if (img.pixelColor(at).alpha() < 250)
            return {};
    }
    const int side = qMin(want.width(), want.height());
    QImage out(side, side, QImage::Format_ARGB32_Premultiplied);
    out.fill(Qt::transparent);
    QPainter g(&out);
    g.setRenderHints(QPainter::Antialiasing | QPainter::SmoothPixmapTransform);
    const double scale = side / (2 * rad);
    QBrush brush(img);
    brush.setTransform(QTransform::fromTranslate(-mid.x(), -mid.y()) * QTransform::fromScale(scale, scale)
                       * QTransform::fromTranslate(side / 2.0, side / 2.0));
    g.setPen(Qt::NoPen);
    g.setBrush(brush);
    g.drawEllipse(QRectF(0, 0, side, side));
    g.end();
    return QPixmap::fromImage(out);
}
} // namespace

QPixmap ToastIconProvider::requestPixmap(const QString &rawId, QSize *size, const QSize &requested)
{
    const QSize want = requested.isValid() && requested.width() > 0 ? requested : QSize(64, 64);
    // The id arrives percent-encoded from QML (a path has slashes and maybe spaces).
    QString id = QUrl::fromPercentEncoding(taos::IconWatch::plainId(rawId).toUtf8());
    if (id.startsWith(u"file://"_s))
        id = QUrl(id).toLocalFile();
    QIcon ic;
    if (id.startsWith(u'/')) {
        if (QFileInfo(id).isFile())
            ic = QIcon(id);
    } else if (!id.isEmpty()) {
        ic = QIcon::fromTheme(id);
        if (ic.isNull())
            ic = QIcon::fromTheme(id.toLower());
        if (ic.isNull()) // a hicolor tree without an index.theme (a bare prefix): look for the scalable file
            for (const QString &d : QIcon::themeSearchPaths()) {
                const QString f = d + u"/hicolor/scalable/apps/"_s + id + u".svg"_s;
                if (QFileInfo::exists(f)) { ic = QIcon(f); break; }
            }
    }
    QPixmap pm;
    if (!ic.isNull()) {
        QImage big = ic.pixmap(want * 2).toImage(); // twice the size, so a cut tile stays sharp
        big.setDevicePixelRatio(1);
        pm = roundTile(big, want);
        if (pm.isNull())
            pm = ic.pixmap(want);
    }
    if (pm.isNull()) {
        pm = QPixmap(1, 1); // "no icon": the QML draws the app's initial
        pm.fill(Qt::transparent);
    }
    if (size)
        *size = pm.size();
    return pm;
}
