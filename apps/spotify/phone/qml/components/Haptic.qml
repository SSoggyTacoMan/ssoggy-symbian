// Belle touch feedback effects; see js/haptic.js (the meanings, from
// BitChord's Haptics.kt). Loaded by main.qml.
//
// Each meaning maps onto the nearest Qt Mobility 1.1 ThemeEffect. Only a few
// effects are used, all from QFeedbackEffect's theme list: BasicButton,
// SensitiveItem, ItemDrop and LongPress were already in use; CheckBox and
// SensitiveButton are new here and not yet felt on the N8.
import QtQuick 1.1
import QtMobility.feedback 1.1

Item {
    ThemeEffect { id: basicButton; effect: ThemeEffect.BasicButton }
    ThemeEffect { id: sensitiveItem; effect: ThemeEffect.SensitiveItem }
    ThemeEffect { id: itemDrop; effect: ThemeEffect.ItemDrop }
    ThemeEffect { id: longPress; effect: ThemeEffect.LongPress }
    ThemeEffect { id: checkBox; effect: ThemeEffect.CheckBox }
    ThemeEffect { id: sensitiveButton; effect: ThemeEffect.SensitiveButton }

    function play(kind) {
        switch (kind) {
        case "tick": sensitiveItem.play(); break;
        case "select": itemDrop.play(); break;
        case "toggleOn": checkBox.play(); break;
        case "toggleOff": sensitiveButton.play(); break;
        case "expand": longPress.play(); break;
        // tap, skipNext, skipPrev, resume, pause: a firm button click.
        default: basicButton.play(); break;
        }
    }
}
