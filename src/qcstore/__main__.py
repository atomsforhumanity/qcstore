"""Commands: ``qcstore verify URI [--repair]`` and ``qcstore export SRC DEST``.

Also runnable as ``python -m qcstore``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .export import export
from .store import Store
from .verify import verify


def main(argv: list[str] | None = None) -> int:
    """Run a command; return the exit status (1 if problems were found)."""
    parser = argparse.ArgumentParser(prog="qcstore")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser(
        "verify",
        help="check every record: keys, completeness, blob digests, pointers",
    )
    check.add_argument("uri", help="the store: a directory, file:// URI or export URL")
    check.add_argument(
        "--repair",
        action="store_true",
        help="rewrite missing or stale current.json files (nothing else changes)",
    )
    _export_parser(commands)
    args = parser.parse_args(argv)
    if args.command == "export":
        return _export(args)

    report = verify(Store(args.uri), repair=args.repair)
    for path in report.incomplete:
        print(f"incomplete (ignored): {path}")
    for path in report.repaired:
        print(f"repaired: {path}")
    for problem in report.problems:
        print(f"problem: {problem}")
    print(
        f"{report.keys} calculations, {report.runs} runs, "
        f"{len(report.incomplete)} incomplete, {len(report.problems)} problems"
        + (f", {len(report.repaired)} repaired" if report.repaired else "")
    )
    return 1 if report.problems else 0


def _export_parser(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    cmd = commands.add_parser(
        "export",
        help="write a frozen, redacted export of a selection, to publish or archive",
        description=(
            "Write a frozen export of a selection of SRC into DEST: a read-only store "
            "with a .listing in every directory, manifest.json and index.sqlite. By "
            "default each selected key's preferred run, redacted."
        ),
    )
    cmd.add_argument("src", help="the source store")
    cmd.add_argument("dest", help="a new (or empty) directory")
    pick = cmd.add_mutually_exclusive_group()
    pick.add_argument(
        "--tag", action="append", default=[], help="select keys with this tag (repeat)"
    )
    pick.add_argument(
        "--query",
        help='select keys with a run matching Index.query(**JSON): \'{"program": "xtb"}\'',
    )
    pick.add_argument("--keys", type=Path, help="select the keys in FILE, one per line")
    cmd.add_argument(
        "--identities",
        help='only runs valid for these identities, as JSON: \'{"xtb": "6.7.1"}\'',
    )
    cmd.add_argument(
        "--all-runs",
        action="store_true",
        help="every run of each key, not the preferred",
    )
    cmd.add_argument(
        "--include-withdrawn",
        action="store_true",
        help="with --all-runs, keep withdrawn runs",
    )
    cmd.add_argument(
        "--all-tags", action="store_true", help="keep every tag, not only --tag's"
    )
    cmd.add_argument(
        "--no-redact",
        dest="redact",
        action="store_false",
        help="copy records and blobs unchanged (host names, scratch paths, meta)",
    )
    cmd.add_argument(
        "--keep-extras",
        action="append",
        default=[],
        help="an execution.extras entry to keep when redacting (repeat)",
    )
    cmd.add_argument(
        "--keep-meta",
        action="append",
        default=[],
        help="a run meta entry to keep when redacting (repeat)",
    )
    cmd.add_argument(
        "--drop-blobs",
        action="append",
        default=[],
        metavar="GLOB",
        help="leave out logs and files whose output path matches (repeat): logs, *.logs",
    )
    cmd.add_argument(
        "--scrub",
        action="append",
        default=[],
        metavar="LABEL=REGEX",
        help=(
            "replace matches by <scrubbed> outside inputs (repeat): "
            "'build-paths=/opt/builds/[^ ]*'; the manifest shows the label and its "
            "match count, not the pattern"
        ),
    )
    cmd.add_argument("--source-id", help="an opaque name for the source (not a path)")
    cmd.add_argument(
        "--dry-run", action="store_true", help="print the counts; write nothing"
    )


def _labelled(entries: list[str]) -> dict[str, str]:
    """``LABEL=REGEX`` arguments by label."""
    out = {}
    for entry in entries:
        label, sep, pattern = entry.partition("=")
        if not sep or not label:
            raise ValueError(f"--scrub takes LABEL=REGEX; got {entry!r}.")
        if label in out:
            raise ValueError(f"--scrub label {label!r} given twice.")
        out[label] = pattern
    return out


def _export(args: argparse.Namespace) -> int:
    keys = None
    if args.keys is not None:
        lines = args.keys.read_text().splitlines()
        keys = [k.strip() for k in lines if k.strip() and not k.startswith("#")]
    try:
        manifest = export(
            Store(args.src),
            args.dest,
            tags=args.tag,
            query=json.loads(args.query) if args.query else None,
            keys=keys,
            identities=json.loads(args.identities) if args.identities else None,
            all_runs=args.all_runs,
            include_withdrawn=args.include_withdrawn,
            all_tags=args.all_tags,
            redact=args.redact,
            keep_extras=args.keep_extras,
            keep_meta=args.keep_meta,
            drop_blobs=args.drop_blobs,
            scrub=_labelled(args.scrub),
            source_id=args.source_id,
            dry_run=args.dry_run,
        )
    except (ValueError, TypeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    counts = manifest["counts"]
    summary = (
        f"{counts['keys']} calculations, {counts['runs']} runs, {counts['blobs']} blobs, "
        f"{counts['bytes']} bytes"
    )
    if args.dry_run:  # the manifest on stdout, as JSON; the summary beside it
        print(summary, file=sys.stderr)
        for entry in manifest["redaction"]["scrub"]:
            print(
                f"scrub {entry['label']}: {entry['matches']} matches", file=sys.stderr
            )
        print(json.dumps(manifest, indent=2))
    else:
        print(f"{summary}; root {manifest['root']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
