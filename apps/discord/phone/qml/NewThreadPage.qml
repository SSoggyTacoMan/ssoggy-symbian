// Start a thread on a message, or write a new forum post (`messageId` "").
import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/theme.js" as T
import "js/util.js" as U

Page {
    id: page
    property variant client
    property variant app
    property string channelId: ""
    property string messageId: ""   // "" = a forum post
    property string tagId: ""
    property string suggested: ""   // the message, as a first guess at the name
    property bool busy: false
    property string nonce: U.nonce()   // one per submission: edited words are a new one
    property bool post: messageId === ""
    objectName: "newThread"
    orientationLock: PageOrientation.LockPortrait

    function trimmed(s) { return s.replace(/^\s+|\s+$/g, ""); }

    function create() {
        busy = true;
        client.newThread(channelId, trimmed(name.text), body.text, messageId, tagId, nonce, function (tid) {
            page.busy = false;
            if (tid === "" || page.status !== PageStatus.Active) return;
            pageStack.pop(undefined, true);
            page.app.openChat(tid);
        });
    }

    tools: ToolBarLayout {
        ToolButton { iconSource: "toolbar-back"; onClicked: pageStack.pop() }
    }

    Rectangle { anchors.fill: parent; color: T.bgChat }

    PageHeader {
        id: header
        title: page.post ? "New post" : "Start a thread"
        client: page.client
    }

    Column {
        anchors.top: header.bottom
        anchors.topMargin: platformStyle.paddingLarge
        x: T.pad
        width: parent.width - 2 * T.pad
        spacing: platformStyle.paddingLarge

        TextField {
            id: name
            width: parent.width
            placeholderText: page.post ? "Title" : "Thread name"
            maximumLength: 100
            readOnly: page.busy   // the answer closes the form: nothing typed meanwhile may be lost
            text: page.suggested.replace(/\s+/g, " ").substring(0, 40)
            onTextChanged: page.nonce = U.nonce()
        }
        TextArea {
            id: body
            width: parent.width
            height: 180
            readOnly: page.busy
            visible: page.post
            placeholderText: "Message"
            onTextChanged: page.nonce = U.nonce()
        }
        Button {
            anchors.horizontalCenter: parent.horizontalCenter
            text: page.busy ? "Creating\u2026" : page.post ? "Post" : "Create"
            enabled: !page.busy && page.trimmed(name.text) !== "" && (!page.post || page.trimmed(body.text) !== "")
            onClicked: page.create()
        }
    }
}
