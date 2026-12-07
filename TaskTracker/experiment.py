"""Practical 7-8: back up five tasks, lose storage and verify recovery."""
import hashlib
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
NAME = 'p78-tasktracker'
VOLUME = 'p78-tasktracker-data'
BASE = 'http://127.0.0.1:8083'
HEADERS = {'Authorization': 'Bearer demo-b-token', 'Content-Type': 'application/json'}
EXTRA_TITLES = ['Confirm customer delivery', 'Send final invoice']
NEW_TITLE = 'Confirm service after recovery'


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def save(name, value):
    path = ROOT / 'evidence' / name
    path.write_text(json.dumps(value, indent=2) + '\n')


def stamp():
    return dict(utc=datetime.now(timezone.utc).isoformat(timespec='microseconds'),
                monotonic_ns=time.monotonic_ns())


def docker(*args, check=True):
    result = subprocess.run(['docker', *args], text=True, capture_output=True)
    with (ROOT / 'evidence/docker-commands.jsonl').open('a') as file:
        file.write(json.dumps(dict(time_utc=stamp()['utc'], command=['docker', *args],
                                   returncode=result.returncode, stdout=result.stdout,
                                   stderr=result.stderr)) + '\n')
    if check and result.returncode:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip())
    return result.returncode, result.stdout


def api(method, path, body=None, expected=200, tenant='B'):
    headers = dict(HEADERS)
    if tenant == 'A':
        headers['Authorization'] = 'Bearer demo-a-token'
    request = Request(BASE + path, headers=headers,
                      data=None if body is None else json.dumps(body).encode(), method=method)
    try:
        response = urlopen(request, timeout=10)
    except HTTPError as exc:
        response = exc
    with response:
        status, value = response.status, json.load(response)
    with (ROOT / 'evidence/experiment-requests.jsonl').open('a') as file:
        file.write(json.dumps(dict(time_utc=stamp()['utc'], tenant=tenant,
                                   method=method, url=BASE + path, request_headers=headers,
                                   request_body=body, status=status, response=value,
                                   expected_status=expected)) + '\n')
    require(status == expected, f'{method} {path}: expected {expected}, got {status}: {value}')
    return value


def ready():
    for _ in range(80):
        try:
            with urlopen(BASE + '/health', timeout=1) as response:
                if response.status == 200 and json.load(response) == {'status': 'ok'}:
                    return
        except (OSError, URLError):
            pass
        time.sleep(0.25)
    raise RuntimeError('API did not become ready; inspect docker logs ' + NAME)


def table(label, records):
    print('\n' + label, flush=True)
    print('Tenant B | Plus plan | GET /tasks: HTTP 200')
    print(f'{"ID":<5} {"STATUS":<12} TITLE')
    for record in records:
        print(f'{record["id"]:<5} {record["status"]:<12} {record["title"]}')
    print(f'Count: {len(records)}', flush=True)


def pause(filename, following):
    print('\nSAVE SCREENSHOT: ' + filename, flush=True)
    input(f'Then press Enter to {following}: ')


def worker(mode, image):
    writable = mode == 'restore'
    _, output = docker('run', '--rm', '--user', '0:0',
        '-v', f'{VOLUME}:/data' + ('' if writable else ':ro'),
        '-v', str(ROOT / 'backups') + ':/backup' + (':ro' if writable else ''),
        '-v', str(ROOT / 'sqlite_worker.py') + ':/worker.py:ro',
        '--entrypoint', 'python', image, '/worker.py', mode,
        '/backup/tasktracker.sqlite' if writable else '/data/tasks.sqlite',
        '/data/tasks.sqlite' if writable else '/backup/tasktracker.sqlite',
        '/backup/snapshot.json')
    return json.loads(output)


def start_clean(image):
    docker('volume', 'create', VOLUME)
    docker('run', '-d', '--name', NAME, '-p', '127.0.0.1:8083:8080',
           '-v', f'{VOLUME}:/data', image)
    ready()


def snapshot_ok(meta):
    backup = ROOT / 'backups/tasktracker.sqlite'
    require(backup.is_file(), 'Backup file is missing')
    require(hashlib.sha256(backup.read_bytes()).hexdigest() == meta['sha256'],
            'Backup checksum mismatch')


