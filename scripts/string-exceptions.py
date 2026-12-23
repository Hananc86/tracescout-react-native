#!/usr/bin/env python3
"""Rewrite an enumerated set of diagnostic message strings.

These are the free-text `detail` halves of typed refusals: the typed reason
beside them is the contract and is never touched. Each entry is an exact match
asserted to occur once, so this is a short audited list rather than a blanket
rewrite of string literals. The text being replaced is pinned by the sha256 of
the whole literal, quotes included, so this file does not repeat it.
"""
import hashlib
import re

_LITERAL = re.compile(r'"(?:[^"\\\n]|\\.)*"')

EXCEPTIONS = [
    ("android/src/main/java/com/tracescout/rn/MetadataOnlyCarrier.kt",
     'e5465510338e6a72fd21e7e2d7a9ca1182a95a7d9bb58800955e117b3af86010',
     '"the ledger holds a durable terminal claim; terminal emission is out of scope"'),
    ("android/src/main/java/com/tracescout/rn/MetadataOnlyCarrier.kt",
     'd67b84ea2546472e011d49d7cefecad97b72e2f2e733dfa59f14a043407eff3e',
     '"an absent first sequence is the finality-only shape, which is out of scope"'),
    ("android/src/main/java/com/tracescout/rn/MetadataOnlyCarrier.kt",
     'd1b0c3f48afafe92314fd91e6fafd26b913222806ecd04e1f86cf09b16c66fd3',
     '"the frozen snapshot asserts terminal; terminal emission is out of scope"'),
]


def main():
    n = 0
    for path, old, new in EXCEPTIONS:
        s = open(path, encoding="utf-8").read()
        found = [m for m in _LITERAL.finditer(s)
                 if hashlib.sha256(m.group(0).encode()).hexdigest() == old]
        c = len(found)
        if c == 0 and s.count(new):
            continue  # already applied
        if c != 1:
            raise SystemExit(f"REFUSED: {path}: exact match x{c} for sha256 {old[:12]}")
        a, b = found[0].span()
        open(path, "w", encoding="utf-8").write(s[:a] + new + s[b:])
        n += 1
    print(f"diagnostic strings rewritten: {n} of {len(EXCEPTIONS)}")


if __name__ == "__main__":
    main()
