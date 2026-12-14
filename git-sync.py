
from __future__ import annotations
import hashlib
import json
import logging
import os
import shutil
import signal
import sqlite3
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional
BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / 'hash-table.db'
SELF_STATE_PATH = BASE_DIR / '.git-sync-state.json'
SSH_DIR = Path(os.environ.get('GIT_SYNC_SSH_DIR', str(Path.home() / '.ssh')))
MAX_FILE_SIZE = 256 * 1024
SCAN_INTERVAL = 10
REMOTE_INTERVAL = 60
PUSH_IDLE_SECONDS = 60
MAX_PUSH_DELAY = 5 * 60
GIT_TIMEOUT = 180
GITHUB_OWNER = 'Daniel523-dev'
DEFAULT_BRANCH = os.environ.get('GIT_SYNC_DEFAULT_BRANCH', 'main')
@dataclass(frozen=True)
class RepoConfig:
    name: str
    directory: str
    repository: str
    key_suffix: str
    @property
    def path(self) -> Path:return BASE_DIR / self.directory
    @property
    def remote_url(self) -> str:return f'git@github.com:{GITHUB_OWNER}/{self.repository}.git'
REPOS = (RepoConfig('UI', 'UI', 'Java-Project---UI', 'Java-Project---UI'), RepoConfig('Backend', 'Backend', 'Java-Project---Backend', 'Java-Project---Backend'), RepoConfig('PipeIPC', 'PipeIPC', 'Java-Project---PipeIPC', 'Java-Project---PipeIPC'))
logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s', datefmt='%Y-%m-%d %H:%M:%S')
log = logging.getLogger('git-sync')
def git_env_for_key(key_path: Optional[Path]=None) -> dict[str, str]:
    env = os.environ.copy()
    env['GIT_TERMINAL_PROMPT'] = '0'
    env['GCM_INTERACTIVE'] = 'Never'
    if key_path is not None:
        key = key_path.resolve().as_posix().replace('"', '\\"')
        env['GIT_SSH_COMMAND'] = f'ssh -i "{key}" -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=accept-new'
    return env
def run_git(cwd: Path, *args: str, env: Optional[dict[str, str]]=None, check: bool=True, timeout: int=GIT_TIMEOUT, input_data: Optional[bytes]=None) -> subprocess.CompletedProcess:
    cmd = ['git', *map(str, args)]
    try:result = subprocess.run(cmd, cwd=str(cwd), env=env or os.environ.copy(), input=input_data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, check=False)
    except FileNotFoundError as exc:raise RuntimeError('Git was not found. Install Git and ensure it is on PATH.') from exc
    except subprocess.TimeoutExpired as exc:raise RuntimeError(f"Git command timed out: {' '.join(cmd)}") from exc
    if check and result.returncode != 0:
        stdout = result.stdout.decode(errors='replace').strip()
        stderr = result.stderr.decode(errors='replace').strip()
        detail = stderr or stdout or f'exit code {result.returncode}'
        raise RuntimeError(f"Git command failed ({' '.join(cmd)}): {detail}")
    return result
def git_output(cwd: Path, *args: str, env=None, check=True) -> str:return run_git(cwd, *args, env=env, check=check).stdout.decode(errors='replace').strip()
def discover_remote_branch(remote_url: str, env: dict[str, str]) -> str:
    result = subprocess.run(['git', 'ls-remote', '--symref', remote_url, 'HEAD'], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=GIT_TIMEOUT, check=False)
    if result.returncode == 0:
        for line in result.stdout.decode(errors='replace').splitlines():
            if line.startswith('ref:') and line.endswith('\tHEAD'):
                ref = line.split()[1]
                if ref.startswith('refs/heads/'):return ref.removeprefix('refs/heads/')
    heads = subprocess.run(['git', 'ls-remote', '--heads', remote_url], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=GIT_TIMEOUT, check=False)
    if heads.returncode == 0:
        branches = []
        for line in heads.stdout.decode(errors='replace').splitlines():
            fields = line.split()
            if len(fields) == 2 and fields[1].startswith('refs/heads/'):branches.append(fields[1].removeprefix('refs/heads/'))
        if branches:
            if 'main' in branches:return 'main'
            if 'master' in branches:return 'master'
            return sorted(branches)[0]
    return DEFAULT_BRANCH
