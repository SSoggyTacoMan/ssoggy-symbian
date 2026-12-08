# Symstore: an on-phone app store for our Symbian apps. Lists catalog.json from the Latest
# GitHub release (directly, or through the a1 relay), downloads a .sis, checks its sha256 and
# hands it to the system installer.
TEMPLATE = app
TARGET = Symstore
VERSION = 1.1.0
QT += declarative network

HEADERS += src/version.h src/sha256.h src/sha512.h src/ed25519.h src/config.h src/device.h src/fetcher.h src/installer.h src/sisregistry.h src/bundle.h
SOURCES += src/main.cpp src/sha256.cpp src/sha512.cpp src/ed25519.cpp src/config.cpp src/device.cpp src/fetcher.cpp src/installer.cpp src/sisregistry.cpp src/bundle.cpp
RESOURCES += app.qrc
OTHER_FILES += $$files(qml/*.qml) $$files(qml/js/*.js)

symbian {
    # 0xE... = unprotected test UID range, fine for self-signed installs.
    # Distinct from Symchat 0xE1B3C4A2, Symspot 0xE5F07A01 and Symbiscord 0xE0D15C0D.
    TARGET.UID3 = 0xE5707E01
    # Only the network: the SIS registry is readable without capabilities and the downloads
    # go to a public folder.
    TARGET.CAPABILITY = NetworkServices
    TARGET.EPOCHEAPSIZE = 0x40000 0x2000000
    ICON = icons/symstore.svg

    # sisregistryclient: installed version by UID (swi/sisregistry*.h). apgrfx: RApaLsSession::StartDocument,
    # the fallback that hands a .sis to the installer.
    LIBS += -lsisregistryclient -lapgrfx -lefsrv

    # The same Qt Quick Components dependency the other apps declare (in Belle firmware).
    vendorinfo = "%{\"Symstore\"}" ":\"Symstore\""
    componentsdep = "(0x200346DE), 1, 1, 0, {\"Qt Quick components for Symbian\"}"
    app_deployment.pkg_prerules += vendorinfo componentsdep
    DEPLOYMENT += app_deployment

    # Symstore-full.sis: qmake ... BUNDLE_DIR=<folder> also installs the folder's catalog.json,
    # catalog.json.sig and *.sis into the manager's private folder, where src/bundle.cpp finds them.
    # CI fills the folder from a store release (store-bundle.yml); without BUNDLE_DIR this is the plain manager.
    !isEmpty(BUNDLE_DIR) {
        bundle_files.sources = $$BUNDLE_DIR/catalog.json $$BUNDLE_DIR/catalog.json.sig $$files($$BUNDLE_DIR/*.sis)
        bundle_files.path = !:/private/e5707e01/bundle
        DEPLOYMENT += bundle_files
    }
    DEPLOYMENT.display_name = Symstore
}
