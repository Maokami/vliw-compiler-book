"""Import new native Artifact HTML exports, validate, commit and push.

Run by the user's LaunchAgent. No browser credentials or Sites tokens are stored.
"""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
import artifact_sync

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / 'build/artifact-watch-state.json'


def run(args, **kw):
    env = dict(os.environ)
    env['GIT_TERMINAL_PROMPT'] = '0'
    env['GIT_SSH_COMMAND'] = 'ssh -o BatchMode=yes'
    if not env.get('SSH_AUTH_SOCK'):
        result = subprocess.run(['launchctl', 'getenv', 'SSH_AUTH_SOCK'], capture_output=True, text=True)
        if result.stdout.strip():
            env['SSH_AUTH_SOCK'] = result.stdout.strip()
    return subprocess.run(args, cwd=ROOT, env=env, text=True, capture_output=True, timeout=300, **kw)


def git(*args):
    result = run(['git', *args])
    if result.returncode:
        raise RuntimeError(result.stderr[-1000:])
    return result.stdout.strip()


def import_export(path, root=ROOT):
    """Apply only a clean three-way merge; return originals for a bounded rollback."""
    state_path = root / '.sync/artifact-base.json'
    base = json.loads(state_path.read_text())
    incoming = artifact_sync.extract(path)
    changes, conflicts = artifact_sync.prepare(root, base, incoming)
    if conflicts:
        raise ValueError('Merge conflict: ' + ', '.join(conflicts))
    if not changes:
        return {}, incoming['sha256']
    originals = {root / 'course' / name: old.encode() for name, (old, _) in changes.items()}
    originals[state_path] = state_path.read_bytes()
    for name, (_, text) in changes.items():
        (root / 'course' / name).write_text(text)
    state_path.write_text(json.dumps(incoming, ensure_ascii=False, indent=2) + '\n')
    return originals, incoming['sha256']


def save(state):
    STATE.parent.mkdir(exist_ok=True)
    temporary = STATE.with_suffix('.tmp')
    temporary.write_text(json.dumps(state, ensure_ascii=False, indent=2) + '\n')
    temporary.replace(STATE)


def once(downloads):
    if not STATE.exists():
        raise RuntimeError('Install the watcher before running it')
    state = json.loads(STATE.read_text())
    try:
        entries = list(downloads.iterdir())
        state['directory_checked_at'] = time.time()
        state['directory_readable'] = True
    except PermissionError:
        state.update(status='permission required for Downloads', directory_readable=False, checked_at=time.time())
        save(state)
        return
    if git('branch', '--show-current') != 'main' or git('status', '--porcelain'):
        state['status'] = 'waiting for a clean main branch'; save(state); return
    if not state.get('git_remote_checked_at'):
        remote = git('ls-remote', 'origin', 'HEAD')
        state['git_remote_checked_at'] = time.time()
        state['remote_head_at_probe'] = remote.split()[0]
        save(state)
    if state.get('pending_push'):
        if git('rev-parse', 'HEAD') != state['pending_push']:
            state['status'] = 'manual review needed: HEAD moved before retrying push'; save(state); return
        git('push', 'origin', 'main'); state.pop('pending_push'); state['status'] = 'pushed'; save(state); return
    candidates = sorted((p for p in entries if p.is_file() and p.suffix.lower() == '.html' and 'vliw' in p.name.lower() and p.stat().st_mtime > state['installed_at'] and time.time() - p.stat().st_mtime > 2), key=lambda p: p.stat().st_mtime, reverse=True)
    if not candidates:
        return
    path = candidates[0]
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest == state.get('processed_sha256'):
        return
    if digest == state.get('blocked_sha256') and git('rev-parse', 'HEAD') == state.get('blocked_head'):
        return
    originals = {}; applied = {}
    try:
        originals, digest = import_export(path)
        if not originals:
            state.update(status='unchanged', processed_sha256=digest, file=str(path), checked_at=time.time()); save(state); return
        applied = {p: p.read_bytes() for p in originals}
        checks = [['npm', 'run', 'build'], ['npm', 'test'], ['python3', 'course/tests/check_pages.py'], ['node', 'course/tests/test_core.js'], ['node', 'course/tests/test_accel.js']]
        for command in checks:
            result = run(command)
            if result.returncode:
                raise RuntimeError(' '.join(command) + ': ' + (result.stdout + result.stderr)[-1800:])
        # Abort rather than include an edit made by another process during checks.
        if any(p.read_bytes() != content for p, content in applied.items()):
            raise RuntimeError('Source changed during validation; manual review required')
        paths = [str(p.relative_to(ROOT)) for p in originals]
        git('add', '--', *paths)
        staged = git('diff', '--cached', '--name-only').splitlines()
        if set(staged) - set(paths):
            git('restore', '--staged', '--', *paths)
            raise RuntimeError('Unrelated staged files found; stopped')
        git('commit', '-m', 'Sync reviewed Artifact export ' + digest[:12])
        state.update(status='validated; pushing', pending_push=git('rev-parse', 'HEAD'), processed_sha256=digest, file=str(path), checked_at=time.time())
        save(state)
        originals = {}  # A committed revision is never rolled back implicitly.
        git('push', 'origin', 'main'); state.pop('pending_push'); state['status'] = 'pushed; GitHub checks and publication queued'; save(state)
    except Exception as error:
        for p, content in originals.items():
            if p.read_bytes() == applied.get(p):
                p.write_bytes(content)
        state.update(status='blocked', error=str(error), blocked_sha256=digest, blocked_head=git('rev-parse', 'HEAD'), checked_at=time.time()); save(state)
        print(str(error), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inbox', '--downloads', dest='downloads', type=Path, default=Path.home() / 'VLIW-교재-동기화')
    parser.add_argument('--once', action='store_true')
    parser.add_argument('--status', action='store_true')
    args = parser.parse_args()
    if args.status:
        print(STATE.read_text() if STATE.exists() else 'not installed'); return
    (ROOT / 'build').mkdir(exist_ok=True)
    with (ROOT / 'build/artifact-watch.lock').open('w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        once(args.downloads)


if __name__ == '__main__':
    main()
