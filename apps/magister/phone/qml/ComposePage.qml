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
        else if (replyTo === "" && blank(subjectField.text)) error = Strings.needSubject;
        else if (blank(bodyField.text)) error = Strings.needBody;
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
                if (app.pageStack.currentPage === page) app.goBack();       // else the reader went on already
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

    function blank(text) { return text.replace(/\s/g, "") === ""; }

    // What was typed exists only here.
    function leave() {
        if (busy || (blank(bodyField.text) && blank(subjectField.text))) app.goBack();
        else discard.open();
    }

    tools: ToolBarLayout {
        ToolButton { platformInverted: ui.light; iconSource: "toolbar-back"; onClicked: page.leave() }
    }

    Rectangle { anchors.fill: parent; color: ui.page; z: -1 }

    PageHeader {
        id: header
        title: page.replyTo !== "" ? Strings.reply : Strings.newMessage
        titleSize: ui.title
        sub: page.replyTo !== "" ? Strings.toWord + page.replyName : ""
    }

    Flickable {
        anchors { top: header.bottom; left: parent.left; right: parent.right; bottom: parent.bottom }
        contentWidth: width
        contentHeight: col.height + 28
        clip: true

        Column {
            id: col
            y: 6
            width: parent.width
            spacing: 12

            Flow {
                x: ui.margin
                width: parent.width - 2 * ui.margin
                visible: page.chosen.length > 0
                spacing: ui.gap
                Repeater {
                    model: page.chosen
                    delegate: Chip { selected: true; limit: col.width - 2 * ui.margin; text: modelData.name + "  \u00d7"; onClicked: page.drop(modelData.id) }
                }
            }
            Item {
                width: parent.width
                height: searchField.height
                visible: page.replyTo === ""
                TextField {
                    id: searchField
                    x: ui.margin
                    width: parent.width - 2 * ui.margin - 50
                    platformInverted: ui.light
                    placeholderText: page.chosen.length > 0 ? Strings.oneMoreRecipient : Strings.recipientSearch
                    Keys.onReturnPressed: page.search()
                    Keys.onEnterPressed: page.search()
                }
                IconButton { x: parent.width - ui.margin - 44; y: 3; icon: "search"; accent: true; onClicked: page.search() }
            }
            Column {
                width: parent.width
                visible: page.contacts.length > 0
                Repeater {
                    model: page.contacts
                    delegate: ListRow {
                        icon: "person"
                        title: modelData.name
                        sub: modelData.info || ""
                        first: index === 0
                        last: index === page.contacts.length - 1
                        onClicked: page.choose(modelData.id, modelData.name)
                        Icon { name: "plus"; accent: true }
                    }
                }
            }
            Txt {
                x: ui.margin
                visible: page.searched && page.contacts.length === 0
                text: Strings.noContacts
                color: ui.sub
                font.pixelSize: ui.small
            }
            TextField {
                id: subjectField
                x: ui.margin
                width: parent.width - 2 * ui.margin
                platformInverted: ui.light
                placeholderText: page.replyTo !== "" ? Strings.replySubjectHint : Strings.subjectHint
                maximumLength: 200
            }
            TextArea {
                id: bodyField
                x: ui.margin
                width: parent.width - 2 * ui.margin
                height: 190
                platformInverted: ui.light
                placeholderText: Strings.bodyHint
            }
            Notice { tone: page.unsure ? "warn" : "bad"; text: page.error }
            Btn {
                x: ui.margin
                width: parent.width - 2 * ui.margin
                primary: !page.unsure
                enabled: !page.busy
                text: page.unsure ? Strings.sendAgain : (page.busy ? Strings.busy : Strings.send)
                onClicked: page.unsure ? page.sendAnew() : page.ask()
            }
        }
    }

    QueryDialog {
        id: discard
        titleText: Strings.discardTitle
        message: Strings.discardQuestion
        acceptButtonText: Strings.discard
        rejectButtonText: Strings.keepWriting
        platformInverted: ui.light
        onAccepted: app.goBack()
    }
    QueryDialog {
        id: confirm
        titleText: Strings.send
        message: Strings.sendQuestion
        acceptButtonText: Strings.send
        rejectButtonText: Strings.cancel
        platformInverted: ui.light
        onAccepted: page.sendNow()
    }
}
