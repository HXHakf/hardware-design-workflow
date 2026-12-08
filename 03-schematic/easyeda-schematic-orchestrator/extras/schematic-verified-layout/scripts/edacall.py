#!/usr/bin/env python3
"""Pass a read-only ESO job as argv, avoiding shell quoting and output mixing."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys


def load_job(path: str) -> list[str]:
    with open(path, "r", encoding="utf-8-sig") as fh:
        job = json.load(fh)
    if not isinstance(job, dict) or not isinstance(job.get("argv"), list):
        raise SystemExit('job file must be {"argv": [...]}')
    argv = job["argv"]
    if (not argv or not all(isinstance(a, str) for a in argv) or
            argv[0] not in ("discover", "native-read", "native-library", "native-variants", "native-export")):
        raise SystemExit("job must begin with a read-only ESO discovery, native read or export command")
    editor = job.get("editor", {})
    keys = ("mode", "session", "project-path", "branch-uuid", "evidence")
    if not isinstance(editor, dict) or not all(k in keys and isinstance(v, str) and v for k, v in editor.items()):
        raise SystemExit("invalid explicit ESO editor parameters")
    return [arg for key, val in editor.items() for arg in ("--" + key, val)] + argv


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--job", required=True)
    ap.add_argument("--exe", default="eso")
    ap.add_argument("--out", default=None)
    ap.add_argument("--timeout", type=float, default=180.0)
    ap.add_argument("--print", dest="do_print", choices=["stdout", "none"], default="none")
    args = ap.parse_args()

    argv = load_job(args.job)
    exe = shutil.which(args.exe) or args.exe
    if not shutil.which(args.exe):
        print(f"[edacall] warning: {args.exe!r} not on PATH, invoking as given", file=sys.stderr)

    try:
        proc = subprocess.run(
            [exe, *argv],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=args.timeout,
        )
        code, out, err = proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired as exc:
        code = 124
        out = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
        err = f"timeout after {args.timeout}s: {exc}"

    parsed = None
    stripped = out.strip()
    if stripped[:1] in "{[":
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            parsed = None

    result = {
        "argv": argv,
        "exitCode": code,
        "jsonParsed": parsed is not None,
        "json": parsed,
        "stdout": out,
        "stderr": err,
    }
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)

    if args.do_print == "stdout":
        sys.stdout.write(out)
    else:
        head = stripped.splitlines()[0][:200] if stripped else "(no stdout)"
        print(f"[edacall] exit={code} json={parsed is not None} :: {head}")
    if err.strip():
        print("[edacall] stderr:", err.strip().splitlines()[0][:300], file=sys.stderr)

    if code != 0:
        return code
    if args.do_print == "none" and parsed is None:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
