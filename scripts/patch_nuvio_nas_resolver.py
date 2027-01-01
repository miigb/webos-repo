#!/usr/bin/env python3
"""
Reusable patcher for LG webOS Nuvio (space.nuvio.webos) .ipk packages.

Injects a lightweight, Chrome 79-safe runtime module (`assets/runtime/nas-rivulet-offload.js`)
and hooks `WebOsEngineFsResolver.resolve` in both `app.bundle.js` and `app.bundle.legacy.js`
so any P2P torrent stream (from any addon: Torrentio, TorrentsDB, TPB+, NAS Stream Booster)
offloads transparently to the Synology NAS Rivulet engine (:8095/api/rivulet/resolve -> :11470).

If the NAS is unreachable (1.5s health timeout), it automatically falls back to Nuvio's
built-in local EngineFS so playback never breaks.

Usage:
    python3 webos-repo/scripts/patch_nuvio_nas_resolver.py <input.ipk> <output_dir> [--bump-patch]
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

for _bin_dir in ("/opt/homebrew/bin", "/usr/local/bin"):
    if os.path.isdir(_bin_dir) and _bin_dir not in os.environ.get("PATH", "").split(os.pathsep):
        os.environ["PATH"] = _bin_dir + os.pathsep + os.environ.get("PATH", "")

NAS_OFFLOAD_RUNTIME_JS = r"""(function () {
  if (window.__NUVIO_NAS_OFFLOAD__) return;

  var DEFAULT_BRIDGE_ORIGIN = "http://192.168.1.50:8095";
  var HEALTH_CACHE_MS = 60000;
  var HEALTH_TIMEOUT_MS = 1500;
  var RESOLVE_TIMEOUT_MS = 15000;
  var cachedBridge = { origin: "", ok: false, checkedAt: 0 };

  function cleanOrigin(raw) {
    if (!raw || typeof raw !== "string") return "";
    var m = raw.trim().match(/^(https?:\/\/[^\/\s]+)/i);
    return m ? m[1].replace(/\/+$/, "") : "";
  }

  function discoverBridgeOrigin() {
    try {
      var override = window.localStorage && window.localStorage.getItem("nuvio_nas_bridge_url");
      if (override) {
        var c = cleanOrigin(override);
        if (c) return c;
      }
    } catch (_) {}

    try {
      if (window.localStorage) {
        for (var i = 0; i < window.localStorage.length; i++) {
          var k = window.localStorage.key(i);
          if (!k) continue;
          var v = window.localStorage.getItem(k);
          if (!v || v.indexOf(":8095") === -1) continue;
          var m = v.match(/https?:\/\/([a-zA-Z0-9._-]+:8095)\/stremio/i);
          if (m && m[1]) return "http://" + m[1];
          var m2 = v.match(/https?:\/\/([a-zA-Z0-9._-]+:8095)/i);
          if (m2 && m2[1]) return "http://" + m2[1];
        }
      }
    } catch (_) {}

    return DEFAULT_BRIDGE_ORIGIN;
  }

  function extractInfoHash(stream) {
    if (!stream || typeof stream !== "object") return "";
    var cand = stream.infoHash || (stream.raw && stream.raw.infoHash) || "";
    if (typeof cand === "string" && /^[0-9a-fA-F]{40}$/.test(cand.trim())) {
      return cand.trim().toLowerCase();
    }
    var urls = [
      stream.url,
      stream.externalUrl,
      stream.magnetUri,
      stream.raw && stream.raw.url,
      stream.raw && stream.raw.externalUrl,
      stream.raw && stream.raw.magnetUri
    ];
    for (var i = 0; i < urls.length; i++) {
      var u = urls[i];
      if (typeof u !== "string") continue;
      var m = u.match(/btih:([0-9a-fA-F]{40})/i);
      if (m && m[1]) return m[1].toLowerCase();
    }
    return "";
  }

  function extractSources(stream) {
    var out = [];
    var seen = {};
    function push(val) {
      if (!val || typeof val !== "string") return;
      var s = val.trim();
      if (!s || seen[s]) return;
      seen[s] = true;
      out.push(s);
    }
    var lists = [
      stream && stream.sources,
      stream && stream.raw && stream.raw.sources
    ];
    for (var i = 0; i < lists.length; i++) {
      var arr = lists[i];
      if (!Array.isArray(arr)) continue;
      for (var j = 0; j < arr.length; j++) push(arr[j]);
    }
    var mag = (stream && (stream.url || stream.magnetUri || (stream.raw && stream.raw.url))) || "";
    if (typeof mag === "string" && mag.indexOf("tr=") !== -1) {
      var re = /[?&]tr=([^&]+)/gi;
      var match;
      while ((match = re.exec(mag)) !== null) {
        try { push(decodeURIComponent(match[1])); } catch (_) { push(match[1]); }
      }
    }
    return out;
  }

  function guessMime(filename, url, fallback) {
    var s = String(filename || url || "").toLowerCase().split("?")[0];
    if (/\.mkv$/.test(s)) return "video/x-matroska";
    if (/\.mp4$|\.m4v$/.test(s)) return "video/mp4";
    if (/\.webm$/.test(s)) return "video/webm";
    if (/\.avi$/.test(s)) return "video/x-msvideo";
    if (/\.ts$|\.m2ts$/.test(s)) return "video/mp2t";
    return fallback || null;
  }

  function xhrJson(method, url, bodyObj, timeoutMs) {
    return new Promise(function (resolve) {
      try {
        var xhr = new XMLHttpRequest();
        xhr.open(method, url, true);
        xhr.timeout = timeoutMs;
        if (bodyObj !== null) {
          xhr.setRequestHeader("Content-Type", "application/json");
        }
        xhr.onreadystatechange = function () {
          if (xhr.readyState !== 4) return;
          if (xhr.status >= 200 && xhr.status < 300) {
            try {
              resolve({ ok: true, status: xhr.status, json: JSON.parse(xhr.responseText || "{}") });
            } catch (_) {
              resolve({ ok: false, status: xhr.status, json: null });
            }
          } else {
            resolve({ ok: false, status: xhr.status, json: null });
          }
        };
        xhr.onerror = function () { resolve({ ok: false, status: 0, json: null }); };
        xhr.ontimeout = function () { resolve({ ok: false, status: 0, json: null }); };
        xhr.send(bodyObj !== null ? JSON.stringify(bodyObj) : null);
      } catch (_) {
        resolve({ ok: false, status: 0, json: null });
      }
    });
  }

  function checkBridgeHealth(origin) {
    var now = Date.now();
    if (cachedBridge.origin === origin && (now - cachedBridge.checkedAt) < HEALTH_CACHE_MS) {
      return Promise.resolve(cachedBridge.ok);
    }
    return xhrJson("GET", origin + "/api/rivulet/health", null, HEALTH_TIMEOUT_MS).then(function (res) {
      var ok = !!(res && res.ok && res.json && res.json.ok);
      cachedBridge = { origin: origin, ok: ok, checkedAt: Date.now() };
      return ok;
    });
  }

  function tryResolve(stream, context) {
    try {
      if (!stream || typeof stream !== "object") return Promise.resolve(null);
      if (typeof stream.url === "string" && /^https?:\/\//i.test(stream.url.trim())) {
        return Promise.resolve(null);
      }
      var infoHash = extractInfoHash(stream);
      if (!infoHash) return Promise.resolve(null);

      var rawIdx = stream.fileIdx !== undefined && stream.fileIdx !== null
        ? stream.fileIdx
        : (stream.raw && stream.raw.fileIdx);
      var parsedIdx = Number(rawIdx);
      var hasExplicitIdx = isFinite(parsedIdx) && parsedIdx >= 0;

      var guessFileIdx = {};
      if (context && typeof context === "object") {
        var sNum = Number(context.season);
        var eNum = Number(context.episode);
        if (isFinite(sNum) && sNum > 0) guessFileIdx.season = sNum;
        if (isFinite(eNum) && eNum > 0) guessFileIdx.episode = eNum;
      }

      var origin = discoverBridgeOrigin();
      return checkBridgeHealth(origin).then(function (healthy) {
        if (!healthy) {
          console.warn("[NAS-Offload] NAS Rivulet unreachable at " + origin + "; falling back to local EngineFS");
          return null;
        }
        var payload = {
          infoHash: infoHash,
          fileIdx: hasExplicitIdx ? parsedIdx : null,
          sources: extractSources(stream),
          guessFileIdx: Object.keys(guessFileIdx).length ? guessFileIdx : null
        };
        return xhrJson("POST", origin + "/api/rivulet/resolve", payload, RESOLVE_TIMEOUT_MS).then(function (res) {
          if (!res || !res.ok || !res.json || !res.json.ok || !res.json.playbackUrl) {
            console.warn("[NAS-Offload] NAS resolve failed; falling back to local EngineFS", res && res.status);
            cachedBridge.checkedAt = 0;
            return null;
          }
          var data = res.json;
          var resolvedIdx = typeof data.fileIdx === "number" ? data.fileIdx : (hasExplicitIdx ? parsedIdx : 0);
          var filename = data.filename || (stream.behaviorHints && stream.behaviorHints.filename) || (stream.raw && stream.raw.behaviorHints && stream.raw.behaviorHints.filename) || "";
          var mimeType = guessMime(filename, data.playbackUrl, stream.mimeType || (stream.raw && stream.raw.mimeType));
          var mergedHints = Object.assign({}, stream.behaviorHints || {}, {
            filename: filename || null
          });
          var mergedRaw = Object.assign({}, stream.raw || stream, {
            url: data.playbackUrl,
            infoHash: infoHash,
            fileIdx: resolvedIdx,
            mimeType: mimeType,
            sourceType: mimeType || stream.sourceType,
            engineFs: null
          });
          var resolvedStream = Object.assign({}, stream, {
            infoHash: infoHash,
            fileIdx: resolvedIdx,
            url: data.playbackUrl,
            mimeType: mimeType,
            sourceType: mimeType || stream.sourceType,
            externalUrl: null,
            behaviorHints: mergedHints,
            engineFs: null,
            raw: mergedRaw
          });
          console.log("[NAS-Offload] Routed torrent to NAS Rivulet:", data.playbackUrl);
          return { status: "success", stream: resolvedStream };
        });
      }).catch(function (err) {
        console.warn("[NAS-Offload] Unexpected error; falling back to local EngineFS", err);
        return null;
      });
    } catch (_) {
      return Promise.resolve(null);
    }
  }

  window.__NUVIO_NAS_OFFLOAD__ = {
    version: "1.0.0",
    discoverBridgeOrigin: discoverBridgeOrigin,
    tryResolve: tryResolve
  };
})();
"""

HOOK_SNIPPET = (
    'var __a=arguments,__t=this;'
    'if(window.__NUVIO_NAS_OFFLOAD__&&!__t.__nasBypass){'
    'return window.__NUVIO_NAS_OFFLOAD__.tryResolve(__a[0],__a[1]).then(function(__r){'
    'if(__r)return __r;'
    '__t.__nasBypass=true;'
    'try{return __t.resolve.apply(__t,__a);}'
    'finally{__t.__nasBypass=false;}'
    '});}'
)


def patch_bundle(path, label):
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()

    if "__NUVIO_NAS_OFFLOAD__" in text:
        print(f"[{label}] Already patched, skipping.")
        return

    anchor = text.find("EngineFS local runtime URL is unavailable")
    if anchor == -1:
        raise RuntimeError(f"[{label}] Anchor string not found; upstream structure changed.")

    # Locate the resolve method header preceding the anchor
    window_start = max(0, anchor - 3500)
    window = text[window_start:anchor]

    # Pattern 1: modern bundle `return{async resolve(b={},S={}){`
    m_mod = list(re.finditer(r"return\{async resolve\([^)]*\)\{", window))
    # Pattern 2: legacy bundle `return{resolve:function(){`
    m_leg = list(re.finditer(r"return\{resolve:function\(\)\{", window))

    if m_mod:
        m = m_mod[-1]
        insert_at = window_start + m.end()
        patched = text[:insert_at] + HOOK_SNIPPET + text[insert_at:]
        kind = "modern-async"
    elif m_leg:
        m = m_leg[-1]
        insert_at = window_start + m.end()
        patched = text[:insert_at] + HOOK_SNIPPET + text[insert_at:]
        kind = "legacy-fn"
    else:
        raise RuntimeError(f"[{label}] Could not find WebOsEngineFsResolver.resolve header before anchor.")

    with open(path, "w", encoding="utf-8") as f:
        f.write(patched)
    print(f"[{label}] Patched ({kind}) at offset {insert_at}.")


def patch_index_html(path):
    with open(path, "r", encoding="utf-8") as f:
        html = f.read()

    tag = '<script src="assets/runtime/nas-rivulet-offload.js"></script>'
    if tag in html:
        print("[index.html] Runtime script tag already present.")
        return

    target = '<script src="assets/runtime/legacy-features.js"></script>'
    if target in html:
        html = html.replace(target, target + "\n  " + tag, 1)
    else:
        html = html.replace("</head>", "  " + tag + "\n</head>", 1)

    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    print("[index.html] Injected nas-rivulet-offload.js script tag.")


def main():
    parser = argparse.ArgumentParser(description="Patch Nuvio webOS .ipk to offload torrents to NAS Rivulet.")
    parser.add_argument("input_ipk", help="Path to source space.nuvio.webos_*.ipk")
    parser.add_argument("output_dir", help="Directory to write patched .ipk")
    parser.add_argument("--version", help="Override app version in appinfo.json (e.g. 2.0.2)")
    args = parser.parse_args()

    input_ipk = os.path.abspath(args.input_ipk)
    output_dir = os.path.abspath(args.output_dir)
    os.makedirs(output_dir, exist_ok=True)

    work = tempfile.mkdtemp(prefix="nuvio-nas-patch-")
    try:
        subprocess.run(["ar", "x", input_ipk], cwd=work, check=True)
        data_dir = os.path.join(work, "data")
        os.makedirs(data_dir, exist_ok=True)
        subprocess.run(["tar", "-xzf", os.path.join(work, "data.tar.gz"), "-C", data_dir], check=True)

        app_dir = os.path.join(data_dir, "usr/palm/applications/space.nuvio.webos")
        svc_dirs = []
        palm_svcs = os.path.join(data_dir, "usr/palm/services")
        if os.path.isdir(palm_svcs):
            for name in sorted(os.listdir(palm_svcs)):
                p = os.path.join(palm_svcs, name)
                if os.path.isdir(p):
                    svc_dirs.append(p)

        # Write runtime helper
        runtime_dir = os.path.join(app_dir, "assets/runtime")
        os.makedirs(runtime_dir, exist_ok=True)
        runtime_path = os.path.join(runtime_dir, "nas-rivulet-offload.js")
        with open(runtime_path, "w", encoding="utf-8") as f:
            f.write(NAS_OFFLOAD_RUNTIME_JS)

        # Validate JS syntax via node --check
        subprocess.run(["node", "--check", runtime_path], check=True)

        # Patch index.html + both bundles
        patch_index_html(os.path.join(app_dir, "index.html"))
        patch_bundle(os.path.join(app_dir, "app.bundle.js"), "app.bundle.js")
        patch_bundle(os.path.join(app_dir, "app.bundle.legacy.js"), "app.bundle.legacy.js")

        # Validate patched bundle syntax via node --check
        subprocess.run(["node", "--check", os.path.join(app_dir, "app.bundle.js")], check=True)
        subprocess.run(["node", "--check", os.path.join(app_dir, "app.bundle.legacy.js")], check=True)

        # Optional version override
        appinfo_path = os.path.join(app_dir, "appinfo.json")
        with open(appinfo_path, "r", encoding="utf-8") as f:
            appinfo = json.load(f)
        if args.version:
            appinfo["version"] = args.version
            with open(appinfo_path, "w", encoding="utf-8") as f:
                json.dump(appinfo, f, indent=2)
                f.write("\n")

        # Package with ares-package --no-minify (includes app + companion services)
        cmd = ["ares-package", "--no-minify", app_dir] + svc_dirs + ["-o", output_dir]
        print("[ares-package] Running:", " ".join(cmd))
        subprocess.run(cmd, check=True)

        out_ipk = os.path.join(output_dir, f"{appinfo['id']}_{appinfo['version']}_all.ipk")
        if not os.path.isfile(out_ipk):
            raise RuntimeError(f"Expected output IPK not found: {out_ipk}")
        print(f"[DONE] Patched IPK ready: {out_ipk}")
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
