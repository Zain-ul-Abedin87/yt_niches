# Troubleshooting

Start with `.venv\Scripts\python -m backend.app.cli doctor` (read-only). It names each problem and its fix.

| What you see | Cause | What to do |
|---|---|---|
| "migration refused" / MigrationBlocked | A migration is needed but no backup could be made | Free disk space or close programs holding the database, then run `.\scripts\validate.ps1 -SkipTests -Migrate` again |
| WinError 32 "used by another process" | Another program (the dashboard, a DB viewer) holds the file | Close it and run the command again; backups and deletes already retry a few times |
| Garbled "Â·" in output | The console decodes UTF-8 as cp1252 | Use Windows Terminal, or set `$env:PYTHONIOENCODING="utf-8"` for that window |
| A step stops for quota | The app's daily budget (`YTI_DAILY_QUOTA_BUDGET`, default 9,000 of YouTube's 10,000) is used up | Wait for the quota day to reset (13:00 Pakistan time, 12:00 in US summer time); the 13:30 scheduled try is for this |
| TokenProtectionError | DPAPI couldn't protect or read an OAuth token | Run `.venv\Scripts\python -m backend.app.cli own-analytics status`, then authorize that channel again as the same Windows user |
| Last daily run shows "skipped" | A scheduled try found nothing to do | Normal. Open the Automation page for the reason |
| A page says "Host not allowed" | You opened it by a name not in `YTI_ALLOWED_HOSTS` | Use http://127.0.0.1:8000 |
| pytest fails on your PC | | Run `.\scripts\validate.ps1`; it saves full failures to `logs\pytest-failures-*.txt`. Send that file |
