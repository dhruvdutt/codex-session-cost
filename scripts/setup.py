"""Install or update Session Cost for local Codex. Codex handles hook trust separately."""

import argparse
import json
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

RUNTIME = (
    "chart.py",
    "cost.py",
    "footer.py",
    "prices.json",
    "setup.py",
    "tests/__init__.py",
    "tests/test_chart.py",
    "tests/test_cost.py",
    "tests/test_setup.py",
    "tests/test_footer.py",
    "tests/test_docs.py",
)
FILES = (
    *RUNTIME,
    "SKILL.md",
    "README.md",
    "LICENSE",
    ".github/docs/NOTICE",
    ".github/docs/INSTALL.md",
    ".github/docs/MAINTENANCE.md",
    ".github/docs/TROUBLESHOOTING.md",
    ".github/docs/GATEWAYS.md",
    ".github/CONTRIBUTING.md",
    ".github/SECURITY.md",
    ".github/docs/assets/session-trace.svg",
    ".github/docs/assets/waterfall.svg",
    ".github/docs/assets/cli.png",
    ".github/docs/assets/codex-cli.png",
    ".github/docs/assets/codex-app.png",
    ".github/docs/assets/gateways.png",
)
LABEL = "Session cost · local estimate"


def read(path):
    if path.parent.is_symlink() or path.is_symlink() or (path.exists() and not path.is_file()):
        raise SystemExit(f"Expected a regular file for {path.name}. Nothing was replaced.")
    return path.read_bytes() if path.exists() else None


