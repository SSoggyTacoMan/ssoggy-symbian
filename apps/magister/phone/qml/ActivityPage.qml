import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/api.js" as Api
import "js/format.js" as Format
import "js/lists.js" as Lists
import "js/strings.js" as Strings

// One activiteit and its parts. Signing up or off asks first, and only the relay's answer counts.
// Nothing is cached: what can be signed up for changes.
Page {
    id: page
    objectName: "activity"
    property string activityId: ""
    property string heading: ""
    property variant doc: null
    property bool loading: false
    property bool busy: false
    property string error: ""
    property string pendingElement: ""
    property bool pendingSubscribe: false

    function load() {
        loading = true;
        app.getJson(Api.activityUrl(app.baseUrl, activityId, app.childId), function (status, data, err) {
            loading = false;
            if (status === 200 && data) {
                doc = data;
                error = "";
            } else {
                error = Strings.error(err);
            }
        });
    }

    function ask(elementId, subscribe) {
        if (busy) return;
        pendingElement = elementId;
        pendingSubscribe = subscribe;
        confirm.open();
    }

    function change() {
        busy = true;
        var subscribe = pendingSubscribe;
        app.postJson(Api.signupUrl(app.baseUrl, activityId, pendingElement, subscribe, app.childId), {},
                     function (status, data, err) {
            busy = false;
            app.toast(status === 200 ? (subscribe ? Strings.signedUpDone : Strings.signedOffDone) : Strings.error(err));
            load();
        });
    }

    function stateText(e) {
        var parts = [];
        if (e.subscribed) parts.push(e.required ? Strings.signUpRequired : Strings.signedUp);
        else if (!e.can_subscribe) parts.push(Strings.signUpClosed);
        if (e.max_participants > 0) parts.push(Strings.places(e.places));
        if (e.end) parts.push("t/m " + Lists.day(e.end));
        return parts.join(" · ");
    }

    Component.onCompleted: load()
    tools: BackTools {}

    Rectangle { anchors.fill: parent; color: app.pageColor; z: -1 }

    BackHeader { id: header; text: page.heading }

    Flickable {
        anchors { top: header.bottom; left: parent.left; right: parent.right; bottom: parent.bottom }
        contentWidth: width
        contentHeight: col.height + 28
        clip: true

        Column {
            id: col
            width: parent.width
            spacing: 8

            Text {
                x: 12
                width: parent.width - 24
                visible: page.error !== ""
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                text: page.error
                color: app.testColor
                font.pixelSize: 13
            }
            MarkupBlock {
                doc: page.doc ? { body_markup: page.doc.description_markup, links: page.doc.links, truncated: page.doc.truncated } : null
            }
            Repeater {
                model: page.doc && page.doc.elements ? page.doc.elements : []
                delegate: Rectangle {
                    x: 8
                    width: col.width - 16
                    height: part.height + 20
                    radius: 6
                    color: app.cardColor
                    border.width: 1
                    border.color: modelData.subscribed ? app.successColor : app.borderColor

                    Column {
                        id: part
                        x: 10
                        y: 10
                        width: parent.width - 20
                        spacing: 6
                        Text {
                            width: parent.width
                            textFormat: Text.PlainText
                            wrapMode: Text.Wrap
                            text: modelData.title
                            color: app.textColor
                            font.pixelSize: 14
                            font.bold: true
                        }
                        Text {
                            width: parent.width
                            visible: text !== ""
                            textFormat: Text.StyledText
                            wrapMode: Text.Wrap
                            text: Format.styled(modelData.description_markup, "#7CB6F0")
                            color: app.textColor
                            font.pixelSize: 12
                        }
                        Text {
                            width: parent.width
                            textFormat: Text.PlainText
                            wrapMode: Text.Wrap
                            text: page.stateText(modelData)
                            color: modelData.subscribed ? app.successColor : app.subColor
                            font.pixelSize: 11
                        }
                        Chip {
                            visible: modelData.subscribed ? !modelData.required : !!modelData.can_subscribe
                            preferredWidth: 140
                            strong: !modelData.subscribed
                            text: modelData.subscribed ? Strings.signOff : Strings.signUp
                            onClicked: page.ask(modelData.id, !modelData.subscribed)
                        }
                    }
                }
            }
        }
    }

    BusyIndicator {
        anchors.centerIn: parent
        visible: page.busy || (page.loading && !page.doc)
        running: visible
    }

    QueryDialog {
        id: confirm
        titleText: page.pendingSubscribe ? Strings.signUp : Strings.signOff
        message: page.pendingSubscribe ? Strings.signUpQuestion : Strings.signOffQuestion
        acceptButtonText: page.pendingSubscribe ? Strings.signUp : Strings.signOff
        rejectButtonText: Strings.cancel
        onAccepted: page.change()
    }
}
