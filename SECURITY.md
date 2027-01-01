# Security Policy

## Protected Assets

This project protects three independent assets, using separate secrets and, where encryption applies, separate keys:

| Asset | Mechanism | Module |
|---|---|---|
| Garmin OAuth token | AES-256-GCM + Windows Credential Manager | `garmin_security.py` |
| Garmin Personal API key (optional, variant B) | AES-256-GCM + Windows Credential Manager (own entry, own key) | `garmin_personal_key.py` |
| Mirror archive (`mirror.gla`) | PBKDF2 master key → HKDF section keys → AES-256-GCM per section + HMAC-SHA256 header | `garmin_container.py` |

Additionally, the quality index (`quality_log.json`) is protected by a SHA-256 integrity checksum with automatic restore. See [Data Integrity](#data-integrity) below.

No data is sent to any server operated by this project. There is no telemetry and no cloud storage.
The app connects to external services only as described in [Network Connections](#network-connections).

---

## Token Security

The Garmin OAuth token grants access to your Garmin Connect account and is treated accordingly.

- Encrypted with **AES-256-GCM** before being written to disk
- Encryption key derived via **PBKDF2-HMAC-SHA256** (600,000 iterations — current OWASP recommendation)
- Encryption key stored in **Windows Credential Manager** — never on disk in plaintext
- A fresh random salt on every save — same key produces different ciphertext each time
- Tampered token files are detected on load (authenticated encryption)
- The token is written atomically (a temporary file, then a swap): an interrupted save leaves the stored token untouched
- A login with a saved token hands the token to the Garmin library from memory — no plaintext token file or folder is created (v1.7.8.3). Only the first SSO login lets the library write a temporary plaintext file, which is removed as soon as the token is encrypted. The token that the library renews on its own is saved encrypted again (v1.7.8.3); after an SSO login a renewal in the same session can leave the library's plaintext file until the next login removes it

| Threat | Protected? |
|---|---|
| Token file in cloud sync / accidental upload | ✅ Yes |
| Token file copied from disk without WCM access | ✅ Yes |
| Tampered token file | ✅ Yes — detected on load |
| Attacker with full Windows account access | ❌ No — system-level boundary |

### Token Event Log (v1.6.5.2, extended v1.6.5.7.1)

`garmin_token_log.json` records when and why a token was created, reused,
renewed and saved (`refreshed`, v1.7.8.3) or invalidated (timestamp, event/trigger type, app version, which of the app's
entry points triggered it, exception type name, a truncated error string) —
introduced to measure actual token lifetime instead of guessing it. Routine
reuse (`valid`/`token_reused`, v1.6.5.7.1) carries no exception type or
error string, since no error occurred. This file is **not encrypted and not
a protected asset** in the sense of the table above, by design: it contains
no credentials, no token content, and no data that grants account access.
Sole write authority: `garmin_security.py`.

---

## Personal API Key

The optional Personal API path (v1.7.9.x) reaches Garmin through Garmin's official Personal API with a key that you create at Garmin. Since v1.7.9.7 the app starts it in variant B, which is published as separate release files (`_personal_API` in the name) since v1.7.9.8: the Settings tab has a key entry, **Sync Garmin**, the daily sync and the Force-Refetch fetch through the Personal API, and a lock keeps two Personal runs apart. This section describes how the key is handled.

- Encrypted with **AES-256-GCM** into its own file, `personal_key.enc`, in the log folder
- The encryption key is derived with the same PBKDF2 routine as the token, from a random secret that is kept in **Windows Credential Manager** under its own entry (`personal_api_enc_key`) — never on disk in plaintext, and never shared with the token's secret
- There is no silent fallback to plaintext: if the key cannot be encrypted or the secret cannot be saved, nothing is stored
- The file is written atomically (a temporary file, then a swap)
- An optional expiry date is stored with the key; the app warns when it is 7 days away or less
- The key is never part of the Mirror container or of a backup (both collect named files only, and a test pins this)
- The key and the token it is exchanged for are registered for log masking: a log line shows a placeholder instead (`[PERSONAL_API_KEY]` for the key). Error texts are fixed texts; they never contain the key, the token, a URL, a response body or the message of a foreign exception
- The token is exchanged once per run (it is valid for 24 hours) and held in memory only; the access module writes no file. A live fetch in variant B ("Update Live", or after a successful sync) is a run of its own with its own token
- The key entry of the app takes the key from a password field and empties the field at once; the status line shows only whether a key is stored and its expiry date; a message names the type of an error and never its text. Saving, removing and testing do nothing while a sync runs. If the key store cannot be read, the key is neither removed nor replaced
- While the Personal access is open, the key is in the memory of the app process (a Python string cannot be wiped), the same as the password in variant A

| Threat | Protected? |
|---|---|
| Key file copied from disk without Credential Manager access | ✅ Yes |
| Tampered key file | ✅ Yes — detected on load |
| Key in a log line | ⚠️ Partial — masked in log handlers that carry the filter; not in `print()`, direct writes to a stream, unhandled tracebacks or a handler attached to the root logger after the key was registered |
| Attacker with full Windows account access | ❌ No — system-level boundary |

---

## Container Security

The Mirror feature packs the entire local archive into a single encrypted file (`mirror.gla`). This file is designed to be safe to store on untrusted media (USB drive, cloud sync folder, network share) without exposing any health data.

The container includes ten sections: the **quality index** (`quality_log`), **raw**, **summary**, **context**, **source** (unmodified API responses), **bulk** and **bulk_source** (the Garmin export silo), **diary**, and — since v1.7.9.5 — **personal** and **personal_source** (the Personal API store, when one exists). Each section is independently encrypted. The Personal API key file is not part of any section, and in the two Personal sections only the day files and the counter file of the store are packed (a stray file in those folders is left out).

The container uses a layered key design:

1. **Master key** — derived from the container password via PBKDF2-HMAC-SHA256
2. **Per-section keys** — derived from the master key via HKDF, one key per section. Compromising one section key does not affect others.
3. **Encryption** — AES-256-GCM per section. Each section is independently encrypted with a fresh nonce.
4. **Header authentication** — HMAC-SHA256 over the container header, verified before any decryption attempt. A manipulated header is detected immediately.

| Threat | Protected? |
|---|---|
| Container file copied from disk or cloud | ✅ Yes — useless without the password |
| Container file partially modified or corrupted | ✅ Yes — HMAC verification fails on open |
| Section-level tampering | ✅ Yes — AES-GCM authentication tag fails |
| Attacker with the container password | ❌ No — password is the trust boundary |
| Brute-force of a weak password | ⚠️ Partial — PBKDF2 with 600k iterations slows attacks; a strong password is the user's responsibility |

The container password is not stored anywhere by the application. It must be entered on each Mirror or Import operation.

### Plaintext Archive & Cloud Folders

The protections above cover the Garmin OAuth token, the Personal API key and the Mirror container. The main archive itself — `raw/`, `summary/`, and `context_data/` — is **not encrypted**. This is a deliberate design choice (see [MINDSET.md](docs/MINDSET.md) for the "Open Archive over At-Rest Encryption" reasoning), but it has a practical consequence: if `garmin_data/` is placed inside a cloud sync folder (OneDrive, Dropbox, Google Drive, etc.), that sync client will upload your unencrypted health data automatically — this project has no way to detect or prevent that.

The same applies to data derived from the archive, all stored unencrypted under your base folder:

- `chats/` — saved Chat conversations. With live MCP tool-calling as the data source they contain the health data the model asked for. The API key is not stored in these files.
- `sqlite/mcp_cache.db` — a rebuildable, directly queryable copy of archive data (used by the MCP server and the Export Layer).
- Export Layer output (JSON, CSV, InfluxDB Line Protocol) — written wherever you point it.
- `dashboards/doctor-report/` — the Health Summary PDFs. They hold health figures and any notes you typed into the dialog.

None of these are part of the Mirror container; keep them outside cloud-synced folders as well.

The Personal API store (`garmin_data/personal/`) and its backup (`garmin_data/backup/personal/`) are stored unencrypted like `raw/`. Unlike the items above, the Mirror container does carry the Personal store, encrypted. The safety copies of a Personal Force-Refetch (`garmin_data/backup/force_refetch/personal/`, built in v1.7.9.6, started from the app in variant B since v1.7.9.7) are unencrypted like the other backups and are not part of the container.

If you need cloud storage or off-device backup, use the Mirror feature instead: it packs the entire archive into a single encrypted `.gla` file, which is safe to sync, as described above. For the live working archive, keep `garmin_data/` outside any cloud-synced folder, or accept the plaintext-in-cloud trade-off knowingly.

---

## Data Integrity

The quality index (`quality_log.json`) is the authoritative record of which days are archived and at what quality level. Corruption or silent modification would make the archive unreliable.

- A **SHA-256 checksum** is computed over stable core fields on every save
- The checksum is verified on every load
- A mismatch triggers **automatic restore** from the most recent monthly backup
- The corrupted file is preserved in `backup/autorestore/` before overwrite, for inspection

This is an integrity mechanism, not a confidentiality one — `quality_log.json` is not encrypted.

---

## Cloud LLM Chat (optional)

The Chat tab can use a local model (Ollama or Magnitude) or, optionally, a cloud provider (Anthropic or OpenAI). The cloud backend stays off until you select it and save an API key.

- The API key is stored in Windows Credential Manager, one entry per provider. It is not encrypted a second time and is not written into saved chats.
- With the cloud backend, your messages and the archive data used to answer them (live MCP query results or the daily summary, depending on the data source) are sent to the provider's API.
- Local Ollama models never leave your machine. If you select an Ollama cloud model (names ending in `-cloud`), Ollama sends your prompts to its own servers; GLA lists these like any other installed model.
- Magnitude (v1.7.9.13) is reached on `127.0.0.1:10100`, never through a proxy; the model list comes from the command `magnitude models list`. Magnitude itself can be configured with remote endpoints. GLA lists only models installed on this computer and sends nothing for any other model id. It does not check how Magnitude itself is configured.
- What a provider does with this data is governed by its own terms. See the AI disclaimer in the [README](README.md#project-status--disclaimer).

---

## MCP Server

The MCP server is optional and does not start with the app. It starts when you start it from the MCP tab or the Chat tab, when you run it yourself (`mcp_server.exe` or `Starte_MCP_Server.bat`), or when an MCP client that you configured starts it with `--stdio`. In `--stdio` mode no port is opened; the client that started it can call the same tools and read the archive, and the app's Stop button does not end it. The port and host statements below apply to the HTTP mode.

- It binds to `127.0.0.1` only (default port 8756); the host is not configurable.
- **It has no authentication.** Any program on the same machine that can reach that port can call its tools and read the archive. The tools are read-only queries, plus `refresh_cache`, which rebuilds the local cache.
- "Extra allowed hosts" (off by default, for clients in Docker via `host.docker.internal`) widens the host allow-list. The server still binds to `127.0.0.1`.

| Threat | Protected? |
|---|---|
| Web page in your browser calling the server | ✅ Yes — host/origin allow-list |
| Another computer on the network | ✅ Yes — bound to `127.0.0.1` |
| Another program on your machine querying the archive | ❌ No — no authentication; stop the server when you are not using it |

---

## Self-Update

The Windows builds can update themselves from GitHub Releases (a variant A build only from the variant A files, a variant B build only from the variant B files), triggered from the app or — only if you enable "Auto-apply updates in Daily Sync" (off by default) — by the scheduled daily sync.

- The release ZIP is checked against its SHA-256 checksum file, which is an asset of the same release. A release without a checksum file is refused.
- The previous version is kept in a backup folder. An update started from the app rolls back automatically if the new version does not start; the unattended variant does not.
- **Limits:** the checksum detects a corrupted or incomplete download. It does not prove who published the release (it comes from the same channel as the ZIP), and the executables are not code-signed. Update security therefore rests on the security of the maintainer's GitHub account and release workflow. In that workflow the build itself has read access only; a separate job publishes the finished files.

---

## Network Connections

| Connection | When | What is sent |
|---|---|---|
| Garmin Connect | every sync | login and requests for your own data |
| Open-Meteo, Brightsky (DWD) | context sync | coordinates, to fetch weather, pollen and air quality |
| GitHub Releases | update check and self-update | a request for the latest release; the release files are downloaded |
| Garmin Personal API (`personal.connectapi.garmin.com`) | only when a Personal run is started (variant B: Sync Garmin, the daily sync, the Force-Refetch, Update Live) | the Personal API key, once per run, to obtain a token; then requests for your own data |
| Anthropic / OpenAI | only with the Chat tab's cloud backend | see [Cloud LLM Chat](#cloud-llm-chat-optional) |

---

## Reporting a Vulnerability

If you find a security issue — especially anything related to token handling,
credential exposure, container integrity, or the auth flow — please **do not open a public Issue**.

Report privately via GitHub's built-in mechanism:

**[Report a vulnerability (private)](../../security/advisories/new)**

Include:
- What you found
- How to reproduce it (if applicable)
- Which version you were using

I'll respond when time allows. This is a solo project with no SLA —
but auth-related reports will be prioritized.

---

## Out of Scope

- Garmin Connect itself, its API (the Personal API included), or its SSO infrastructure
- Open-Meteo API (weather, air quality, pollen data — no account, no key)
- Brightsky / Deutscher Wetterdienst API (no account, no key)
- Anthropic, OpenAI and Ollama cloud services, if you choose to use them
- GitHub (release hosting)
- Issues caused by modified or self-compiled builds
- General Python or Windows security questions

---

## Supported Versions

Only the latest release on GitHub is actively maintained.
No backport fixes are provided.