def has_head(repo_path: Path) -> bool:return run_git(repo_path, 'rev-parse', '--verify', 'HEAD', check=False).returncode == 0
def remote_branch_exists(repo_path: Path, branch: str, env) -> bool:
    result = run_git(repo_path, 'show-ref', '--verify', f'refs/remotes/origin/{branch}', env=env, check=False)
    return result.returncode == 0
def resolve_ssh_key(config: RepoConfig) -> tuple[Optional[Path], str]:
    override = os.environ.get(f'GIT_SYNC_KEY_{config.name.upper()}')
    if override:
        key = Path(override).expanduser().resolve()
        if not key.is_file():raise RuntimeError(f'SSH key configured for {config.name} does not exist: {key}')
        return (key, '')
    if not SSH_DIR.is_dir():raise RuntimeError(f'SSH key directory does not exist: {SSH_DIR}')
    ignored = {'known_hosts', 'config', 'authorized_keys', 'environment'}
    matches = []
    for candidate in SSH_DIR.iterdir():
        if not candidate.is_file() or candidate.name.endswith('.pub'):continue
        if candidate.name in ignored:continue
        if candidate.stem.endswith(config.key_suffix):
            matches.append(candidate.resolve())
    if not matches:raise RuntimeError(f'No private SSH key ending in {config.key_suffix!r} was found in {SSH_DIR}. You can set GIT_SYNC_KEY_{config.name.upper()} to its full path.')
    if len(matches) > 1:
        names = ', '.join((str(p) for p in matches))
        raise RuntimeError(f'Multiple SSH keys match {config.name}: {names}')
    key = matches[0]
    prefix = key.stem[:-len(config.key_suffix)].rstrip('_- .')
    return (key, prefix)
class StateDB:
    def __init__(self, path: Path):
        self.connection = sqlite3.connect(str(path), timeout=30)
        self.connection.execute('PRAGMA journal_mode=WAL')
        self.connection.execute('PRAGMA synchronous=NORMAL')
        self.connection.executescript("CREATE TABLE IF NOT EXISTS file_hashes (repo TEXT NOT NULL, path TEXT NOT NULL, sha256 TEXT NOT NULL, size INTEGER NOT NULL, mtime_ns INTEGER NOT NULL, PRIMARY KEY (repo, path)); CREATE TABLE IF NOT EXISTS repo_schedule (repo TEXT PRIMARY KEY, first_pending REAL, last_change REAL, last_remote_check REAL, last_push REAL);")
        columns = {row[1] for row in self.connection.execute("PRAGMA table_info(file_hashes)")}
        if "mtime_ns" not in columns:self.connection.execute("ALTER TABLE file_hashes ADD COLUMN mtime_ns INTEGER NOT NULL DEFAULT 0")
        self.connection.commit()
    def hashes(self, repo: str) -> dict[str, tuple[str, int, int]]:
        rows = self.connection.execute('SELECT path, sha256, size, mtime_ns FROM file_hashes WHERE repo=?', (repo,))
        return {path: (sha, size, mtime) for path, sha, size, mtime in rows}
    def replace_hashes(self, repo: str, values: dict[str, tuple[str, int, int]]) -> None:
        with self.connection:
            self.connection.execute('DELETE FROM file_hashes WHERE repo=?', (repo,))
            self.connection.executemany('INSERT INTO file_hashes(repo,path,sha256,size,mtime_ns) VALUES(?,?,?,?,?)', [(repo, path, sha, size, mtime) for path, (sha, size, mtime) in values.items()])
    def schedule(self, repo: str) -> dict[str, Optional[float]]:
        row = self.connection.execute('SELECT first_pending,last_change,last_remote_check,last_push FROM repo_schedule WHERE repo=?', (repo,)).fetchone()
        if row is None:return {'first_pending': None, 'last_change': None, 'last_remote_check': None, 'last_push': None}
        return dict(zip(('first_pending', 'last_change', 'last_remote_check', 'last_push'), row))
    def update_schedule(self, repo: str, **values: Optional[float]) -> None:
        current = self.schedule(repo)
        current.update(values)
        with self.connection:self.connection.execute('INSERT INTO repo_schedule\n                   (repo,first_pending,last_change,last_remote_check,last_push)\n                   VALUES(?,?,?,?,?)\n                   ON CONFLICT(repo) DO UPDATE SET\n                     first_pending=excluded.first_pending,\n                     last_change=excluded.last_change,\n                     last_remote_check=excluded.last_remote_check,\n                     last_push=excluded.last_push', (repo, current['first_pending'], current['last_change'], current['last_remote_check'], current['last_push']))
    def mark_pending(self, repo: str, now: float) -> None:
        current = self.schedule(repo)
        first = current['first_pending']
        self.update_schedule(repo, first_pending=now if first is None else first, last_change=now)
    def clear_pending(self, repo: str, now: float) -> None:self.update_schedule(repo, first_pending=None, last_change=None, last_push=now)
    def close(self) -> None:self.connection.close()
