<div align="center">

<br />

<img src="src/freehand/web/favicon.svg" alt="FreeDroid — On-Device AI Coding Agent and Linux Workbench for Android" width="150" height="150" />

<h1>FreeDroid — On-Device AI Coding Agent for Android</h1>

<p>
  <strong>A 100% on-device AI coding agent and Linux workbench for Android—no laptop, no root, and no cloud lock-in.</strong><br />
  Run a real Alpine Linux shell, Python 3.11, and any AI model directly from your phone with hardware-backed Zero-Key-Exposure security.
</p>

<p>
  <a href="https://github.com/ygunasekhar72-ops/FreeDroid/releases/latest"><img src="https://img.shields.io/github/v/release/ygunasekhar72-ops/FreeDroid?style=flat-square&color=6333FF&label=release" alt="Latest Release" /></a>
  <img src="https://img.shields.io/badge/Android-arm64--v8a-3DDC84?style=flat-square&logo=android&logoColor=white" alt="Android arm64-v8a" />
  <img src="https://img.shields.io/badge/runtime-Alpine%20Linux%20%2B%20Python%203.11-0EA5E9?style=flat-square&logo=linux&logoColor=white" alt="Alpine Linux + Python 3.11" />
  <img src="https://img.shields.io/badge/size-19.7%20MB-FF3377?style=flat-square" alt="19.7 MB APK" />
  <br />
  <img src="https://img.shields.io/badge/VirusTotal-0%2F52%20Clean-10B981?style=flat-square&logo=virustotal&logoColor=white" alt="VirusTotal 0/52 Clean" />
  <img src="https://img.shields.io/badge/license-PolyForm%20Noncommercial%20%2F%20MIT%20Base-64748B?style=flat-square" alt="License" />
  <a href="https://github.com/ygunasekhar72-ops/FreeDroid/stargazers"><img src="https://img.shields.io/github/stars/ygunasekhar72-ops/FreeDroid?style=flat-square&color=F59E0B" alt="GitHub Stars" /></a>
</p>

<br />

<p>
  <a href="https://github.com/ygunasekhar72-ops/FreeDroid/releases/latest">
    <img src="https://img.shields.io/badge/DOWNLOAD%20FREEDROID%20APK-v0.2.8-6333FF?style=for-the-badge&logo=android&logoColor=white" alt="Download FreeDroid APK" />
  </a>
</p>

<p>
  <a href="https://github.com/ygunasekhar72-ops/FreeDroid/releases/latest">Download FreeDroid</a>
  &nbsp;&middot;&nbsp;
  <a href="#why-freedroid">Why FreeDroid</a>
  &nbsp;&middot;&nbsp;
  <a href="#built-100-on-mobile-with-freedroid">Built on Mobile</a>
  &nbsp;&middot;&nbsp;
  <a href="#zero-key-exposure-security">Security Architecture</a>
  &nbsp;&middot;&nbsp;
  <a href="#build--test">Build from Source</a>
  &nbsp;&middot;&nbsp;
  <a href="#license--attribution">License</a>
</p>

</div>

---

<h3 align="center" id="built-100-on-mobile-with-freedroid">Built 100% on Android with FreeDroid</h3>
<p align="center">Real 3D WebGL worlds planned, coded, tested, and exported entirely on a phone—no laptop involved. Click either preview to launch live:</p>

<table>
  <tr>
    <td align="center" width="50%">
      <a href="https://ygunasekhar72-ops.github.io/FreeDroid/fuji.html">
        <img src="docs/assets/fuji-preview.jpg" alt="Fuji — A walk in Yamanashi (3D WebGL built on Android in FreeDroid)" width="100%" />
      </a>
      <br />
      <strong><a href="https://ygunasekhar72-ops.github.io/FreeDroid/fuji.html">▶ Launch Fuji — A walk in Yamanashi</a></strong>
      <br />
      <sub>6 Yamanashi stops, rowing boat, drivable van, wind &amp; chime physics · <a href="docs/fuji.html">Offline HTML</a></sub>
    </td>
    <td align="center" width="50%">
      <a href="https://ygunasekhar72-ops.github.io/FreeDroid/rive-gauche.html">
        <img src="docs/assets/rive-gauche-preview.jpg" alt="Paris · Rive Gauche (3D WebGL built on Android in FreeDroid)" width="100%" />
      </a>
      <br />
      <strong><a href="https://ygunasekhar72-ops.github.io/FreeDroid/rive-gauche.html">▶ Launch Paris · Rive Gauche (3D)</a></strong>
      <br />
      <sub>Left Bank, Luxembourg Gardens, 4 enterable interiors &amp; photo quests · <a href="docs/rive-gauche.html">Offline HTML</a></sub>
    </td>
  </tr>
</table>

---

