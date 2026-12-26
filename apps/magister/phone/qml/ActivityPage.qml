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
        if (e.subscribed && e.required) parts.push(Strings.signUpRequired);
        else if (!e.subscribed && !e.can_subscribe) parts.push(Strings.signUpClosed);
        if (e.max_participants > 0) parts.push(Strings.places(e.places));
        if (e.end) parts.push("t/m " + Lists.day(e.end));
        return parts.join(" · ");
    }

    Component.onCompleted: load()
    tools: BackTools {}

    Rectangle { anchors.fill: parent; color: ui.page; z: -1 }

    Flickable {
        anchors.fill: parent
        contentWidth: width
        contentHeight: col.height + 24
        clip: true

        Column {
            id: col
            y: 12
            width: parent.width
            spacing: 12

            Par {
                x: ui.margin
                width: parent.width - 2 * ui.margin
                text: page.heading
                font.pixelSize: ui.title
                font.bold: true
            }
            Notice { tone: "bad"; text: page.doc ? page.error : "" }
            MarkupBlock {
                doc: page.doc ? { body_markup: page.doc.description_markup, links: page.doc.links, truncated: page.doc.truncated,
                                  attachments: [] } : null
            }
            Repeater {
                model: page.doc ? page.doc.elements : []
                delegate: Box {
                    x: ui.margin
                    width: col.width - 2 * ui.margin
                    height: part.height + 28
                    radius: ui.radius
                    color: ui.card
                    Column {
                        id: part
                        x: ui.pad
                        y: 14
                        width: parent.width - 2 * ui.pad
                        spacing: 8
                        Item {
                            width: parent.width
                            height: Math.max(24, name.height)
                            Par {
                                id: name
                                width: parent.width - state_.width - 8
                                text: modelData.title
                                font.pixelSize: ui.strong
                                font.bold: true
                            }
                            Tag {
                                id: state_
                                anchors.right: parent.right
                                text: modelData.subscribed ? Strings.signedUp : ""
                                tone: "good"
                            }
                        }
                        Text {
                            width: parent.width
                            visible: text !== ""
                            textFormat: Text.StyledText
                            wrapMode: Text.Wrap
                            text: Format.styled(modelData.description_markup, ui.light ? "#1F55C4" : "#9CBCFF")
                            color: ui.text
                            font.pixelSize: ui.small
                        }
                        Par { width: parent.width; visible: text !== ""; text: page.stateText(modelData); color: ui.sub; font.pixelSize: ui.small }
                        Btn {
                            visible: modelData.subscribed ? !modelData.required : !!modelData.can_subscribe
                            enabled: !page.busy
                            primary: !modelData.subscribed
                            text: modelData.subscribed ? Strings.signOff : Strings.signUp
                            onClicked: page.ask(modelData.id, !modelData.subscribed)
                        }
                    }
                }
            }
        }
    }

    EmptyState {
        y: 130
        visible: page.error !== "" && !page.doc
        icon: "warn"
        title: Strings.notLoaded
        text: page.error
        action: Strings.retry
        onClicked: page.load()
    }
    BusyIndicator {
        anchors.centerIn: parent
        platformInverted: ui.light
        visible: page.busy || (page.loading && !page.doc)
        running: visible
    }

    QueryDialog {
        id: confirm
        titleText: page.pendingSubscribe ? Strings.signUp : Strings.signOff
        message: page.pendingSubscribe ? Strings.signUpQuestion : Strings.signOffQuestion
        acceptButtonText: page.pendingSubscribe ? Strings.signUp : Strings.signOff
        rejectButtonText: Strings.cancel
        platformInverted: ui.light
        onAccepted: page.change()
    }
}
