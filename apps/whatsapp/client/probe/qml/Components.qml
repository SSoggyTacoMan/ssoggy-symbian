// Loads only if Qt Quick Components for Symbian 1.1 are installed on the device.
import QtQuick 1.0
import com.nokia.symbian 1.1

Item {
    width: 1; height: 1
    BusyIndicator { running: false; visible: false }
}
