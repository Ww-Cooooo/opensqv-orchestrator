"""Local project preferences for show, set, and clear.

A record holds a version and the choices route, budget, sharing, and
provider names. An optional official model identifier may be stored when
the route and provider match. The project directory is indexed by a hash
and is not written into the record. Saving, showing, or clearing a
preference does not open a network connection, pay anyone, or send the
preference anywhere.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import sys
import tempfile
from pathlib import Path

VERSION = 1
VERSION_MODEL = 2
LIMIT = 4096
ROUTES = ("host", "antigravity", "web", "local", "solo")
BUDGETS = ("included", "ask", "other")
SHARING = ("none", "brief", "review")
PROVIDERS = ("codex", "gemini", "claude", "grok", "deepseek", "local", "other")
FIELDS = ("version", "route", "budget", "sharing", "providers")
MODEL_FIELDS = FIELDS + ("model",)
# Longest suffix first so xhigh is not read as high.
EFFORTS = ("xhigh", "medium", "high", "low")
MODELS = (
    "gemini-4-carbon-low",
    "gemini-4-carbon-medium",
    "gemini-4-carbon-high",
    "gemini-4-neon-low",
    "gemini-4-neon-medium",
    "gemini-4-neon-high",
    "gemini-4-neon-xhigh",
    "gemini-4-hydrogen-low",
    "gemini-4-hydrogen-medium",
    "gemini-4-hydrogen-high",
    "gemini-4-hydrogen-xhigh",
)
CLEAR_MODEL = "none"
MODEL_ROUTE = "antigravity"
MODEL_PROVIDER = "gemini"


class Refuse(Exception):
    pass


def dumps(payload: dict) -> bytes:
    return json.dumps(
        payload, ensure_ascii=True, separators=(",", ":")
    ).encode("ascii") + b"\n"


def emit(status: str, body: dict | None = None, code: int = 0) -> int:
    payload = {"status": status}
    if body is not None:
        payload.update(body)
    sys.stdout.buffer.write(dumps(payload))
    return code


def fail() -> int:
    sys.stdout.buffer.write(dumps({"status": "ERROR"}))
    return 2


def choice(value, options):
    if type(value) is not str or value not in options:
        raise Refuse()
    return value


def effort_of(model: str) -> str:
    if model not in MODELS:
        raise Refuse()
    for effort in EFFORTS:
        if model.endswith("-" + effort):
            return effort
    raise Refuse()


def model_fits(route, providers, model) -> bool:
    return (
        route == MODEL_ROUTE
        and type(providers) is list
        and MODEL_PROVIDER in providers
        and model in MODELS
    )


def canonical(route, budget, sharing, providers, model=None) -> dict:
    if type(providers) is not list or len(providers) > len(PROVIDERS):
        raise Refuse()
    try:
        repeated = len(set(providers)) != len(providers)
    except TypeError:
        raise Refuse() from None
    if repeated:
        raise Refuse()
    body = {
        "version": VERSION,
        "route": choice(route, ROUTES),
        "budget": choice(budget, BUDGETS),
        "sharing": choice(sharing, SHARING),
        "providers": [choice(item, PROVIDERS) for item in providers],
    }
    if model is None:
        return body
    chosen = choice(model, MODELS)
    if not model_fits(body["route"], body["providers"], chosen):
        raise Refuse()
    effort_of(chosen)
    body["version"] = VERSION_MODEL
    body["model"] = chosen
    return body


def receipt(body: dict) -> dict:
    shown = dict(body)
    if "model" in shown:
        shown["effort"] = effort_of(shown["model"])
    return shown


def strict_object(pairs):
    data = {}
    for name, value in pairs:
        if type(name) is not str or name in data:
            raise ValueError
        data[name] = value
    return data


def parse_record(raw: bytes) -> dict:
    if not raw or raw.startswith(b"\xef\xbb\xbf") or len(raw) > LIMIT:
        raise Refuse()
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=strict_object)
    except (UnicodeError, ValueError):
        raise Refuse() from None
    if type(data) is not dict:
        raise Refuse()
    names = set(data)
    if names == set(FIELDS):
        if type(data["version"]) is not int or data["version"] != VERSION:
            raise Refuse()
        return canonical(
            data["route"], data["budget"], data["sharing"], data["providers"]
        )
    if names == set(MODEL_FIELDS):
        if type(data["version"]) is not int or data["version"] != VERSION_MODEL:
            raise Refuse()
        return canonical(
            data["route"],
            data["budget"],
            data["sharing"],
            data["providers"],
            choice(data["model"], MODELS),
        )
    raise Refuse()


def is_redirect(path: Path) -> bool:
    try:
        info = os.lstat(path)
    except OSError:
        return False
    if stat.S_ISLNK(info.st_mode):
        return True
    tag = getattr(info, "st_reparse_tag", None)
    blocked = {
        getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", None),
        getattr(stat, "IO_REPARSE_TAG_SYMLINK", None),
    }
    return tag in blocked and tag not in (None, 0)


def is_regular(path: Path) -> bool:
    if is_redirect(path):
        return False
    try:
        info = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISREG(info.st_mode)


def normalize_project(raw: str | None) -> Path:
    if raw is None:
        path = Path.cwd()
    else:
        if type(raw) is not str or raw == "" or "\x00" in raw:
            raise Refuse()
        path = Path(raw)
        if not path.is_absolute():
            path = Path.cwd() / path
    try:
        path = Path(os.path.normpath(path))
        if not path.is_absolute():
            raise Refuse()
        current = Path(path.anchor)
        if is_redirect(current):
            raise Refuse()
        for part in path.parts[1:]:
            current = current / part
            if is_redirect(current):
                raise Refuse()
        if is_redirect(path) or not path.is_dir():
            raise Refuse()
    except OSError:
        raise Refuse() from None
    return path


def project_id(project: Path) -> str:
    text = os.path.normcase(os.path.normpath(str(project)))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def ensure_dir(path: Path, create: bool) -> bool:
    if is_redirect(path):
        raise Refuse()
    if path.is_dir():
        return True
    if path.exists():
        raise Refuse()
    if not create:
        return False
    try:
        path.mkdir()
    except FileExistsError:
        pass
    if is_redirect(path) or not path.is_dir():
        raise Refuse()
    return True


def preferences_dir(create: bool) -> Path | None:
    root = Path.home() / ".opensqv"
    folder = root / "preferences"
    if not ensure_dir(root, create):
        return None
    if not ensure_dir(folder, create):
        return None
    return folder


def record_path(project: Path, create: bool) -> Path | None:
    folder = preferences_dir(create)
    if folder is None:
        return None
    dest = folder / (project_id(project) + ".json")
    if is_redirect(dest) or (dest.exists() and not is_regular(dest)):
        raise Refuse()
    if not dest.exists() and not create:
        return None
    return dest


def read_record(path: Path) -> bytes:
    if not is_regular(path):
        raise Refuse()
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        handle = os.open(path, flags)
    except OSError:
        raise Refuse() from None
    try:
        info = os.fstat(handle)
        if not stat.S_ISREG(info.st_mode) or info.st_size > LIMIT:
            raise Refuse()
        raw = os.read(handle, LIMIT + 1)
    finally:
        os.close(handle)
    if len(raw) > LIMIT:
        raise Refuse()
    return raw


def write_record(path: Path, body: dict) -> None:
    if is_redirect(path) or (path.exists() and not is_regular(path)):
        raise Refuse()
    handle, name = tempfile.mkstemp(prefix=".", suffix=".part", dir=path.parent)
    temporary = Path(name)
    replaced = False
    try:
        with os.fdopen(handle, "wb") as stored:
            stored.write(dumps(body))
            stored.flush()
            os.fsync(stored.fileno())
        if is_redirect(path) or (path.exists() and not is_regular(path)):
            raise Refuse()
        os.replace(temporary, path)
        replaced = True
    finally:
        if not replaced:
            try:
                temporary.unlink()
            except OSError:
                pass


def one(values, default=None):
    if values is None:
        if default is None:
            raise Refuse()
        return default
    if type(values) is not list or len(values) != 1:
        raise Refuse()
    return values[0]


def existing_body(project: Path) -> dict | None:
    path = record_path(project, False)
    if path is None:
        return None
    try:
        return parse_record(read_record(path))
    except Refuse:
        return None


def chosen_model(route, providers, requested, previous) -> str | None:
    if requested is None:
        if previous is None or "model" not in previous:
            return None
        kept = previous["model"]
        if model_fits(route, providers, kept):
            return kept
        return None
    if requested == CLEAR_MODEL:
        return None
    return requested


def show(project: Path) -> int:
    path = record_path(project, False)
    if path is None:
        return emit("EMPTY")
    return emit("FOUND", receipt(parse_record(read_record(path))))


def clear(project: Path) -> int:
    path = record_path(project, False)
    if path is None:
        return emit("EMPTY")
    if not is_regular(path):
        raise Refuse()
    path.unlink()
    return emit("CLEARED")


def save(project: Path, args) -> int:
    route = one(args.route)
    budget = one(args.budget, "included")
    sharing = one(args.sharing, "none")
    providers = [] if args.provider is None else args.provider
    requested = None if args.model is None else one(args.model)
    previous = existing_body(project)
    body = canonical(
        route,
        budget,
        sharing,
        providers,
        chosen_model(route, providers, requested, previous),
    )
    path = record_path(project, True)
    if path is None:
        raise Refuse()
    write_record(path, body)
    return emit("SAVED", receipt(body))


class QuietParser(argparse.ArgumentParser):
    def error(self, message):
        raise Refuse()

    def exit(self, status=0, message=None):
        raise Refuse()


def build() -> QuietParser:
    tool = QuietParser(prog="preferences.py", add_help=False, allow_abbrev=False)
    commands = tool.add_subparsers(dest="command", required=True)

    def add(name):
        command = commands.add_parser(name, add_help=False, allow_abbrev=False)
        command.add_argument("--project", action="append")
        return command

    add("show")
    add("clear")
    choose = add("set")
    choose.add_argument("--route", action="append")
    choose.add_argument("--budget", action="append")
    choose.add_argument("--sharing", action="append")
    choose.add_argument("--provider", action="append")
    choose.add_argument("--model", action="append")
    return tool


def run(argv=None) -> int:
    args = build().parse_args(argv)
    project = normalize_project(one(args.project) if args.project else None)
    if args.command == "show":
        return show(project)
    if args.command == "clear":
        return clear(project)
    if args.command == "set":
        return save(project, args)
    raise Refuse()


def main(argv=None) -> int:
    try:
        return run(argv)
    except Exception:
        return fail()


if __name__ == "__main__":
    sys.exit(main())
