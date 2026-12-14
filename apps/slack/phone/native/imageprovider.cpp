#include "imageprovider.h"

#include <QtCore/QBuffer>
#include <QtCore/QCryptographicHash>
#include <QtCore/QDir>
#include <QtCore/QEventLoop>
#include <QtCore/QFile>
#include <QtCore/QFileInfo>
#include <QtCore/QMutex>
#include <QtCore/QRegExp>
#include <QtCore/QStringList>
#include <QtCore/QThreadStorage>
#include <QtCore/QTimer>
#include <QtCore/QUrl>
#include <QtGui/QColor>
#include <QtGui/QDesktopServices>
#include <QtGui/QFont>
#include <QtGui/QImageIOHandler>
#include <QtGui/QImageReader>
#include <QtGui/QPainter>
#include <QtNetwork/QNetworkAccessManager>
#include <QtNetwork/QNetworkReply>
#include <QtNetwork/QNetworkRequest>

#include "native.h"

static const int MIN_PX = 16;
static const int MAX_PX = 360;
static const qint64 MAX_FETCH = 8 * 1024 * 1024;
static const qint64 MAX_DECODE_BYTES = 16 * 1024 * 1024;  // combined raster budget
static const int CACHE_FILES = 600;
static const QRgb BG = qRgb(0, 0, 0);          // the chat background, like media.py BG
static const QRgb TILE = qRgb(0x23, 0x25, 0x29);  // emoji_tile: theme "elevated"
static const QRgb TILE_TEXT = qRgb(0xd1, 0xd2, 0xd3);

// Stops the event loop as soon as a reply grows past MAX_FETCH, so the phone never
// buffers a whole oversized response just to reject it afterwards.
class FetchLoop : public QEventLoop
{
    Q_OBJECT
public:
    // why: no in-class initialisers before C++11
    FetchLoop() : exceeded(false) {}  // NOSONAR
    bool exceeded;
public slots:
    void onProgress(qint64 received, qint64 total)
    {
        if (received > MAX_FETCH || total > MAX_FETCH) {
            exceeded = true;
            quit();
        }
    }
};

static QByteArray fromBase64Url(const QString &s)
{
    QByteArray b = s.toLatin1();
    b.replace('-', '+').replace('_', '/');
    while (b.size() % 4)
        b.append('=');
    return QByteArray::fromBase64(b);
}

// ---------------------------------------------------------------- disk cache

static void pruneCache(const QString &dir)
{
    QDir d(dir);
    const QFileInfoList files = d.entryInfoList(QStringList() << QLatin1String("*.jpg") << QLatin1String("*.png"),
                                               QDir::Files | QDir::NoSymLinks, QDir::Time);
    const QRegExp owned(QLatin1String("[0-9a-f]{40}\\.(jpg|png)"));
    int count = 0;
    for (int i = 0; i < files.size(); ++i) {
        if (!owned.exactMatch(files.at(i).fileName()))
            continue;  // not ours: never count or delete it
        ++count;       // newest first: keep the first CACHE_FILES
        if (count > CACHE_FILES)
            QFile::remove(files.at(i).absoluteFilePath());
    }
}

static QString cacheDir()
{
    static QString dir;
    static QMutex lock;
    QMutexLocker l(&lock);
    if (dir.isEmpty()) {
        dir = QDesktopServices::storageLocation(QDesktopServices::CacheLocation);
        if (dir.isEmpty())
            dir = QDir::tempPath() + QLatin1String("/symbslack-cache");
        dir += QLatin1String("/img");
        QDir().mkpath(dir);
        pruneCache(dir);   // first use per run
    }
    return dir;
}

static QString cachePath(const QString &id, bool png)
{
    return cacheDir() + QLatin1Char('/') +
           QString::fromLatin1(QCryptographicHash::hash(id.toUtf8(), QCryptographicHash::Sha1).toHex()) +  // NOSONAR: cache filename only, not security
           QLatin1String(png ? ".png" : ".jpg");
}

// Save through the cache, pruning in batches so disk use stays bounded during a run.
static void cacheSave(const QString &path, const QImage &img, bool png, int quality)
{
    if (!img.save(path, png ? "PNG" : "JPG", png ? -1 : quality))
        return;
    static QMutex lock;
    static int writes = 0;
    QMutexLocker l(&lock);
    if (++writes % 32 == 0)
        pruneCache(QFileInfo(path).absolutePath());
}

// ---------------------------------------------------------------- fetching

static QThreadStorage<QNetworkAccessManager *> t_nam;

