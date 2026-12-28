import QtQuick 1.1
import com.nokia.symbian 1.1

// Signing in again, when Magister wants a new login. It closes by itself when that is done.
Page {
    id: page
    objectName: "signin"
    tools: BackTools {}
    Rectangle { anchors.fill: parent; color: ui.page; z: -1 }
    SignIn { id: signIn; objectName: "signIn"; anchors.fill: parent; active: true }
    Connections {
        target: app
        onAccountChanged: if (app.account && app.account.state === "ok" && app.pageStack.currentPage === page) app.goBack()
    }
}
