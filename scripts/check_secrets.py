"""Looks for secrets that should not be in the repository.

    python scripts/check_secrets.py            all files Git would share
    python scripts/check_secrets.py --staged   only files in the next commit

This catches common mistakes. It cannot recognise every possible secret, so keep
real keys in `.env`, which Git ignores.
"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP = {"uv.lock", "package-lock.json"}
PATTERNS = {
    "Google API key": r"AIza[0-9A-Za-z_\-]{35}",
    "Google OAuth secret": r"GOCSPX-[0-9A-Za-z_\-]{20,}",
    "Google access token": r"ya29\.[0-9A-Za-z_\-]{30,}",
    "Hugging Face token": r"\bhf_[0-9A-Za-z]{30,}",
    "GitHub token": r"\b(?:ghp|gho|ghs|ghr|github_pat)_[0-9A-Za-z_]{30,}",
    "AWS key": r"\bAKIA[0-9A-Z]{16}\b",
    "Meta access token": r"\bEAA[0-9A-Za-z]{60,}",
    "Private key": r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----",
}


def _git(*arguments: str) -> list[str] | None:
    try:
        done = subprocess.run(
            ["git", *arguments], cwd=ROOT, capture_output=True, encoding="utf-8", check=True
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return [name for name in done.stdout.split("\0") if name]


def _files(staged: bool) -> list[Path]:
    if staged:
        names = _git("diff", "--cached", "--name-only", "--diff-filter=ACM", "-z")
    else:
        names = _git("ls-files", "--cached", "--others", "--exclude-standard", "-z")
    if names is not None:
        return [ROOT / name for name in names]
    # Not a Git repository yet: look at everything except installed packages.
    ignored = {"node_modules", ".venv", "dist", "__pycache__", ".mypy_cache", ".ruff_cache"}
    return [
        path
        for path in ROOT.rglob("*")
        if path.is_file() and path.name != ".env" and not ignored & set(path.parts)
    ]


def main() -> int:
    problems = []
    files = _files(staged="--staged" in sys.argv)
    for path in files:
        name = path.relative_to(ROOT).as_posix()
        if re.fullmatch(r"\.env(\..+)?", path.name) and path.name != ".env.example":
            problems.append(f"{name}: this file holds secrets and must not be shared")
        if path.name in SKIP or not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue  # Images and fonts.
        for number, line in enumerate(text.splitlines(), start=1):
            # The secret itself is not printed.
            problems += [
                f"{name}:{number}: looks like a {label}"
                for label, pattern in PATTERNS.items()
                if re.search(pattern, line)
            ]
    if problems:
        print("Possible secrets found:")
        print("\n".join(f"  {problem}" for problem in problems))
        print("Remove them. If a real key was ever shared, replace it with a new one.")
        return 1
    print(f"No secrets found in {len(files)} files.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
