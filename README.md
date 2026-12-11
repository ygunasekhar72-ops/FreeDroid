# Freehand-Mobile

**Freehand-Mobile** is an open-source, Android-only, 100% on-device port of [Microsoft FreeHand](https://github.com/microsoft/FreeHand) engineered with **Zero-Key-Exposure** isolation so prompt-injected `bash` commands cannot silently steal your API keys.

## Exact FreeHand Feature Parity
Freehand-Mobile preserves the complete FreeHand agent harness and real-time workbench:
- **Minimalist Harness:** 7-line system prompt (`prompt.md`), single `bash` tool with model-chosen timeouts and plain-English progress descriptions, self-editable conversation transcript (`transcript.json`), and live token/cost/time meter.
- **Multi-Provider & Real-Time Steering:** OpenAI Responses API (including WebSocket `response.steer` mid-turn steering), Anthropic Messages, OpenAI-compatible gateways/local servers, GitHub Copilot, Vertex, and Azure/Bedrock.
- **Full Mobile Workbench:** Streaming Markdown + LaTeX, collapsible bash steps, Changes diff + line-level Undo/Rewind (private Git snapshot repo), Files tree + inline preview (code, Markdown, images, PDF, CSV), Git + isolated worktrees, Local Web Preview, Integrated PTY Terminal, MCP servers, Skills (`SKILL.md`), and Trash/Recovery.
- **Touch-First Android UX:** Bottom navigation (`Chat`, `Files`, `Changes`, `Git`, `Terminal`), quick-key toolbar (`Esc`, `Tab`, `/`, `@`, `!`, `Ctrl-C`), Android Storage Access Framework pickers, haptic feedback, Foreground Service for background turns, and an interactive `pre_bash` security approval bottom sheet.

## Zero-Key-Exposure Security Architecture

Unlike desktop FreeHand (where `bash` runs as the same user that owns `~/.freehand/auth.json`), Freehand-Mobile splits credentials from execution on-device:

1. **Android Keystore Vault (`KeystoreVault.kt` + `mobile_vault.py`):** API keys and OAuth tokens are encrypted at rest with AES-256-GCM in Android Keystore. Plaintext `auth.json` is never written to disk, and Android cloud backup is disabled.
2. **Blind `bash` & PTY Sandbox (`ProotSandboxManager.kt` + `mobile_sandbox.py`):** Every `bash` command and PTY runs with a scrubbed environment (`*KEY*`, `*SECRET*`, `*TOKEN*`, `FREEHAND_MOBILE_VAULT_*` stripped) inside an isolated `proot` Linux rootfs mounting only the active workspace and session directory.
3. **Interactive `pre_bash` Exfiltration Guard (`mobile_guard.py` + `mobile-ui.js`):** Hard-blocks `/data/data/`, `auth.json`, and `/proc/*/environ` reads, and pauses outbound network/remote Git commands (`curl`, `wget`, `nc`, `ssh`, `git push`) for explicit mobile tap-to-approve.
4. **Output Secret Redaction:** Any known key or provider key pattern printed by a command is automatically scrubbed to `[REDACTED_SECRET]` before entering the model context or session journal.

See [SECURITY.md](SECURITY.md) for the full threat model.

## Running Tests & Building

### 1. Run Python Security & Engine Tests
```bash
pytest -q tests/test_mobile_security.py
```

### 2. Build Android APK
Open `android/` in Android Studio (JDK 17, Android SDK 35) or build via Gradle:
```bash
cd android
./gradlew assembleDebug
```

## License & Attribution
MIT License. Built on [Microsoft FreeHand](https://github.com/microsoft/FreeHand) (MIT). See `LICENSE` and `THIRD_PARTY_NOTICES.md`.
