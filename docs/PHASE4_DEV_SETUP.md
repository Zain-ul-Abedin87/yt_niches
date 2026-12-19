# Phase 4 development copy on your Windows PC

Phase 4 lives on the branch `claude/phase-4`. It is not merged and not deployed to testers. To look at it with your
own data, run it next to everything else, fully separate:

| | Your dashboard | Private beta | Phase 4 dev |
|---|---|---|---|
| Folder | `D:\!Zain\yt_niches` | same | `D:\!Zain\yt_niches_phase4` (git worktree) |
| Database | `data\yti.db` | `data\testers\<name>.db` | `..\yt_niches_phase4\data\phase4-dev.db` (a copy) |
| Port | 8000 | router 8100, copies 8111-8113 | 8040 |
| Keys | your `.env` | none | none (reads no `.env`) |
| ngrok | never | yes | never |

## Set it up (two stages)
The script is only on `claude/phase-4`, so first make the worktree from your normal folder (this changes nothing in
your folder or on your branch):
```powershell
cd "D:\!Zain\yt_niches"
git fetch origin claude/phase-4
git worktree add --detach ..\yt_niches_phase4 origin/claude/phase-4
```
Then run the script from the worktree:
```powershell
powershell -ExecutionPolicy Bypass -File ..\yt_niches_phase4\scripts\phase4\setup_dev.ps1
```
It prints OK or FAIL for each stage:
1. fetches `claude/phase-4` and makes the worktree (your folder's own branch doesn't change);
2. makes the worktree's own `.venv` and installs the project's requirements there;
3. copies `data\yti.db` read-only with SQLite's online backup and prints the integrity check and the row counts of
   the original and the copy, plus the original's checksum before and after (it must say "unchanged");
4. migrates the copy only to the Phase 4 schema (`d8f0a2c4e6b8`); its backup goes to the worktree's `data\backups`;
5. starts the dev server in a new window: http://127.0.0.1:8040/today

Later starts: `powershell -ExecutionPolicy Bypass -File ..\yt_niches_phase4\scripts\phase4\start_dev.ps1`.
A fresh copy of your database: add `-FreshCopy` to setup_dev.ps1. To stop: close the dev server's window.

## What the dev copy can't do
- It has no YouTube key and no Anthropic key, so Run on the Watchlist is refused, and no AI call is possible.
  Nothing uses quota or AI credits. A live run needs your separate yes with an allowance.
- Scheduled watching stays off; no Windows task is registered.

## Remove it
```powershell
cd "D:\!Zain\yt_niches"
git worktree remove ..\yt_niches_phase4 --force
```
This deletes the worktree folder and its database copy. Your own database and backups are not touched.
