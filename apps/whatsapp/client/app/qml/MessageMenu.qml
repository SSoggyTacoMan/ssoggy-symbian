import QtQuick 1.1
import com.nokia.symbian 1.1

// Long-press menu on a message: reply, react, forward, edit, copy, retry, delete.
// Part of ChatPage.qml: uses its ids (page, msgs, list, header, contextBar, ...).
ContextMenu {
    id: messageMenu
    // what the menu is about; "sent" = it has a WhatsApp id (not still on its way out)
    property variant r: page.menuIndex >= 0 && page.menuIndex < msgs.count ? msgs.get(page.menuIndex) : null
    property bool sent: r !== null && r.msgId.indexOf("local-") !== 0 && r.msgId.indexOf("fwd-") !== 0
    property bool live: sent && r.type !== "other"   // not deleted, not an unsupported kind
    MenuLayout {
        MenuItem {
            text: "Reply"
            visible: messageMenu.live
            onClicked: page.startReply(page.menuIndex)
        }
        MenuItem {
            text: "React"
            visible: messageMenu.live
            onClicked: page.reactId = page.menuId
        }
        MenuItem {
            text: "Forward"
            visible: messageMenu.live
            onClicked: page.forward(page.menuIndex)
        }
        MenuItem {
            text: "Edit"
            visible: messageMenu.sent && messageMenu.r.me && messageMenu.r.type === "text"
                     && page.menuNow - messageMenu.r.ts < 15 * 60
            onClicked: page.startEdit(page.menuIndex)
        }
        MenuItem {
            text: messageMenu.r && messageMenu.r.starred ? "Unstar" : "Star"
            visible: messageMenu.sent && (messageMenu.live || (messageMenu.r.kind !== "" && messageMenu.r.kind !== "viewonce"))
            onClicked: page.toggleStar(page.menuIndex)
        }
        MenuItem {
            text: "Save to phone"
            visible: messageMenu.sent && messageMenu.r.type === "image"
            onClicked: app.saveImage(page.menuId)
        }
        MenuItem {
            text: "Copy text"
            visible: page.menuIndex >= 0 && page.menuIndex < msgs.count && msgs.get(page.menuIndex).body !== ""
            onClicked: platform.copy(msgs.get(page.menuIndex).body)
        }
        MenuItem {
            text: "Retry sending"
            visible: page.menuIndex >= 0 && page.menuIndex < msgs.count && msgs.get(page.menuIndex).ack === "failed"
            onClicked: page.retry(page.menuIndex)
        }
        MenuItem {
            text: "Delete for everyone"
            visible: messageMenu.live && messageMenu.r.me && page.menuNow - messageMenu.r.ts < 2 * 86400
            onClicked: {
                unsendDialog.targetId = page.menuId;
                unsendDialog.open();
            }
        }
        MenuItem {
            text: "Delete for me"
            onClicked: {
                var r = msgs.get(page.menuIndex);
                if (r.msgId.indexOf("local-") !== 0)
                    app.request("DELETE", "/messages/" + encodeURIComponent(r.msgId), null, null);
                msgs.remove(page.menuIndex);
            }
        }
    }
}