def ensure_repo(config: RepoConfig, env: dict[str, str]) -> str:
    path = config.path
    branch = discover_remote_branch(config.remote_url, env)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.mkdir()
    if not (path / '.git').exists():
        existing = list(path.iterdir())
        if existing:raise RuntimeError(f'{path} exists and is not a Git repository, move it or initialize it first.')
        remote_heads = subprocess.run(['git', 'ls-remote', '--heads', config.remote_url], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=GIT_TIMEOUT, check=False)
        if remote_heads.returncode != 0:raise RuntimeError(f"Cannot access {config.remote_url}: {remote_heads.stderr.decode(errors='replace').strip()}")
        if remote_heads.stdout.strip():
            path.rmdir()
            run = subprocess.run(['git', 'clone', '--branch', branch, config.remote_url, str(path)], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=GIT_TIMEOUT, check=False)
            if run.returncode != 0:raise RuntimeError(run.stderr.decode(errors='replace').strip())
        else:
            run_git(path, 'init', env=env)
            run_git(path, 'remote', 'add', 'origin', config.remote_url, env=env)
            run_git(path, 'checkout', '-b', branch, env=env)
    remotes = git_output(path, 'remote', env=env, check=False).splitlines()
    if 'origin' not in remotes:run_git(path, 'remote', 'add', 'origin', config.remote_url, env=env)
    else:
        current_url = git_output(path, 'remote', 'get-url', 'origin', env=env)
        if current_url != config.remote_url:run_git(path, 'remote', 'set-url', 'origin', config.remote_url, env=env)
    run_git(path, 'fetch', 'origin', f'+refs/heads/{branch}:refs/remotes/origin/{branch}', env=env, check=False)
    if not has_head(path):
        if remote_branch_exists(path, branch, env):
            run_git(path, 'checkout', '-B', branch, f'origin/{branch}', env=env)
            run_git(path, 'branch', '--set-upstream-to', f'origin/{branch}', branch, env=env)
        else:
            current = git_output(path, 'symbolic-ref', '--short', 'HEAD', env=env, check=False)
            if not current:run_git(path, 'checkout', '-b', branch, env=env)
    else:
        current = git_output(path, 'branch', '--show-current', env=env)
        if current != branch:
            dirty = git_output(path, 'status', '--porcelain', env=env)
            if dirty:raise RuntimeError(f'{path} is on branch {current!r} with local changes, expected {branch!r}. Resolve this before continuing.')
            if remote_branch_exists(path, branch, env):run_git(path, 'checkout', '-B', branch, f'origin/{branch}', env=env)
            else:run_git(path, 'checkout', '-B', branch, env=env)
        if remote_branch_exists(path, branch, env):run_git(path, 'branch', '--set-upstream-to', f'origin/{branch}', branch, env=env, check=False)
    run_git(path, 'config', 'user.name', 'Git Sync', env=env)
    run_git(path, 'config', 'user.email', 'git-sync@localhost', env=env)
    if config.name == 'Backend':exclude_backend_self_script(path, env)
    return branch
