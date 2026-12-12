#!/usr/bin/env python3
"""Build a Symbian^3/Belle Qt app into a self-signed .sis, without Raptor or Perl.

Raptor (sbs) and abld are the official build drivers, but they are not in the
archived SDK. This script runs the same tools in the same order Raptor 2.17
did for a Qt Quick app built against this exact SDK (SymbianSR1Qt474 with
GCCE 4.6.3); the flags are copied from a real 2014 Raptor build log that
ships inside the SDK archive (epoc32/build/*.log).

    moc -> g++ (compile) -> g++ (link to ELF) -> elf2e32 (E32 image)
        -> cpp + rcomp (resources) -> makesis -> signsis

Runs on Windows: elf2e32, rcomp, makesis and signsis exist only as .exe.

Usage:
    python symbuild.py --sdk <SymbianSR1Qt474 dir> --gcce <arm-2012.03 dir>
                       --project phone/shell --out build
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

EXE_UID1 = "0x1000007a"
EXE_UID2 = "0x100039ce"
QT_PACKAGE_UID = "0x2001E61C"  # the Qt libraries package on the phone
QT_MIN_VERSION = (4, 7, 4)
# Symbian^3 and later (Anna, Belle), as qmake's default_post.prf declares them.
PLATFORM_PRODUCT_UIDS = ("0x20022E6D", "0x20032DE7")


def log(msg: str) -> None:
    print(f"[symbuild] {msg}", flush=True)


def run(cmd: list[str], cwd: Path | None = None, env: dict | None = None) -> None:
    printable = " ".join(f'"{c}"' if " " in c else c for c in cmd)
    print(f"+ {printable}", flush=True)
    result = subprocess.run(cmd, cwd=cwd, env=env)
    if result.returncode != 0:
        sys.exit(f"[symbuild] FAILED ({result.returncode}): {cmd[0]}")


def p(path: Path) -> str:
    """Forward-slash absolute paths: the GCCE tools and elf2e32 prefer them."""
    return path.resolve().as_posix()


class Build:
    def __init__(self, sdk: Path, gcce: Path, project: Path, out: Path, debug: bool,
                 signer: tuple[Path, Path] | None = None, variant: str = "release") -> None:
        self.sdk = sdk.resolve()
        # (certificate, private key) for signsis. None: Qt's public test cert,
        # which expired in 2019; used only where Symspot's key isn't available.
        if signer is None:
            qt = self.sdk / "src" / "s60installs"
            signer = (qt / "selfsigned.cer", qt / "selfsigned.key")
        self.signer = tuple(path.resolve() for path in signer)
        self.epoc = self.sdk / "epoc32"
        self.tools = self.epoc / "tools"
        self.gcce_bin = gcce.resolve() / "bin"
        self.project = project.resolve()
        self.out = out.resolve()
        self.variant = "udeb" if debug else "urel"
        self.debug = debug
        self.cfg = json.loads((self.project / "project.json").read_text())
        self.target = self.cfg["target"]
        self.variant_name = variant
        self.features = features_for(self.cfg, variant)
        self.uid3 = self.cfg["uid3"].lower()
        self.obj_dir = self.out / "obj"
        self.moc_dir = self.out / "moc"

        exe = ".exe" if os.name == "nt" else ""
        self.gxx = self.gcce_bin / f"arm-none-symbianelf-g++{exe}"
        self.cpp = self.gcce_bin / f"arm-none-symbianelf-cpp{exe}"
        for tool in (self.gxx, self.cpp):
            if not tool.exists():
                sys.exit(f"[symbuild] missing compiler: {tool}")

        # rcomp runs uidcrc and the tools load DLLs from epoc32/tools.
        self.env = dict(os.environ)
        self.env["PATH"] = os.pathsep.join(
            [str(self.tools), str(self.gcce_bin), str(self.sdk / "bin"), self.env.get("PATH", "")]
        )
        self.env["EPOCROOT"] = p(self.sdk) + "/"

    # ---- paths -------------------------------------------------------------

    def include_dirs(self) -> list[Path]:
        inc = self.epoc / "include"
        dirs = [self.project / "src", self.project, self.moc_dir]
        dirs += [self.sdk / "include" / m for m in self.cfg["qt_modules"]]
        dirs += [
            self.sdk / "include",
            self.sdk / "mkspecs" / "common" / "symbian",
            inc,
            inc / "stdapis",
            inc / "stdapis" / "sys",
            inc / "stdapis" / "stlportv5",
            inc / "mw",
            inc / "platform" / "mw",
            inc / "platform",
            inc / "platform" / "loc",
            inc / "platform" / "mw" / "loc",
            inc / "platform" / "loc" / "sc",
            inc / "platform" / "mw" / "loc" / "sc",
        ]
        return dirs

    def defines(self) -> list[str]:
        qt_defs = [f"QT_{m[2:].upper()}_LIB" for m in self.cfg["qt_modules"]]
        defs = [
            "__MARM_INTERWORK__", "__SUPPORT_CPP_EXCEPTIONS__", "_UNICODE",
            "__SYMBIAN32__", "__EPOC32__", "__MARM__", "__EABI__",
            f'__PRODUCT_INCLUDE__="{p(self.epoc / "include" / "feature_settings.hrh")}"',
            "UNICODE", "QT_KEYPAD_NAVIGATION", "QT_SOFTKEYS_ENABLED", "QT_USE_MATH_H_FLOATS",
            *qt_defs,
            "__MARM_ARMV5__", "__GCCE_4__", "__GCCE_4_6__", "__GCCE__", "__EXE__",
            "__SYMBIAN_STDCPP_SUPPORT__",
        ]
        defs += ["_DEBUG"] if self.debug else ["NDEBUG", "QT_NO_DEBUG"]
        defines = self.cfg.get("feature_defines", {})
        defs += [defines[name] for name, on in sorted(self.features.items()) if not on and name in defines]
        return defs

    def linked_qt_modules(self) -> list[str]:
        """qt_modules minus the ones only a switched-off feature needs (headers stay on the
        include path: the sources still name their types)."""
        return [m for m in self.cfg["qt_modules"] if m not in self.dropped_libs()]

    def linked_system_libs(self) -> list[str]:
        return [lib for lib in self.cfg["system_libs"] if lib not in self.dropped_libs()]

    def dropped_libs(self) -> set[str]:
        libs = self.cfg.get("feature_libs", {})
        return {lib for name, on in self.features.items() if not on for lib in libs.get(name, [])}

    @property
    def lib_dir(self) -> Path:
        return self.epoc / "release" / "armv5" / "lib"

    @property
    def static_dir(self) -> Path:
        return self.epoc / "release" / "armv5" / self.variant

    def soname(self) -> str:
        major, minor = 10, 0  # Symbian's default binary version, like qmake
        return f"{self.target}{{{major:04x}{minor:04x}}}[{self.uid3[2:]}].exe"

    # ---- steps -------------------------------------------------------------

    def compat_include_dirs(self) -> list[Path]:
        # Belle omits throw() on HsException's destructor, but STLport
        # requires it on overrides of std::exception's destructor. Keep the
        # SDK's imported class and RTTI intact for typed exception catches.
        header = self.epoc / "include" / "platform" / "mw" / "hsexception.h"
        if not header.is_file():
            return []
        contents = header.read_bytes()
        old = b"IMPORT_C virtual ~HsException();"
        if contents.count(old) != 1:
            return []
        overlay = self.out / "sdk-include"
        overlay.mkdir(parents=True, exist_ok=True)
        (overlay / header.name).write_bytes(
            contents.replace(old, b"IMPORT_C virtual ~HsException() throw();")
        )
        return [overlay]

    def moc(self) -> list[Path]:
        self.moc_dir.mkdir(parents=True, exist_ok=True)
        moc = self.sdk / "bin" / "moc.exe"
        outputs = []
        for header in self.cfg.get("moc_headers", []):
            src = self.project / header
            dst = self.moc_dir / f"moc_{src.stem}.cpp"
            run([str(moc), *[f"-D{d}" for d in ("__SYMBIAN32__", "Q_OS_SYMBIAN")],
                 p(src), "-o", p(dst)], env=self.env)
            outputs.append(dst)
        return outputs

    def rcc(self) -> list[Path]:
        """Compile the QML UI into the app (qrc:/qml/...) with Qt's rcc."""
        qml_dir = self.cfg.get("qml_dir")
        if not qml_dir:
            return []
        root = (self.project / qml_dir).resolve()
        files = sorted(
            f for f in root.rglob("*")
            if f.is_file() and f.suffix.lower() in (".qml", ".js", ".png", ".jpg", ".svg", ".qmldir")
            or f.name == "qmldir"
        )
        if not files:
            sys.exit(f"[symbuild] no QML files in {root}")
        entries = "\n".join(
            f'    <file alias="qml/{f.relative_to(root).as_posix()}">{p(f)}</file>' for f in files
        )
        qrc = self.out / "qml.qrc"
        qrc.write_text(f'<!DOCTYPE RCC><RCC version="1.0">\n<qresource prefix="/">\n{entries}\n</qresource>\n</RCC>\n')
        out = self.moc_dir / "qrc_qml.cpp"
        self.moc_dir.mkdir(parents=True, exist_ok=True)
        run([str(self.sdk / "bin" / "rcc.exe"), "-name", "qml", p(qrc), "-o", p(out)], env=self.env)
        log(f"bundled {len(files)} QML files")
        return [out]

    def compile(self, sources: list[Path]) -> list[Path]:
        self.obj_dir.mkdir(parents=True, exist_ok=True)
        base = [
            str(self.gxx),
            "-O0" if self.debug else "-O2",
            "-fexceptions", "-Wall", "-Wno-unknown-pragmas",
            "-march=armv5te", "-mapcs", "-mthumb-interwork", "-marm",
            "-mfloat-abi=soft", "-fvisibility-inlines-hidden",
            "-Wno-ctor-dtor-privacy", "-Wno-unused-parameter",
            "-x", "c++", "-c",
            *[f"-D{d}" for d in self.defines()],
            "-include", p(self.epoc / "include" / "gcce" / "gcce.h"),
            *[f"-I{p(d)}" for d in self.compat_include_dirs() + self.include_dirs()],
        ]
        objects = []
        for src in sources:
            obj = self.obj_dir / (src.stem + ".o")
            run([*base, "-o", p(obj), p(src)], env=self.env)
            objects.append(obj)
        return objects

    def link(self, objects: list[Path]) -> Path:
        sym = self.out / f"{self.target}.exe.sym"
        dsos = [f"{m}.dso" for m in reversed(self.linked_qt_modules())]
        dsos += [f"{lib}.dso" for lib in self.linked_system_libs()]
        dsos += ["drtaeabi.dso", "dfpaeabi.dso"]
        for dso in dsos:
            if not (self.lib_dir / dso).exists():
                sys.exit(f"[symbuild] missing import library: {dso}")
        cmd = [
            str(self.gxx),
            "-Wl,-Ttext,0x8000", "-Wl,--no-undefined", "-nodefaultlibs",
            "-Wl,-shared", "-Wl,-Tdata,0x400000", "-Wl,--default-symver",
            f"-Wl,-soname={self.soname()}",
            "-Wl,--entry=_E32Startup",
            f"-Wl,-u,_E32Startup,{p(self.static_dir / 'eexe.lib')}",
            "-o", p(sym),
            f"-Wl,-Map={p(self.out / (self.target + '.exe.map'))}",
            *[p(o) for o in objects],
            "-Wl,--start-group", p(self.static_dir / "usrt3_1.lib"), "-Wl,--end-group",
            p(self.static_dir / "usrt3_1.lib"),
            p(self.static_dir / "qtmain.lib"),
            *[p(self.lib_dir / d) for d in dsos],
            "-lsupc++", "-lgcc", "-lgcc_eh",
        ]
        run(cmd, env=self.env)
        return sym

    def elf2e32(self, sym: Path) -> Path:
        exe = self.out / f"{self.target}.exe"
        heap_min, heap_max = self.cfg["heap"]
        cmd = [
            str(self.tools / "elf2e32.exe"),
            f"--sid={self.uid3}",
            "--version=10.0",
            "--capability=" + "+".join(self.cfg["capabilities"]),
            f"--linkas={self.soname()}",
            "--fpu=softvfp",
            "--targettype=EXE",
            f"--output={p(exe)}",
            f"--elfinput={p(sym)}",
            f"--uid1={EXE_UID1}", f"--uid2={EXE_UID2}", f"--uid3={self.uid3}",
            f"--stack={self.cfg['stack']}",
            f"--heap={heap_min},{heap_max}",
            "--codepaging=default", "--datapaging=default",
            "--compressionmethod=bytepair",
            f"--libpath={p(self.lib_dir)}",
        ]
        if self.debug:
            cmd.append("--debuggable")
        run(cmd, env=self.env)
        return exe

    def resources(self) -> list[tuple[Path, str]]:
        built = []
        inc = self.epoc / "include"
        for res in self.cfg["resources"]:
            rss = self.project / res["rss"]
            rpp = self.out / (rss.stem + ".rpp")
            rsc = self.out / (rss.stem + ".rsc")
            run([
                str(self.cpp), "-nostdinc", "-undef", "-Wno-trigraphs",
                "-D_UNICODE", "-DLANGUAGE_SC", "-DLANGUAGE_sc",
                "-include", p(inc / "feature_settings.hrh"),
                f"-I{p(self.project)}",
                *[f"-I{p(d)}" for d in (inc, inc / "mw", inc / "platform" / "mw",
                                         inc / "platform", inc / "platform" / "loc",
                                         inc / "platform" / "mw" / "loc")],
                p(rss), "-o", p(rpp),
            ], env=self.env)
            cmd = [
                str(self.tools / "rcomp.exe"), "-m045,046,047", "-u",
                f"-o{p(rsc)}", f"-h{p(self.out / (rss.stem + '.rsg'))}",
                f"-s{p(rpp)}", f"-i{p(rss)}",
            ]
            if "uids" in res:
                cmd.append("-{" + ",".join(res["uids"]) + "}")
            run(cmd, env=self.env)
            built.append((rsc, res["install"]))
        return built

    def files(self) -> list[tuple[Path, str]]:
        """Plain files to install as they are (project.json "files"): the
        license and notices, which the GPL wants shipped with the app. Each is
        also copied next to the .sis, so the build artifact carries it too."""
        copied = []
        for entry in self.cfg.get("files", []):
            src = (self.project / entry["src"]).resolve()
            if not src.is_file():
                sys.exit(f"[symbuild] missing file for the package: {src}")
            dest = entry["install"]
            copy = self.out / dest.replace("/", "\\").rsplit("\\", 1)[-1]
            shutil.copyfile(src, copy)
            copied.append((copy, dest))
        return copied

    def package(self, exe: Path, resources: list[tuple[Path, str]]) -> Path:
        major, minor, build = self.cfg["version"]
        lines = [
            "; Generated by phone/tools/symbuild.py",
            "&EN",
            f'#{{"{self.cfg["caption"]}"}},({self.uid3}),{major},{minor},{build}',
            f'%{{"{self.cfg["vendor"]}"}}',
            f':"{self.cfg["vendor"]}"',
            *[f'[{uid}],0,0,0,{{"S60ProductID"}}' for uid in PLATFORM_PRODUCT_UIDS],
            "({}), {}, {}, {}, {{\"Qt\"}}".format(QT_PACKAGE_UID, *QT_MIN_VERSION),
            f'"{exe.resolve()}" - "!:\\sys\\bin\\{self.target}.exe"',
            *[f'"{rsc.resolve()}" - "{dest}"' for rsc, dest in resources],
            *[f'"{src.resolve()}" - "{dest}"' for src, dest in self.files()],
        ]
        pkg = self.out / f"{self.target}.pkg"
        pkg.write_bytes(("\r\n".join(lines) + "\r\n").encode("utf-8"))
        log(f"package file:\n{pkg.read_text()}")

        unsigned = self.out / f"{self.target}_unsigned.sis"
        signed = self.out / f"{self.target}.sis"
        run([str(self.tools / "makesis.exe"), str(pkg), str(unsigned)], cwd=self.out, env=self.env)
        cert, key = self.signer
        log(f"signing with {cert.name}")
        run([str(self.tools / "signsis.exe"), str(unsigned), str(signed), str(cert), str(key)],
            cwd=self.out, env=self.env)
        return signed

    def all(self) -> Path:
        if self.out.exists():
            shutil.rmtree(self.out)
        self.out.mkdir(parents=True)
        off = sorted(name for name, on in self.features.items() if not on)
        log(f"building {self.target} ({self.variant}, {self.variant_name} variant) from {self.project}"
            + (f"; left out: {', '.join(off)}" if off else ""))
        sources = [self.project / s for s in self.cfg["sources"]] + self.moc() + self.rcc()
        exe = self.elf2e32(self.link(self.compile(sources)))
        sis = self.package(exe, self.resources())
        log(f"done: {sis} ({sis.stat().st_size} bytes)")
        return sis


