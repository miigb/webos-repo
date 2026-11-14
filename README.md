# webOS Homebrew Channel Repository

Custom repository for LG Smart TVs running webOS with **Homebrew Channel**.

## How to Add to Your LG TV

1. Open **Homebrew Channel** on your LG TV.
2. Click the **Settings** icon in the top right corner.
3. Scroll to **Repositories** and click **Add Repository**.
4. Enter the URL:
   ```
   https://miigb.github.io/webos-repo/
   ```
   *(Or direct manifest: `https://miigb.github.io/webos-repo/api/apps.json`)*
5. Click **Add** and return to the main catalog.
6. Your custom apps will now appear in the Homebrew store!

---

## Included Packages (Active Catalog in `apps.json`)

| App | Package File | Version | Architecture / Target | Notes |
| :--- | :--- | :--- | :--- | :--- |
| **YouTube Cobalt AdFree (Starterless)** | `youtube.leanback.v4_2.0.1_arm.ipk` | `2.0.1` | Native ARM Cobalt | **Primary YouTube client.** Starboard native runtime fixes the November 2026 30-60s undefined/QR code error (Google SABR / poToken attestation). Starterless build resolves Issue #68 startup crash on K7LP (`55UP77006LB`). Clean uninstall required before install. |
| **VortX TV (Pre-Configured)** | `com.vortx.tv_0.4.0_all.ipk` | `0.4.0` | Universal webOS (Chrome 79+) | Baked-in Stremio Cloud, Synology NAS (`:8095` / `:11470`), and Plex (`:32400`) |
| **Xbox Cloud Gaming** | `com.redphx.better-xcloud_6.2.2_all.ipk` | `6.2.2` | Universal webOS (Chrome 79+) | Real-time transpilation via Synology NAS bridge (`:8097`/`:8095`) |
| **YouTube AdFree (Universal Web)** | `youtube.leanback.v4_0.8.5_all.ipk` | `0.8.5` | webOS 3.0 - 6.0 (`_all.ipk`) | Universal Web release from `NicholasBly/youtube-webos`, patched with `_TV_O18` UA and non-expiring hover video previews (Sound & Resume). Maintained as secondary lightweight alternative. |
| **Lampa** | `lampa.tv_2.3.0_all.ipk` | `2.3.0` | Universal webOS | Connected to NAS TorrServer (`:8090`) & Subtitle Proxy (`:8095`) |
| **Doorbell PiP** | `com.doorbell.pip_1.1.0_all.ipk` | `1.1.0` | Universal webOS | Multi-camera (Ring + Eufy) Picture-in-Picture overlay |
| **Nuvio TV** | `space.nuvio.webos_1.2.3_all.ipk` | `1.2.3` | Universal webOS | Native media center with Stremio addon support |
| **Homebrew Channel (Custom)** | `org.webosbrew.hbchannel_0.7.3_all.ipk` | `0.7.3` | Universal webOS | Pre-configured with `https://miigb.github.io/webos-repo/api/apps.json` & `webosappclub` |

---

## YouTube Playback Architecture & Technical Notes (November 2026)

### 1. Root Cause of the 30-60s "Undefined" / QR Code Cutoff
In November 2026, YouTube rolled out strict server-side SABR streaming enforcement (`serverAbrStreamingUrl` and `poToken` Proof-of-Origin attestation).
- On webOS 6.0 (`Chrome/79.0.3945.79`), web-based YouTube TV clients running inside the stock Chromium WebView cannot fulfill modern botguard / poToken attestation challenges for signed-in accounts.
- As a result, video streams for authenticated users abruptly fail after 30 to 60 seconds with an HTTP 403 / "undefined" error accompanied by a QR code on the TV screen.

### 2. Starterless Native Cobalt (`v2.0.1`) Solution
- **Native Starboard Engine**: `RF1705/youtube-webos-cobalt-adfree` v2.0.1 runs Google's official Starboard C++ media pipeline rather than Chromium 79 WebView. Native Cobalt implements the official YouTube TV client protocol and handles authentication tokens natively without SABR / poToken stream drops.
- **Resolution of Issue #68 on K7LP SoC**: Previous Cobalt builds (`v1.1.6` and `v1.2.1`) crashed immediately on startup on the user's LG TV (`55UP77006LB`, Realtek RTD2874 / `k7lp` board, firmware `03.53.45`) due to launcher script / starter process incompatibilities. Release `v2.0.1` removes the starter process entirely and launches Cobalt directly, running stably without crashes.
- **Installation Prerequisite (Clean Uninstall)**: Because Native Cobalt registers native app endpoints and Starboard local storage, any previous installation of `youtube.leanback.v4` (Universal Web or older Cobalt) and the stock LG YouTube app must be completely uninstalled before installing `v2.0.1`.

### 3. Universal Web (`v0.8.5`) Maintenance
- `NicholasBly/youtube-webos` `v0.8.5` (`youtube.leanback.v4_0.8.5_all.ipk`) is maintained in the repository for devices or users preferring the lightweight web-based interface.
- Patched automatically via `scripts/update_youtube_adfree.py` with:
  - `_TV_O18/$firmwareVersion$` User-Agent in `appinfo.json`.
  - Non-expiring `{data: true, creation, expiration}` envelopes across all signed-in profiles to preserve Hover Video Previews with Sound & Resume.

---

## 1-Click Disaster Recovery & Agent Guidelines

If an LG firmware update or Developer Mode expiration ever clears your apps:
- Double-click **`~/Desktop/Restore LG TV.command`** on your Mac.
- Full details & troubleshooting: See **[LG TV Recovery Guide](file:///Users/miguelbrito/Development/DS218/webos-repo/LG_TV_RECOVERY_GUIDE.md)**.
- AI Model Packaging & Chrome 79 Rules: See **[AGENTS.md](file:///Users/miguelbrito/Development/DS218/webos-repo/AGENTS.md)**.

---

## Live Web Preview

Visit the web interface: **[https://miigb.github.io/webos-repo/](https://miigb.github.io/webos-repo/)**
