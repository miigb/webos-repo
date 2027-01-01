# AGENTS.md — LG webOS Homebrew Repository & Packaging Rules

> **MANDATORY INSTRUCTIONS FOR ALL AI MODELS**
> Read these rules carefully before modifying or packaging any `.ipk` application for the user's LG Smart TV (`55UP77006LB`, `webOS 6.5.3` / `Chrome 79` at `192.168.1.153`).

---

## 1. Strict LG webOS 6.0 (`Chrome/79.0.3945.79`) Packaging Rules

1. **Never Use `<script type="module">` on `file://` Origins**:
   - Packaged webOS apps execute on `file:///media/developer/apps/usr/palm/applications/<app-id>/index.html`.
   - Chromium on `file://` blocks ES module scripts due to CORS (`origin 'null'`).
   - Always load bundles using `<script defer src="./assets/..."></script>`.
2. **Eliminate `import.meta` Before Packaging**:
   - In non-module `<script defer>` tags, any occurrence of `import.meta` (such as Vite's `import.meta.url` inside worker or preload wrappers) triggers an immediate **parse-time `Uncaught SyntaxError: Cannot use 'import.meta' outside a module`**, aborting the entire bundle and leaving a blank screen after the splash screen.
   - Always replace `import.meta.url` with `(document.currentScript&&document.currentScript.src||location.href)` and verify `grep -c "import.meta" bundle.js` returns `0`.
3. **Always Transpile JS & CSS to `--target=chrome79`**:
   - Modern Vite/Rollup bundles use ES2021+ and modern CSS syntax unsupported by Chrome 79.
   - Always run:
     ```bash
     npx --yes esbuild input.js --target=chrome79 --minify --outfile=output.js
     npx --yes esbuild input.css --target=chrome79 --minify --outfile=output.css
     ```
4. **Always Polyfill Post-Chrome-79 Web APIs Before the Main Bundle**:
   - Inject an inline `<script>` before the bundle that polyfills:
     - `AbortSignal.timeout(ms)` (added in Chrome 103)
     - `crypto.randomUUID()` (undefined on non-secure `file://` origins)
     - `Object.hasOwn()`, `String.prototype.replaceAll()`, `Array.prototype.at()`
5. **Allow `http://` LAN Addon & Media URLs**:
   - Replace strict `/^https:\/\//i` regex validators with `/^https?:\/\//i` so local Synology NAS endpoints (`http://192.168.1.50:8095/...`, `http://192.168.1.50:11470/...`, `http://192.168.1.50:32400/...`) work natively.

---

## 2. YouTube AdFree Architecture & Rules (Cobalt v2.0.1 Native vs Universal Web v0.8.5)

### Primary Client: Starterless Native Cobalt (`v2.0.1` ARM)
- **Package**: `youtube.leanback.v4_2.0.1_arm.ipk` (upstream: `RF1705/youtube-webos-cobalt-adfree`).
- **Why It Is Required (November 2026 SABR / poToken Enforcement)**:
  - Google activated strict server-side SABR streaming (`serverAbrStreamingUrl` + `poToken` attestation).
  - Chromium 79 WebView on webOS 6.0 cannot pass botguard/poToken attestation challenges for signed-in Google accounts, abruptly halting video playback at 30-60s with an HTTP 403 / "undefined" error and a QR code.
  - Native Cobalt uses Google's Starboard C++ media pipeline rather than Chromium WebView, natively satisfying YouTube TV client requirements with zero playback drops on signed-in accounts.
- **Why v2.0.1 Works on K7LP (Fixing Issue #68 Crash)**:
  - Earlier Cobalt builds (`v1.1.6` and `v1.2.1`) crashed immediately on startup on the user's LG TV (`55UP77006LB`, Realtek RTD2874 / `k7lp` board, firmware `03.53.45`) due to launcher starter script incompatibilities.
  - Release `v2.0.1` is **Starterless**: it eliminates the wrapper process and directly executes the native Starboard runtime (`starboard/libcobalt.so`), running cleanly without startup crashes.
- **Mandatory Installation Rule (Clean Uninstall First)**:
  - Always cleanly remove any older `youtube.leanback.v4` package and the stock LG YouTube app (`ares-install -r youtube.leanback.v4`) before installing `v2.0.1` to prevent package manager collisions or storage namespace locks.

### Secondary Client: Universal Web (`v0.8.5` All)
- **Package**: `youtube.leanback.v4_0.8.5_all.ipk` (upstream: `NicholasBly/youtube-webos`).
- Maintained in the repository as a lightweight web alternative (ideal for guest mode or unauthenticated viewing).
- Whenever a new release comes out (`0.8.5+`), **NEVER download and publish the upstream `.ipk` unpatched**, because upstream replaced `_TV_O18/$firmwareVersion$` with `_TV_$chipSetName$/$firmwareVersion$` (which disables hover video previews on `K7LP`) and defaults `forcePreviews` to `"disabled"`.
- Always run the automated updater and hover-preview patcher script:
  ```bash
  python3 /Users/miguelbrito/Development/DS218/webos-repo/scripts/update_youtube_adfree.py --install --push
  ```
- What `scripts/update_youtube_adfree.py` does automatically:
  1. Fetches the Universal Web (`_all.ipk` for webOS 3.0-6.0) asset from `NicholasBly/youtube-webos`.
  2. Patches `appinfo.json` inside `data.tar.gz` to restore `_TV_O18/$firmwareVersion$` in `vendorExtension.userAgent` and `"wolwowlan": true`.
  3. Patches `webOSUserScripts/userScript.js` with a version-agnostic bootstrap IIFE that forces `forcePreviews: "force_on"` and writes a valid non-expiring `{data: true, creation, expiration}` envelope across all profile namespaces at startup, 1000ms, and 2600ms.
  4. Updates `/Users/miguelbrito/Downloads/Software/webOS/`, `webos-repo/packages/`, `webos-repo/manifests/`, `apps.json`, and `api/apps.json` (with `?v=<sha256[:8]>` cache-busters), installs onto the TV, and pushes to GitHub.

---

## 3. Nuvio TV (`space.nuvio.webos`) Mandatory NAS Torrent-Offload Patch

- **Package**: `space.nuvio.webos_<version>_all.ipk` (upstream: `NuvioMedia/NuvioTVSmart`).
- **Why It Is Mandatory**:
  - Upstream Nuvio webOS has no external Streaming Server URL setting and boots a local Node.js EngineFS (`space.nuvio.webos.service` on `127.0.0.1:2710`) inside the 1 GB RAM LG TV whenever any addon returns a bare `infoHash`.
  - Combined RAM usage (`space.nuvio.webos.service` 184-241 MB + `WebAppMgr` 234-283 MB + `starfish-media-pipeline` 77-93 MB) triggers webOS `memchute` kills and `autoReload` restarts every 15-30 minutes, plus `"torrent not available"` errors when the service respawns.
- **Strict Rule**: **NEVER install or publish an upstream `space.nuvio.webos_*.ipk` unpatched.** Always run the reusable patcher before installing on the TV or committing to `webos-repo`:
  ```bash
  python3 /Users/miguelbrito/Development/DS218/webos-repo/scripts/patch_nuvio_nas_resolver.py <upstream.ipk> /tmp/nuvio-patched
  ```
- **What `scripts/patch_nuvio_nas_resolver.py` does automatically**:
  1. Injects `assets/runtime/nas-rivulet-offload.js` (pure ES5, Chrome 38/79 safe) into `index.html`.
  2. Hooks `WebOsEngineFsResolver.resolve` in both `app.bundle.js` and `app.bundle.legacy.js` and validates syntax via `node --check`.
  3. Auto-discovers the Synology NAS `:8095` host from Nuvio's installed addons (with `nuvio_nas_bridge_url` `localStorage` override and `http://192.168.1.50:8095` default), probes `/api/rivulet/health` (1.5s timeout), resolves any `infoHash` via `POST /api/rivulet/resolve` -> NAS `:11470`, and falls back to local EngineFS if the NAS is unreachable.
  4. Repackages the app and both companion services via `ares-package --no-minify`.

---

## 4. Release Checklist for `webos-repo`

1. Package with `ares-package --no-minify <app-dir> -o /tmp/`.
2. Test directly on the TV first:
   ```bash
   ares-setup-device -m tv -i "host=192.168.1.153"
   ares-install -d tv /tmp/<package>.ipk
   ares-launch -d tv <app-id>
   ```
3. Copy `.ipk` to `packages/`, compute `shasum -a 256` and `stat -f%z`, update `manifests/<id>.manifest.json`, `apps.json`, `api/apps.json` (append `?v=<sha256[:8]>` to `ipkUrl` and `manifestUrl`), and `index.html`.
4. Commit and push to `origin main` (`https://github.com/miigb/webos-repo.git`).
