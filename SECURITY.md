# Security Model — Freehand-Mobile (Android)

Freehand-Mobile is designed so that **even if a malicious repository or webpage triggers prompt injection inside the LLM, the `bash` tool cannot silently steal the user's API keys**.

## Threat Model & Defenses

| Attack Vector | Defense in Freehand-Mobile |
|---|---|
| Reading `~/.freehand/auth.json` from `bash` | **Eliminated.** When `FREEHAND_MOBILE_ANDROID=1` or `FREEHAND_MOBILE_VAULT_URL` is active, `auth.py` routes all credential reads/writes to `KeystoreVault.kt` (AES-256-GCM in Android Keystore). Plaintext `auth.json` is never written. |
| Reading `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` from `env` | **Eliminated.** `mobile_sandbox.scrub_sandbox_env()` unconditionally strips `*KEY*`, `*SECRET*`, `*TOKEN*`, `*PASSWORD*`, `*CREDENTIAL*`, `FREEHAND_MOBILE_VAULT_*`, `OPENAI_*`, `ANTHROPIC_*`, `AWS_*`, and `GH_*` from every `bash` and PTY subprocess. |
| Querying the local Keystore broker from `bash` | **Blocked.** The broker binds strictly to `127.0.0.1` with a 256-bit ephemeral boot token verified in constant time. That token is stripped from all child processes, `/proc/*/environ` reads are hard-blocked by `mobile_guard.py`, and `proot` isolates the filesystem. |
| Silent data exfiltration (`curl`, `wget`, `nc`, `git push`) | **Gated.** `mobile_guard.py` intercepts outbound network and remote Git write commands and pauses execution until the user taps **Allow Once**, **Allow for Session**, or **Deny** on the Android approval sheet. |
| Secret leakage into session logs / LLM context | **Redacted.** `mobile_sandbox.redact_secrets()` scrubs both active vault secrets and common provider key formats (`sk-...`, `sk-ant-...`, `AIza...`, `ghp_...`, `AKIA...`) before returning output to the model or writing session journals. |
| WebView / preview XSS stealing session tokens | **Isolated.** `MainActivity.kt` restricts WebView navigation strictly to `127.0.0.1`/`localhost`, disables `allowFileAccess` and mixed content, and keeps `Content-Security-Policy: sandbox` on all previews and downloads. |
| Cloud backup extracting encrypted prefs | **Disabled.** `AndroidManifest.xml` sets `android:allowBackup="false"` and `data_extraction_rules.xml` excludes all files and shared preferences from cloud backup and device transfer. |
