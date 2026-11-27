from __future__ import annotations
import hashlib
import os
import shutil
import sqlite3
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable
BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "hash-table.db"
MAX_FILE_SIZE = 256 * 1024
SCAN_INTERVAL = 10
REMOTE_INTERVAL = 60
PUSH_IDLE_SECONDS = 60
PUSH_MAX_DELAY_SECONDS = 5 * 60
SELF_SYNC_REPO = "Backend"
SELF_SYNC_FILENAME = "git-sync.py"
@dataclass
class RepoSpec:
    folder: str
    full_name: str
    key_suffix: str
    key: Path | None = None
    username: str = ""
    @property
    def path(self) -> Path:return BASE_DIR / self.folder
    @property
    def ssh_url(self) -> str:return f"git@github.com:{self.full_name}.git"
SPECS = (RepoSpec("UI", "Daniel523-dev/Java-Project---UI", "Java-Project---UI"), RepoSpec("Backend", "Daniel523-dev/Java-Project---Backend", "Java-Project---Backend"), RepoSpec("PipeIPC", "Daniel523-dev/Java-Project---PipeIPC", "Java-Project---PipeIPC"),)
class SyncError(RuntimeError):pass
def log(message: str) -> None:print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {message}", flush=True)
def resolve_ssh_key(spec: RepoSpec) -> tuple[Path, str]:
    profile = Path(os.environ.get("USERPROFILE", str(Path.home())))
    ssh_dir = profile / ".ssh"
    suffix = "-" + spec.key_suffix
    matches = [p for p in ssh_dir.glob("*" + suffix) if p.is_file() and not p.name.endswith(".pub")]
    if not matches:raise SyncError(f"No SSH key matching {ssh_dir / ('*' + suffix)}")
    if len(matches) != 1:raise SyncError(f"Expected one key matching *{suffix}; found: " + ", ".join(p.name for p in matches))
    key = matches[0]
    if not Path(str(key) + ".pub").is_file():raise SyncError(f"Missing public key: {key}.pub")
    username = key.name[:-len(suffix)]
    if not username:raise SyncError(f"Could not extract username from SSH key filename: {key.name}")
    return key.resolve(), username
def ssh_environment(key: Path) -> dict[str, str]:
    env = os.environ.copy()
    key_text = key.as_posix().replace('"', '\\"')
    env["GIT_SSH_COMMAND"] = (f'ssh -i "{key_text}" -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=accept-new')
    env["GIT_SSH_VARIANT"] = "ssh"
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env
def _run_git(spec: RepoSpec, cwd: Path, *args: str, check: bool = True, text: bool = True) -> subprocess.CompletedProcess:
    if spec.key is None:raise SyncError(f"{spec.folder}: SSH key was not initialized")
    result = subprocess.run(["git", *args], cwd=cwd, env=ssh_environment(spec.key), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=text, encoding="utf-8" if text else None, errors="replace" if text else None, )
    if check and result.returncode:
        stderr = result.stderr if text else result.stderr.decode("utf-8", "replace")
        stdout = result.stdout if text else result.stdout.decode("utf-8", "replace")
        detail = (stderr or stdout or f"exit code {result.returncode}").strip()
        raise SyncError(f"git {' '.join(args)} failed in {cwd}: {detail}")
    return result
