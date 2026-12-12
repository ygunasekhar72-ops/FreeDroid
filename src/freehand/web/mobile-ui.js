// FreeDroid touch UI enhancements:
// 1. Off-canvas sidebar enforcement & smart Android Back handling (closes overlays, then minimizes)
// 2. Termux-style Extra-Keys Touch Bar inside #termdock (ESC, TAB, sticky CTRL, arrows, symbols, PASTE)
// 3. Android Gboard/IME-safe hidden input bridge for integrated PTY terminal
// 4. Hides desktop-only menu actions (Open in editor, Open working folder, Finder/Explorer)
(function () {
  "use strict";

  const isSmallScreen = () =>
    Boolean(window.freehandMobile) ||
    Boolean(window.AndroidFreehand) ||
    window.matchMedia("(max-width: 900px)").matches ||
    window.matchMedia("(pointer: coarse)").matches;

  function authHeaders() {
    const base = { "Content-Type": "application/json" };
    if (typeof window.freehandAuthHeaders === "function") {
      return Object.assign(base, window.freehandAuthHeaders());
    }
    const token =
      (window.localStorage && localStorage.getItem("freehandAuthToken")) ||
      (window.sessionStorage && sessionStorage.getItem("freehandAuthToken")) ||
      "";
    if (token) base["Authorization"] = "Bearer " + token;
    return base;
  }

  function haptic(kind) {
    if (window.freehandMobile && typeof window.freehandMobile.haptic === "function") {
      window.freehandMobile.haptic(kind);
    }
  }

  function getTerminalInput() {
    return document.querySelector("#termdock .term-input");
  }

  function sendTerminalKey(key, opts) {
    const target = getTerminalInput() || document.querySelector(".terminal-screen, [data-terminal-screen]");
    if (!target) return;
    target.dispatchEvent(
      new KeyboardEvent("keydown", {
        key,
        bubbles: true,
        cancelable: true,
        ...(opts || {}),
      })
    );
    haptic("light");
  }

  function sendTerminalText(text) {
    if (!text) return;
    const termInput = getTerminalInput();
    if (termInput) {
      termInput.value = text;
      termInput.dispatchEvent(new Event("input", { bubbles: true }));
      haptic("light");
      return;
    }
    const term = document.querySelector(".terminal-screen, [data-terminal-screen]");
    if (term) {
      term.dispatchEvent(
        new ClipboardEvent("paste", {
          bubbles: true,
          cancelable: true,
          clipboardData: (() => {
            const dt = new DataTransfer();
            dt.setData("text/plain", text);
            return dt;
          })(),
        })
      );
      haptic("light");
    }
  }

  // ---- Termux-Style Extra-Keys Touch Bar for Integrated Terminal ----
  let ctrlSticky = false;
  let ctrlButtonRef = null;

  function setCtrlSticky(next) {
    ctrlSticky = Boolean(next);
    if (ctrlButtonRef) {
      ctrlButtonRef.classList.toggle("is-active", ctrlSticky);
      ctrlButtonRef.setAttribute("aria-pressed", ctrlSticky ? "true" : "false");
    }
  }

  function bindStickyCtrlInterceptor(termInput) {
    if (!termInput || termInput.dataset.fhCtrlBound === "1") return;
    termInput.dataset.fhCtrlBound = "1";
    termInput.addEventListener(
      "input",
      (e) => {
        if (!ctrlSticky) return;
        const val = termInput.value;
        if (!val) return;
        const ch = val.slice(-1);
        termInput.value = "";
        e.stopImmediatePropagation();
        setCtrlSticky(false);
        sendTerminalKey(ch.toLowerCase(), { ctrlKey: true });
      },
      true
    );
  }

  function installTerminalExtraKeys() {
    const mount = () => {
      const dock = document.getElementById("termdock");
      if (!dock) return false;
      const termInput = getTerminalInput();
      if (termInput) bindStickyCtrlInterceptor(termInput);
      if (document.getElementById("fh-term-extrakeys")) return true;

      const bar = document.createElement("div");
      bar.id = "fh-term-extrakeys";
      bar.setAttribute("role", "toolbar");
      bar.setAttribute("aria-label", "Terminal extra keys");

      const KEYS = [
        { label: "ESC", key: "Escape" },
        { label: "TAB", key: "Tab" },
        { label: "CTRL", toggleCtrl: true },
        { label: "↑", key: "ArrowUp" },
        { label: "↓", key: "ArrowDown" },
        { label: "←", key: "ArrowLeft" },
        { label: "→", key: "ArrowRight" },
        { label: "/", text: "/" },
        { label: "~", text: "~" },
        { label: "-", text: "-" },
        { label: "|", text: "|" },
        { label: "&&", text: " && " },
        { label: "PASTE", paste: true },
      ];

      for (const item of KEYS) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "fh-ek-btn" + (item.toggleCtrl ? " fh-ek-mod" : "");
        btn.textContent = item.label;
        btn.setAttribute("tabindex", "-1");
        if (item.toggleCtrl) {
          btn.setAttribute("aria-pressed", "false");
          ctrlButtonRef = btn;
        }

        // Prevent soft keyboard from closing or losing focus on tap
        btn.addEventListener("pointerdown", (e) => {
          e.preventDefault();
        });

        btn.addEventListener("click", async (e) => {
          e.preventDefault();
          const ti = getTerminalInput();
          if (ti) {
            bindStickyCtrlInterceptor(ti);
            ti.focus();
          }

          if (item.toggleCtrl) {
            setCtrlSticky(!ctrlSticky);
            haptic("light");
            return;
          }

          if (item.paste) {
            try {
              if (navigator.clipboard && navigator.clipboard.readText) {
                const clip = await navigator.clipboard.readText();
                if (clip) sendTerminalText(clip);
              }
            } catch {}
            return;
          }

          if (item.key) {
            const useCtrl = ctrlSticky;
            if (useCtrl) setCtrlSticky(false);
            sendTerminalKey(item.key, useCtrl ? { ctrlKey: true } : undefined);
            return;
          }

          if (item.text) {
            if (ctrlSticky && item.text.length === 1) {
              setCtrlSticky(false);
              sendTerminalKey(item.text, { ctrlKey: true });
            } else {
              sendTerminalText(item.text);
            }
          }
        });

        bar.appendChild(btn);
      }

      const statusNode = dock.querySelector(".term-status");
      if (statusNode) dock.insertBefore(bar, statusNode);
      else dock.appendChild(bar);
      return true;
    };

    if (mount()) return;
    const obs = new MutationObserver(() => {
      if (mount()) obs.disconnect();
    });
    obs.observe(document.body, { childList: true, subtree: true });
  }

  // ---- Android Soft Keyboard (Gboard/IME) PTY Bridge ----
  function installTerminalImeBridge() {
    if (document.getElementById("fh-term-ime")) return;
    const ime = document.createElement("input");
    ime.id = "fh-term-ime";
    ime.type = "text";
    ime.autocomplete = "off";
    ime.autocapitalize = "off";
    ime.spellcheck = false;
    ime.setAttribute("autocorrect", "off");
    ime.setAttribute("aria-label", "Mobile terminal keyboard input");

    let composing = false;
    ime.addEventListener("compositionstart", () => { composing = true; });
    ime.addEventListener("compositionend", () => {
      composing = false;
      flushImeText();
    });
    ime.addEventListener("input", () => {
      if (!composing) flushImeText();
    });
    ime.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === "Backspace" || e.key === "Tab" || e.key === "Escape") {
        e.preventDefault();
        sendTerminalKey(e.key);
      }
    });

    function flushImeText() {
      const text = ime.value;
      if (!text) return;
      ime.value = "";
      if (ctrlSticky && text.length === 1) {
        setCtrlSticky(false);
        sendTerminalKey(text.toLowerCase(), { ctrlKey: true });
        return;
      }
      sendTerminalText(text);
    }

    document.addEventListener("click", (e) => {
      if (e.target && e.target.closest && e.target.closest(".terminal-screen, [data-terminal-screen]")) {
        const termInput = getTerminalInput();
        (termInput || ime).focus();
      }
    });

    document.body.appendChild(ime);
  }

  // ---- Hide Desktop-Only Menu Actions (Open in editor, Open working folder, etc.) ----
  const DESKTOP_ACTION_RE = /^(open working folder|open in editor|open in vs ?code|open in cursor|reveal in finder|reveal in explorer|show in finder|show in explorer)$/i;

  function pruneDesktopMenuItems(root) {
    if (!root || !root.querySelectorAll) return;
    const candidates = root.querySelectorAll("button, [role='menuitem'], .menu-item, .overview-row");
    for (const el of candidates) {
      const label = (el.textContent || "").trim();
      if (DESKTOP_ACTION_RE.test(label)) {
        el.style.display = "none";
        el.setAttribute("data-fh-desktop-hidden", "1");
      }
    }
  }

  function installDesktopActionPruner() {
    pruneDesktopMenuItems(document.body);
    let pending = new Set();
    let rafId = 0;
    const flush = () => {
      rafId = 0;
      const batch = pending;
      pending = new Set();
      for (const node of batch) {
        if (node.isConnected) pruneDesktopMenuItems(node);
      }
    };
    const obs = new MutationObserver((mutations) => {
      for (const m of mutations) {
        for (const node of m.addedNodes) {
          if (node.nodeType !== 1) continue;
          // Skip high-frequency chat streaming & terminal nodes to keep scrolling/streaming 60fps
          if (node.closest && node.closest("#log, #termdock, .terminal-screen")) continue;
          if (
            (node.matches && node.matches(".pop, .menu, dialog, [role='menu'], .overview-row, button")) ||
            (node.querySelector && node.querySelector(".pop, .menu, [role='menuitem'], .overview-row"))
          ) {
            pending.add(node);
          }
        }
      }
      if (pending.size && !rafId) {
        rafId = requestAnimationFrame(flush);
      }
    });
    obs.observe(document.body, { childList: true, subtree: true });
  }

  // ---- Smart Android Back Button Handler ----
  // Returns "handled" if an overlay/drawer/sidebar/terminal was closed,
  // or "exit" when on the main chat screen so Android minimizes the app cleanly.
  window.__freehandMobileBack = function () {
    const openMenu = document.querySelector("body > .pop, .pop, .popover:not([hidden]), .menu.open");
    if (openMenu) {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
      return "handled";
    }
    const openDialog = document.querySelector("dialog[open], .modal.open");
    if (openDialog) {
      if (openDialog.tagName === "DIALOG" && typeof openDialog.close === "function") {
        openDialog.close();
      } else {
        window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
      }
      return "handled";
    }
    const app = document.getElementById("app");
    if (app && app.classList.contains("nav")) {
      app.classList.remove("nav");
      return "handled";
    }
    const drawer = document.getElementById("drawer");
    if (drawer && !drawer.hidden) {
      const closeBtn = document.getElementById("drawer-close");
      if (closeBtn) closeBtn.click();
      else drawer.hidden = true;
      return "handled";
    }
    const termdock = document.getElementById("termdock");
    if (termdock && !termdock.hidden && termdock.offsetHeight > 0) {
      if (window.freehandPanels && window.freehandPanels.terminal) {
        try { window.freehandPanels.terminal.hide(); } catch {}
      } else {
        termdock.hidden = true;
      }
      return "handled";
    }
    return "exit";
  };

  function installBackHandler() {
    window.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      const app = document.getElementById("app");
      if (app && app.classList.contains("nav")) {
        app.classList.remove("nav");
        return;
      }
      const drawer = document.getElementById("drawer");
      if (drawer && !drawer.hidden) {
        const closeBtn = document.getElementById("drawer-close");
        if (closeBtn) closeBtn.click();
        else drawer.hidden = true;
      }
    });
  }

  function installThemeSync() {
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    let lastDark = null;
    const sync = () => {
      const attr = document.documentElement.getAttribute("data-theme");
      const isDark = attr === "dark" ? true : attr === "light" ? false : mq.matches;
      if (isDark === lastDark) return;
      lastDark = isDark;
      if (window.freehandMobile && typeof window.freehandMobile.setSystemTheme === "function") {
        window.freehandMobile.setSystemTheme(isDark);
      }
    };
    sync();
    new MutationObserver(sync).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    if (mq.addEventListener) mq.addEventListener("change", sync);
  }

  function init() {
    if (isSmallScreen()) {
      document.documentElement.classList.add("fh-mobile");
      const app = document.getElementById("app");
      if (app) app.classList.remove("nav");
      installTerminalImeBridge();
      installTerminalExtraKeys();
      installBackHandler();
      installDesktopActionPruner();
      installThemeSync();
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
