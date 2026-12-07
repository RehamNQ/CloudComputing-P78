# Practical Works 7–8: TaskTracker backup and recovery

Reham Qassem, N4250c.

I used my TaskTracker application from Practical Works 5–6 for this experiment on 5 December 2026. I backed up five tasks, added two more, removed the working volume and restored the saved database into clean storage. I then created and read a new task.

My combined report is in the PDF and Word files in this folder. I kept all five screenshots in screenshots/. My application, scripts, original logs and database backup are in TaskTracker/. S

My measured recovery time was 31.886 seconds. The potential data loss window was 108.648 seconds. Five original tasks returned and two later tasks were lost. Both targets were met: RTO 600 seconds and RPO 300 seconds.