def run_git(spec: RepoSpec, *args: str, check: bool = True, text: bool = True) -> subprocess.CompletedProcess:return _run_git(spec, spec.path, *args, check=check, text=text)
def run_git_outside(spec: RepoSpec, *args: str) -> None:
    if spec.key is None:raise SyncError(f"{spec.folder}: SSH key was not initialized")
    result = subprocess.run(["git", *args], cwd=BASE_DIR, env=ssh_environment(spec.key), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", )
    if result.returncode:raise SyncError((result.stderr or result.stdout or "git command failed").strip())
def get_upstream(spec: RepoSpec) -> tuple[str, str] | None:
    result = run_git(spec, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}", check=False, )
    if result.returncode:return None
    ref = result.stdout.strip()
    if "/" not in ref:return None
    return tuple(ref.split("/", 1))
def remote_ref_exists(spec: RepoSpec, ref: str) -> bool:return run_git(spec, "show-ref", "--verify", "--quiet", f"refs/remotes/{ref}", check=False).returncode == 0
def remote_default_ref(spec: RepoSpec) -> str | None:
    target = run_git(spec, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD", check=False, )
    if target.returncode == 0:
        ref = target.stdout.strip()
        if ref.startswith("origin/") and remote_ref_exists(spec, ref):return ref
    advertised = run_git(spec, "ls-remote", "--symref", "origin", "HEAD", check=False)
    if advertised.returncode == 0:
        for line in advertised.stdout.splitlines():
            if line.startswith("ref: refs/heads/") and line.endswith("\tHEAD"):
                branch = line[len("ref: refs/heads/"):].split("\t", 1)[0]
                ref = f"origin/{branch}"
                if remote_ref_exists(spec, ref):return ref
    branches = run_git(spec, "for-each-ref", "--format=%(refname:short)", "refs/remotes/origin", )
    refs = {line.strip() for line in branches.stdout.splitlines() if line.strip() and not line.strip().endswith("/HEAD")}
    for preferred in ("origin/main", "origin/master"):
        if preferred in refs:return preferred
    if len(refs) == 1:return next(iter(refs))
    return None
def has_staged_changes(spec: RepoSpec) -> bool:return run_git(spec, "diff", "--cached", "--quiet", check=False).returncode != 0
def ensure_tracking(spec: RepoSpec) -> tuple[tuple[str, str] | None, bool]:
    bootstrapped = False
    head = run_git(spec, "rev-parse", "--verify", "HEAD", check=False)
    if head.returncode:
        remote_ref = remote_default_ref(spec)
        if remote_ref is None:return None, False
        branch = remote_ref.removeprefix("origin/")
        local_ref = f"refs/heads/{branch}"
        local_branch_exists = run_git(spec, "show-ref", "--verify", "--quiet", local_ref, check=False).returncode == 0
        if local_branch_exists:run_git(spec, "checkout", branch)
        else:
            if has_staged_changes(spec):raise SyncError(f"{spec.folder}: cannot bootstrap from the remote while local changes are staged. Commit or unstage them first.")
            run_git(spec, "checkout", "--track", "-B", branch, remote_ref)
        bootstrapped = True
        log(f"{spec.folder}: initialized local branch from {remote_ref}")
    branch = run_git(spec, "branch", "--show-current").stdout.strip()
    if not branch:raise SyncError(f"{spec.folder}: detached HEAD; check out a branch first")
    if get_upstream(spec) is None:
        same_name = f"origin/{branch}"
        target = same_name if remote_ref_exists(spec, same_name) else remote_default_ref(spec)
        if target:
            run_git(spec, "branch", "--set-upstream-to", target, branch)
            log(f"{spec.folder}: configured upstream {branch} -> {target}")
    return get_upstream(spec), bootstrapped
def exclude_backend_self_script(spec: RepoSpec) -> None:
    if spec.folder != SELF_SYNC_REPO:return
    local_script = spec.path / SELF_SYNC_FILENAME
    tracked = run_git(spec, "ls-files", "--error-unmatch", "--", SELF_SYNC_FILENAME, check=False)
    status = run_git(spec, "status", "--porcelain=v1", "--", SELF_SYNC_FILENAME, check=False)
    if (local_script.exists() or local_script.is_symlink()) and (tracked.returncode != 0 or status.stdout.strip()):raise SyncError(f"{spec.folder}: {SELF_SYNC_FILENAME} already exists locally with untracked or modified content. Move it outside Backend before enabling the exclusion; it was not deleted.")
    run_git(spec, "sparse-checkout", "set", "--no-cone", "/*", "!/git-sync.py", )
    if local_script.exists() or local_script.is_symlink():raise SyncError(f"{spec.folder}: Git did not exclude /{SELF_SYNC_FILENAME} from the local working tree")
    log(f"{spec.folder}: excluding /{SELF_SYNC_FILENAME} locally")
def ensure_repo(spec: RepoSpec) -> None:
    path = spec.path
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or (path.is_dir() and not any(path.iterdir())):
        log(f"{spec.folder}: cloning {spec.full_name}")
        run_git_outside(spec, "clone", spec.ssh_url, str(path))
    elif not (path / ".git").exists():raise SyncError(f"{path} exists but is not a Git repository. Move it aside or clone {spec.ssh_url} into that directory. Nothing was overwritten.")
    remotes = run_git(spec, "remote", check=False)
    remote_names = set(remotes.stdout.splitlines())
    if "origin" in remote_names:run_git(spec, "remote", "set-url", "origin", spec.ssh_url)
    else:run_git(spec, "remote", "add", "origin", spec.ssh_url)
    fetched = run_git(spec, "fetch", "origin", check=False)
    if fetched.returncode:
        detail = fetched.stderr.strip() or fetched.stdout.strip()
        raise SyncError(f"{spec.folder}: fetch failed: {detail}")
    run_git(spec, "remote", "set-head", "origin", "--auto", check=False)
    upstream, _bootstrapped = ensure_tracking(spec)
    exclude_backend_self_script(spec)
    if upstream is None:log(f"{spec.folder}: no remote branch available yet; will check again after fetch")
def ensure_database(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=FULL")
    conn.execute("CREATE TABLE IF NOT EXISTS file_hashes (repo TEXT NOT NULL, path TEXT NOT NULL, sha256 TEXT NOT NULL, size INTEGER NOT NULL, PRIMARY KEY (repo, path))")
    conn.execute("CREATE TABLE IF NOT EXISTS repo_state (repo TEXT PRIMARY KEY, initialized INTEGER NOT NULL DEFAULT 0, first_change REAL, last_change REAL, pending_push INTEGER NOT NULL DEFAULT 0, last_remote_check REAL NOT NULL DEFAULT 0)")
    conn.commit()
def state_for(conn: sqlite3.Connection, repo: str) -> sqlite3.Row:
    conn.execute("INSERT OR IGNORE INTO repo_state(repo) VALUES (?)", (repo,))
    return conn.execute("SELECT * FROM repo_state WHERE repo=?", (repo,)).fetchone()
def is_backend_self_script(root: Path, rel: str) -> bool:return root.resolve() == (BASE_DIR / SELF_SYNC_REPO).resolve() and rel == SELF_SYNC_FILENAME
def scan_files(root: Path) -> tuple[dict[str, tuple[str, int]], set[str], list[str]]:
    hashes: dict[str, tuple[str, int]] = {}
    oversized: set[str] = set()
    errors: list[str] = []
    for directory, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        current = Path(directory)
        dirnames[:] = [name for name in dirnames
            if name != ".git" and not (current / name).is_symlink()]
        for filename in filenames:
            if filename == ".git":continue
            path = current / filename
            try:
                before = path.lstat()
                if not path.is_file() or path.is_symlink():continue
                rel = path.relative_to(root).as_posix()
                if is_backend_self_script(root, rel):continue
                if before.st_size > MAX_FILE_SIZE:
                    oversized.add(rel)
                    continue
                digest = hashlib.sha256()
                total = 0
                with path.open("rb") as stream:
                    while chunk := stream.read(64 * 1024):
                        total += len(chunk)
                        if total > MAX_FILE_SIZE:
                            oversized.add(rel)
                            break
                        digest.update(chunk)
                if total > MAX_FILE_SIZE:continue
                after = path.lstat()
                if (before.st_size != after.st_size or before.st_mtime_ns != after.st_mtime_ns or before.st_ino != after.st_ino):
                    errors.append(f"changed while being hashed: {rel}")
                    continue
                hashes[rel] = (digest.hexdigest(), total)
            except FileNotFoundError:errors.append(f"disappeared while scanning: {path}")
            except OSError as exc:errors.append(f"{path}: {exc}")
    return hashes, oversized, errors
def db_hashes(conn: sqlite3.Connection, folder: str) -> dict[str, tuple[str, int]]:return {path: (digest, size)
        for path, digest, size in conn.execute("SELECT path, sha256, size FROM file_hashes WHERE repo=?", (folder,))}
def mark_oversized(conn: sqlite3.Connection, folder: str, paths: Iterable[str]) -> None:
    for path in set(paths):conn.execute("INSERT INTO file_hashes(repo,path,sha256,size) VALUES(?,?,?, -1) ON CONFLICT(repo,path) DO UPDATE SET sha256='',size=-1", (folder, path, ""), )
    conn.commit()
def write_hashes(conn: sqlite3.Connection, folder: str, hashes: dict[str, tuple[str, int]], paths: Iterable[str],) -> None:
    for path in set(paths):
        item = hashes.get(path)
        if item is None:conn.execute("DELETE FROM file_hashes WHERE repo=? AND path=?", (folder, path))
        else:conn.execute("INSERT INTO file_hashes(repo,path,sha256,size) VALUES(?,?,?,?) ON CONFLICT(repo,path) DO UPDATE SET sha256=excluded.sha256,size=excluded.size", (folder, path, item[0], item[1]), )
    conn.commit()
def parse_status_paths(raw: bytes) -> set[str]:
    parts = raw.split(b"\0")
    paths: set[str] = set()
    i = 0
    while i < len(parts):
        record = parts[i]
        i += 1
        if not record or len(record) < 4:continue
        status = record[:2].decode("ascii", "replace")
        paths.add(os.fsdecode(record[3:]).replace("\\", "/"))
        if "R" in status or "C" in status:
            if i < len(parts) and parts[i]:
                paths.add(os.fsdecode(parts[i]).replace("\\", "/"))
                i += 1
    return paths
def head_file_size(spec: RepoSpec, path: str) -> int | None:
    result = run_git(spec, "cat-file", "-s", f"HEAD:{path}", check=False)
    if result.returncode:return None
    try:return int(result.stdout.strip())
    except ValueError:return None
def initial_dirty_paths(spec: RepoSpec, current_hashes: dict[str, tuple[str, int]],) -> set[str]:
    raw = run_git(spec, "status", "--porcelain=v1", "-z", "--untracked-files=all", text=False).stdout
    candidates = parse_status_paths(raw)
    selected: set[str] = set()
    for path in candidates:
        if spec.folder == SELF_SYNC_REPO and path == SELF_SYNC_FILENAME:continue
        if path in current_hashes:
            selected.add(path)
            continue
        disk_path = spec.path.joinpath(*path.split("/"))
        try:
            if disk_path.exists() and disk_path.stat().st_size > MAX_FILE_SIZE:continue
        except OSError:continue
        if not disk_path.exists():
            size = head_file_size(spec, path)
            if size is not None and size <= MAX_FILE_SIZE:selected.add(path)
    return selected
def commit_paths(conn: sqlite3.Connection, spec: RepoSpec, paths: Iterable[str], scan_hashes: dict[str, tuple[str, int]], now: float,) -> bool:
    selected: set[str] = set()
    for rel in set(paths):
        if spec.folder == SELF_SYNC_REPO and rel == SELF_SYNC_FILENAME:continue
        disk_path = spec.path.joinpath(*rel.split("/"))
        try:
            if disk_path.exists() and disk_path.stat().st_size > MAX_FILE_SIZE:continue
        except OSError:continue
        selected.add(rel)
    if not selected:return False
    if has_staged_changes(spec):raise SyncError(f"{spec.folder}: staged changes already exist. The watcher will not mix them into an automatic commit; commit or unstage them first.")
    pathspecs = sorted(selected)
    result = run_git(spec, "--literal-pathspecs", "add", "-A", "--", *pathspecs, check=False)
    if result.returncode:
        run_git(spec, "--literal-pathspecs", "reset", "--", *pathspecs, check=False)
        raise SyncError(f"{spec.folder}: git add failed: {result.stderr.strip()}")
    committed = False
    if has_staged_changes(spec):
        message = f"{spec.username}: automatic sync ({spec.folder})"
        try:run_git(spec, "-c", f"user.name={spec.username}", "-c", f"user.email={spec.username}@users.noreply.github.com", "commit", "-m", message, )
        except SyncError:
            run_git(spec, "--literal-pathspecs", "reset", "--", *pathspecs, check=False)
            raise
        row = state_for(conn, spec.folder)
        first = row["first_change"] if row["pending_push"] else now
        conn.execute("UPDATE repo_state SET first_change=?,last_change=?,pending_push=1 WHERE repo=?", (first, now, spec.folder), )
        conn.commit()
        log(f"{spec.folder}: committed {len(selected)} changed path(s): {message}")
        committed = True
    else:log(f"{spec.folder}: file hash changed, but Git had no committable diff")
    write_hashes(conn, spec.folder, scan_hashes, selected)
    return committed
def initialize_repo_db(conn: sqlite3.Connection, spec: RepoSpec) -> None:
    row = state_for(conn, spec.folder)
    if row["initialized"]:return
    hashes, _oversized, errors = scan_files(spec.path)
    if errors:raise SyncError(f"{spec.folder}: initial scan incomplete: {errors[0]}")
    for path, (digest, size) in hashes.items():conn.execute("INSERT OR REPLACE INTO file_hashes(repo,path,sha256,size) VALUES(?,?,?,?)", (spec.folder, path, digest, size), )
    conn.execute("UPDATE repo_state SET initialized=1 WHERE repo=?", (spec.folder,))
    conn.commit()
    dirty = initial_dirty_paths(spec, hashes)
    if dirty:commit_paths(conn, spec, dirty, hashes, time.time())
    log(f"{spec.folder}: initialized hash baseline ({len(hashes)} eligible file(s))")
def scan_and_commit(conn: sqlite3.Connection, spec: RepoSpec, now: float) -> None:
    hashes, oversized, errors = scan_files(spec.path)
    if errors:
        log(f"{spec.folder}: scan skipped ({errors[0]})")
        return
    old = db_hashes(conn, spec.folder)
    changed = {path for path, value in hashes.items() if old.get(path) != value}
    deleted = {path for path, (_digest, old_size) in old.items() if old_size >= 0 and path not in hashes and path not in oversized}
    paths = changed | deleted
    if paths:
        log(f"{spec.folder}: detected {len(paths)} changed/deleted file(s)")
        commit_paths(conn, spec, paths, hashes, now)
    mark_oversized(conn, spec.folder, oversized)
def merge_conflict_paths(spec: RepoSpec) -> list[str]:
    raw = run_git(spec, "diff", "--name-only", "--diff-filter=U", "-z", text=False).stdout
    return [os.fsdecode(p).replace("\\", "/") for p in raw.split(b"\0") if p]
def resolve_conflicts_remote_wins(spec: RepoSpec, paths: list[str]) -> None:
    for path in paths:
        stage_three = run_git(spec, "cat-file", "-e", f":3:{path}", check=False)
        if stage_three.returncode == 0:
            run_git(spec, "--literal-pathspecs", "checkout", "--theirs", "--", path)
            run_git(spec, "--literal-pathspecs", "add", "--", path)
        else:run_git(spec, "--literal-pathspecs", "rm", "-f", "--ignore-unmatch", "--", path)
def dirty_worktree_paths(spec: RepoSpec) -> set[str]:
    raw = run_git(spec, "status", "--porcelain=v1", "-z", "--untracked-files=all", text=False).stdout
    return parse_status_paths(raw)
def update_db_after_merge(conn: sqlite3.Connection, spec: RepoSpec, changed_paths: Iterable[str],) -> None:
    paths = set(changed_paths)
    if spec.folder == SELF_SYNC_REPO:paths.discard(SELF_SYNC_FILENAME)
    if not paths:return
    hashes, oversized, errors = scan_files(spec.path)
    if errors:
        log(f"{spec.folder}: merged, but hash table refresh deferred ({errors[0]})")
        return
    dirty = dirty_worktree_paths(spec)
    safe_paths = paths - dirty - oversized
    write_hashes(conn, spec.folder, hashes, safe_paths)
    mark_oversized(conn, spec.folder, oversized)
def refresh_db_after_bootstrap(conn: sqlite3.Connection, spec: RepoSpec) -> None:
    hashes, oversized, errors = scan_files(spec.path)
    if errors:
        log(f"{spec.folder}: remote bootstrap succeeded, but hash refresh deferred ({errors[0]})")
        return
    old = db_hashes(conn, spec.folder)
    dirty = dirty_worktree_paths(spec)
    affected = set(old) | set(hashes)
    safe_paths = affected - dirty - oversized
    write_hashes(conn, spec.folder, hashes, safe_paths)
    mark_oversized(conn, spec.folder, oversized)
    log(f"{spec.folder}: refreshed hash baseline after remote bootstrap")
def sync_remote(conn: sqlite3.Connection, spec: RepoSpec, now: float) -> None:
    conn.execute("UPDATE repo_state SET last_remote_check=? WHERE repo=?", (now, spec.folder))
    conn.commit()
    fetched = run_git(spec, "fetch", "origin", check=False)
    if fetched.returncode:
        detail = fetched.stderr.strip() or fetched.stdout.strip()
        log(f"{spec.folder}: fetch failed: {detail}")
        return
    run_git(spec, "remote", "set-head", "origin", "--auto", check=False)
    upstream, bootstrapped = ensure_tracking(spec)
    if bootstrapped:refresh_db_after_bootstrap(conn, spec)
    if upstream is None:
        head = run_git(spec, "rev-parse", "--verify", "HEAD", check=False)
        if head.returncode:log(f"{spec.folder}: remote has no commits/default branch yet; waiting")
        else:log(f"{spec.folder}: no upstream branch configured; remote pull skipped")
        return
    remote, branch = upstream
    remote_ref = f"{remote}/{branch}"
    if not remote_ref_exists(spec, remote_ref):return
    old_head = run_git(spec, "rev-parse", "HEAD").stdout.strip()
    if run_git(spec, "merge-base", "--is-ancestor", remote_ref, "HEAD", check=False).returncode == 0:return
    message = f"{spec.username}: merge remote changes ({spec.folder})"
    merged = run_git(spec, "-c", f"user.name={spec.username}", "-c", f"user.email={spec.username}@users.noreply.github.com", "merge", "--no-edit", "--allow-unrelated-histories", "-X", "theirs", "-m", message, remote_ref, check=False, )
    if merged.returncode:
        conflicts = merge_conflict_paths(spec)
        if not conflicts:
            run_git(spec, "merge", "--abort", check=False)
            detail = merged.stderr.strip() or merged.stdout.strip()
            log(f"{spec.folder}: remote merge deferred (working-tree/merge issue): {detail}")
            return
        try:
            resolve_conflicts_remote_wins(spec, conflicts)
            run_git(spec, "-c", f"user.name={spec.username}", "-c", f"user.email={spec.username}@users.noreply.github.com", "commit", "--no-edit", )
            log(f"{spec.folder}: resolved {len(conflicts)} conflict(s), choosing remote versions")
        except SyncError as exc:
            run_git(spec, "merge", "--abort", check=False)
            log(f"{spec.folder}: conflict resolution failed; merge aborted: {exc}")
            return
    new_head = run_git(spec, "rev-parse", "HEAD").stdout.strip()
    if new_head != old_head:
        raw = run_git(spec, "diff", "--name-only", "--no-renames", "-z", f"{old_head}..{new_head}", text=False, ).stdout
        changed = [os.fsdecode(p).replace("\\", "/") for p in raw.split(b"\0") if p]
        update_db_after_merge(conn, spec, changed)
        log(f"{spec.folder}: integrated remote changes ({len(changed)} affected path(s))")
    ahead = run_git(spec, "rev-list", "--count", f"{remote_ref}..HEAD", check=False)
    try:ahead_count = int(ahead.stdout.strip()) if ahead.returncode == 0 else 0
    except ValueError:ahead_count = 0
    if ahead_count:
        row = state_for(conn, spec.folder)
        if not row["pending_push"]:
            conn.execute("UPDATE repo_state SET first_change=?,last_change=?,pending_push=1 WHERE repo=?", (now, now, spec.folder), )
            conn.commit()
def push_if_due(conn: sqlite3.Connection, spec: RepoSpec, now: float) -> None:
    row = state_for(conn, spec.folder)
    if not row["pending_push"]:return
    first = row["first_change"] or now
    last = row["last_change"] or first
    if now - last < PUSH_IDLE_SECONDS and now - first < PUSH_MAX_DELAY_SECONDS:return
    upstream = get_upstream(spec)
    if upstream is None:
        log(f"{spec.folder}: push deferred; no upstream branch configured")
        return
    remote, branch = upstream
    refspec = f"HEAD:refs/heads/{branch}"
    result = run_git(spec, "push", remote, refspec, check=False)
    if result.returncode:
        detail = result.stderr.strip() or result.stdout.strip()
        log(f"{spec.folder}: push failed; fetching/merging remote before retry: {detail}")
        sync_remote(conn, spec, now)
        result = run_git(spec, "push", remote, refspec, check=False)
        if result.returncode:
            detail = result.stderr.strip() or result.stdout.strip()
            log(f"{spec.folder}: push still failing; will retry: {detail}")
            return
    conn.execute("UPDATE repo_state SET pending_push=0,first_change=NULL,last_change=NULL WHERE repo=?", (spec.folder,), )
    conn.commit()
    log(f"{spec.folder}: pushed to {remote}/{branch}")
def sync_self_to_backend(spec: RepoSpec) -> None:
    source = Path(__file__).resolve()
    backend = spec.path.resolve()
    if backend == source.parent or backend in source.parents:raise SyncError(f"Self-sync source must be outside the Backend directory: {source}")
    if not source.is_file():raise SyncError(f"Self-sync source does not exist: {source}")
    upstream = get_upstream(spec)
    if upstream is None:
        log(f"{spec.folder}: self-sync deferred; no upstream branch configured")
        return
    _upstream_remote, branch = upstream
    with tempfile.TemporaryDirectory(prefix="git-sync-publish-") as temp_dir:
        worktree = Path(temp_dir) / "repo"
        cloned = subprocess.run(["git", "clone", "--single-branch", "--branch", branch,spec.ssh_url, str(worktree)],cwd=BASE_DIR,env=ssh_environment(spec.key),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding="utf-8",errors="replace",)
        if cloned.returncode:
            detail = cloned.stderr.strip() or cloned.stdout.strip()
            raise SyncError(f"{spec.folder}: self-sync clone failed: {detail}")
        destination = worktree / SELF_SYNC_FILENAME
        destination.write_bytes(source.read_bytes())
        local_blob = _run_git(spec, worktree, "hash-object", str(destination)).stdout.strip()
        remote_blob = _run_git(spec, worktree, "rev-parse", f"HEAD:{SELF_SYNC_FILENAME}", check=False)
        if remote_blob.returncode == 0 and remote_blob.stdout.strip() == local_blob:return
        _run_git(spec, worktree, "add", "-f", "--", SELF_SYNC_FILENAME)
        staged = _run_git(spec, worktree, "diff", "--cached", "--quiet", check=False)
        if staged.returncode == 0:return
        if staged.returncode != 1:raise SyncError(f"{spec.folder}: could not inspect staged self-sync changes")
        message = f"{spec.username}: update git-sync.py"
        _run_git(spec,worktree,"-c", f"user.name={spec.username}","-c", f"user.email={spec.username}@users.noreply.github.com","commit", "-m", message,)
        pushed = _run_git(spec,worktree,"push","origin",f"HEAD:refs/heads/{branch}",check=False,)
        if pushed.returncode:
            detail = pushed.stderr.strip() or pushed.stdout.strip()
            raise SyncError(f"{spec.folder}: self-sync push failed: {detail}")
        log(f"{spec.folder}: published /{SELF_SYNC_FILENAME} to origin/{branch}")
def main() -> int:
    conn: sqlite3.Connection | None = None
    try:
        if not shutil.which("git"):raise SyncError("Git was not found on PATH. Install Git for Windows first.")
        for spec in SPECS:
            spec.key, spec.username = resolve_ssh_key(spec)
            ensure_repo(spec)
        conn = sqlite3.connect(DB_PATH, timeout=30)
        conn.row_factory = sqlite3.Row
        ensure_database(conn)
        conn.execute("DELETE FROM file_hashes WHERE repo=? AND path=?",(SELF_SYNC_REPO, SELF_SYNC_FILENAME),)
        conn.commit()
        for spec in SPECS:
            initialize_repo_db(conn, spec)
            upstream = get_upstream(spec)
            if upstream:
                remote, branch = upstream
                ref = f"refs/remotes/{remote}/{branch}"
                if run_git(spec, "show-ref", "--verify", "--quiet", ref, check=False).returncode == 0:
                    count = run_git(spec, "rev-list", "--count", f"{remote}/{branch}..HEAD", check=False)
                    if count.returncode == 0 and int(count.stdout.strip() or "0") > 0:
                        row = state_for(conn, spec.folder)
                        if not row["pending_push"]:
                            now = time.time()
                            conn.execute("UPDATE repo_state SET first_change=?,last_change=?,pending_push=1 WHERE repo=?",(now, now, spec.folder),)
                            conn.commit()
        backend_spec = next(spec for spec in SPECS if spec.folder == SELF_SYNC_REPO)
        try:sync_self_to_backend(backend_spec)
        except SyncError as exc:log(f"Backend: self-sync deferred: {exc}")
        last_self_sync = time.time()
        log(f"Watching {len(SPECS)} repositories; database: {DB_PATH}")
        next_scan = time.monotonic()
        while True:
            cycle_started = time.monotonic()
            now = time.time()
            for spec in SPECS:
                try:
                    scan_and_commit(conn, spec, now)
                    row = state_for(conn, spec.folder)
                    if now - row["last_remote_check"] >= REMOTE_INTERVAL:sync_remote(conn, spec, now)
                    push_if_due(conn, spec, now)
                except SyncError as exc:log(str(exc))
                except Exception as exc:log(f"{spec.folder}: unexpected error: {type(exc).__name__}: {exc}")
            if now - last_self_sync >= REMOTE_INTERVAL:
                try:sync_self_to_backend(backend_spec)
                except SyncError as exc:log(f"Backend: self-sync deferred: {exc}")
                last_self_sync = now
            next_scan += SCAN_INTERVAL
            delay = max(0.0, next_scan - time.monotonic())
            if delay == 0 and time.monotonic() - cycle_started > SCAN_INTERVAL:next_scan = time.monotonic()
            time.sleep(delay)
    except KeyboardInterrupt:
        log("Stopped")
        return 0
    except SyncError as exc:
        log(f"FATAL: {exc}")
        return 1
    finally:
        if conn is not None:conn.close()
if __name__ == "__main__":raise SystemExit(main())
# test
