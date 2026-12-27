"""Run the normal schematic CLI on the explicit personal online route."""

import sys

from .cli import main as run


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    for index, arg in enumerate(args):
        if arg == "--mode" or arg.startswith("--mode="):
            mode = arg.partition("=")[2] if "=" in arg else (args + [""])[index + 1]
            if mode != "online":
                print("eso-online requires online mode. Use eso for local projects.", file=sys.stderr)
                return 2
    return run(["--mode", "online", *args], online_only=True)


if __name__ == "__main__":
    raise SystemExit(main())
