"""
Renames the task dirs of msdmo filter instances: ms-filter-<X> -> msdmo-filter-<X>, in output/ and .drypipe/

    python3 rename_msdmo_filter_keys.py <base_dir>             # dry run
    python3 rename_msdmo_filter_keys.py <base_dir> --apply
    python3 rename_msdmo_filter_keys.py --rollback <log>

Every rename is appended to ./rename-msdmo-filter-keys.<host>.log as "src<TAB>dst"
"""
import argparse
import getpass
import re
import socket
import subprocess
import sys
from pathlib import Path


def main():

    parser = argparse.ArgumentParser()
    parser.add_argument("base_dir", type=Path, nargs="?")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--rollback", type=Path)
    args = parser.parse_args()

    def busy_reasons():
        user = getpass.getuser()

        job_dirs = subprocess.run(
            ["squeue", "-u", user, "-h", "-o", "%Z"], capture_output=True, text=True, check=True
        ).stdout.splitlines()

        for d in job_dirs:
            if re.search(r"/msdmo/[^/]+-filter(/|$)", d):
                yield f"job running in {d}"

        if subprocess.run(["pgrep", "-u", user, "-f", "dry_pipe.cli array-submit"], capture_output=True).returncode == 0:
            yield "an array-submit is running"

    def task_dirs_parents():
        for pid in sorted(args.base_dir.glob("msdmo/*-filter")):
            for d in [pid / "output", pid / ".drypipe"]:
                if d.is_dir():
                    yield d

    def renames_in(d):
        for src in sorted(d.glob("ms-filter-*")):
            yield src, d / f"msdmo-filter-{src.name.removeprefix('ms-filter-')}"

    def rollback():
        with open(args.rollback) as f:
            pairs = [line.rstrip("\n").split("\t") for line in f]

        for src, dst in reversed(pairs):
            if Path(src).exists():
                sys.exit(f"{src} exists, will not roll back {dst}")
            Path(dst).rename(src)

        print(f"{len(pairs)} renames rolled back")

    if args.rollback is not None:
        rollback()
        return

    busy = list(busy_reasons())
    if busy:
        sys.exit("\n".join(busy))

    plan = {d: list(renames_in(d)) for d in task_dirs_parents()}

    collisions = [dst for pairs in plan.values() for _, dst in pairs if dst.exists()]
    if collisions:
        sys.exit("\n".join(f"collision: {dst}" for dst in collisions))

    if not args.apply:
        for d, pairs in plan.items():
            if pairs:
                print(f"{d}: {len(pairs)} to rename")
        print(f"total: {sum(len(pairs) for pairs in plan.values())} to rename, dry run")
        return

    log = Path.cwd() / f"rename-msdmo-filter-keys.{socket.gethostname().split('.')[0]}.log"

    with open(log, "a", buffering=1) as f:
        for d, pairs in plan.items():
            if not pairs:
                continue

            for src, dst in pairs:
                src.rename(dst)
                f.write(f"{src}\t{dst}\n")

            left = list(d.glob("ms-filter-*"))
            missing = [dst for _, dst in pairs if not dst.is_dir()]
            if left or missing:
                sys.exit(f"{d}: {len(left)} left, {len(missing)} missing after rename, aborting, see {log}")

            print(f"{d}: {len(pairs)} renamed")


if __name__ == "__main__":
    main()
