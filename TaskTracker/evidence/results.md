# Practical Works 7 and 8 results

Snapshot UTC: 2026-12-05T12:50:19.390623+00:00
Failure UTC: 2026-12-05T12:52:08.038190+00:00
Recovered UTC (after write and read): 2026-12-05T12:52:39.923809+00:00

| Measure | Actual | Proposed target | Met |
|---|---:|---:|---|
| Recovery time | 31.886 seconds | 600 seconds | True |
| Potential data loss window | 108.648 seconds | 300 seconds | True |

Five original tasks were restored with every saved field unchanged. Two tasks created after the snapshot were absent before the new write. The recovered API accepted a new task with HTTP 201 and returned the same task with HTTP 200. Its ID is 6; the final list has six tasks.

The recovery interval includes the empty-volume test, screenshot pauses, restore and successful writing and reading. Elapsed times use the same Linux monotonic clock across the VM and its containers. UTC differences are also saved in results.json for comparison.

A restored SQLite sequence can reuse an ID from a lost task. The new task is a different record; lost tasks are identified by their saved titles and full contents as well as IDs. Raw API responses are in experiment-requests.jsonl.

The snapshot contains exactly the five records that existed before backup. The two later records cannot be recovered from it. More frequent backups reduce the potential loss window. The backup is outside the deleted Docker volume, but on the same VM disk, so disk loss would require a copy on separate storage.
