// Belle touch feedback effects; see js/haptic.js. Loaded by main.qml.
import QtQuick 1.1
import QtMobility.feedback 1.1

Item {
    ThemeEffect { id: tap; effect: ThemeEffect.BasicButton }
    ThemeEffect { id: light; effect: ThemeEffect.SensitiveItem }
    ThemeEffect { id: confirm; effect: ThemeEffect.ItemDrop }
    ThemeEffect { id: longPress; effect: ThemeEffect.LongPress }

    function play(kind) {
        if (kind === "light")
            light.play();
        else if (kind === "confirm")
            confirm.play();
        else if (kind === "long")
            longPress.play();
        else
            tap.play();
    }
}
