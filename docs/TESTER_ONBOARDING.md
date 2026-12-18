# Inviting 3–5 trusted creators to test (owner guide)

> **Current release (19 Dec 2026):** the running setup (tester1–tester3 behind one protected ngrok address) is
> described in `docs/RELEASE_OPERATIONS.md`; send testers `docs/TESTER_GUIDE.md`.

Each tester gets their own copy of your research. It holds only the groups you choose, has its own password,
and keeps their saves. Nothing they do reaches `data/yti.db`. Technical details: `docs/TESTER_ACCESS.md`.

## 1. Make a copy for each tester (your PC)

```powershell
python -m backend.app.cli tester-create sara --groups technology --hosts sara.localhost
```

- Choose the groups that tester should see (`tester-list` shows existing copies; at most 5).
- The command prints the tester's password **once**. Send it to the tester privately, separately from the address.
- Remove a copy when the test ends: `python -m backend.app.cli tester-remove sara --yes`.

## 2. Start it

```powershell
python -m backend.app.cli tester-serve sara
```

At start, and every 12 hours, the copy deletes YouTube data older than 30 days (the copy can't refresh it).
Recreate a copy after a few weeks if a tester needs current data.

## 3. How the tester reaches it

This is your decision. Nothing is exposed yet.
- **Same PC or LAN:** pass `--host 0.0.0.0` to `tester-serve` and add the LAN name to `--hosts`.
- **Internet (ngrok or similar):** needs your separate go-ahead first (see `docs/TESTER_ACCESS.md`).

## 4. What the tester sees

1. A sign-in box (their name and the password you sent).
2. A privacy policy written for testers: what their copy holds, the cookies it sets, 30-day retention, and how to get their copy deleted. It shows none of your file paths or settings.
3. A welcome page with a 20-minute test plan and what feedback to send you.

Testers can save channel formats, notes, keyword lists, research topics, video ideas, their own niche categories,
competitor marks and rules-made briefs. Since 18 Dec they can also keep a separate profile for each channel in a group and confirm observed sub-niches by ticking them (nothing is added without a tick). Ideas that lack evidence are listed as left out, each with its reason. Saving a Claude-written idea is owner-only, because AI stays off for testers. YouTube searches, collections, AI, settings and admin pages are switched
off and hidden from their menus. A button they can't use doesn't appear.

## 5. Collecting feedback

The welcome page asks testers to send feedback straight to you (message or email), with the page address and a
screenshot. On their copy you can also see what they saved:
- Relevant / not relevant marks: Research page.
- Formats they set: stored with `set_by = tester`.

Their copy file is `data/testers/<name>.db`.
