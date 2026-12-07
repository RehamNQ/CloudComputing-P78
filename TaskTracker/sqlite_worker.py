"""Create or restore a SQLite snapshot while the application is stopped."""
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_tasks(path):
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        integrity = db.execute('PRAGMA integrity_check').fetchone()[0]
        if integrity != 'ok':
            raise RuntimeError('SQLite integrity check failed: ' + integrity)
        tasks = [dict(row) for row in db.execute('SELECT * FROM tasks ORDER BY id')]
    return tasks


def backup(source, target, metadata):
    source, target, metadata = map(Path, (source, target, metadata))
    if target.exists() or metadata.exists():
        raise RuntimeError('Backup already exists; refusing to overwrite it')
    snapshot_ns = time.time_ns()
    snapshot_monotonic_ns = time.monotonic_ns()
    snapshot_utc = datetime.fromtimestamp(snapshot_ns / 1e9, timezone.utc).isoformat(timespec='microseconds')
    with closing(sqlite3.connect(source.resolve().as_uri() + '?mode=ro', uri=True)) as src:
        with closing(sqlite3.connect(target)) as dst:
            src.backup(dst)
    tasks = read_tasks(target)
    if len(tasks) != 5 or any(row['tenant_id'] != 'B' for row in tasks):
        raise RuntimeError('Snapshot does not contain exactly five B tasks')
    result = dict(snapshot_utc=snapshot_utc, snapshot_epoch_ns=snapshot_ns,
                  snapshot_monotonic_ns=snapshot_monotonic_ns,
                  bytes=target.stat().st_size, sha256=digest(target), integrity_check='ok',
                  task_count=len(tasks), writes_paused=True)
    with target.open('rb') as file:
        os.fsync(file.fileno())
    metadata.write_text(json.dumps(result, indent=2) + '\n')
    os.chmod(target, 0o644)
    os.chmod(metadata, 0o644)
    return result


def restore(source, target, metadata, change_owner=True):
    source, target, metadata = map(Path, (source, target, metadata))
    meta = json.loads(metadata.read_text())
    if digest(source) != meta['sha256']:
        raise RuntimeError('Backup checksum mismatch')
    read_tasks(source)
    # The caller has stopped the service and verified the replacement volume is empty.
    shutil.copyfile(source, target)
    os.chmod(target, 0o600)
    if change_owner:
        os.chown(target, 10001, 10001)
    with target.open('rb') as file:
        os.fsync(file.fileno())
    if digest(target) != meta['sha256']:
        raise RuntimeError('Restored database checksum mismatch')
    read_tasks(target)
    return dict(integrity_check='ok', restored_sha256=digest(target))


if __name__ == '__main__':
    mode, source, target, metadata = sys.argv[1:]
    if mode == 'backup':
        result = backup(source, target, metadata)
    elif mode == 'restore':
        result = restore(source, target, metadata)
    else:
        raise SystemExit('Use backup or restore')
    print(json.dumps(result, indent=2))
