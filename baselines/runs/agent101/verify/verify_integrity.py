"""Check the agent team's archive against its own manifest.

python -I verify_integrity.py <outer_dir> <inner_dir>

outer_dir holds manifest.md and agent101_submission.zip; inner_dir is that zip, extracted.
Nothing in the submission is imported or executed: files are only hashed and compared.
"""
import hashlib
import re
import sys
from pathlib import Path


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    outer, inner = Path(sys.argv[1]), Path(sys.argv[2])
    manifest = (outer / "manifest.md").read_text(encoding="utf-8")
    problems = []

    # 1. every "| code/... | <sha> |" row
    listed = dict(re.findall(r"^\| (code/\S+) \| ([0-9a-f]{64}) \|$", manifest, re.M))
    on_disk = {p.relative_to(inner).as_posix() for p in inner.rglob("*") if p.is_file()}
    code_on_disk = {p for p in on_disk if p.startswith("code/")}
    ok = 0
    for rel, want in sorted(listed.items()):
        f = inner / rel
        if not f.exists():
            problems.append(f"listed in manifest but missing from archive: {rel}")
        elif sha(f) != want:
            problems.append(f"SHA-256 differs from manifest: {rel}")
        else:
            ok += 1
    for rel in sorted(code_on_disk - set(listed)):
        problems.append(f"in archive but not in manifest: {rel}")
    print(f"code/ files: {len(listed)} listed, {len(code_on_disk)} in archive, {ok} hashes match")

    # 2. the four submitted prediction files: traces/ copy == runs/ copy == manifest hash
    rows = re.findall(r"^\| (\w+) \| ([\d-]+) \| (traces/\S+) \| (code/\S+) \| ([0-9a-f]{64}) \|$", manifest, re.M)
    for split, date, trace, source, want in rows:
        t, s = inner / trace, inner / source
        st = "ok"
        if not t.exists() or not s.exists():
            st = "MISSING"
        elif not (sha(t) == sha(s) == want):
            st = "MISMATCH"
        if st != "ok":
            problems.append(f"submitted predictions {split}: {st}")
        print(f"submitted {split:<9} {trace}  traces==runs==manifest: {st}")
    if len(rows) != 4:
        problems.append(f"expected 4 submitted prediction rows in the manifest, found {len(rows)}")

    # 3. the archive itself
    m = re.search(r"agent101_submission\.zip: ([0-9a-f]{64})", manifest)
    z = outer / "agent101_submission.zip"
    if m and z.exists():
        same = sha(z) == m.group(1)
        print(f"agent101_submission.zip SHA-256 matches manifest: {same}")
        if not same:
            problems.append("agent101_submission.zip SHA-256 differs from the manifest "
                            f"(have {sha(z)}, manifest says {m.group(1)})")

    # 4. files the archive's README promises
    readme = (inner / "README.txt").read_text(encoding="utf-8")
    promised = {l.strip() for l in readme.splitlines() if re.match(r"^(code|traces|report)/\S+$|^README\.txt$", l.strip())}
    for rel in sorted(promised - on_disk):
        problems.append(f"named in README.txt but not in the archive: {rel}")
    for rel in sorted(on_disk - promised):
        problems.append(f"in the archive but not named in README.txt: {rel}")
    print(f"README.txt names {len(promised)} files; archive has {len(on_disk)}")

    print()
    print("PROBLEMS:" if problems else "No integrity problems.")
    for p in problems:
        print(" -", p)


if __name__ == "__main__":
    main()
