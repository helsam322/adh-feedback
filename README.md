# iSchool – Student Digital Portfolios (ADH School)

Static portfolio pages for iSchool students, published with GitHub Pages from `docs/`.

**Privacy model.** This repository is public, so nothing in it is readable without a key:

- Every student page (`docs/p/<id>.html`) is AES-256-GCM encrypted. Its key exists only in the `#…` part of the student's own QR link, which browsers never send to the server and which is never stored here.
- The student data (`data/store.enc`) and the staff directory are encrypted with keys derived from the `PORTFOLIO_SECRET` Actions secret.
- The staff page (`/staff/`) is unlocked with a staff password (PBKDF2, 600,000 rounds).
- `robots.txt` and `noindex` keep pages out of search engines.

## Updating with new feedback or projects
1. Open the staff page, enter the password, and in **Add new feedback or projects** choose the new export (.xlsx). Your browser saves an encrypted `.enc` file.
2. Upload that file to `data/inbox/` (Add file → Upload files → Commit).
3. The **Build portfolios** action imports it (no duplicates; project links refreshed), writes Arabic summaries for changed students if `ANTHROPIC_API_KEY` is set, rebuilds the pages and commits. Links and QR codes never change.

Never upload a plain .xlsx — the build deletes unencrypted files, but they would remain in git history.

## One-time setup
- Settings → Pages → *Deploy from a branch* → `main` / `/docs`.
- Settings → Secrets and variables → Actions → `PORTFOLIO_SECRET` (and optionally `ANTHROPIC_API_KEY`).

## Layout
| Path | Purpose |
|---|---|
| `docs/` | The published site (encrypted pages, staff page, assets) |
| `data/store.enc` | Encrypted student data and summaries |
| `data/staff_wrap.json` | Staff key locked with the staff password |
| `data/inbox/` | Drop encrypted reports here |
| `tools/` | Import, AI summaries, build (`python tools/build.py`) |
| `tools/set_staff_password.py` | Change the staff password |

QR library: qrcode-generator by Kazuhiko Arase (MIT).
