import argparse
import os
from pathlib import Path
import sys
import sysconfig
import tokenize
import trace
import unittest


def canonical(filename):
    return os.path.normcase(os.path.realpath(os.path.abspath(filename)))


def line_ranges(lines):
    ranges = []
    for line in sorted(lines):
        if not ranges or line > ranges[-1][1] + 1:
            ranges.append([line, line])
        else:
            ranges[-1][1] = line
    return ", ".join(str(start) if start == end else f"{start}-{end}" for start, end in ranges)


def display_path(path):
    return Path(os.path.relpath(path, Path.cwd())).as_posix()


def report_coverage(sources, counts, show_missing):
    hits_by_file = {}
    for (filename, lineno), count in counts.items():
        if count:
            hits_by_file.setdefault(canonical(filename), set()).add(lineno)

    total_hits = 0
    total_lines = 0
    for source in sources:
        key = canonical(str(source))
        with tokenize.open(str(source)) as stream:
            source_lines = stream.readlines()
        executable = {
            line for line in trace._find_executable_linenos(str(source)) if isinstance(line, int)
        }
        hits = {line for line in hits_by_file.get(key, set()) if 1 <= line <= len(source_lines)}
        missing = {
            line for line in executable - hits
            if 1 <= line <= len(source_lines) and trace.PRAGMA_NOCOVER not in source_lines[line - 1]
        }
        denominator = hits | missing
        percentage = f"{100 * len(hits) / len(denominator):.1f}%" if denominator else "n/a"
        print(f"{display_path(source)}: {len(hits)}/{len(denominator)} executable lines ({percentage})")
        if show_missing:
            print(f"  missing: {line_ranges(missing) or 'none'}")
        total_hits += len(hits)
        total_lines += len(denominator)

    percentage = f"{100 * total_hits / total_lines:.1f}%" if total_lines else "n/a"
    print(f"Total: {total_hits}/{total_lines} executable lines ({percentage}) across {len(sources)} listed files")
    print("Scope: only --source files; tests, ignored modules, and all other repository code are excluded")
    return 0 if total_lines else 2


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, action="append", required=True)
    parser.add_argument("--ignore-module", action="append", default=[])
    parser.add_argument("--show-missing", action="store_true")
    parser.add_argument("unittest_args", nargs=argparse.REMAINDER)
    args = parser.parse_args()

    unittest_args = args.unittest_args
    if unittest_args[:1] == ["--"]:
        unittest_args = unittest_args[1:]
    if not unittest_args:
        parser.error("unittest arguments are required after --")

    sources = list(dict.fromkeys(source.resolve() for source in args.source))
    for source in sources:
        if not source.is_file():
            parser.error(f"source file not found: {source}")

    ignoredirs = set()
    for name in ("stdlib", "platstdlib", "purelib", "platlib"):
        path = sysconfig.get_path(name)
        if path:
            ignoredirs.add(path)
            ignoredirs.add(os.path.realpath(path))

    tracer = trace.Trace(
        count=1,
        trace=0,
        ignoremods=args.ignore_module,
        ignoredirs=sorted(ignoredirs),
    )
    argv = [f"{Path(sys.executable).name} -m unittest", *unittest_args]
    namespace = {"__name__": "__main__", "unittest": unittest, "argv": argv}
    old_argv = sys.argv
    old_path = sys.path[:]
    status = 0
    try:
        sys.argv = argv
        sys.path.insert(0, str(Path.cwd()))
        tracer.runctx("unittest.main(module=None, argv=argv)", namespace, namespace)
    except SystemExit as error:
        status = error.code if isinstance(error.code, int) else (0 if error.code is None else 1)
    finally:
        sys.argv = old_argv
        sys.path = old_path

    report_status = report_coverage(sources, tracer.results().counts, args.show_missing)
    return status or report_status


if __name__ == "__main__":
    sys.exit(main())
