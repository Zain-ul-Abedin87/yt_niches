# Publishing the privacy page (you do this; nothing here is published for you)

Google's forms (derived-metrics application, OAuth brand verification for own analytics and for the Google
Ads API) ask for a public privacy policy URL and usually a home page. The app's own `/privacy` page only runs
on your PC at 127.0.0.1, so Google can't open it.

`public_site/` holds two standalone files: `index.html` and `privacy.html`. They contain no data, no
credentials, no scripts, no analytics and no tracking. They describe the tool, so keep them in step with the
in-app `/privacy` page when features change.

## Before you publish
1. Open `public_site/privacy.html` and `public_site/index.html` and replace both `[FILL IN: ...]` lines with
   a contact email you're happy to have public (a separate address is fine).
2. Read both pages once. If anything isn't true for how you use the tool, tell me and I'll change it.

## Free hosting with GitHub Pages (recommended: a separate public repository)
Your `yt_niches` repository should stay private. GitHub's free plan publishes Pages from public
repositories, so use a new, empty public repository that holds only these two files.

1. On github.com: New repository, name e.g. `yti-privacy`, Public, no template. Create.
2. Upload `index.html` and `privacy.html` (Add file > Upload files), commit to `main`.
3. Settings > Pages > Build and deployment: Source "Deploy from a branch", Branch `main`, folder `/ (root)`.
   Save.
4. Wait a minute or two. The page shows the address, usually
   `https://<your-github-username>.github.io/yti-privacy/privacy.html`.
5. Open that address in a private browser window to check it loads.
6. Use that URL in the Google forms. Copy nothing else from this repo into the public one.

## Don't
- Don't turn on Pages for the private `yt_niches` repository or make it public: it holds your channel
  profiles and history.
- Don't put the API key, `.env`, the database, backups, screenshots with private data or logs in the public
  repository.
