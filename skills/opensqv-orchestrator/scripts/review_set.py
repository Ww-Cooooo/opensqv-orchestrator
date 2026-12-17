"""Compare named local files with an earlier review snapshot. No network or code execution."""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

FORMAT = "review-set/v1"
LABEL = re.compile(r"[a-zA-Z][a-zA-Z0-9_.-]{0,63}")
DIGEST = re.compile(r"[0-9a-f]{64}")


def regular_file(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("expected a regular file")


def fingerprint(path):
    regular_file(path)
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def collect(pairs):
    files = {}
    for item in pairs:
        name, sep, source = item.partition("=")
        if not sep or not source or not LABEL.fullmatch(name) or name in files:
            raise ValueError("invalid or repeated label")
        files[name] = fingerprint(Path(source))
    return files


def unique_object(pairs):
    item = dict(pairs)
    if len(item) != len(pairs):
        raise ValueError("duplicate JSON key")
    return item


def load(path):
    regular_file(path)
    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_object)
    if not isinstance(data, dict) or set(data) != {"format", "sha256"} or data["format"] != FORMAT:
        raise ValueError("unknown snapshot")
    files = data["sha256"]
    if not isinstance(files, dict) or not files:
        raise ValueError("empty file set")
    if any(not LABEL.fullmatch(key) or not isinstance(value, str) or not DIGEST.fullmatch(value)
           for key, value in files.items()):
        raise ValueError("invalid fingerprint")
    return files


def run(args):
    files = collect(args.files)
    if args.action == "freeze":
        snapshot = {"format": FORMAT, "sha256": files}
        with args.snapshot.open("x", encoding="utf-8", newline="\n") as dest:
            json.dump(snapshot, dest, indent=2, sort_keys=True)
            dest.write("\n")
        return 0, {"status": "RECORDED", "files": len(files)}

    expected = load(args.snapshot)
    changed = sorted(k for k in files.keys() & expected.keys() if files[k] != expected[k])
    added = sorted(files.keys() - expected.keys())
    missing = sorted(expected.keys() - files.keys())
    if changed or added or missing:
        return 1, {"status": "DIFFERENT", "changed": changed, "added": added, "missing": missing}
    return 0, {"status": "MATCH", "files": len(files)}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("action", choices=("freeze", "check"))
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("files", metavar="LABEL=FILE", nargs="+")
    args = parser.parse_args()
    try:
        code, result = run(args)
    except FileExistsError:
        code, result = 2, {"status": "ERROR", "reason": "Snapshot already exists. Keep the original."}
    except (OSError, ValueError, RecursionError):
        code, result = 2, {"status": "ERROR", "reason": "Check the snapshot, labels and local file access."}
    print(json.dumps(result, sort_keys=True))
    return code


if __name__ == "__main__":
    sys.exit(main())