def exclude_backend_self_script(repo_path: Path, env: dict[str, str]) -> None:
    run_git(repo_path, 'sparse-checkout', 'init', '--no-cone', env=env)
    run_git(repo_path, 'sparse-checkout', 'set', '--no-cone', '/*', '!/git-sync.py', env=env)
    exclude_file = repo_path / '.git' / 'info' / 'exclude'
    exclude_file.parent.mkdir(parents=True, exist_ok=True)
    current = exclude_file.read_text(encoding='utf-8', errors='replace') if exclude_file.exists() else ''
    if '/git-sync.py' not in current.splitlines():
        with exclude_file.open('a', encoding='utf-8') as stream:
            if current and (not current.endswith('\n')):stream.write('\n')
            stream.write('/git-sync.py\n')
    local_copy = repo_path / 'git-sync.py'
    if local_copy.exists():
        backup = BASE_DIR / f'Backend-git-sync.py-local-copy-{int(time.time())}.bak'
        shutil.move(str(local_copy), str(backup))
        log.warning('Moved unexpected Backend/git-sync.py outside the checkout to %s', backup)
def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):digest.update(block)
    return digest.hexdigest()
def nul_paths(data: bytes) -> list[str]:return [part.decode(errors='surrogateescape') for part in data.split(b'\x00') if part]
def is_generated_path(relative: str) -> bool:
    parts = relative.replace('\\', '/').split('/')
    if any(part in {'__pycache__', '.pytest_cache', '.mypy_cache', '.ruff_cache'} for part in parts):return True
    return relative.lower().endswith(('.pyc', '.pyo', '.pyd'))
def merge_in_progress(repo_path: Path, env: dict[str, str]) -> bool:
    merge_head = run_git(repo_path, 'rev-parse', '--quiet', '--verify', 'MERGE_HEAD', env=env, check=False)
    unmerged = run_git(repo_path, 'ls-files', '-u', '-z', env=env, check=False)
    return merge_head.returncode == 0 or bool(unmerged.stdout)
def remove_tracked_generated_files(config: RepoConfig, env: dict[str, str]) -> int:
    root = config.path
    listing = run_git(root, 'ls-files', '-z', env=env)
    generated = [path for path in nul_paths(listing.stdout) if is_generated_path(path)]
    for start in range(0, len(generated), 80):
        batch = generated[start:start + 80]
        run_git(root, 'rm', '-f', '--', *batch, env=env)
    if generated:log.info('Removed %d tracked generated file(s) from %s', len(generated), config.name)
    return len(generated)
def stash_selector_for_oid(repo_path: Path, wanted_oid: str, env: dict[str, str]) -> Optional[str]:
    listing = git_output(repo_path, 'stash', 'list', '--format=%H%x09%gd', env=env)
    for line in listing.splitlines():
        fields = line.split('\t', 1)
        if len(fields) == 2 and fields[0] == wanted_oid:return fields[1]
    return None
def eligible_stage_paths(config: RepoConfig, env: dict[str, str], old_hashes) -> list[str]:
    root = config.path
    candidates: set[str] = set()
    diff = run_git(root, 'diff', '--name-only', '-z', 'HEAD', env=env, check=False)
    if diff.returncode == 0:candidates.update(nul_paths(diff.stdout))
    staged = run_git(root, 'diff', '--cached', '--name-only', '-z', env=env, check=False)
    if staged.returncode == 0:candidates.update(nul_paths(staged.stdout))
    untracked = run_git(root, 'ls-files', '--others', '--exclude-standard', '-z', env=env, check=False)
    if untracked.returncode == 0:candidates.update(nul_paths(untracked.stdout))
    eligible = []
    for relative in sorted(candidates):
        rel = relative.replace('\\', '/')
        if is_generated_path(rel):continue
        if config.name == 'Backend' and rel == 'git-sync.py':continue
        full = root / Path(relative)
        if full.is_file():
            try:
                if full.stat().st_size <= MAX_FILE_SIZE:
                    eligible.append(relative)
            except OSError:continue
        else:
            old = old_hashes.get(rel)
            tracked = run_git(root, 'ls-files', '--error-unmatch', '--', relative, env=env, check=False).returncode == 0
            if tracked and (old is None or old[1] <= MAX_FILE_SIZE):eligible.append(relative)
    return eligible