def run():
    (ROOT / 'evidence').mkdir(exist_ok=True)
    (ROOT / 'backups').mkdir(exist_ok=True)
    require(not (ROOT / 'backups/tasktracker.sqlite').exists(),
            'A backup already exists. Stop here; do not overwrite or rerun the experiment.')
    original_path = ROOT / 'evidence/original-five.json'
    require(original_path.is_file(), 'Missing evidence/original-five.json')
    original = json.loads(original_path.read_text())
    require(len(original) == 5 and len({row['id'] for row in original}) == 5,
            'Expected five distinct original records')
    require(all(row['tenant_id'] == 'B' for row in original), 'Expected only B records')
    _, info = docker('inspect', NAME)
    info = json.loads(info)[0]
    mounts = [m for m in info['Mounts'] if m['Destination'] == '/data']
    require(len(mounts) == 1 and mounts[0].get('Name') == VOLUME,
            'Container is not using the dedicated P78 volume; stopped for safety')
    require(info['State']['Running'], 'Start the P78 container first')
    image = info['Image']
    require(api('GET', '/tasks') == original, 'Current B data differs from original-five.json')
    require(api('GET', '/tasks', tenant='A') == [], 'Expected no A records in the test volume')
    save('objectives.json', dict(rto_seconds=600, rpo_seconds=300,
                                reason='A small local task tracker can tolerate a short interruption and up to five minutes of recent changes.'))
    save('container-before.json', info)
    _, version = docker('version', '--format', '{{.Server.Version}}')
    save('environment.json', dict(docker_server=version.strip(), image_id=image,
                                  container=NAME, volume=VOLUME, url=BASE,
                                  source_sha256={name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                                                 for name in ['server.py', 'Dockerfile', 'experiment.py', 'sqlite_worker.py']}))

    print('Creating a consistent backup with the application stopped...', flush=True)
    docker('stop', NAME)
    meta = worker('backup', image)
    snapshot_ok(meta)
    save('backup-verification.json', meta)
    docker('start', NAME)
    ready()
    require(api('GET', '/tasks') == original, 'Original records changed during backup')
    added = [api('POST', '/tasks', {'title': title}, 201) for title in EXTRA_TITLES]
    seven = api('GET', '/tasks')
    require(seven == original + added, 'Expected exactly the original five plus two new tasks')
    save('after-backup-two.json', added)
    save('before-failure-seven.json', seven)
    print('\nBACKUP VERIFIED')
    print('Snapshot UTC:', meta['snapshot_utc'])
    print('Backup:', ROOT / 'backups/tasktracker.sqlite')
    print('Bytes:', meta['bytes'], '| SQLite integrity_check: ok')
    print('SHA-256:', meta['sha256'])
    table('PRACTICAL 7: SEVEN RECORDS BEFORE FAILURE', seven)
    pause('P78_02_Backup_and_seven_records.png', 'start the simulated failure')

    snapshot_ok(meta)
    failure = stamp()
    save('failure-start.json', failure)
    docker('stop', NAME)
    docker('rm', NAME)
    docker('volume', 'rm', VOLUME)
    code, _ = docker('volume', 'inspect', VOLUME, check=False)
    require(code != 0, 'Original P78 volume was not removed')
    snapshot_ok(meta)
    start_clean(image)
    empty = api('GET', '/tasks')
    require(empty == [] and api('GET', '/tasks', tenant='A') == [], 'New volume is not empty')
    for record in seven:
        api('GET', f'/tasks/{record["id"]}', expected=404)
    save('empty-volume.json', dict(status=200, records=empty, original_ids_unavailable=[r['id'] for r in seven]))
    print('\nPRACTICAL 8: WORKING DATA STORE LOST')
    print('Failure started UTC:', failure['utc'])
    print('Original P78 volume removed; backup file still present and checksum unchanged.')
    print('New clean volume | Tenant B | GET /tasks: HTTP 200 []')
    print('All seven previous IDs: HTTP 404. Count: 0', flush=True)
    pause('P78_03_Empty_volume_after_failure.png', 'restore the backup')

    docker('stop', NAME)
    restored_check = worker('restore', image)
    save('restore-integrity.json', restored_check)
    docker('start', NAME)
    ready()
    restored = api('GET', '/tasks')
    require(restored == original, 'Restored records do not match all original fields')
    for record in original:
        require(api('GET', f'/tasks/{record["id"]}') == record, 'Record contents changed')
    for record in added:
        api('GET', f'/tasks/{record["id"]}', expected=404)
    save('restored-five.json', restored)
    table('PRACTICAL 8: FIVE ORIGINAL RECORDS RESTORED', restored)
    print('Verified: IDs, owners, titles, statuses and creation times match the originals.')
    print('Both post-backup tasks are absent (HTTP 404 before the new write):')
    for record in added:
        print(f'  ID {record["id"]}: {record["title"]}')
    pause('P78_04_Five_records_restored.png', 'create and read a new task')

    new = api('POST', '/tasks', {'title': NEW_TITLE}, 201)
    require(api('GET', f'/tasks/{new["id"]}') == new, 'New task could not be read back')
    recovered = stamp()
    save('recovered-at.json', recovered)
    final = api('GET', '/tasks')
    require(final == original + [new], 'Unexpected final data')
    save('new-task-after-recovery.json', new)
    save('final-six.json', final)
    elapsed = (recovered['monotonic_ns'] - failure['monotonic_ns']) / 1e9
    loss_window = (failure['monotonic_ns'] - meta['snapshot_monotonic_ns']) / 1e9
    result = dict(snapshot_utc=meta['snapshot_utc'], failure_utc=failure['utc'],
        recovered_utc=recovered['utc'], recovery_seconds=round(elapsed, 6),
        potential_data_loss_seconds=round(loss_window, 6),
        recovery_wall_seconds=round((datetime.fromisoformat(recovered['utc']) - datetime.fromisoformat(failure['utc'])).total_seconds(), 6),
        loss_window_wall_seconds=round((datetime.fromisoformat(failure['utc']) - datetime.fromisoformat(meta['snapshot_utc'])).total_seconds(), 6),
        rto_target_seconds=600, rpo_target_seconds=300,
        rto_met=elapsed <= 600, rpo_met=loss_window <= 300,
        restored_records=5, lost_records=2, lost_tasks=added, new_task=new,
        notes='Recovery includes empty-volume checks and screenshot pauses, and ends only after the new task is created and read successfully. IDs can be reused after restoring the old SQLite sequence; lost tasks were checked absent before the new insert.')
    save('results.json', result)
    summary = f'''# Practical Works 7 and 8 results

Snapshot UTC: {result['snapshot_utc']}
Failure UTC: {result['failure_utc']}
Recovered UTC (after write and read): {result['recovered_utc']}

| Measure | Actual | Proposed target | Met |
|---|---:|---:|---|
| Recovery time | {elapsed:.3f} seconds | 600 seconds | {result['rto_met']} |
| Potential data loss window | {loss_window:.3f} seconds | 300 seconds | {result['rpo_met']} |

Five original tasks were restored with every saved field unchanged. Two tasks created after the snapshot were absent before the new write. The recovered API accepted a new task with HTTP 201 and returned the same task with HTTP 200. Its ID is {new['id']}; the final list has six tasks.

The recovery interval includes the empty-volume test, screenshot pauses, restore and successful writing and reading. Elapsed times use the same Linux monotonic clock across the VM and its containers. UTC differences are also saved in results.json for comparison.

A restored SQLite sequence can reuse an ID from a lost task. The new task is a different record; lost tasks are identified by their saved titles and full contents as well as IDs. Raw API responses are in experiment-requests.jsonl.

The snapshot contains exactly the five records that existed before backup. The two later records cannot be recovered from it. More frequent backups reduce the potential loss window. The backup is outside the deleted Docker volume, but on the same VM disk, so disk loss would require a copy on separate storage.
'''
    (ROOT / 'evidence/results.md').write_text(summary)
    print('\nPRACTICAL 8: RECOVERED SERVICE ACCEPTS NEW DATA')
    print('POST /tasks: HTTP 201 | GET new task: HTTP 200')
    print(f'New task ID {new["id"]}: {new["title"]}')
    print('Final count: 6 | Original records restored: 5 | Actual records lost: 2')
    print('Snapshot UTC:', result['snapshot_utc'])
    print('Failure UTC: ', result['failure_utc'])
    print('Recovered UTC:', result['recovered_utc'])
    print(f'Recovery time: {elapsed:.3f} seconds | RTO <= 600: {result["rto_met"]}')
    print(f'Data loss window: {loss_window:.3f} seconds | RPO <= 300: {result["rpo_met"]}')
    print('All API responses and calculations saved in evidence/.', flush=True)
    print('\nSAVE SCREENSHOT: P78_05_New_record_and_timings.png')
    print('Experiment finished. Do not rerun it; keep the backup and evidence.')


if __name__ == '__main__':
    try:
        run()
    except Exception as exc:
        print('\nSTOPPED:', exc, file=sys.stderr, flush=True)
        print('Keep the files and send the output; do not rerun or delete anything.', file=sys.stderr)
        raise SystemExit(1)
