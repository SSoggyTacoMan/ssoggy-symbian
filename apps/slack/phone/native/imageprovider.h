// image://symbslack/... : direct mode's replacement for the relay's /media, /avatar and /emoji
// (paths built by js/direct.js imageUrl()).
//
//   m/<px>/<c|s>/<base64url of an image URL>      fetched, scaled to px; c = round
//   l/<px>/<rrggbb>/<base64url of a name>          letter avatar (round, that colour)
//   e/<px>/<base64url of a URL | ->/<b64url name>  an emoji picture with alpha, or a lettered
//                                                  tile when there is none
//
// Same look as the relay (media.py): opaque images, round ones with the black chat
// background baked into the corners (no clip or alpha blending in QML 1.1); emoji keep their
// alpha so they sit on any chip. Only https image hosts the relay allows are fetched, and
// only files.slack.com (private files) gets the Slack session. Results are cached on disk.
// Fetching blocks, so QML Images using it set `asynchronous: true` (Qt then calls the
// provider on a loader thread).

#ifndef SYMBSLACK_IMAGEPROVIDER_H
#define SYMBSLACK_IMAGEPROVIDER_H

#include <QtDeclarative/QDeclarativeImageProvider>

class SymbslackImageProvider : public QDeclarativeImageProvider
{
public:
    SymbslackImageProvider();
    QImage requestImage(const QString &id, QSize *size, const QSize &requestedSize);
};

#endif