def refresh_hash_table(config: RepoConfig, db: StateDB) -> None:
    root = config.path
    values: dict[str, tuple[str, int, int]] = {}
    listing = run_git(root, 'ls-files', '--cached', '--others', '--exclude-standard', '-z', check=False)
    if listing.returncode != 0:return
    for relative in nul_paths(listing.stdout):
        rel = relative.replace('\\', '/')
        if is_generated_path(rel):continue
        if config.name == 'Backend' and rel == 'git-sync.py':continue
        full = root / Path(relative)
        try:
            stat = full.stat()
            if not full.is_file() or stat.st_size > MAX_FILE_SIZE:continue
            values[rel] = (sha256_file(full), stat.st_size, stat.st_mtime_ns)
        except (FileNotFoundError, PermissionError, OSError):continue
    db.replace_hashes(config.name, values)
def scan_and_commit(config: RepoConfig, branch: str, env: dict[str, str], db: StateDB) -> bool:
    root = config.path
    if merge_in_progress(root, env):raise RuntimeError(f'{config.name} has an unfinished merge or unresolved index entries; resolve or abort it before syncing.')
    remove_tracked_generated_files(config, env)
    old_hashes = db.hashes(config.name)
    paths = eligible_stage_paths(config, env, old_hashes)
    for start in range(0, len(paths), 80):
        batch = paths[start:start + 80]
        run_git(root, 'add', '-A', '-f', '--', *batch, env=env)
    staged = run_git(root, 'diff', '--cached', '--quiet', env=env, check=False)
    committed = False
    if staged.returncode == 1:
        stamp = datetime.now().astimezone().strftime('%Y-%m-%d %H:%M:%S %z')
        run_git(root, 'commit', '-m', f'Auto-sync {config.name}: {stamp}', env=env)
        committed = True
        log.info('Committed local changes in %s', config.name)
    elif staged.returncode not in (0, 1):raise RuntimeError(f'Could not inspect staged changes in {config.name}')
    refresh_hash_table(config, db)
    if committed:db.mark_pending(config.name, time.time())
    return committed
def fetch_and_merge(config: RepoConfig, branch: str, env: dict[str, str]) -> bool:
    root = config.path
    if merge_in_progress(root, env):raise RuntimeError(f'{config.name} has an unfinished merge or unresolved index entries; resolve or abort it before syncing.')
    fetch = run_git(root,'fetch', 'origin',f'+refs/heads/{branch}:refs/remotes/origin/{branch}',env=env,check=False)
    if fetch.returncode != 0:
        message = fetch.stderr.decode(errors='replace').strip()
        if "couldn't find remote ref" in message.lower() or 'could not find remote ref' in message.lower():return False
        raise RuntimeError(f'Fetch failed for {config.name}: {message}')
    if not remote_branch_exists(root, branch, env):return False
    if not has_head(root):
        run_git(root, 'checkout', '-B', branch, f'origin/{branch}', env=env)
        return True
    counts = git_output(root, 'rev-list', '--left-right', '--count',f'HEAD...origin/{branch}', env=env).split()
    ahead, behind = int(counts[0]), int(counts[1])
    if behind == 0:return False
    status = run_git(root, 'status', '--porcelain', env=env)
    stash_created = False
    stash_oid = None
    if status.stdout.strip():
        before_stashes = set(git_output(root, 'stash', 'list', '--format=%H', env=env).splitlines())
        stash = run_git(root, 'stash', 'push', '--all', '-m', f'git-sync-{config.name}-{int(time.time())}', env=env, check=False)
        if stash.returncode != 0:raise RuntimeError(f'Could not protect local changes in {config.name}: {stash.stderr.decode(errors="replace").strip()}')
        after_stashes = git_output(root, 'stash', 'list', '--format=%H', env=env).splitlines()
        new_stashes = [oid for oid in after_stashes if oid not in before_stashes]
        if new_stashes:
            stash_oid = new_stashes[0]
            stash_created = True
        else:
            remaining = git_output(root, 'status', '--porcelain', env=env)
            if remaining:raise RuntimeError(f'Local changes remain after attempting to stash {config.name}; refusing to merge.')
    merge_succeeded = False
    try:
        merge = run_git(root,'merge', '--no-edit',f'origin/{branch}',env=env,check=False)
        if merge.returncode != 0:
            detail = merge.stderr.decode(errors='replace').strip()
            if 'unrelated histories' in detail.lower():merge = run_git(root,'merge','--allow-unrelated-histories','--no-edit',f'origin/{branch}',env=env,check=False)
            if merge.returncode != 0:
                detail = merge.stderr.decode(errors='replace').strip() or merge.stdout.decode(errors='replace').strip()
                run_git(root, 'merge', '--abort', env=env, check=False)
                raise RuntimeError(f'Merge failed for {config.name}: {detail}')
        merge_succeeded = True
    finally:
        if stash_created and stash_oid:
            restore = run_git(root, 'stash', 'apply', '--index', stash_oid, env=env, check=False)
            if restore.returncode != 0:
                detail = restore.stderr.decode(errors='replace').strip() or restore.stdout.decode(errors='replace').strip()
                raise RuntimeError(f'Local changes could not be fully restored in {config.name}. Your original changes remain protected in stash {stash_oid}. Resolve the conflicts manually before continuing. Details: {detail}')
            selector = stash_selector_for_oid(root, stash_oid, env)
            if selector is not None:run_git(root, 'stash', 'drop', selector, env=env)
    if merge_succeeded:log.info('Merged remote changes into %s while preserving local changes.', config.name)
    return merge_succeeded
