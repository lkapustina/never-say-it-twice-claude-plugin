"""The few questions the plugin asks git. Every one is answered from the repository on this
machine: nothing here fetches, pulls or talks to a remote in any other way.

Only the read-only commands in LOCAL are ever run. When git is missing, the folder is not a
repository, or git takes too long, the answer is "cannot tell" and the caller leaves things as
they are.
"""
import re
import subprocess
from typing import List, Optional, Sequence, Tuple

LOCAL = frozenset(("rev-parse", "symbolic-ref", "for-each-ref", "merge-base", "cat-file", "log", "diff"))
_NOT_PASSED_ON = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_NAMESPACE")
MAIN_NAMES = ("main", "master")


def run(root: str, env: dict, args: Sequence[str], timeout: float = 3.0) -> Tuple[Optional[int], str]:
    """Run one read-only git command in `root`. Returns (exit code, output); the code is None when it could not run."""
    if not args or args[0] not in LOCAL:
        return None, ""
    environment = dict((name, value) for name, value in dict(env).items() if name not in _NOT_PASSED_ON)
    environment.update({"GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0", "GIT_PAGER": "cat", "LC_ALL": "C"})
    command = ["git", "--no-pager", "-c", "core.fsmonitor=false", "-c", "core.quotepath=false"] + list(args)
    try:
        done = subprocess.run(
            command, cwd=root, env=environment, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        return None, ""
    return done.returncode, done.stdout.decode("utf-8", "replace")


def is_repository(root: str, env: dict) -> bool:
    code, out = run(root, env, ["rev-parse", "--is-inside-work-tree"])
    return code == 0 and out.strip() == "true"


def _refs(root: str, env: dict, patterns: Sequence[str]) -> Optional[List[str]]:
    code, out = run(root, env, ["for-each-ref", "--format=%(refname)"] + list(patterns))
    return [line for line in out.splitlines() if line] if code == 0 else None


def branch_refs(root: str, env: dict, name: str) -> Optional[List[str]]:
    """The local branch of that name and the copies of remote ones (origin/name). None when git cannot tell."""
    found = _refs(root, env, ["refs/heads/" + name, "refs/remotes/*/" + name])
    if found is None:
        return None
    remote = re.compile(r"^refs/remotes/[^/]+/%s$" % re.escape(name))
    return [ref for ref in found if ref == "refs/heads/" + name or remote.match(ref)]


def main_refs(root: str, env: dict) -> List[str]:
    """The main branch, as the refs a merge is checked against: what origin calls its head, else main, else master."""
    names = []  # type: List[str]
    code, out = run(root, env, ["symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD"])
    if code == 0 and "/" in out.strip():
        names.append(out.strip().split("/", 1)[1])
    names += [name for name in MAIN_NAMES if name not in names]
    for name in names:
        found = _refs(root, env, ["refs/heads/" + name, "refs/remotes/origin/" + name]) or []
        found = [ref for ref in found if ref in ("refs/heads/" + name, "refs/remotes/origin/" + name)]
        if found:
            return found
    return []


def short(ref: str) -> str:
    """refs/heads/main as "main", refs/remotes/origin/main as "origin/main"."""
    for start in ("refs/heads/", "refs/remotes/", "refs/tags/"):
        if ref.startswith(start):
            return ref[len(start):]
    return ref


def _within(root: str, env: dict, commit: str, targets: Sequence[str]) -> Optional[str]:
    """The first of `targets` that already has `commit` in its history. "" when none has; None when git cannot tell."""
    for target in targets:
        code, _out = run(root, env, ["merge-base", "--is-ancestor", commit, target])
        if code == 0:
            return target
        if code != 1:
            return None
    return ""


def commit_of(root: str, env: dict, name: str) -> str:
    """Where the branch stands now, as a short commit id. "" when there is no such branch here."""
    for ref in branch_refs(root, env, name) or []:
        code, out = run(root, env, ["rev-parse", "--verify", "--quiet", "--short=12", ref + "^{commit}"])
        if code == 0 and out.strip():
            return out.strip()
    return ""


def branch_state(root: str, env: dict, name: str, commit: str = "") -> Tuple[Optional[str], str]:
    """What has become of a branch: ("open", ""), ("merged", "main"), ("gone", ""), or (None, "") when git cannot tell.

    `commit` is where the branch stood when the entry was written. With it, a branch that is not
    here counts as gone only if this copy of the repository has had it; a copy that never fetched
    the branch cannot tell.
    """
    if not is_repository(root, env):
        return None, ""
    refs = branch_refs(root, env, name)
    if refs is None:
        return None, ""
    mains = main_refs(root, env)
    if refs:
        if not mains or any(ref in mains for ref in refs):
            return "open", ""
        merged_into = ""
        for ref in refs:
            target = _within(root, env, ref, mains)
            if target is None:
                return None, ""
            if not target:
                return "open", ""
            merged_into = target
        return "merged", short(merged_into)
    if not commit:
        return "gone", ""
    code, _out = run(root, env, ["cat-file", "-e", commit + "^{commit}"])
    if code != 0:
        return None, ""  # never seen here
    target = _within(root, env, commit, mains) if mains else ""
    return ("merged", short(target)) if target else ("gone", "")


def tag_exists(root: str, env: dict, name: str) -> Optional[bool]:
    """Whether a tag of that name (or matching that pattern) is in this repository. None when git cannot tell."""
    if not is_repository(root, env):
        return None
    found = _refs(root, env, ["refs/tags/" + name])
    return None if found is None else bool(found)


def _pairs(out: str) -> List[Tuple[str, str]]:
    """(old, new) for each rename, (old, "") for each deletion, from `--name-status -z` output."""
    fields = out.split("\0")
    found = []  # type: List[Tuple[str, str]]
    index = 0
    while index < len(fields) - 1:
        status = fields[index]
        if status.startswith("R") and index + 2 < len(fields):
            found.append((fields[index + 1], fields[index + 2]))
            index += 3
        elif status.startswith("D"):
            found.append((fields[index + 1], ""))
            index += 2
        else:
            index += 3 if status.startswith("C") else 2
    return found


def not_committed(root: str, env: dict) -> Optional[List[Tuple[str, str]]]:
    """Files renamed or deleted since the last commit: (old, new) or (old, ""). None when git cannot tell."""
    code, out = run(root, env, ["diff", "HEAD", "--no-ext-diff", "--no-textconv", "--relative", "-M", "--name-status", "--diff-filter=DR", "-z"], timeout=5.0)
    return _pairs(out) if code == 0 else None


def deleted_in_history(root: str, env: dict, pathspecs: Sequence[str], most: int = 200) -> Optional[List[Tuple[str, str]]]:
    """(commit, path) for files under `pathspecs` that a commit took away, newest commit first. None when git cannot tell."""
    args = ["log", "--no-ext-diff", "--no-textconv", "--relative", "--diff-filter=D", "--name-only", "-z", "--format=%x01%H", "--max-count=%d" % most, "--"]
    code, out = run(root, env, args + list(pathspecs), timeout=5.0)
    if code != 0:
        return None
    found = []  # type: List[Tuple[str, str]]
    for block in out.split("\x01")[1:]:
        commit, _line, names = block.partition("\n")
        commit = commit.strip("\0\n ")
        found += [(commit, name.strip("\n")) for name in names.split("\0") if name.strip("\n")]
    return found


def renamed_in(root: str, env: dict, commit: str) -> List[Tuple[str, str]]:
    """(old, new) for the files that commit renamed."""
    if not re.match(r"^[0-9a-f]{7,40}$", commit):
        return []
    args = ["diff", "--no-ext-diff", "--no-textconv", "--relative", "-M", "--name-status", "--diff-filter=R", "-z", commit + "^", commit]
    code, out = run(root, env, args, timeout=5.0)
    return [pair for pair in _pairs(out) if pair[1]] if code == 0 else []
