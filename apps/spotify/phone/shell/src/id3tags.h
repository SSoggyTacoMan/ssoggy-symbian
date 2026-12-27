#ifndef SYMSPOT_ID3TAGS_H
#define SYMSPOT_ID3TAGS_H

#include <QByteArray>
#include <QString>

class QFile;

// Just enough of ID3v1 and ID3v2.2/2.3/2.4 for title, artist, album, track
// number, length and the cover. Frames are read one at a time with seeks,
// so a big cover we don't need is never loaded.
namespace id3 {

struct Tags
{
    QString title, artist, album, albumArtist;
    int number;
    int ms;
    QByteArray picture;
    int pictureType;  // 3 = front cover; -1 = none yet

    Tags() : number(0), ms(0), pictureType(-1) {}
};

// ID3v2 at the start of the file; the cover only when `wantPicture`.
void readV2(QFile &file, bool wantPicture, Tags &tags);
// ID3v1 at the end: fills only what v2 left empty.
void readV1(QFile &file, Tags &tags);

}  // namespace id3

#endif
