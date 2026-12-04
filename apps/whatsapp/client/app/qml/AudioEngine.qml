import QtQuick 1.1
import QtMultimediaKit 1.1

// Loaded through a Loader so the app still runs if the phone lacks QtMultimediaKit:
// voice notes then show "can't play on this phone" instead of breaking the UI.
Audio {
    autoLoad: true
    volume: 1.0
}
