#ifndef SYMSTORE_BUNDLE_H
#define SYMSTORE_BUNDLE_H

#include <QtCore/QObject>
#include <QtCore/QString>

// The copy of the store that travels inside Symstore-full.sis: a signed catalog.json and the app
// .sis files it lists, installed with the manager into its private folder
// (<drive>:/private/e5707e01/bundle). Symstore from the plain Symstore.sis has none of it, and then
// available() is false and nothing here is used.
//
// Trust is the same as for a downloaded catalog: catalog.json.sig must verify against
// STORE_CATALOG_PUBLIC_KEY (version.h) when the bundle is read; an unsigned or wrongly signed
// bundle counts as absent. A bundled .sis is copied out only if its size and SHA-256 are the ones the
// QML side passes in (from the catalog), and the Installer hashes it again before it opens it. The
// installer cannot read another app's private folder, so stage() copies into the public download folder.
class Bundle : public QObject
{
    Q_OBJECT
public:
    explicit Bundle(QObject *parent = 0);

    // True when a bundle folder was found and its catalog.json verified.
    Q_INVOKABLE bool available() const { return !m_catalog.isEmpty(); }
    // The verified catalog.json text, "" when there is no usable bundle.
    Q_INVOKABLE QString catalog() const { return m_catalog; }
    // Where the bundle was found, "" if nowhere (for the diagnostics page).
    Q_INVOKABLE QString dir() const { return m_dir; }
    // Why a bundle folder that exists is not used ("" when there is none, or it is fine).
    Q_INVOKABLE QString problem() const { return m_problem; }
    // True when the last stage() failed because the copy is not the file the catalog lists (damaged or
    // swapped), as opposed to a full disk or a read error: the QML side then stops using that copy.
    Q_INVOKABLE bool lastWasMismatch() const { return m_mismatch; }
    // Whether the bundle holds `file` with exactly this size. (stage() also checks the SHA-256.)
    Q_INVOKABLE bool has(const QString &file, int size) const;
    // Copies the bundled `file` into the download folder if its size and sha256 match, and returns
    // the new path. "" on failure; lastError() says why.
    Q_INVOKABLE QString stage(const QString &file, int size, const QString &sha256);
    Q_INVOKABLE QString lastError() const { return m_error; }

private:
    static bool plainName(const QString &file);
    QString m_dir;
    QString m_catalog;
    QString m_error;
    QString m_problem;
    bool m_mismatch;
};

#endif
