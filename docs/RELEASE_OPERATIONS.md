# Private beta: owner operations

Run every command in PowerShell in `D:\!Zain\yt_niches`. Nothing here touches your own dashboard on port 8000, and
port 8000 is never put through ngrok.

## How it fits together
```
tester's browser --https--> ngrok (checks name + password) --> router 127.0.0.1:8100 --> tester1 127.0.0.1:8111
                                                                               (by name)  tester2 127.0.0.1:8112
                                                                                          tester3 127.0.0.1:8113
your browser --> your dashboard 127.0.0.1:8000 (data\yti.db; never tunnelled)
```
- Each tester copy checks the password again. A copy has its own database (`data\testers\<name>.db`), no API keys,
  and AI, live YouTube and analytics are off.
- **Secrets on this PC only (git-ignored):**
  - tester passwords: `data\testers\<name>.json`;
  - ngrok tester config: `data\release\ngrok_testers.yml`;
  - your ngrok authtoken: `%LOCALAPPDATA%\ngrok\ngrok.yml`.
- Process IDs are recorded in `data\release\pids.json`. Logs are in `logs\release\` and hold paths and status
  codes only, never passwords.

## Start everything (also after a Windows restart)
```powershell
powershell -ExecutionPolicy Bypass -File scripts\release\start_testers.ps1
```
```powershell
powershell -ExecutionPolicy Bypass -File scripts\release\start_ngrok.ps1
```
- The second command prints **the tester address**.
- **The address can change.** The free ngrok plan can't reserve an address, so it may change every time ngrok
  restarts. The script then updates and restarts the tester copies by itself. Send testers the new address; their
  saved work stays.

Your own dashboard, if it isn't running:
```powershell
.\.venv\Scripts\python.exe -m backend.app.cli serve --host 127.0.0.1 --port 8000
```

## Check health
```powershell
powershell -ExecutionPolicy Bypass -File scripts\release\health.ps1
```
- **Healthy:** every process shows "running", the router answers 401, and the ngrok line shows the address with
  "public: 401" (protected and reachable).

## Restart a failed piece
- **A tester copy or the router:** run `start_testers.ps1` again. It starts only what isn't running.
- **ngrok:** stop it with `stop_all.ps1 -NgrokOnly`, then run `start_ngrok.ps1` again.

## EMERGENCY: stop all outside access now
```powershell
powershell -ExecutionPolicy Bypass -File scripts\release\stop_all.ps1 -NgrokOnly
```
- This closes the tunnel at once, while the copies keep running locally.
- To stop everything (tunnel, router and copies), leave out `-NgrokOnly`.
- If the scripts fail, close all outside access from https://dashboard.ngrok.com: open **Agents** (or
  **Endpoints**) and stop the agent.

## Give the passwords out safely
- **Where the password is.** Read a tester's password only on this PC:
  ```powershell
  (Get-Content data\testers\tester1.json | ConvertFrom-Json).password
  ```
- **Separate messages.** Send the address and the guide (`docs\TESTER_GUIDE.md`) in one message, and the tester
  name + password in a **separate** message, ideally on another app (for example the address by email, the
  password by WhatsApp or Signal).
- **Never** post passwords in a group chat, a document, GitHub or a screenshot.

## Rotate a tester's password
```powershell
.\.venv\Scripts\python.exe scripts\release\rotate_password.py tester2
```
```powershell
.\.venv\Scripts\python.exe scripts\release\make_ngrok_config.py --testers tester1,tester2,tester3
```
```powershell
powershell -ExecutionPolicy Bypass -File scripts\release\stop_all.ps1
```
```powershell
powershell -ExecutionPolicy Bypass -File scripts\release\start_testers.ps1
```
```powershell
powershell -ExecutionPolicy Bypass -File scripts\release\start_ngrok.ps1
```
- Then send the new password (and the address, if it changed).

## Remove a tester workspace (only with your decision)
- **Cut access, keep the data.** Rotate their password and leave their name out of `--testers` when you rebuild
  the ngrok config and restart.
- **Delete their copy too** (permanent; their saved work is lost):
  ```powershell
  .\.venv\Scripts\python.exe -m backend.app.cli tester-remove tester2 --yes
  ```

## Sleep, shutdown and internet loss
- **The testers use your PC.**
  - **Sleep or shutdown:** while the PC sleeps or is off, testers get an ngrok error page; nothing is lost.
  - **After a restart:** run the two start commands above (and expect a new address).
- **Internet drop:** ngrok reconnects by itself when the connection returns. If the address changed, run
  `health.ps1` to see the new one.
- **Keep testing reliable:** during test hours, set Windows **Settings → System → Power → Sleep** to "Never" while
  plugged in.

## Feedback
- **From testers:** they send feedback to you directly (see `docs\TESTER_GUIDE.md`).
- **What they saved:** what a tester saved stays in their copy. Open it read-only with any SQLite viewer, or start
  their copy and look at their Video Ideas and Creator profile.