> [!NOTE]
> **FreeDroid** is an independent, Android-only mobile port built on the open-source [Microsoft FreeHand](https://github.com/microsoft/FreeHand) engine (MIT License). It is not affiliated with, sponsored by, or endorsed by Microsoft Corporation.

## Why FreeDroid

| Capability | What Runs On Your Phone |
| :--- | :--- |
| **On-Device Linux & Python** | Bundled **Python 3.11** (Chaquopy) + unprivileged **Alpine Linux PRoot** sandbox so `bash`, `git`, package installs, and local dev servers run natively on Android. |
| **Zero-Key-Exposure Vault** | API keys and OAuth tokens are encrypted at rest with **AES-256-GCM** in Android Keystore—never written as plaintext `auth.json` and completely unreachable from `bash`. |
| **Any AI Provider** | Bring your own model: **OpenAI Responses API** (with live WebSocket `response.steer`), **Anthropic Claude**, **Google Gemini / Vertex**, **GitHub Copilot**, **Azure / Bedrock**, or local OpenAI-compatible gateways. |
| **Mobile-Polished Workbench** | Faithful FreeHand agent harness with plain-English `bash` progress, editable `transcript.json`, live token/cost/time meter, and a Termux-style Terminal Extra-Keys bar (`ESC`, `TAB`, sticky `CTRL`, arrows, pipes, `PASTE`). |
| **True Background Execution** | Start a coding task and switch freely to Instagram, Netflix, or any other app—the Foreground Service + smart `WakeLock` keeps your agent running uninterrupted and sends a tap-to-open notification the moment it finishes. |

## What's New in v0.2.8

- **Clean ChatGPT Account Switching & Replacement** — Signing in with another ChatGPT account now sends `prompt=login` with a fresh client registration so OpenAI shows its login page instead of auto-continuing the old account, cleanly replaces the previous ChatGPT account without duplicating connections or breaking the Model list, and adds a **Switch account** button directly on the ChatGPT connection card.

## What's New in v0.2.7

- **Built-In Mandatory Game Quality Skill Pack (`freedroid-game-quality`)** — Bundles the complete 17-file FreeDroid Photorealism & Game Quality Master Skill Pack (`SKILL.md` + 16 domain reference guides covering PBR/lighting, shaders, assets, worlds, water, atmosphere, physics, animation, living worlds, mobile performance, diagnostics, and quality gates) directly into the harness.
- **Always-On Enforcement & PRoot Mount** — Mounted read-only inside Alpine PRoot at `/opt/freedroid-skills/core/freedroid-game-quality/` and enforced in both `<context>` and the system prompt so the agent must read `SKILL.md` and relevant `references/*.md` guides before planning or writing code on any game topic.

## What's New in v0.2.6

Everything lives under a unified, live-reactive **Settings → Extensions** and **Settings → MCP servers** experience, keeping the base APK at **~19.7 MB** (`arm64-v8a`) with zero dangerous storage permissions (Google Play Protect clean) and full Zero-Key-Exposure security:

| Capability | What It Adds |
| :--- | :--- |
| **Smart Video, Audio & ZIP Uploads** | Attach `.mp4`/`.mov`/`.webm` videos (up to 100 MB) and `.zip`/binary files directly from `+`: Android hardware extracts timeline keyframes (attached as real vision frames for every model) + `audio.wav` with automatic speech transcription and an offline acoustic sound timeline, while `.zip` archives auto-extract safely with zip-slip/symlink guards. |
| **Unified Multi-Provider Model Picker** | Every chat (new or existing) merges **Recent** and **All models** across all configured providers with live mid-chat switching and automatic Settings sync. |
| **Android-Native MCP System** | Native in-process JSON-RPC 2.0 transport for built-in servers (`nedo`) plus seamless `freehand mcp list\|tools\|call` execution directly from `bash` on Android—supporting built-in, HTTP, and hardened stdio MCP servers with full secret redaction. |
| **Unified Extensions & Live Installer** | 1-click Quick Setup, live background install progress with streaming logs, automatic app-to-device storage offload, and 4 feature flags (`Android Folder Access` enabled by default). |
| **Advanced Terminal Mode** | Desktop-level Alpine PRoot `/bin/bash`, toolpack `PATH` binds, 300s default command timeout, and 256 KB PTY paste support. |
| **Android Folder Access (SAF)** | On-by-default Storage Access Framework (`/mnt/android`) with zero `MANAGE_EXTERNAL_STORAGE` or legacy storage permissions and hard blocks on `/data/data/`, `shared_prefs`, `keystore`, and `auth.json`. |
| **3D & Game Builder Skills** | 3 built-in 3D/game `SKILL.md` playbooks plus a pure-Python `freehand.tools.mesh3d` binary `.glb` / `.obj` generator. |
| **Dual-Engine NeDO Physics** | 1-click unmodified `zhojyu/nedo` repo setup, 100% offline phone CPU XPBD cloth/flag/cape simulator (`simulation.json` + `.glb`), and an optional HTTPS worker bridge for Google Colab/cloud CUDA GPUs. |


## Zero-Key-Exposure Security

Unlike desktop agents where `bash` runs under the same user that owns plaintext API keys, FreeDroid physically separates credentials from shell execution on-device:

```mermaid
flowchart LR
    UI["Mobile UI & Agent Harness"] --> Vault["Android Keystore Vault<br/>(AES-256-GCM · No Plaintext auth.json)"]
    UI --> Sandbox["Alpine Linux PRoot Sandbox<br/>(Scrubbed Env · No API Keys)"]
    Sandbox --> Guard["Path Guards & Secret Redactor<br/>([REDACTED_SECRET])"]
    Guard --> UI
```

1. **Hardware-Backed Vault (`KeystoreVault.kt` + `mobile_vault.py`):** Keys stay encrypted inside Android Keystore with Android cloud backup disabled.
2. **Scrubbed Execution Environment (`ProotSandboxManager.kt` + `mobile_sandbox.py`):** Every `bash` command, hook, MCP stdio server, and PTY strips `*KEY*`, `*SECRET*`, `*TOKEN*`, and `FREEHAND_MOBILE_VAULT_*` before launch.
3. **Hard Path Guards & Output Redaction:** App-private paths (`/data/data/`, `auth.json`, `/proc/*/environ`) are blocked, and any known secret pattern printed by a command is scrubbed to `[REDACTED_SECRET]` before reaching the model context or session log.

Read the full threat model in **[SECURITY.md](SECURITY.md)**.

## Install FreeDroid APK on Android

1. Download the latest signed **`FreeDroid-v0.2.8-release.apk`** (`arm64-v8a`, ~19.6 MB) from **[GitHub Releases](https://github.com/ygunasekhar72-ops/FreeDroid/releases/latest)**.
2. Open the APK on your Android phone (Android 10+ / `arm64-v8a`) and allow installation from your browser or Files app.
3. Launch **FreeDroid**, add your preferred AI provider (**ChatGPT / OpenAI**, **Anthropic Claude**, **Google Gemini**, **GitHub Copilot**, or any **Custom OpenAI-compatible endpoint**), and start building directly on your phone.

## Frequently Asked Questions

- **Does FreeDroid require root or a laptop?** No. FreeDroid bundles Python 3.11 and an unprivileged Alpine Linux PRoot sandbox that runs 100% locally on stock Android phones.
- **Can FreeDroid run AI coding tasks in the background?** Yes. Start a task and switch to other apps—FreeDroid's Foreground Service keeps the agent running and notifies you when it finishes.
- **Are my API keys safe from terminal commands?** Yes. Keys live in Android Keystore (AES-256-GCM) and are scrubbed from every `bash` command, PTY terminal, and MCP server environment.

## Support This Project

FreeDroid was built out of a simple belief: **you shouldn't need an expensive laptop or a cloud IDE to build and ship real software—your phone should be enough.**

**Give us a star only if you genuinely love this project.** We don't want empty numbers—we want real builders who believe in coding from anywhere. Every single star tells us this matters and motivates us to keep pushing FreeDroid further, faster, and smarter in future releases.

## Build & Test

<details>
<summary><strong>Click to expand test & Android release build commands</strong></summary>

### 1. Run Python Security, Launch-Readiness & Stress Tests
```bash
PYTHONPATH=src:tests python3 -m pytest -v tests/
PYTHONPATH=src:tests python3 tests/stress_test.py
```

### 2. Build Signed Android APK
Open `android/` in Android Studio (JDK 17, Android SDK 35, Python 3.11) or run via Gradle:
```bash
cd android
./gradlew assembleRelease
```

</details>

## License & Attribution

- **FreeDroid Android App, Mobile Security Layer & Branding:** `Copyright (c) 2026 Y Guna Sekhar` — licensed under **[PolyForm Noncommercial 1.0.0](https://polyformproject.org/licenses/noncommercial/1.0.0/)** (FreeDroid name & logo: All Rights Reserved). Commercial use, repackaging, or rebranding without written permission is prohibited. See [LICENSE-FREEDROID.md](LICENSE-FREEDROID.md).
- **Upstream Microsoft FreeHand (`src/freehand/`):** Remains under the **MIT License** (`Copyright (c) Microsoft Corporation`). See [LICENSE](LICENSE).
- **Third-Party Notices (PRoot GPL-2.0, Alpine Linux, Chaquopy, etc.):** See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). All license notices are also bundled inside the APK under `assets/licenses/`.
