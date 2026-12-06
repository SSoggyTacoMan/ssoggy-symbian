# Symchat device probe (M0b): reports Qt version, SSL support and TLS version.
TEMPLATE = app
TARGET = BelleProbe
QT += declarative network
SOURCES += main.cpp
RESOURCES += probe.qrc
OTHER_FILES += qml/main.qml qml/Components.qml

symbian {
    # 0xE... = unprotected test UID range, fine for self-signed / unsigned installs
    TARGET.UID3 = 0xE1B3C4A1
    TARGET.CAPABILITY = NetworkServices
    TARGET.EPOCHEAPSIZE = 0x40000 0x2000000
    # localized vendor shows "Symchat"; the unique vendor must stay "Belle Chat" or installed copies refuse the upgrade
    vendorinfo = "%{\"Symchat\"}" ":\"Belle Chat\""
    probe_deployment.pkg_prerules += vendorinfo
    DEPLOYMENT += probe_deployment
}
