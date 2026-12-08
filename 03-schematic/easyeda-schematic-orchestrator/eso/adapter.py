"""Offline-only compiler adapter. Native traffic is handled by LCEDA-Pro."""
import json
import os
import shutil
import subprocess
import uuid
from pathlib import Path
from .core import Refused, dump, file_digest, now


def result(envelope):
    if not isinstance(envelope, dict) or envelope.get("ok") is not True or not isinstance(envelope.get("result"), dict):
        raise Refused("missing successful typed result envelope")
    return envelope["result"]


class EasyEDA:
    def __init__(self, binary="easyeda", evidence=None, *, window=None):
        found = shutil.which(binary)
        if not found:
            raise Refused("easyeda CLI missing: install upstream CLI or pass --easyeda /absolute/path")
        self.binary = str(Path(found).resolve())
        self.evidence = Path(evidence) if evidence else None
        self.window = window
        self.counter = 0

    def run(self, args, *, target=None, json_output=True, timeout=90, check=True):
        args = list(map(str, args))
        if not args:
            raise Refused("Offline compiler command required")
        command = tuple(args[:2])
        local = {("sch","compose"), ("sch","materialize"), ("sch","lib-layout"),
                 ("sch","layout-plan"), ("sch","layout-sheet-plan")}
        apply = command == ("sch","apply") and "--dry-run" in args
        vectors = command == ("sch","sheet-geometry") and "--from-svg" in args and "--exact" not in args
        safe = args == ["--version"] or command in local or apply or vectors
        if target or not safe or any(flag.split("=")[0] in ("--project","--doc","--window","--host","--ports")
                                     for flag in args):
            raise Refused("schematic-only offline compiler refuses live operations")
        argv = [self.binary, *args]
        env = dict(os.environ, EASYEDA_NO_AUTOSTART="1")
        self.counter += 1
        search_input = None
        if args[:2] in (['sch', 'lib-layout'], ['sch', 'layout-plan']) and args.count('--from') == 1:
            index = args.index('--from') + 1
            if index < len(args) and Path(args[index]).is_file():
                search_input = (Path(args[index]), file_digest(args[index]))
        started = now()
        label = started.replace(":", "").replace(".", "") + "-" + uuid.uuid4().hex
        try:
            p = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", env=env, timeout=timeout)
            receipt = {"started_at": started, "argv": argv, "exit_code": p.returncode,
                       "stdout": p.stdout, "stderr": p.stderr, "completed_at": now()}
        except subprocess.TimeoutExpired as e:
            receipt = {"started_at": started, "argv": argv, "exit_code": None, "timeout": True,
                       "stdout": (e.stdout or b"").decode(errors="replace") if isinstance(e.stdout, bytes) else e.stdout,
                       "stderr": (e.stderr or b"").decode(errors="replace") if isinstance(e.stderr, bytes) else e.stderr}
            if search_input is not None:
                receipt['input_sha256'] = search_input[1]
            if self.evidence:
                dump(self.evidence / f"{label}-{self.counter:03d}-{args[0]}-timeout.json", receipt)
            raise Refused("Offline compiler timed out; review its input and receipt before rerunning") from e
        if search_input is not None:
            receipt['input_sha256'] = search_input[1]
            if not search_input[0].is_file() or file_digest(search_input[0]) != search_input[1]:
                receipt['input_changed'] = True
                if self.evidence:
                    dump(self.evidence / (label + '-input-changed.json'), receipt)
                raise Refused('offline search input changed while the tool was running')
        if self.evidence:
            # A per-call identity also preserves receipts from concurrent processes.
            dump(self.evidence / f"{label}-{self.counter:03d}-{args[0]}.json", receipt)
        if check and p.returncode:
            raise Refused(f"upstream exited {p.returncode}: {p.stderr.strip() or p.stdout[-1000:]}")
        if not json_output:
            return receipt
        try:
            return json.loads(p.stdout)
        except json.JSONDecodeError as e:
            raise Refused(f"upstream did not return valid JSON for {args}") from e
