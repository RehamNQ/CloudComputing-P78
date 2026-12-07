# My TaskTracker backup and recovery experiment

Reham Qassem, group N4250c  
Cloud Computing, Practical Works 7–8  
Experiment date: 5 December 2026

## What I tested

I used my TaskTracker application from Practical Works 5–6. It stores tasks and tenant details in `/data/tasks.sqlite`, inside the Docker volume `p78-tasktracker-data`. There are no separate user-uploaded files in this application.

I used tenant B and its Plus plan, which allows 10 tasks. I created five tasks, saved a consistent backup, and then added two more tasks. After that, I removed the working volume and restored the backup into a new volume. I checked the recovered records through the API and created and read a new task.

I kept the backup in `backups/tasktracker.sqlite`, outside the working Docker volume. I stopped the application while taking the SQLite snapshot so no writes could happen during the backup. My helper script used the SQLite backup API, checked database integrity and saved a SHA-256 checksum.

## My results

| Event | UTC on 5 December 2026 |
|---|---|
| Backup snapshot | 12:50:19.390623 |
| Failure started | 12:52:08.038190 |
| New write and read verified | 12:52:39.923809 |

| Measure | My result | Target I chose before the test |
|---|---:|---:|
| Recovery time | 31.886 seconds | RTO ≤ 600 seconds |
| Potential data loss window | 108.648 seconds | RPO ≤ 300 seconds |
| Original tasks restored | 5 | 5 |
| Tasks actually lost | 2 | Recorded after recovery |

Both time targets were met in this run. I measured elapsed time with the Linux monotonic clock and also saved UTC differences. My recovery interval includes the empty-volume checks and screenshot pauses. It ends after a successful new write and read.

The lost tasks were “Confirm customer delivery” and “Send final invoice”. I created them after the backup, so they were not in the snapshot. I checked that both were absent before adding the new task, “Confirm service after recovery”. The new task received ID 6 because restoring the old database also restored its ID sequence. Its title and timestamp are different from the lost task with that ID.

## My files

- `server.py` and `Dockerfile`: my application and container build.
- `seed_five.py`: creates the original five tasks through the API on fresh storage.
- `experiment.py`: runs my backup, failure and recovery checks.
- `sqlite_worker.py`: creates and restores the SQLite snapshot.
- `backups/tasktracker.sqlite`: my five-task backup, 24,576 bytes.
- `backups/snapshot.json`: snapshot timestamp, checksum and integrity result.
- `evidence/`: my original API responses, Docker command logs, saved records and measurements.
- `../screenshots/`: the five numbered screenshots used in my report.

I saved the complete records before backup and after recovery in `evidence/original-five.json` and `evidence/restored-five.json`. Their IDs, owners, titles, statuses and creation times match. My timing calculations are in `evidence/results.json`.

## How I can reproduce the experiment

The commands below are for a fresh test with Docker and Python 3 available. My recorded `evidence/` and `backups/` folders stay unchanged. I can make a new folder containing only these source files:

```bash
mkdir -p "$HOME/TaskTracker-P78-repeat"
cp server.py Dockerfile experiment.py sqlite_worker.py seed_five.py \
  "$HOME/TaskTracker-P78-repeat/"
cd "$HOME/TaskTracker-P78-repeat"
mkdir -p evidence backups
```

The dedicated names `p78-tasktracker` and `p78-tasktracker-data` must be available before a new run. I do not reuse the Practical 5–6 volume. If the names still belong to my recorded experiment, I preserve that data before clearing them for a repeat test.

I build the image and start the application with its own volume:

```bash
docker image inspect python:3.12-slim >/dev/null 2>&1 || docker pull python:3.12-slim
docker build --pull=false --network=none -t p78-tasktracker:1 .
docker volume create p78-tasktracker-data
docker run -d --name p78-tasktracker \
  -p 127.0.0.1:8083:8080 \
  -v p78-tasktracker-data:/data p78-tasktracker:1
curl -i http://127.0.0.1:8083/health
```

Once the health check returns HTTP 200, I create the initial records and run the experiment:

```bash
python3 seed_five.py
set -o pipefail
python3 -u experiment.py 2>&1 | tee evidence/session.txt
```

The script pauses at the main stages so I can capture the output before continuing. It removes only the dedicated P78 working container and volume. It checks an empty store, restores the backup while the application is stopped, verifies the five original records and the absence of the two later tasks, and finally creates and reads a new task. It refuses to overwrite an existing backup.

For a manual API check, I use the public demonstration token for tenant B:

```bash
curl -i -H 'Authorization: Bearer demo-b-token' \
  http://127.0.0.1:8083/tasks
```

After the test, I stop the service with `docker stop p78-tasktracker`. My backup and evidence remain in the project folder.

## What I learned

Only the five tasks that existed at snapshot time could be recovered. More frequent successful backups would reduce the amount of recent work at risk. My backup survived loss of the Docker volume, but it is on the same VM disk. I would need another copy on separate storage to recover from loss of that disk.
