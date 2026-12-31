#!/usr/bin/env python3
"""Run every test, at the same time. Takes about 20 seconds; the game does not have to be closed.

    python3 tests/run.py            # all of them
    python3 tests/run.py monster    # only files with "monster" in their name
"""
import glob
import os
import subprocess
import sys

TESTS = os.path.dirname(os.path.abspath(__file__))
SKIPPED = 77
TIMEOUT = 100


def main():
    paths = [p for p in sorted(glob.glob(os.path.join(TESTS, "test_*.py")))
             if all(word in os.path.basename(p) for word in sys.argv[1:])]
    if not paths:
        print("no test matches", " ".join(sys.argv[1:]))
        return 1
    running = [(p, subprocess.Popen([sys.executable, p], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True))
               for p in paths]
    failed = skipped = 0
    for path, process in running:
        try:
            output = process.communicate(timeout=TIMEOUT)[0]
        except subprocess.TimeoutExpired:
            process.terminate()
            output = process.communicate()[0] + "\nTIMED OUT"
        lines = output.strip().splitlines() or ["(no output)"]
        result = {0: "ok", SKIPPED: "SKIPPED"}.get(process.returncode, "FAILED")
        failed += result == "FAILED"
        skipped += result == "SKIPPED"
        print(f"{result:8}{os.path.basename(path)}: {lines[-1]}")
        if result == "FAILED":
            print("\n".join("    " + line for line in lines if not line.startswith("PASS")))
    print(f"\n{len(paths) - failed - skipped} passed, {failed} failed, {skipped} skipped")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
