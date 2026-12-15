// Freehand-Mobile Android WebView bridge.
// Maps Kotlin @JavascriptInterface (window.AndroidFreehand) onto FreeHand's
// expected window.freehandDesktop contract so all existing UI/workbench code works natively.
(function () {
  "use strict";

  const native = window.AndroidFreehand || null;
  if (!native) return;

  const commandListeners = new Set();
  const pendingCallbacks = new Map();
  let nextCbId = 1;

  // Called by Kotlin MainActivity / MobileBridge when an async SAF picker returns a result.
  window.__freehandMobileResolve = function (cbId, value) {
    const entry = pendingCallbacks.get(cbId);
    if (!entry) return;
    pendingCallbacks.delete(cbId);
    entry.resolve(value);
  };

  // Called by Kotlin to dispatch menu/shortcut commands (e.g. new-session, stop, settings).
  window.__freehandMobileCommand = function (name, value) {
    for (const fn of commandListeners) {
      try {
        fn(name, value);
      } catch (err) {
        console.error("freehandMobile command error:", err);
      }
    }
  };

  function invokeAsync(fnName, ...args) {
    return new Promise((resolve) => {
      if (typeof native[fnName] !== "function") {
        resolve(null);
        return;
      }
      const id = String(nextCbId++);
      pendingCallbacks.set(id, { resolve });
      try {
        native[fnName](id, ...args);
      } catch {
        pendingCallbacks.delete(id);
        resolve(null);
      }
    });
  }

  function nativeCopy(text) {
    try {
      if (typeof native.copyText === "function") {
        native.copyText(String(text || ""));
        return true;
      }
    } catch {}
    return false;
  }

  // Ensure navigator.clipboard.writeText always succeeds on http://127.0.0.1 in Android WebView.
  if (typeof native.copyText === "function") {
    const origClip = navigator.clipboard;
    const origWrite = origClip && typeof origClip.writeText === "function"
      ? origClip.writeText.bind(origClip)
      : null;
    try {
      const shim = {
        writeText: (text) => {
          if (nativeCopy(text)) return Promise.resolve();
          return origWrite ? origWrite(text) : Promise.reject(new Error("Clipboard unavailable"));
        },
        readText: () => {
          try {
            if (typeof native.readText === "function") {
              return Promise.resolve(String(native.readText() || ""));
            }
          } catch {}
          return origClip && typeof origClip.readText === "function"
            ? origClip.readText.bind(origClip)()
            : Promise.resolve("");
        },
      };
      Object.defineProperty(navigator, "clipboard", { value: shim, configurable: true });
    } catch {}
  }

  const bridge = {
    platform: "android",
    isMobile: true,

    pickFolder: () => invokeAsync("pickFolder"),
    saveAs: (name) => invokeAsync("saveAs", String(name || "download")),
    restartService: () => invokeAsync("restartService"),
    checkUpdates: async (force = true) => {
      try {
        const res = await fetch(`/api/updates/check${force ? "?force=1" : ""}`, { credentials: "same-origin" });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return await res.json();
      } catch {
        return { available: false, channel: "android", message: "Could not check for updates right now." };
      }
    },
    setShortcuts: () => Promise.resolve(true),

    saveUIState: (changes) => {
      try {
        if (typeof native.saveUIState === "function") {
          native.saveUIState(JSON.stringify(changes || {}));
        }
      } catch {}
      return Promise.resolve(true);
    },
    ackUIState: () => Promise.resolve(true),

    lastFolder: () => {
      try {
        return Promise.resolve(typeof native.lastFolder === "function" ? native.lastFolder() || null : null);
      } catch {
        return Promise.resolve(null);
      }
    },
    rememberFolder: (folder) => {
      try {
        if (typeof native.rememberFolder === "function") {
          native.rememberFolder(folder === null ? "" : String(folder));
        }
      } catch {}
    },

    attention: () => {
      try {
        if (typeof native.haptic === "function") native.haptic("medium");
      } catch {}
    },
    focus: () => {},
    notify: (title, body, id, look) => {
      try {
        if (typeof native.notify === "function") {
          native.notify(String(title || ""), String(body || ""), String(id || ""), Boolean(look && look.ok));
        }
      } catch {}
    },
    copyText: (text) => nativeCopy(text),
    readText: () => {
      try {
        if (typeof native.readText === "function") return String(native.readText() || "");
      } catch {}
      return "";
    },
    openExternal: (url) => {
      try {
        if (typeof native.openExternal === "function") {
          native.openExternal(String(url || ""));
          return true;
        }
      } catch {}
      return false;
    },
    downloadUrl: (url, name) => {
      try {
        if (typeof native.downloadUrl === "function") {
          native.downloadUrl(String(url || ""), String(name || "download"));
          return true;
        }
      } catch {}
      return false;
    },
    downloadBlob: (blob, name) => {
      try {
        if (typeof native.downloadBase64 === "function" && blob) {
          const reader = new FileReader();
          reader.onload = () => {
            const s = String(reader.result || "");
            const idx = s.indexOf(",");
            native.downloadBase64(
              String(name || "download"),
              String(blob.type || "application/octet-stream"),
              idx >= 0 ? s.slice(idx + 1) : ""
            );
          };
          reader.readAsDataURL(blob);
          return true;
        }
      } catch {}
      return false;
    },
    setSystemTheme: (dark) => {
      try {
        if (typeof native.setSystemTheme === "function") native.setSystemTheme(Boolean(dark));
      } catch {}
    },

    // Browser File objects on Android WebView upload content directly rather than exposing host paths.
    pathFor: () => "",
    thumbnailFor: () => Promise.resolve(""),
    onCommand: (listener) => {
      if (typeof listener === "function") commandListeners.add(listener);
    },
    haptic: (kind) => {
      try {
        if (typeof native.haptic === "function") native.haptic(String(kind || "light"));
      } catch {}
    },
  };

  window.freehandMobile = bridge;
  if (!window.freehandDesktop) {
    window.freehandDesktop = bridge;
  }
  document.documentElement.classList.add("fh-mobile");
})();
