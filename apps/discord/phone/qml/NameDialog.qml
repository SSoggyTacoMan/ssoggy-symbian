// A SelectionDialog for rows that carry more than a name. Belle's own row shows modelData,
// which only a model with a single role has: with more, every row comes out blank.
import QtQuick 1.1
import com.nokia.symbian 1.1

SelectionDialog {
    id: dialog
    delegate: MenuItem {
        text: model.name
        onClicked: { dialog.selectedIndex = index; dialog.accept(); }
    }
}