def commits_ahead(config: RepoConfig, branch: str, env: dict[str, str]) -> int:
    root = config.path
    if not has_head(root):return 0
    if not remote_branch_exists(root, branch, env):return int(git_output(root, 'rev-list', '--count', 'HEAD', env=env) or '0')
    result = run_git(root, 'rev-list', '--count', f'origin/{branch}..HEAD', env=env, check=False)
    if result.returncode != 0:return 0
    return int(result.stdout.decode().strip() or '0')
def maybe_push(config: RepoConfig, branch: str, env: dict[str, str], db: StateDB) -> None:
    now = time.time()
    ahead = commits_ahead(config, branch, env)
    if ahead <= 0:
        db.clear_pending(config.name, now)
        return
    schedule = db.schedule(config.name)
    if schedule['first_pending'] is None:
        db.mark_pending(config.name, now)
        schedule = db.schedule(config.name)
    first = schedule['first_pending'] or now
    last_change = schedule['last_change'] or first
    idle = now - last_change
    age = now - first
    if idle < PUSH_IDLE_SECONDS and age < MAX_PUSH_DELAY:return
    run_git(config.path, 'push', '-u', 'origin', f'HEAD:refs/heads/{branch}', env=env)
    db.clear_pending(config.name, now)
    log.info('Pushed %d commit(s) from %s', ahead, config.name)
def process_repo(config: RepoConfig, branch: str, env: dict[str, str], db: StateDB, force_remote: bool=False) -> None:
    now = time.time()
    if merge_in_progress(config.path, env):raise RuntimeError(f'{config.name} has an unfinished merge or unresolved index entries; resolve or abort it before syncing.')
    scan_and_commit(config, branch, env, db)
    schedule = db.schedule(config.name)
    due = force_remote or schedule['last_remote_check'] is None or now - schedule['last_remote_check'] >= REMOTE_INTERVAL
    if due:
        merged = fetch_and_merge(config, branch, env)
        db.update_schedule(config.name, last_remote_check=now)
        if merged:refresh_hash_table(config, db)
    if config.name == 'Backend':exclude_backend_self_script(config.path, env)
    if commits_ahead(config, branch, env) > 0:
        schedule = db.schedule(config.name)
        if schedule['first_pending'] is None:db.mark_pending(config.name, now)
    maybe_push(config, branch, env, db)
def file_hash(data: bytes) -> str:return hashlib.sha256(data).hexdigest()
def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(mode='wb', dir=str(path.parent), prefix=path.name + '.', suffix='.tmp', delete=False) as stream:
            temp_path = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_path, path)
    finally:
        if temp_path is not None and temp_path.exists():temp_path.unlink()
