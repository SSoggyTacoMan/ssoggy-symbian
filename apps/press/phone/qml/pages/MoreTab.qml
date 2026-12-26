// Meer: search, settings, and disconnecting.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../components"
import "../js/strings.js" as S
import "../js/theme.js" as T

Item {
    id: tab
    property variant client
    property variant app
    property bool ready: client ? true : false

    Header { id: header; title: S.tabMore }
    Flickable {
        id: flick
        anchors { left: parent.left; right: parent.right; top: header.bottom; bottom: parent.bottom }
        contentHeight: rows.height
        clip: true
        Column {
            id: rows
            width: flick.width
            SettingRow { title: S.search; onClicked: tab.app.openSearch() }
            SettingRow { title: S.refreshAll; onClicked: { tab.client.sync(true); tab.app.toast(tab.client.offline ? S.errOffline : S.refreshing); } }
            SettingRow {
                title: S.settingPictures; detail: S.settingPicturesText
                toggle: true; checked: tab.ready && tab.client.showPictures
                onClicked: tab.client.setSetting("pictures", !tab.client.showPictures)
            }
            SettingRow {
                title: S.settingOnOpen; detail: S.settingOnOpenText
                toggle: true; checked: tab.ready && tab.client.refreshOnOpen
                onClicked: tab.client.setSetting("onOpen", !tab.client.refreshOnOpen)
            }
            SettingRow {
                title: S.settingPrefetch; detail: S.settingPrefetchText
                toggle: true; checked: tab.ready && tab.client.prefetchOn
                onClicked: tab.client.setSetting("prefetch", !tab.client.prefetchOn)
            }
            SettingRow {
                title: S.settingLite; detail: S.settingLiteText
                toggle: true; checked: tab.ready && tab.client.liteMode
                onClicked: tab.client.setSetting("lite", !tab.client.liteMode)
            }
            SettingRow {
                title: S.settingMeter; detail: S.settingMeterText
                toggle: true; checked: tab.ready && tab.client.showMeter
                onClicked: tab.client.setSetting("meter", !tab.client.showMeter)
            }
            Item {
                width: parent.width
                height: 64
                PlainText {
                    anchors { left: parent.left; leftMargin: T.pad; verticalCenter: parent.verticalCenter }
                    text: S.settingTextSize
                    font.pixelSize: T.normal - 1
                }
                Row {
                    anchors { right: parent.right; rightMargin: 4; verticalCenter: parent.verticalCenter }
                    IconButton { icon: "text-smaller.png"; enabled: tab.ready && tab.client.textStep > 0; onClicked: tab.client.setTextStep(tab.client.textStep - 1) }
                    PlainText { width: 24; height: 48; verticalAlignment: Text.AlignVCenter; horizontalAlignment: Text.AlignHCenter; text: tab.ready ? tab.client.textStep + 1 : "" }
                    IconButton { icon: "text-larger.png"; enabled: tab.ready && tab.client.textStep < 4; onClicked: tab.client.setTextStep(tab.client.textStep + 1) }
                }
                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: T.line }
            }
            SettingRow { visible: tab.ready && !tab.client.open; title: S.opmlHint; detail: S.opmlHintText + (tab.ready ? tab.client.base : "") }
            SettingRow { title: S.clearCache; detail: S.clearCacheText; onClicked: tab.client.clearArticles() }
            SettingRow {
                title: S.settingRelay
                detail: tab.ready ? tab.client.relayName + (tab.client.demo ? " (" + S.demo + ")" : "") + " · " + tab.client.base : ""
            }
            SettingRow { title: S.settingDevice; detail: tab.ready ? tab.client.deviceName : "" }
            SettingRow {
                property string label: tab.ready && tab.client.open ? S.forgetAll : S.unpair
                title: label
                danger: true
                onClicked: tab.app.confirm(label, tab.client.open ? S.forgetAllAsk : S.unpairAsk, label, function () { tab.client.unpair(); })
            }
            SettingRow { title: S.about; detail: S.aboutText(S.version) }
        }
        ScrollDecorator { flickableItem: flick }
    }
}
