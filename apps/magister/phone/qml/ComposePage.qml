import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/api.js" as Api
import "js/lists.js" as Lists
import "js/strings.js" as Strings

// A new message or an answer. The nonce names this one message to the relay, so pressing
// send again after a lost answer can't send it twice.
Page {
    id: page
    objectName: "compose"
    property string replyTo: ""
    property string replyName: ""
    property variant contacts: []
    property variant chosen: []          // [{id, name}]
    property bool searched: false
    property int asked: 0
    property bool busy: false
    property bool unsure: false
    property string error: ""
    property string nonce: Lists.nonce()

    function search() {
        var q = searchField.text.replace(/^\s+|\s+$/g, "");
        if (q.length < 2) {
            error = Strings.searchTooShort;
            return;
        }
        error = "";
        var mine = asked + 1;
        asked = mine;
        app.getJson(Api.contactsUrl(app.baseUrl, q), function (status, data, err) {
            if (mine !== asked) return;
            searched = true;
            if (status === 200 && data) contacts = data.items;
            else error = Strings.error(err);
        });
    }

    function choose(id, name) {
        if (!Lists.find(chosen, id)) chosen = chosen.concat([{ id: id, name: name }]);
        asked = asked + 1;
        contacts = [];
        searched = false;
        searchField.text = "";
    }

    function drop(id) {
        var out = [];
        for (var i = 0; i < chosen.length; i++) {
            if (chosen[i].id !== id) out.push(chosen[i]);
        }
        chosen = out;
    }

    function ask() {
        error = "";
        if (replyTo === "" && chosen.length === 0) error = Strings.needRecipient;
        else if (replyTo === "" && subjectField.text.replace(/\s/g, "") === "") error = Strings.needSubject;
        else if (bodyField.text.replace(/\s/g, "") === "") error = Strings.needBody;
        else confirm.open();
    }

    function sendNow() {
        var body = { nonce: nonce, subject: subjectField.text, body: bodyField.text };
        if (replyTo !== "") {
            body.reply_to = replyTo;
        } else {
            body.to = [];
            for (var i = 0; i < chosen.length; i++) body.to.push(chosen[i].id);
        }
        busy = true;
        app.postJson(Api.joinUrl(app.baseUrl, "/api/v1/messages"), body, function (status, data, err) {
            busy = false;
            if (status === 200) {
                app.toast(Strings.sent);
                app.dataRev++;
                app.goBack();
                return;
            }
            unsure = !!err && err.code === "send_unsure";
            error = Strings.error(err);
        });
    }

    function sendAnew() {
        nonce = Lists.nonce();
        unsure = false;
        ask();
    }

    tools: BackTools {}

    Rectangle { anchors.fill: parent; color: app.pageColor; z: -1 }

    BackHeader { id: header; text: page.replyTo !== "" ? Strings.reply : Strings.newMessage }

    Flickable {
        anchors { top: header.bottom; left: parent.left; right: parent.right; bottom: parent.bottom }
        contentWidth: width
        contentHeight: col.height + 28
        clip: true

        Column {
            id: col
            x: 10
            y: 8
            width: parent.width - 20
            spacing: 8

            Text {
                width: parent.width
                visible: page.replyTo !== ""
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                text: Strings.toLabel + ": " + page.replyName
                color: app.subColor
                font.pixelSize: 13
            }
            Row {
                visible: page.replyTo === ""
                spacing: 6
                TextField {
                    id: searchField
                    width: col.width - 76
                    height: 44
                    placeholderText: Strings.recipientSearch
                }
                Chip {
                    preferredWidth: 70
                    text: Strings.search
                    onClicked: page.search()
                }
            }
            Repeater {
                model: page.contacts
                delegate: Chip {
                    preferredWidth: col.width
                    text: modelData.name + (modelData.info ? " (" + modelData.info + ")" : "")
                    onClicked: page.choose(modelData.id, modelData.name)
                }
            }
            Text {
                visible: page.searched && page.contacts.length === 0
                textFormat: Text.PlainText
                text: Strings.noContacts
                color: app.subColor
                font.pixelSize: 12
            }
            Repeater {
                model: page.chosen
                delegate: Chip {
                    preferredWidth: col.width
                    selected: true
                    text: Strings.toLabel + ": " + modelData.name + "  ✕"
                    onClicked: page.drop(modelData.id)
                }
            }
            TextField {
                id: subjectField
                width: parent.width
                placeholderText: page.replyTo !== "" ? Strings.replySubjectHint : Strings.subjectHint
                maximumLength: 200
            }
            TextArea {
                id: bodyField
                width: parent.width
                height: 180
                placeholderText: Strings.bodyHint
            }
            Text {
                width: parent.width
                visible: page.error !== ""
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                text: page.error
                color: app.testColor
                font.pixelSize: 13
            }
            Chip {
                preferredWidth: col.width
                strong: true
                visible: !page.unsure
                text: page.busy ? Strings.busy : Strings.send
                onClicked: if (!page.busy) page.ask()
            }
            Chip {
                preferredWidth: col.width
                visible: page.unsure
                text: Strings.sendAgain
                onClicked: page.sendAnew()
            }
        }
    }

    QueryDialog {
        id: confirm
        titleText: Strings.send
        message: Strings.sendQuestion
        acceptButtonText: Strings.send
        rejectButtonText: Strings.cancel
        onAccepted: page.sendNow()
    }
}
