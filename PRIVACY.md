# Privacy — /lfm

**/lfm (Looking For More)** is designed to be **100% serverless with zero user-data retention**.

- **No accounts, no backend database, no telemetry:** Matchmaking runs entirely through Steamworks native lobbies (`ISteamMatchmaking`).
- **Daily catalog refresh:** At most once every 24 hours (or when you click *Check Catalog Updates*), `/lfm` sends a plain, anonymous `GET` request to this repository's GitHub Pages endpoint (`coop_catalog.json`) using a standard `If-None-Match` (`ETag`) header. No Steam ID, username, game library, or device identifier is transmitted.
- **Local preferences only:** Your UI preferences and cached catalog copy stay locally on your device.

Published by Moon Sifu. See the Moon Sifu studio website for the full studio privacy policy and support contact.
