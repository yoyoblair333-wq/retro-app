#!/usr/bin/env python3
"""Write MANIFEST.sha256: sha256 of every tracked file except the manifest itself.

    python3 tools/make_manifest.py
"""
import hashlib
import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
files = subprocess.run(["git", "-C", ROOT, "ls-files"], capture_output=True, text=True, check=True).stdout.split()
files = sorted(set(files) | set(subprocess.run(["git", "-C", ROOT, "ls-files", "--others", "--exclude-standard"],
                                                capture_output=True, text=True, check=True).stdout.split()))
with open(os.path.join(ROOT, "MANIFEST.sha256"), "w") as out:
    for f in files:
        if f == "MANIFEST.sha256":
            continue
        out.write(hashlib.sha256(open(os.path.join(ROOT, f), "rb").read()).hexdigest() + "  " + f + "\n")
print(f"{len(files)} files")
