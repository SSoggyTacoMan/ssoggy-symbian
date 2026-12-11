// Sleep timer picker: presets, "end of this song", and a custom length in
// 5-minute steps up to 12 hours. The timer itself runs on the relay
// (relay/symspot_relay/sleep.py, from BitChord's SleepTimer.kt), so it
// keeps time while the phone sleeps and works when the phone is a remote.
//
// An Item holding the dialogs side by side, like TrackMenu.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../js/haptic.js" as Haptic

Item {
    id: picker
    property Item store

    function open() {
        choices.clear();
        if (store.sleep)
            choices.append({name: "Off", action: "off", minutes: 0});
        var presets = [15, 30, 45, 60];
        for (var i = 0; i < presets.length; i++)
            choices.append({name: label(presets[i]), action: "minutes", minutes: presets[i]});
        if (store.track)
            choices.append({name: "End of this song", action: "track", minutes: 0});
        choices.append({name: "Custom…", action: "custom", minutes: 0});
        dialog.selectedIndex = -1;
        dialog.open();
    }

    // 95 -> "1 h 35 min"
    function label(minutes) {
        if (minutes < 60)
            return minutes + " min";
        var h = Math.floor(minutes / 60);
        var m = minutes % 60;
        return h + " h" + (m > 0 ? " " + m + " min" : "");
    }

    function choose(row) {
        if (row.action === "custom") {
            customSlider.value = 90;
            customDialog.open();
            return;
        }
        Haptic.play(row.action === "off" ? "toggleOff" : "select");
        if (row.action === "off")
            store.command("sleep", {off: true});
        else if (row.action === "track")
            store.command("sleep", {end_of_track: true});
        else
            store.command("sleep", {minutes: row.minutes});
    }

    ListModel { id: choices }

    SelectionDialog {
        platformInverted: skin.light
        id: dialog
        titleText: "Sleep timer"
        model: choices

        delegate: MenuItem {
            platformInverted: skin.light
            text: model.name
            onClicked: {
                dialog.selectedIndex = index;
                dialog.accept();
            }
        }

        onAccepted: {
            if (selectedIndex >= 0 && selectedIndex < choices.count)
                picker.choose(choices.get(selectedIndex));
        }
    }

    CommonDialog {
        platformInverted: skin.light
        id: customDialog
        titleText: "Sleep in…"
        buttonTexts: ["Start", "Cancel"]

        content: Item {
            width: parent.width
            height: customColumn.height + 2 * platformStyle.paddingLarge

            Column {
                id: customColumn
                x: platformStyle.paddingLarge
                y: platformStyle.paddingLarge
                width: parent.width - 2 * platformStyle.paddingLarge
                spacing: platformStyle.paddingMedium

                Text {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    color: skin.text
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: platformStyle.fontSizeLarge
                    font.bold: true
                    text: picker.label(Math.round(customSlider.value))
                }

                Slider {
                    platformInverted: skin.light
                    id: customSlider
                    width: parent.width
                    minimumValue: 5
                    maximumValue: 720
                    stepSize: 5
                    value: 90
                }
            }
        }

        onButtonClicked: {
            if (index !== 0)
                return;
            Haptic.play("select");
            picker.store.command("sleep", {minutes: Math.round(customSlider.value)});
        }
    }
}