static QByteArray fetch(const QUrl &url)
{
    if (!Native::isSlackImageUrl(url))
        return QByteArray();  // never a general-purpose fetcher
    if (!t_nam.hasLocalData())
        t_nam.setLocalData(new QNetworkAccessManager);
    QNetworkRequest req(url);
    req.setRawHeader("User-Agent", Native::userAgent());
    if (Native::isSlackHost(url)) {
        // files.slack.com: private files need the session (the relay adds it the same way).
        const QList<QPair<QByteArray, QByteArray> > headers = Native::slackHeaders();
        // why: no range-for before C++11
        for (int i = 0; i < headers.size(); ++i)  // NOSONAR
            req.setRawHeader(headers.at(i).first, headers.at(i).second);
    }
    QNetworkReply *reply = t_nam.localData()->get(req);
    FetchLoop loop;
    QTimer timer;
    timer.setSingleShot(true);
    QObject::connect(&timer, SIGNAL(timeout()), &loop, SLOT(quit()));
    QObject::connect(reply, SIGNAL(finished()), &loop, SLOT(quit()));
    QObject::connect(reply, SIGNAL(downloadProgress(qint64,qint64)),
                     &loop, SLOT(onProgress(qint64,qint64)));
    timer.start(20000);
    loop.exec();
    QByteArray data;
    if (loop.exceeded) {
        reply->abort();
    } else if (reply->isFinished() && reply->error() == QNetworkReply::NoError) {
        // A redirect is not followed: Qt 4 hands it back as a finished reply with no image.
        if (reply->bytesAvailable() <= MAX_FETCH)
            data = reply->readAll();
    } else {
        reply->abort();
    }
    reply->deleteLater();
    return data;
}

// ---------------------------------------------------------------- drawing

static QImage flatten(const QImage &src)
{
    QImage out(src.size(), QImage::Format_RGB32);
    out.fill(BG);
    QPainter p(&out);
    p.drawImage(0, 0, src);
    return out;
}

static QImage circle(const QImage &square, int px)
{
    // Supersample the edge: paint at 2x with antialiasing, then scale down smoothly.
    const int big = px * 2;
    QImage canvas(big, big, QImage::Format_RGB32);
    canvas.fill(BG);
    QPainter p(&canvas);
    p.setRenderHint(QPainter::Antialiasing, true);
    p.setRenderHint(QPainter::SmoothPixmapTransform, true);
    p.setPen(Qt::NoPen);
    p.setBrush(QBrush(square.scaled(big, big, Qt::IgnoreAspectRatio, Qt::SmoothTransformation)));
    p.drawEllipse(0, 0, big, big);
    p.end();
    return canvas.scaled(px, px, Qt::IgnoreAspectRatio, Qt::SmoothTransformation);
}

// Decodes `data` at most about 2*px per side, or refuses what would not fit the heap.
static QImage decode(const QByteArray &data, int px, bool cover)
{
    QBuffer buf;
    buf.setData(data);
    buf.open(QIODevice::ReadOnly);
    QImageReader reader(&buf);
    const QSize orig = reader.size();
    if (orig.isEmpty())
        return QImage();
    const qint64 pixels = (qint64)orig.width() * orig.height();
    QSize scaled;  // empty: decode at full size
    if (orig.width() > px * 2 || orig.height() > px * 2) {
        scaled = orig;
        scaled.scale(px * 2, px * 2, cover ? Qt::KeepAspectRatioByExpanding : Qt::KeepAspectRatio);
        if (scaled.isEmpty())
            return QImage();
        if (!reader.supportsOption(QImageIOHandler::ScaledSize))
            scaled = QSize();
    }
    const QSize decoded = scaled.isEmpty() ? orig : scaled;
    const qint64 out = (qint64)decoded.width() * decoded.height();
    qint64 decoding;
    if (scaled.isEmpty()) {
        decoding = pixels;
    } else {
        const QByteArray format = reader.format().toLower();
        if (format == "jpeg" || format == "jpg") {
            // libjpeg decodes straight to 1/2, 1/4 or 1/8 size: never the full raster.
            const qint64 eighth = (qint64)((orig.width() + 7) / 8) * ((orig.height() + 7) / 8);
            decoding = qMax(4 * out, eighth) + out;
        } else {
            decoding = pixels + out;  // PNG/GIF: full size first, then scaled
        }
    }
    const qint64 side = qMin(decoded.width(), decoded.height());
    const qint64 after = out + (cover ? 2 * side * side : out);
    // why: no if-init statements before C++17
    if (qMax(decoding, after) * 4 > MAX_DECODE_BYTES)  // NOSONAR
        return QImage();
    if (!scaled.isEmpty())
        reader.setScaledSize(scaled);
    return reader.read();  // first frame of a GIF
}

static QImage shrink(const QByteArray &data, int px, bool round)
{
    QImage img = decode(data, px, round);
    if (img.isNull())
        return QImage();
    if (round) {
        const int s = qMin(img.width(), img.height());
        img = flatten(img.copy((img.width() - s) / 2, (img.height() - s) / 2, s, s));
        return circle(img, px);
    }
    img = flatten(img);
    return img.scaled(px, px, Qt::KeepAspectRatio, Qt::SmoothTransformation);
}