VARIANTS = ("release", "safe", "full")


def features_for(cfg: dict, variant: str) -> dict[str, bool]:
    """Which optional native parts go into the build (project.json "features").

    release: as project.json says. safe: none of them, so the .exe imports only what apps that
    are known to start on an N8 import (a test build for a phone where Symspot won't open).
    full: all of them, as before the launch problem.
    """
    if variant not in VARIANTS:
        raise ValueError(f"unknown variant {variant!r}")
    features = dict(cfg.get("features", {}))
    if variant == "safe":
        return dict.fromkeys(features, False)
    if variant == "full":
        return dict.fromkeys(features, True)
    return features


def parse_version(text: str) -> list[int]:
    """"0.3.61" -> [0, 3, 61], for --version. The SIS build field is 16-bit (TVersion.iBuild)."""
    parts = text.split(".")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        raise ValueError(f"version {text!r} is not like 0.3.61")
    major, minor, build = (int(p) for p in parts)
    if major > 127 or minor > 99 or build > 32767:
        raise ValueError(f"version {text!r} is out of range for a .sis (127.99.32767)")
    return [major, minor, build]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sdk", type=Path, required=True, help="SymbianSR1Qt474 directory")
    ap.add_argument("--gcce", type=Path, required=True, help="arm-2012.03 directory")
    ap.add_argument("--project", type=Path, required=True, help="directory with project.json")
    ap.add_argument("--out", type=Path, default=Path("build"))
    ap.add_argument("--debug", action="store_true", help="udeb build")
    ap.add_argument("--cert", type=Path, help="signing certificate (PEM); needs --key")
    ap.add_argument("--key", type=Path, help="unencrypted PEM private key for --cert")
    ap.add_argument("--variant", choices=VARIANTS, default="release",
                    help="which optional native parts to build in (see features_for)")
    ap.add_argument("--version", help="package version instead of project.json's, e.g. 0.3.61 (CI puts its build counter last)")
    args = ap.parse_args()
    version = None
    if args.version:
        try:
            version = parse_version(args.version)
        except ValueError as e:
            ap.error(str(e))
    if (args.cert is None) != (args.key is None):
        ap.error("--cert and --key go together")
    signer = None
    if args.cert:
        for path in (args.cert, args.key):
            if not path.is_file() or path.stat().st_size == 0:
                ap.error(f"missing or empty: {path}")
        signer = (args.cert, args.key)
    build = Build(args.sdk, args.gcce, args.project, args.out, args.debug, signer, args.variant)
    if version:
        build.cfg["version"] = version
    build.all()


if __name__ == "__main__":
    main()
