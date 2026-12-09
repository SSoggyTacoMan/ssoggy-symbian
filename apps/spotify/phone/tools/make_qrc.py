"""Write phone/shell/qml.qrc for the qmake build (shell/symspot.pro): every QML-side file under
phone/qml as qrc:/qml/<path>, the same set tools/symbuild.py bundles.

    python apps/spotify/phone/tools/make_qrc.py
"""
from pathlib import Path

PHONE = Path(__file__).resolve().parent.parent
SUFFIXES = (".qml", ".js", ".png", ".jpg", ".svg", ".qmldir")


def qml_files(root: Path) -> list[Path]:
    return sorted(f for f in root.rglob("*") if f.is_file() and (f.suffix.lower() in SUFFIXES or f.name == "qmldir"))


def render(root: Path) -> str:
    entries = "\n".join(
        f'    <file alias="qml/{f.relative_to(root).as_posix()}">{Path("..", "qml", f.relative_to(root)).as_posix()}</file>'
        for f in qml_files(root)
    )
    return f'<!DOCTYPE RCC><RCC version="1.0">\n<qresource prefix="/">\n{entries}\n</qresource>\n</RCC>\n'


def main() -> None:
    shell, root = PHONE / "shell", PHONE / "qml"
    text = render(root)
    (shell / "qml.qrc").write_text(text, encoding="utf-8")
    print(f"qml.qrc: {text.count('<file ')} files")


if __name__ == "__main__":
    main()
