# FreeDroid

**FreeDroid** is an open-source, Android-only, 100% on-device AI coding agent and mobile workbench built from [Microsoft FreeHand](https://github.com/microsoft/FreeHand), engineered with **Zero-Key-Exposure** isolation so prompt-injected `bash` commands cannot read or exfiltrate your API keys.

> **Notice:** FreeDroid is an unofficial, independent Android port based on Microsoft FreeHand (MIT License). It is not affiliated with, sponsored by, or endorsed by Microsoft Corporation.

## Support This Project

FreeDroid was built out of a simple belief: you shouldn't need an expensive laptop or a cloud IDE to build and ship real software—your phone should be enough.

**Give us a star only if you genuinely love this project.** We don't want empty numbers—we want real builders who believe in coding from anywhere. Every single star tells us this matters and motivates us to keep pushing FreeDroid further, faster, and smarter in future releases.

## Download

Grab the latest signed `arm64-v8a` APK from [GitHub Releases](https://github.com/ygunasekhar72-ops/FreeDroid/releases/latest).

## Features

- **Faithful FreeHand Workbench:** Minimalist harness, single `bash` tool with plain-English progress descriptions, self-editable conversation transcript (`transcript.json`), and live token/cost/time meter.
- **Multi-Provider & Real-Time Steering:** OpenAI Responses API (including WebSocket `response.steer` mid-turn steering), Anthropic Messages, OpenAI-compatible gateways/local servers, GitHub Copilot, Vertex, and Azure/Bedrock.
- **On-Device Linux Environment:** Bundled Python 3.11 runtime (Chaquopy) + unprivileged Alpine Linux PRoot sandbox so `git`, `sh`, package installs, and local dev servers run directly on your phone without root.
- **Mobile-Polished UI:** Clean FreeHand interface adapted for touch screens, responsive Settings & Models configuration, native Android Back handling, hardware-accelerated WebView, external browser handoff for OAuth & local dev previews, and a Foreground Service for long-running turns.

## Zero-Key-Exposure Security Architecture

Unlike desktop workflows where `bash` runs as the same user that owns plaintext API keys, FreeDroid splits credentials from shell execution on-device:

1. **Android Keystore Vault (`KeystoreVault.kt` + `mobile_vault.py`):** API keys and OAuth tokens are encrypted at rest with AES-256-GCM in Android Keystore. Plaintext `auth.json` is never written to disk, and Android cloud backup is disabled.
2. **Isolated `bash` & PTY Sandbox (`ProotSandboxManager.kt` + `mobile_sandbox.py`):** Every `bash` command, hook, MCP stdio server, and PTY runs with a scrubbed environment (`*KEY*`, `*SECRET*`, `*TOKEN*`, `FREEHAND_MOBILE_VAULT_*` stripped) inside an isolated Alpine PRoot rootfs.
3. **Hard Path Guards & Output Secret Redaction:** Sensitive app-private paths (`/data/data/`, `auth.json`, `/proc/*/environ`) are blocked, and any known key pattern printed by a command is automatically redacted to `[REDACTED_SECRET]` before entering the model context or session journal.

See [SECURITY.md](SECURITY.md) for the full threat model.

## Running Tests & Building

### 1. Run Python Security, Launch-Readiness & Stress Tests
```bash
PYTHONPATH=src:tests python3 -m pytest -v tests/test_mobile_security.py tests/test_all_features.py tests/test_launch_readiness.py
PYTHONPATH=src:tests python3 tests/stress_test.py
```

### 2. Build Android APK
Open `android/` in Android Studio (JDK 17, Android SDK 35, Python 3.11) or build via Gradle:
```bash
cd android
./gradlew assembleRelease
```

## License & Attribution

- **Original FreeDroid Android app, mobile security layer & branding:** `Copyright (c) 2026 Y Guna Sekhar` — licensed under [PolyForm Noncommercial 1.0.0](https://polyformproject.org/licenses/noncommercial/1.0.0/) (FreeDroid name & logo: All Rights Reserved). Commercial use, repackaging, or rebranding without written permission is prohibited. See [LICENSE-FREEDROID.md](LICENSE-FREEDROID.md).
- **Upstream Microsoft FreeHand (`src/freehand/`):** Remains under the **MIT License** (`Copyright (c) Microsoft Corporation`). See [LICENSE](LICENSE).
- **Third-Party Notices (PRoot GPL-2.0, Alpine Linux, Chaquopy, etc.):** See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). All license notices are also bundled inside the APK under `assets/licenses/`.
