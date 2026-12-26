import QtQuick 1.1
import com.nokia.symbian 1.1
import "../../phone/qml"

// Text that is too long is cut off with dots, also in Qt 4 (see Txt.qml).
Page {
    objectName: "probe"
    property string words: "Lichamelijke opvoeding en nog veel meer woorden"
    property bool good: line.truncated && line.paintedWidth <= 90 && brief.truncated && brief.paintedHeight < 40
                        && !all.truncated && all.paintedHeight > 60
    Txt { id: line; width: 90; text: parent.words }
    Par { id: brief; width: 90; lines: 1; text: parent.words }
    Par { id: all; width: 90; text: parent.words }
}
