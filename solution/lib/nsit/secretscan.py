"""Keeps secrets out of the store.

Every text the write command is about to keep goes through scan(). It looks for
  - the shapes of well-known keys and tokens,
  - `password=...`-style assignments,
  - long random-looking strings,
  - the actual values in the project's own .env files and in the environment.
A finding names the kind of secret and never repeats its value.

The .env files are only read here, on this machine, to compare; nothing from them is kept or sent.
"""
import math
import os
import re
from typing import Iterable, Iterator, List, Optional, Sequence, Tuple

from .store import STORE_DIR

Known = Tuple[str, str, str]  # (name, value, where it was found)

_SHAPES = [
    ("a private key", r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY"),
    ("an API key (sk-...)", r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{16,}"),
    ("a Stripe key", r"\b(?:sk|rk|pk)_(?:live|test)_[A-Za-z0-9]{8,}"),
    ("a webhook signing secret", r"\bwhsec_[A-Za-z0-9]{8,}"),
    ("a GitHub token", r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})"),
    ("a GitLab token", r"\bglpat-[A-Za-z0-9_-]{16,}"),
    ("an npm token", r"\bnpm_[A-Za-z0-9]{20,}"),
    ("an AWS access key id", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("a Slack token", r"\bxox[abeoprs]-[A-Za-z0-9-]{10,}"),
    ("a Slack webhook address", r"hooks\.slack\.com/services/[A-Za-z0-9/]{10,}"),
    ("a Google API key", r"\bAIza[0-9A-Za-z_-]{30,}"),
    ("a JSON web token", r"\beyJ[A-Za-z0-9_-]{6,}\.eyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}"),
    ("an address with a password in it", r"[A-Za-z][A-Za-z0-9+.-]*://[^/\s:@]+:[^/\s@]+@"),
    ("an Authorization header value", r"(?i)\b(?:bearer|basic)\s+[A-Za-z0-9._~+/=-]{16,}"),
    ("a long hex string (a key, or a full hash: use a short one)", r"(?<![0-9A-Za-z])[0-9a-fA-F]{32,}(?![0-9A-Za-z])"),
]
_SHAPES = [(kind, re.compile(pattern)) for kind, pattern in _SHAPES]

# `password = hunter2`, `API_KEY: abc123`, `the token is abc123`
_ASSIGNED = re.compile(
    r"(?i)(passw(?:or)?d|passwd|pwd|secret|token|api[ _-]?key|access[ _-]?key|private[ _-]?key|credentials?|auth)"
    r"[A-Za-z0-9_]*(\s*=\s*|\s*:\s*|\s+is\s+)[\"']?([^\s\"',;)]+)"
)
_NOT_A_VALUE = frozenset(
    """
    true false yes no on off none null nil undefined required optional missing unset empty enabled
    disabled basic bearer digest oauth changeme example placeholder redacted removed secret
    """.split()
)

_TOKEN = re.compile(r"[A-Za-z0-9_-]{20,}")
_BASE64 = re.compile(r"[A-Za-z0-9+/]{40,}={0,2}")

_SECRET_NAME = re.compile(
    r"(?i)key|token|secret|passw|pwd|credential|auth|private|signature|salt|dsn|cert|webhook|bearer|jwt"
    r"|(?:^|[_.-])(?:pass|cred|creds|pat)(?:$|[_.-])"
)
_HARMLESS = frozenset(
    """
    true false yes no on off null none nil undefined localhost development production staging test
    testing debug info warn warning error local default changeme example
    """.split()
)
_ENV_FILE_LIMIT = 200 * 1024
_ENV_FILES_MOST = 40
_ENV_DEPTH = 3
_SKIP_DIRS = frozenset(
    """
    .git node_modules .venv venv env vendor dist build target __pycache__ .tox .mypy_cache
    .pytest_cache .next .nuxt .cache .idea .vscode
    """.split()
) | {STORE_DIR}
_NOT_REAL = (".example", ".sample", ".template", ".dist", ".defaults", ".tpl")
_ENV_LINE = re.compile(r"^\s*(?:export\s+)?([^#;=\s][^=\s]*)\s*=\s*(.*?)\s*$")


def _entropy(text: str) -> float:
    counts = {}  # type: dict
    for char in text:
        counts[char] = counts.get(char, 0) + 1
    total = float(len(text))
    return -sum(count / total * math.log(count / total, 2) for count in counts.values())


def _placeholder(value: str) -> bool:
    """`<your key>`, `$TOKEN`, `process.env.API_KEY`, `GITHUB_TOKEN`: a pointer, not the value."""
    if not value or value[0] in "<$%{[(*":
        return True
    if re.match(r"^(?:x{3,}|X{3,}|\.{3,}|-+|_+)$", value) or value.lower() in _NOT_A_VALUE:
        return True
    if re.match(r"^[A-Za-z_]+(?:\.[A-Za-z_]+)+(?:\(\))?$", value):
        return True
    return bool(re.match(r"^[A-Z][A-Z_]*$", value))


def _assigned(text: str) -> List[str]:
    for match in _ASSIGNED.finditer(text):
        word, separator, value = match.group(1).lower(), match.group(2).strip(), match.group(3).rstrip(".")
        if _placeholder(value):
            continue
        digit = any(char.isdigit() for char in value)
        if separator == "=":
            if word.startswith(("pass", "pwd")):
                found = len(value) >= 4
            else:
                mixed = value != value.lower() and value != value.upper()
                found = (digit and len(value) >= 4) or (mixed and len(value) >= 6) or len(value) >= 8
        else:
            found = digit and len(value) >= 6
        if found:
            return ["a %s written out next to its name" % ("password" if word.startswith(("pass", "pwd")) else "secret")]
    return []


def _random_looking(text: str) -> List[str]:
    for match in _TOKEN.finditer(text):
        for part in re.split(r"[_-]+", match.group(0)):
            if len(part) < 20 or part.isalpha() or part.isdigit():
                continue
            digits = sum(1 for char in part if char.isdigit())
            entropy = _entropy(part)
            if entropy >= 4.0 or (digits >= 3 and entropy >= 3.5):
                return ["a long random-looking string (a key or a token)"]
    for match in _BASE64.finditer(text):
        token = match.group(0)
        if any(char.isdigit() for char in token) and _entropy(token) >= 4.5:
            return ["a long random-looking string (a key or a token)"]
    return []


def _worth_guarding(name: str, value: str) -> bool:
    """Whether a value from an .env file is one the store must never repeat."""
    if len(value) < 4 or value.lower() in _HARMLESS:
        return False
    if value.startswith(("${", "$(", "<", "{{")) or re.match(r"^\$[A-Za-z_]\w*$", value):
        return False
    if value.isdigit() and len(value) < 8:
        return False
    if value.startswith(("/", "./", "../", "~/")):
        return False
    if _SECRET_NAME.search(name):
        return not re.match(r"^[a-z]{1,7}$", value)
    if "://" in value and "@" not in value:
        return False
    digit = any(char.isdigit() for char in value)
    letter = any(char.isalpha() for char in value)
    if len(value) >= 8 and digit and letter:
        return True
    return len(value) >= 20 and not any(char.isspace() for char in value)


def _unquote(raw: str) -> str:
    if raw[:1] in ('"', "'"):
        end = raw.rfind(raw[0])
        if end > 0:
            return raw[1:end]
    return re.split(r"\s+#", raw, 1)[0].strip()


def parse_env(text: str) -> Iterator[Tuple[str, str]]:
    """(name, value) for each `NAME=value` line of an .env-style file."""
    for line in text.splitlines():
        match = _ENV_LINE.match(line)
        if match:
            yield match.group(1), _unquote(match.group(2))


def _is_env_file(name: str) -> bool:
    lower = name.lower()
    if lower.endswith(_NOT_REAL):
        return False
    return lower == ".env" or lower.startswith(".env.") or lower.endswith(".env") or lower in (".envrc", ".npmrc", ".pypirc")


def _env_files(root: str) -> Iterator[str]:
    count = 0
    for folder, folders, files in os.walk(root):
        depth = 0 if folder == root else os.path.relpath(folder, root).count(os.sep) + 1
        folders[:] = sorted(name for name in folders if name not in _SKIP_DIRS) if depth < _ENV_DEPTH else []
        for name in sorted(files):
            if _is_env_file(name):
                yield os.path.join(folder, name)
                count += 1
                if count >= _ENV_FILES_MOST:
                    return


def project_secrets(root: str, environ: Optional[dict] = None) -> List[Known]:
    """The values this project must not see repeated: from its .env files and the environment."""
    known = []  # type: List[Known]
    seen = set()
    for path in _env_files(root):
        try:
            if os.path.getsize(path) > _ENV_FILE_LIMIT:
                continue
            with open(path, encoding="utf-8", errors="replace") as handle:
                text = handle.read()
        except OSError:
            continue
        where = os.path.relpath(path, root).replace(os.sep, "/")
        for name, value in parse_env(text):
            if value not in seen and _worth_guarding(name, value):
                seen.add(value)
                known.append((name, value, where))
    for name, value in sorted((os.environ if environ is None else environ).items()):
        if value not in seen and len(value) >= 12 and _SECRET_NAME.search(name) and _worth_guarding(name, value):
            seen.add(value)
            known.append((name, value, "the environment"))
    return known


def scan(text: str, known: Sequence[Known] = ()) -> List[str]:
    """The kinds of secret found in `text`. Empty when it is clean."""
    found = []  # type: List[str]
    for name, value, where in known:
        if value in text:
            found.append("the value of %s from %s" % (name, where))
    found += [kind for kind, shape in _SHAPES if shape.search(text)]
    found += _assigned(text)
    found += _random_looking(text)
    return found


def scan_all(texts: Iterable[str], known: Sequence[Known] = ()) -> List[str]:
    """scan() over several texts, each kind named once."""
    found = []  # type: List[str]
    for text in texts:
        for kind in scan(text, known):
            if kind not in found:
                found.append(kind)
    return found
