// ID3 tag reading for the phone's music library (split from locallibrary.cpp).
#include "id3tags.h"

#include <QBuffer>
#include <QFile>
#include <QIODevice>

namespace id3 {
namespace {

const qint64 kMaxFrame = 4 * 1024 * 1024;

int be32(const uchar *p) { return (p[0] << 24) | (p[1] << 16) | (p[2] << 8) | p[3]; }
int be24(const uchar *p) { return (p[0] << 16) | (p[1] << 8) | p[2]; }
int synchsafe(const uchar *p)
{
    return ((p[0] & 0x7f) << 21) | ((p[1] & 0x7f) << 14) | ((p[2] & 0x7f) << 7) | (p[3] & 0x7f);
}

// Undo ID3 "unsynchronisation": every FF 00 becomes FF.
QByteArray deunsync(const QByteArray &in)
{
    QByteArray out;
    out.reserve(in.size());
    for (int i = 0; i < in.size(); ++i) {
        out.append(in[i]);
        if (uchar(in[i]) == 0xff && i + 1 < in.size() && in[i + 1] == 0)
            ++i;
    }
    return out;
}

QString utf16(const char *p, int n, bool bigEndian)
{
    QString s;
    s.reserve(n / 2);
    for (int i = 0; i + 1 < n; i += 2) {
        ushort c = bigEndian ? ushort((uchar(p[i]) << 8) | uchar(p[i + 1]))
                             : ushort((uchar(p[i + 1]) << 8) | uchar(p[i]));
        if (c == 0)
            break;
        s.append(QChar(c));
    }
    return s;
}

// Text in one of ID3's four encodings, up to the first terminator (v2.4
// separates several values with one; we keep the first).
QString decodeText(char enc, const char *p, int n)
{
    switch (enc) {
    case 1:  // UTF-16 with a byte order mark
        if (n >= 2 && uchar(p[0]) == 0xfe && uchar(p[1]) == 0xff)
            return utf16(p + 2, n - 2, true);
        if (n >= 2 && uchar(p[0]) == 0xff && uchar(p[1]) == 0xfe)
            return utf16(p + 2, n - 2, false);
        return utf16(p, n, false);
    case 2:  // UTF-16BE
        return utf16(p, n, true);
    case 3: {  // UTF-8
        int len = 0;
        while (len < n && p[len])
            ++len;
        return QString::fromUtf8(p, len);
    }
    default: {  // ISO-8859-1
        int len = 0;
        while (len < n && p[len])
            ++len;
        return QString::fromLatin1(p, len);
    }
    }
}

QString frameText(const QByteArray &data)
{
    if (data.isEmpty())
        return QString();
    return decodeText(data[0], data.constData() + 1, data.size() - 1).trimmed();
}

// Where a terminated string in `enc` ends (index after its terminator).
int skipString(const QByteArray &d, int pos, char enc)
{
    if (enc == 1 || enc == 2) {
        while (pos + 1 < d.size() && (d[pos] || d[pos + 1]))
            pos += 2;
        return pos + 2;
    }
    while (pos < d.size() && d[pos])
        ++pos;
    return pos + 1;
}

// APIC (v2.3/2.4): enc, MIME type\0, picture type, description\0, data.
// PIC (v2.2):      enc, 3-letter format, picture type, description\0, data.
void takePicture(const QByteArray &d, bool v22, Tags &tags)
{
    if (d.size() < 4)
        return;
    char enc = d[0];
    int pos = v22 ? 4 : skipString(d, 1, 0);
    if (pos >= d.size())
        return;
    int type = uchar(d[pos]);
    pos = skipString(d, pos + 1, enc);
    if (pos >= d.size())
        return;
    // Keep the first picture, unless a front cover comes later.
    if (tags.pictureType == 3 || (tags.pictureType >= 0 && type != 3))
        return;
    tags.picture = d.mid(pos);
    tags.pictureType = type;
}

void takeFrame(const QByteArray &id, const QByteArray &d, bool v22, Tags &tags)
{
    if (id == "TIT2" || id == "TT2")
        tags.title = frameText(d);
    else if (id == "TPE1" || id == "TP1")
        tags.artist = frameText(d);
    else if (id == "TPE2" || id == "TP2")
        tags.albumArtist = frameText(d);
    else if (id == "TALB" || id == "TAL")
        tags.album = frameText(d);
    else if (id == "TRCK" || id == "TRK")
        tags.number = frameText(d).section(QLatin1Char('/'), 0, 0).toInt();
    else if (id == "TLEN" || id == "TLE")
        tags.ms = frameText(d).toInt();
    else if (id == "APIC" || id == "PIC")
        takePicture(d, v22, tags);
}

bool wanted(const QByteArray &id, bool wantPicture)
{
    static const char *ids[] = {"TIT2", "TT2", "TPE1", "TP1", "TPE2", "TP2", "TALB", "TAL",
                                "TRCK", "TRK", "TLEN", "TLE"};
    for (unsigned i = 0; i < sizeof(ids) / sizeof(ids[0]); ++i) {
        if (id == ids[i])
            return true;
    }
    return wantPicture && (id == "APIC" || id == "PIC");
}

// Walks the frames of a tag body (after the 10-byte header) in `dev`,
// from its current position to `end`.
void readFrames(QIODevice *dev, qint64 end, int version, bool wantPicture, Tags &tags)
{
    const bool v22 = version == 2;
    const int headerSize = v22 ? 6 : 10;
    while (dev->pos() + headerSize <= end) {
        QByteArray h = dev->read(headerSize);
        if (h.size() < headerSize)
            return;
        const uchar *p = reinterpret_cast<const uchar *>(h.constData());
        if (p[0] == 0)
            return;  // padding: no more frames
        QByteArray id = h.left(v22 ? 3 : 4);
        for (int i = 0; i < id.size(); ++i) {
            char c = id[i];
            if (!((c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9')))
                return;  // not a frame: broken tag or padding
        }
        qint64 size = v22 ? be24(p + 3) : version == 4 ? synchsafe(p + 4) : be32(p + 4);
        if (size <= 0 || dev->pos() + size > end)
            return;
        // v2.3 flags: compressed (0x80) or encrypted (0x40) in byte 9.
        // v2.4 flags: compressed 0x08, encrypted 0x04, unsynchronised 0x02,
        // data length indicator 0x01, all in byte 9.
        uchar format = v22 ? 0 : p[9];
        bool unreadable = version == 3 ? (format & 0xc0) : version == 4 ? (format & 0x0c) : false;
        if (unreadable || !wanted(id, wantPicture) || size > kMaxFrame) {
            dev->seek(dev->pos() + size);
            continue;
        }
        QByteArray d = dev->read(size);
        if (version == 4) {
            if (format & 0x02)
                d = deunsync(d);
            if ((format & 0x01) && d.size() >= 4)
                d = d.mid(4);
        }
        takeFrame(id, d, v22, tags);
    }
}

void readId3v2(QFile &file, bool wantPicture, Tags &tags)
{
    file.seek(0);
    QByteArray h = file.read(10);
    if (h.size() < 10 || !h.startsWith("ID3"))
        return;
    const uchar *p = reinterpret_cast<const uchar *>(h.constData());
    int version = p[3];
    if (version < 2 || version > 4)
        return;
    uchar flags = p[5];
    qint64 size = synchsafe(p + 6);
    qint64 end = qMin<qint64>(10 + size, file.size());

    if ((flags & 0x80) && version < 4) {
        // The whole tag is unsynchronised: undo it in memory, then read
        // the frames from there.
        QByteArray body = deunsync(file.read(qMin<qint64>(size, kMaxFrame)));
        QBuffer buf(&body);
        buf.open(QIODevice::ReadOnly);
        if (version == 3 && (flags & 0x40) && body.size() >= 4)
            buf.seek(4 + be32(reinterpret_cast<const uchar *>(body.constData())));
        readFrames(&buf, body.size(), version, wantPicture, tags);
        return;
    }

    if ((flags & 0x40) && version >= 3) {
        // Skip the extended header.
        QByteArray x = file.read(4);
        if (x.size() < 4)
            return;
        const uchar *xp = reinterpret_cast<const uchar *>(x.constData());
        file.seek(version == 4 ? 10 + synchsafe(xp) : 14 + be32(xp));
    }
    readFrames(&file, end, version, wantPicture, tags);
}

QString latin1Field(const QByteArray &d, int from, int len)
{
    QByteArray f = d.mid(from, len);
    int n = f.indexOf('\0');
    if (n >= 0)
        f.truncate(n);
    return QString::fromLatin1(f).trimmed();
}

void readId3v1(QFile &file, Tags &tags)
{
    if (file.size() < 128)
        return;
    file.seek(file.size() - 128);
    QByteArray d = file.read(128);
    if (d.size() < 128 || !d.startsWith("TAG"))
        return;
    if (tags.title.isEmpty())
        tags.title = latin1Field(d, 3, 30);
    if (tags.artist.isEmpty())
        tags.artist = latin1Field(d, 33, 30);
    if (tags.album.isEmpty())
        tags.album = latin1Field(d, 63, 30);
    if (tags.number == 0 && d[125] == 0 && d[126] != 0)
        tags.number = uchar(d[126]);
}

}  // namespace

void readV2(QFile &file, bool wantPicture, Tags &tags)
{
    readId3v2(file, wantPicture, tags);
}

void readV1(QFile &file, Tags &tags)
{
    readId3v1(file, tags);
}

}  // namespace id3