def save_self_state(base_hash: Optional[str]) -> None:
    data = json.dumps({'base_hash': base_hash}, indent=2).encode('utf-8') + b'\n'
    atomic_write(SELF_STATE_PATH, data)
def load_self_state() -> Optional[str]:
    try:
        state = json.loads(SELF_STATE_PATH.read_text(encoding='utf-8'))
        return state.get('base_hash')
    except FileNotFoundError:return None
    except (OSError, json.JSONDecodeError) as exc:raise RuntimeError(f'Cannot read self-sync state file {SELF_STATE_PATH}: {exc}') from exc
def save_backup(script_path: Path, data: bytes, label: str) -> Path:
    suffix = file_hash(data)[:12]
    backup = script_path.with_name(f'{script_path.name}.{label}-{suffix}.bak')
    if not backup.exists():atomic_write(backup, data)
    return backup
def remote_script_history_contains(repo: Path, env: dict[str, str], branch: str, wanted_hash: str) -> bool:
    commits = run_git(repo, 'log', '--format=%H', f'refs/remotes/origin/{branch}', '--', 'git-sync.py', env=env, check=False)
    if commits.returncode != 0:return False
    for commit in commits.stdout.decode(errors='replace').splitlines():
        blob = run_git(repo, 'show', f'{commit}:git-sync.py', env=env, check=False)
        if blob.returncode == 0 and file_hash(blob.stdout) == wanted_hash:return True
    return False
def sync_self_script(remote_url: str, branch: str, script_path: Path=Path(__file__), env: Optional[dict[str, str]]=None) -> str:
    script_path = script_path.resolve()
    current_env = (env or os.environ.copy()).copy()
    current_env['GIT_TERMINAL_PROMPT'] = '0'
    if not script_path.is_file():raise RuntimeError(f'Cannot self-sync, script file is missing: {script_path}')
    local_data = script_path.read_bytes()
    local_hash = file_hash(local_data)
    base_hash = load_self_state()
    branch = branch.removeprefix('refs/heads/')
    with tempfile.TemporaryDirectory(prefix='git-sync-self-') as temp_name:
        repo = Path(temp_name)
        run_git(repo, 'init', env=current_env)
        run_git(repo, 'remote', 'add', 'origin', remote_url, env=current_env)
        listing = run_git(repo, 'ls-remote', '--heads', 'origin', f'refs/heads/{branch}', env=current_env, check=False)
        if listing.returncode != 0:raise RuntimeError(listing.stderr.decode(errors='replace').strip())
        remote_commit = None
        remote_data = None
        if listing.stdout.strip():
            run_git(repo, 'fetch', '--no-tags', 'origin', f'+refs/heads/{branch}:refs/remotes/origin/{branch}', env=current_env)
            remote_commit = git_output(repo, 'rev-parse', f'refs/remotes/origin/{branch}', env=current_env)
            blob = run_git(repo, 'show', f'{remote_commit}:git-sync.py', env=current_env, check=False)
            if blob.returncode == 0:remote_data = blob.stdout
        remote_hash = file_hash(remote_data) if remote_data is not None else None
        def push_local() -> str:
            if remote_commit:run_git(repo, 'checkout', '-B', branch, remote_commit, env=current_env)
            else:run_git(repo, 'checkout', '--orphan', branch, env=current_env)
            (repo / 'git-sync.py').write_bytes(local_data)
            run_git(repo, 'config', 'user.name', 'Git Sync', env=current_env)
            run_git(repo, 'config', 'user.email', 'git-sync@localhost', env=current_env)
            run_git(repo, 'add', '--', 'git-sync.py', env=current_env)
            run_git(repo, 'commit', '-m', 'Update git-sync.py', env=current_env)
            run_git(repo, 'push', 'origin', f'HEAD:refs/heads/{branch}', env=current_env)
            save_self_state(local_hash)
            return 'pushed'
        if base_hash is None:
            if remote_data is None:return push_local()
            if local_hash == remote_hash:
                save_self_state(local_hash)
                return 'unchanged'
            if remote_script_history_contains(repo, current_env, branch, local_hash):base_hash = local_hash
            else:
                local_backup = save_backup(script_path, local_data, 'local-conflict')
                remote_backup = save_backup(script_path, remote_data, 'remote-conflict')
                log.error('Initial self-sync conflict: local and remote script differ and no common baseline can be identified. Local backup: %s, remote backup: %s', local_backup, remote_backup)
                return 'conflict'
        local_changed = local_hash != base_hash
        remote_changed = remote_hash != base_hash
        if not local_changed and (not remote_changed):return 'unchanged'
        if local_hash == remote_hash:
            save_self_state(local_hash)
            return 'unchanged'
        if local_changed and (not remote_changed):return push_local()
        if remote_changed and (not local_changed):
            if remote_data is None:
                log.error('Remote git-sync.py was deleted, leaving the local copy untouched.')
                return 'remote-deletion'
            try:compile(remote_data, str(script_path), 'exec')
            except (SyntaxError, ValueError, TypeError) as exc:raise RuntimeError(f'Remote git-sync.py has invalid Python syntax, not pulling: {exc}')
            if file_hash(script_path.read_bytes()) != local_hash:
                log.error('Local script changed during self-sync, refusing to overwrite it.')
                return 'local-race'
            backup = save_backup(script_path, local_data, 'local-backup')
            atomic_write(script_path, remote_data)
            save_self_state(remote_hash)
            log.info('Pulled remote git-sync.py, previous local version backed up to %s', backup)
            return 'pulled'
        local_backup = save_backup(script_path, local_data, 'local-conflict')
        remote_backup = save_backup(script_path, remote_data or b'', 'remote-conflict')
        log.error('SELF-SYNC CONFLICT: both copies changed. Local: %s, remote backup: %s. Neither copy was overwritten.', local_backup, remote_backup)
        return 'conflict'
