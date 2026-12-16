# Backup guide

## Where things go
- Database backups: `database\backups\yti-*.db` (or `YTI_BACKUP_DIR`).
- Your own data as JSON: `database\exports` (format `yti-user-data` version 3).

## Commands
```powershell
.venv\Scripts\python -m backend.app.cli backup                          # new backup plus a user-data export; old backups are never changed
.venv\Scripts\python -m backend.app.cli restore-test                    # READ-ONLY: copies the newest backup to a temp folder and checks it
.venv\Scripts\python -m backend.app.cli export-user-data                # only your own data: profiles, notes, queries, labels, briefs, lists
.venv\Scripts\python -m backend.app.cli import-user-data FILE --dry-run # shows what would be added; writes nothing
.venv\Scripts\python -m backend.app.cli import-user-data FILE           # adds missing records only; never deletes or overwrites
.venv\Scripts\python -m backend.app.cli backup --no-create --prune-old  # preview of a clean-up of old backups
.venv\Scripts\python -m backend.app.cli backup --no-create --prune-old --apply   # really deletes beyond --keep (default 14)
```

## Rules the app follows
- Every migration makes a backup first. If no backup can be made, the migration refuses and
  your database stays as it is.
- YouTube API data may be kept 30 days (Developer Policies III.E.4). A backup is still storage,
  so the daily run applies the 30-day rule to old backups, one verified temporary copy at a time,
  while `YTI_AUTO_PRUNE_BACKUPS=true` (your decision D1, 16 Dec). Your own data is never removed.
- Exports hold no expired API data. Older export formats (1 and 2) still import.

## Restoring
Restore-test never restores. To really restore, stop the app, copy the database file aside,
then copy the backup over `data\yti.db` (or the path `.venv\Scripts\python -m backend.app.cli db-info` shows). Run `.venv\Scripts\python -m backend.app.cli doctor`
afterwards. This is a manual step on purpose.
