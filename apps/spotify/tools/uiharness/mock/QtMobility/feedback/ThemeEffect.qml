import QtQuick 2.15
// Qt Mobility ThemeEffect: no vibration on a desktop. The enum values only need to exist.
QtObject {
    enum Effect { Basic, Sensitive, BasicButton, SensitiveButton, BasicKeypad, SensitiveKeypad, BasicSlider, SensitiveSlider, BasicItem, SensitiveItem, ItemScroll, ItemPick, ItemDrop, ItemMoveOver, BounceEffect, CheckBox, MultipleCheckBox, Editor, TextSelection, BlankSelection, LineSelection, EmptyLineSelection, PopUp, PopupOpen, PopupClose, Flick, StopFlick, MultiPointTouchActivate, RotateStep, LongPress, PositiveTap }
    property int effect: 0
    function play() {}
}