def distinct(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON keys")
    return result


def reject_constant(value):
    raise ValueError("Invalid JSON number")


def decode(data):
    return json.loads(data, object_pairs_hook=distinct, parse_constant=reject_constant)


def encode(data):
    return (json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode()


def flags_for(handler, script):
    """Recognize our command, including paths with spaces. Never run existing commands."""
    if handler.get("type") != "command" or not isinstance(handler.get("command"), str):
        return None
    try:
        words = shlex.split(handler["command"])
    except ValueError:
        return None
    if (
        len(words) not in (5, 6)
        or words[1:3] != ["-I", "-B"]
        or words[4:] not in (["--hook"], ["--hook", "--banner"])
    ):
        return None
    if words[3] != str(script):
        return None
    return words[4:]


def hook_update(original, script, args, *, add_missing=True):
    """Patch only matching command handlers while keeping group order and metadata."""
    config = decode(original) if original is not None else {}
    before = encode(config)
    hooks = config.setdefault("hooks", {})
    groups = hooks.get("Stop", [])
    if not isinstance(groups, list):
        raise ValueError("Invalid Stop list")
    retained = []
    found = False

    def command(banner):
        return shlex.join(
            [sys.executable, "-I", "-B", str(script), "--hook"] + (["--banner"] if banner else [])
        )

    for group in groups:
        handlers = group.get("hooks")
        if not isinstance(handlers, list):
            raise ValueError("Invalid handler list")
        kept = []
        for handler in handlers:
            flags = flags_for(handler, script)
            if flags is None:
                kept.append(handler)
                continue
            if not found and not args.remove:
                banner = args.banner or (args.upgrade and "--banner" in flags)
                # Keep disabled flags, metadata, group ordering and other handlers.
                handler["command"] = command(banner)
                kept.append(handler)
            found = True
        if kept or not handlers:
            group["hooks"] = kept
            retained.append(group)
    if not found and (args.remove or not add_missing):
        return original
    if not found:
        retained.append(
            {
                "hooks": [
                    dict(
                        type="command",
                        command=command(args.banner),
                        timeout=10,
                        statusMessage=LABEL,
                    )
                ]
            }
        )
    if retained:
        hooks["Stop"] = retained
    else:
        hooks.pop("Stop", None)
    after = encode(config)
    return original if before == after else after


def merged_prices(existing, packaged):
    old = decode(existing)
    new = decode(packaged)
    before = encode(old)
    for name in ("order", "unit"):
        if name in old and old[name] != new[name]:
            raise ValueError("Incompatible pricing units")
    for name, value in new.items():
        if name in ("models", "bedrock"):
            target = old.setdefault(name, {})
            for slug, rates in value.items():
                if slug not in target:
                    target[slug] = rates
                    continue
                # Only a strict, unchanged history may inherit newer dated rates.
                # Preserve customized histories in full, even if just one rate differs.
                history = target[slug]
                if (
                    isinstance(history, list)
                    and history
                    and isinstance(rates, list)
                    and rates[: len(history)] == history
                ):
                    suffix = rates[len(history) :]
                    if suffix and all(
                        isinstance(row, dict) and isinstance(row.get("from"), str) for row in suffix
                    ):
                        history.extend(suffix)
        else:
            old.setdefault(name, value)
    # Importing additional prices must not make old values look newly verified.
    if encode(old) != before:
        old["checked"] = min(old["checked"], new["checked"])
        return encode(old)
    return existing


def prepare(here, dest, stage, upgrade):
    """Stage and validate before touching either the existing package or its hook."""
    # Keep installed runtime paths stable for existing hooks and footer registrations.
    runtime = here / "scripts" if (here / "scripts").is_dir() else here
    bundle = {name: read((runtime if name in RUNTIME else here) / name) for name in FILES}
    if not all(bundle.values()):
        raise SystemExit("Incomplete bundle. Extract all files from the ZIP first.")
    old = {name: read(dest / name) for name in FILES}
    if dest.exists() and here != dest and old != bundle:
        if old["cost.py"] is None or old["SKILL.md"] is None:
            raise SystemExit("Existing skill folder is unrecognized. Nothing was replaced.")
        if old["prices.json"] is not None:
            if not upgrade:
                raise SystemExit(
                    "Existing installation differs. Use the upgrade command in .github/docs/INSTALL.md."
                )
            try:
                bundle["prices.json"] = merged_prices(old["prices.json"], bundle["prices.json"])
            except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
                raise SystemExit("Incompatible prices.json. Nothing was replaced.") from None
    stage.mkdir(mode=0o700)
    for name, data in bundle.items():
        (stage / name).parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        (stage / name).write_bytes(data)
    check = subprocess.run(
        [
            sys.executable,
            "-IB",
            str(stage / "cost.py"),
            "--check-prices",
            str(stage / "prices.json"),
        ],
        env=dict(HOME=str(stage.parent), CODEX_HOME=str(stage.parent), PATH=os.defpath),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=10,
    )
    if check.returncode:
        raise SystemExit("Price validation failed. Nothing was replaced.")
    return old != bundle, old


def check_replace_target(dest):
    """Never relocate a repository, an arbitrary folder or an unrelated skill."""
    if (dest / ".git").exists() or (dest / ".git").is_symlink():
        raise SystemExit("The installed path is a Git checkout. Move or update it manually.")
    if not read(dest / "cost.py") or not read(dest / "SKILL.md"):
        raise SystemExit("Unrecognized skill directory. Nothing was replaced.")


def install(home, here, args):
    dest = home / "skills" / "session-cost"
    file = home / "hooks.json"
    for directory in (home, dest.parent, dest):
        if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
            raise SystemExit("Use regular Codex home and skill directories.")
    if not home.is_dir():
        raise SystemExit("Codex home does not exist.")
    original = updated = None
    if not args.cli_only:
        original = read(file)
        try:
            add_missing = not args.upgrade or not dest.exists() or args.banner
            updated = hook_update(original, dest / "cost.py", args, add_missing=add_missing)
        except (ValueError, TypeError, AttributeError, OverflowError, RecursionError):
            raise SystemExit(
                "Existing hooks.json format is unsupported. No changes made."
            ) from None
    if args.remove and updated == original and not (args.uninstall and dest.exists()):
        print(
            "No installed hook or skill found." if args.uninstall else "No session-cost hook found."
        )
        return

    backup = None
    with tempfile.TemporaryDirectory(dir=home) as tmp:
        stage = Path(tmp) / "session-cost"
        tmp_hooks = Path(tmp) / "hooks.json"
        if args.uninstall:
            change = dest.exists()
            old = {name: read(dest / name) for name in FILES} if change else {}
        elif args.remove:
            change = False
        else:
            change, old = prepare(here, dest, stage, args.upgrade)
        if updated != original:
            tmp_hooks.write_bytes(updated)
            tmp_hooks.chmod(0o600)
        if change:
            dest.parent.mkdir(exist_ok=True, mode=0o700)
            if (
                dest.parent.is_symlink()
                or dest.is_symlink()
                or any(read(dest / name) != data for name, data in old.items())
            ):
                raise SystemExit("Skill changed during setup. Run setup again.")
            if dest.exists():
                check_replace_target(dest)
                if args.uninstall and b"name: session-cost" not in old["SKILL.md"].splitlines():
                    raise SystemExit("The skill has an unexpected name. Nothing was removed.")
                backup = (
                    Path(tempfile.mkdtemp(prefix="previous-session-cost-", dir=home))
                    / "session-cost"
                )
                dest.rename(backup)
        staged = False
        try:
            if change and not args.uninstall:
                stage.rename(dest)
                staged = True
            if not args.cli_only and read(file) != original:
                raise SystemExit("hooks.json changed during setup. Run setup again.")
            if updated != original:
                os.replace(tmp_hooks, file)
        except BaseException:
            if staged:
                dest.rename(stage)
            if backup:
                backup.rename(dest)
            raise
    if backup:
        print("Previous skill backed up in", backup.parent)
    if args.uninstall:
        print(
            "Removed the installed skill and its Stop hook. Any CLI footer registration remains separate."
        )
    elif args.remove:
        print("Removed the session cost hook. The manual skill remains available.")
    elif args.cli_only:
        print(
            "Installed the skill files. Hooks were left untouched. See .github/docs/INSTALL.md for CLI footer registration."
        )
    elif args.upgrade and updated == original:
        print("Skill up to date. Hook settings unchanged. Restart Codex.")
    else:
        print("Installed. Restart Codex and review the Stop hook in Settings > Hooks.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    flags = ap.add_mutually_exclusive_group()
    flags.add_argument("--remove", action="store_true", help="Remove only this Stop hook")
    flags.add_argument(
        "--uninstall",
        action="store_true",
        help="Remove the hook and move the installed skill to a backup",
    )
    flags.add_argument(
        "--cli-only",
        action="store_true",
        help="Install files without reading or changing hooks.json",
    )
    flags.add_argument("--banner", action="store_true", help="Also request a macOS notification")
    ap.add_argument(
        "--upgrade",
        action="store_true",
        help="Back up and upgrade from an extracted bundle, preserving rates and banner preference",
    )
    args = ap.parse_args()
    if args.uninstall:
        args.remove = True
    if args.remove and args.upgrade:
        ap.error("--upgrade cannot be combined with --remove or --uninstall.")
    if os.name != "posix" or not sys.executable or sys.version_info < (3, 9):
        raise SystemExit("Run this installer with Python 3.9 or newer on macOS or Linux.")
    if args.banner and sys.platform != "darwin":
        print("The notification banner runs only on macOS.", file=sys.stderr)
    home = Path(os.getenv("CODEX_HOME") or Path.home() / ".codex").expanduser()
    if not home.is_absolute():
        raise SystemExit("Use an absolute CODEX_HOME.")
    try:
        here = Path(__file__).resolve().parent
        if here.name == "scripts" and (here.parent / "SKILL.md").is_file():
            here = here.parent
        install(home.resolve(), here, args)
    except (OSError, subprocess.TimeoutExpired):
        raise SystemExit(
            "Unable to complete setup. Check directory access and the Python interpreter."
        ) from None


if __name__ == "__main__":
    main()
