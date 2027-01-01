# /lfm — Community Hub & Co-op Catalog

Public community hub and daily over-the-air (OTA) game catalog for **`/lfm` (Looking For More)** — a zero-friction, 100% serverless Steam co-op matchmaking utility for Windows PC and Steam Deck by Moon Sifu.

## Quick Links

- **Suggest a Co-op Game:** Open the **Issues** tab and select **Suggest a Co-op Game**
- **Feedback & Ideas:** Open the **Discussions** tab
- **Report a Bug / Steam Deck Issue:** Open the **Issues** tab and select **Bug Report**
- **Catalog Data:** [`data/coop_catalog.json`](data/coop_catalog.json)
- **Privacy & Release Notes:** [`PRIVACY.md`](PRIVACY.md) · [`CHANGELOG.md`](CHANGELOG.md)

## How the Community Catalog Works

1. **Suggest a game:** Open a **Suggest a Co-op Game** issue with the Steam AppID (or Store URL), join method, and short host/joiner instructions.
2. **Maintainer review:** A maintainer verifies the details and applies the `approved-game` label.
3. **Automated PR & validation:** GitHub Actions runs `tools/add_game.py` to fetch Steam Store metadata, validates `data/coop_catalog.json`, and opens a Pull Request.
4. **Daily OTA delivery:** Once merged into `main`, GitHub Pages publishes the updated `coop_catalog.json`. `/lfm` clients pick up new games automatically within 24 hours (or immediately via *Check Catalog Updates*) without requiring a Steam update.

## Validating Locally (Contributors)

Requires Python 3.11+ (standard library only, no third-party packages):

```bash
python tools/add_game.py --validate
```