// An emoji picture keeps its alpha, centred in a px square (media.shrink_png).
static QImage emojiPicture(const QByteArray &data, int px)
{
    QImage img = decode(data, px, false);
    if (img.isNull())
        return QImage();
    img = img.convertToFormat(QImage::Format_ARGB32_Premultiplied)
             .scaled(px, px, Qt::KeepAspectRatio, Qt::SmoothTransformation);
    QImage out(px, px, QImage::Format_ARGB32_Premultiplied);
    out.fill(0);
    QPainter p(&out);
    p.drawImage((px - img.width()) / 2, (px - img.height()) / 2, img);
    return out;
}

static QString firstLetter(const QString &name)
{
    const QString n = name.trimmed();
    return n.isEmpty() ? QLatin1String("?") : n.left(1).toUpper();
}

static QImage letterAvatar(const QString &name, const QString &hex, int px)
{
    QColor color(QLatin1Char('#') + hex);
    if (!color.isValid())
        color = QColor(0x12, 0x64, 0xa3);   // AVATAR_PALETTE[0]
    const int big = px * 2;
    QImage canvas(big, big, QImage::Format_RGB32);
    canvas.fill(BG);
    QPainter p(&canvas);
    p.setRenderHint(QPainter::Antialiasing, true);
    p.setRenderHint(QPainter::TextAntialiasing, true);
    p.setPen(Qt::NoPen);
    p.setBrush(color);
    p.drawEllipse(0, 0, big, big);
    QFont f = p.font();
    f.setPixelSize(big / 2);
    f.setBold(true);
    p.setFont(f);
    p.setPen(Qt::white);
    p.drawText(QRect(0, 0, big, big), Qt::AlignCenter, firstLetter(name));
    p.end();
    return canvas.scaled(px, px, Qt::IgnoreAspectRatio, Qt::SmoothTransformation);
}

// No picture for this emoji: a small rounded tile with its first letter (media.emoji_tile),
// so a reaction chip still shows something and stays tappable.
static QImage emojiTile(const QString &name, int px)
{
    const int big = px * 2;
    QImage canvas(big, big, QImage::Format_ARGB32_Premultiplied);
    canvas.fill(0);
    QPainter p(&canvas);
    p.setRenderHint(QPainter::Antialiasing, true);
    p.setRenderHint(QPainter::TextAntialiasing, true);
    p.setPen(Qt::NoPen);
    p.setBrush(QColor(TILE));
    p.drawRoundedRect(QRectF(0, 0, big, big), big / 4.0, big / 4.0);
    QFont f = p.font();
    f.setPixelSize(big * 55 / 100);
    f.setBold(true);
    p.setFont(f);
    p.setPen(QColor(TILE_TEXT));
    p.drawText(QRect(0, 0, big, big), Qt::AlignCenter, firstLetter(name));
    p.end();
    return canvas.scaled(px, px, Qt::IgnoreAspectRatio, Qt::SmoothTransformation);
}

// ---------------------------------------------------------------- provider

SymbslackImageProvider::SymbslackImageProvider()
    : QDeclarativeImageProvider(QDeclarativeImageProvider::Image)
{
}

QImage SymbslackImageProvider::requestImage(const QString &id, QSize *size, const QSize &)  // NOSONAR
{
    QImage out;
    const QStringList parts = id.split(QLatin1Char('/'));
    if (parts.size() >= 4) {
        const QString kind = parts.at(0);
        const int px = qBound(MIN_PX, parts.at(1).toInt(), MAX_PX);
        const bool png = kind == QLatin1String("e");
        const QString path = cachePath(id, png);
        if (QFile::exists(path))
            out.load(path);
        if (out.isNull()) {
            bool keep = true;   // a fallback tile is not cached: the picture may come later
            if (kind == QLatin1String("l")) {
                out = letterAvatar(QString::fromUtf8(fromBase64Url(parts.at(3))), parts.at(2), px);
            } else if (kind == QLatin1String("m")) {
                const QByteArray data = fetch(QUrl::fromEncoded(fromBase64Url(parts.at(3))));
                if (!data.isEmpty())
                    out = shrink(data, px, parts.at(2) == QLatin1String("c"));
            } else if (png) {
                if (parts.at(2) != QLatin1String("-")) {  // NOSONAR
                    const QByteArray data = fetch(QUrl::fromEncoded(fromBase64Url(parts.at(2))));
                    if (!data.isEmpty())
                        out = emojiPicture(data, px);
                }
                if (out.isNull()) {
                    out = emojiTile(QString::fromUtf8(fromBase64Url(parts.at(3))), px);
                    keep = false;
                }
            }
            if (!out.isNull() && keep)
                cacheSave(path, out, png, px <= 160 ? 70 : 80);
        }
    }
    if (size)
        *size = out.size();
    return out;
}

#include "imageprovider.moc"