def main() -> int:
    stop_event = threading.Event()
    def request_stop(signum, frame):
        log.info('Shutdown requested.')
        stop_event.set()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:signal.signal(sig, request_stop)
        except (ValueError, OSError):pass
    try:subprocess.run(['git', '--version'], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except (FileNotFoundError, subprocess.CalledProcessError):
        log.error('Git is not installed or is not available on PATH.')
        return 1
    configs: dict[str, tuple[RepoConfig, dict[str, str], str]] = {}
    for config in REPOS:
        try:
            key, key_user = resolve_ssh_key(config)
            env = git_env_for_key(key)
            branch = ensure_repo(config, env)
            configs[config.name] = (config, env, branch)
            if key_user:log.info('Initialized %s (SSH key prefix: %s, branch: %s)', config.name, key_user, branch)
            else:log.info('Initialized %s (branch: %s)', config.name, branch)
        except Exception as exc:log.exception('Could not initialize %s: %s', config.name, exc)
    if not configs:
        log.error('No repositories could be initialized.')
        return 1
    db = StateDB(DB_PATH)
    try:
        backend = configs.get('Backend')
        if backend:
            config, backend_env, backend_branch = backend
            try:
                outcome = sync_self_script(config.remote_url, backend_branch, script_path=Path(__file__), env=backend_env)
                log.info('Initial self-sync result: %s', outcome)
            except Exception as exc:log.exception('Initial self-sync failed: %s', exc)
        last_self_sync = time.time()
        first_cycle = True
        while not stop_event.is_set():
            cycle_start = time.time()
            for config, env, branch in configs.values():
                if stop_event.is_set():break
                try:process_repo(config, branch, env, db, force_remote=first_cycle)
                except Exception as exc:log.exception('Sync cycle failed for %s: %s', config.name, exc)
            now = time.time()
            if now - last_self_sync >= REMOTE_INTERVAL:
                backend = configs.get('Backend')
                if backend:
                    config, backend_env, backend_branch = backend
                    try:
                        outcome = sync_self_script(config.remote_url, backend_branch, script_path=Path(__file__), env=backend_env)
                        log.info('Self-sync result: %s', outcome)
                    except Exception as exc:log.exception('Self-sync failed: %s', exc)
                last_self_sync = now
            first_cycle = False
            elapsed = time.time() - cycle_start
            stop_event.wait(max(0.1, SCAN_INTERVAL - elapsed))
    finally:db.close()
    log.info('Stopped.')
    return 0
if __name__ == '__main__':raise SystemExit(main())