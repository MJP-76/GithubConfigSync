# Changelog

## Latest Releases

## 1.7.14

- **Dark theme** — follows the device by default; **Theme** in the header picks Auto, Light or Dark and saves with the other options (`theme`), so it survives a reload and an add-on restart. Also settable from the add-on's Configuration tab.
- **No more half-dark page** — `color-scheme: light dark` used to flip inputs and scrollbars while the page stayed light, because Home Assistant's theme variables do not reach an ingress iframe. Both palettes are explicit now, and the theme is applied before first paint.
- **Auto is the device preference** — HA does not pass its own selected theme into the add-on's ingress page, so it cannot be followed directly.

## 1.7.13

- **JSON credentials no longer bypass the content check** — `"password": "hunter2"` was missed because a quote sits between key and colon; `access_token` and `refresh_token` were missed because `_` breaks the word boundary. With `/addon_configs` a default folder, this could ship credentials under default settings.
- **`.gitignore` rules match again after the layout change** — anchored patterns stopped covering `config/...`; both spellings are tried now.
- **The dry-run plan says when it is truncating** — lists were capped at 50 while counts were complete, so 70 upserts showed 50 names. Now `… and N more not shown`.
- **A scrubbed esphome file is no longer blocked for containing the word `password`** — `password: !secret x` is a reference, not a value. A real credential elsewhere in the file still blocks it.
- **Documented** that `safe_config_paths` cannot reach `.storage`, and why.

## 1.7.12

- **A dry run no longer writes state.** Clean Repo rewrote the scan baseline and could write the repository marker while previewing, so the next real sync agreed with its own preview instead of with the repository. The scheduler had the same shape. Every baseline write is now guarded or documented as forcing live, and a test audits it.
- **The custom component's duplicate ignore list is removed.** It had no consumer, but the tests imported and asserted on it — validating a constant nothing reads while the add-on's own lists went untested. Those assertions now exercise `is_ignored()` directly.
- **Documentation aligned** across README, PROJECT, project-guide and both changelogs; version blocks were five versions apart.

## 1.7.11

- **A selection mode with nothing selected now refuses instead of reporting success.** It used to return `Sync completed. Upserted 0, deleted 0` — identical to a healthy sync with nothing to do. It now fails with `Refusing to sync: nothing is selected`, in live and dry run alike. **Visible change:** anyone whose selection was silently empty gets a failure where they used to get a success.
- **Blacklist can actually sync `addon_configs`.** Its path was gated on a flag derived from whether you ticked it, which a blacklist user rightly never does, so the root was walked and then dropped. The path is now unconditional like every other mount. Files under `/addon_configs/` may appear after updating if you use Blacklist.
- **Blacklist's help no longer mentions selecting** — the picker is hidden in that mode. The carry-over behaviour is unchanged.
- Fixed an intermittent test failure.

## 1.7.10

**Stable.** Refactors Blacklist to comply with community best practice.

- **Blacklist is now first in the list and the default** — the only mode that works with zero configuration, so a fresh install syncs instead of reporting success while syncing nothing.
- **Blacklist's default folders refactored to comply with best practice:** it walks `/config` and `/addon_configs` only. `/media`, `/share`, `/ssl` and `/backup` are opt-in, joined if you select them — matching how the community versions a Home Assistant configuration, where anything outside the config directory is deliberately not tracked.
- **⚠️ Breaking for existing Blacklist users:** those four mounts stop syncing until selected. Nothing is deleted — they leave scope and remain in the repository — but they stop updating.
- A note under Mode states that a mode change affects the next sync only and never removes what is already in the repository or its history.

## 1.7.9

- **The Layout dropdown is gone; the migration tick box replaces it**, sitting beside Mode in the main settings rather than in the Danger Zone. Both answered "where do files land?", and only one of them could be right.
- **Ticking now sets the layout to `prefixed`** — removing the last way to choose `flat` would otherwise have left the tick box refusing with nothing left to change.
- **An un-ticked save leaves your stored layout alone**, so a plain settings save can never flip it behind your back. The option itself still reads, stores and defaults to `prefixed`.

## 1.7.8

- **An idle sync no longer commits.** The repository marker was written unconditionally, and GitHub's contents API creates a commit whether or not the bytes differ — so a sync that upserted and deleted nothing still produced a `sync: add repo marker` commit. The marker is now compared first and written only when it differs.

## 1.7.7

- **New: one-shot "Migrate from flat layout to structured" tick box.** Tick it and the next sync clears the repository root of everything that now lives under `config/`, in that sync's single commit, keeping this add-on's own marker, `README.md` and `repository.yaml`. It then writes `.github-config-sync-migrated.json` to the repository root and greys itself out permanently. Requires Layout to be `prefixed`.

- **The Layout dropdown has never worked.** `repo_layout` was missing from the options the UI posts and options are replaced wholesale on save, so the choice was erased immediately and the layout reverted to the `prefixed` default. A payload without the key now keeps what is stored.

- **The migration reads the repository rather than the scan baseline.** A baseline only holds what a previous sync recorded, so after a run that scanned nothing every operation reading it returned an empty plan while appearing to succeed — which is why normal sync, Clean Repo and Migrate Layout were all no-ops.
- **The `Migrate Layout` button is gone.** The tick box supersedes it, and by 1.7.7 it had become a silent no-op: it read the scan baseline, and after a run that scanned nothing the baseline held no root paths at all, so it reported success while moving nothing. Its whole job now belongs to the tick box, which reads the repository instead.

## 1.7.6

Fixes the Sync button, which was reporting success without syncing anything.

- **Manual sync ignored your selection.** It re-created its config from a field list copied from a much older version and dropped `sync_paths`, `safe_config_paths`, `security_override_all_filters` and `repo_layout`. Whitelist with an empty selection scans nothing, so every manual sync returned "Sync completed" for a run that touched no files - while the scheduled sync, which does not rebuild, kept working.

- **Clean Upload had the same bug and is worse for it:** it forces `dry_run` off while dropping `repo_layout`, so a flat repository would have staged files under `config/` beside the originals.

- Both rebuilds are gone, pinned by a structural test, an endpoint test, and a regression test that posts to the endpoint the Sync button actually calls.

**Upgrading from 1.7.1 or earlier:** tick **Migrate from flat layout to structured** and sync once to move onto the `prefixed` layout, or set `repo_layout: flat` in the add-on's options file to keep files at the root.

## 1.7.5

Fixes the cause of a sync that hangs while reporting itself as running.

- **One client's rate limit could stall every other client.** The backoff state was module-global, so any request that drew a rate limit made *every* GitHub client in the process wait on it, including clients that had hit no limit of their own and could not clear it.

- **In practice the add-on was stalling itself.** Its update check runs unauthenticated, because it reads the add-on's public repository and cannot use your token, and unauthenticated requests share GitHub's much smaller 60/hour per-IP budget. When that was spent, the update check opened a backoff of roughly half an hour and authenticated syncs queued behind it, reporting "running" while waiting on a limit they had not hit.

- The backoff state now belongs to each client, and the update check gives up on a rate limit rather than sleeping through one. Syncs that hit a real limit still back off and retry exactly as before.

## 1.7.4

Fixes 1.7.3's own logging, which never reached the log.

- **The sync lifecycle lines added in 1.7.3 were discarded.** The app configured no logging at all, so Python's fallback handler dropped everything below WARNING - including the new start and finish lines. A sync that ran cleanly was indistinguishable in the log from one that never started, which is the exact ambiguity 1.7.3 was meant to remove.

## 1.7.3

Fixes a sync that reports itself as running and then does nothing.

- **The rate-limit gate outlived the sync that opened it.** It was module-global and cleared only as time passed over; a cancelled or failed sync left it open, and the next run - a manual one especially - sat waiting on it, reporting "running" while making no requests at all. Only a restart cleared it. Every sync now clears the gate when it ends, however it ends.
- **A rate limit that does not clear fails instead of retrying forever.** The request loop had no ceiling, so a permanently refused request retried for hours with no error and no explanation. It now honours the wait GitHub asks for, three times, then raises.
- **GitHub's explanation is logged and kept in the error**, so an exhausted quota can be told apart from a token that cannot reach the repository.
- **Waiters are no longer released in lockstep.** They fired simultaneously, which draws a secondary rate limit that re-arms the gate, so the backoff could never converge.
- **Syncs are logged.** There were no log calls in the sync engine or server at all, so a sync starting, running, succeeding or failing produced no output. Start, outcome, counts and duration are now recorded.

## 1.7.2

Prefixed repository layout, a size cap, and selection by picking only.

- **The config directory now syncs to `config/` inside the repository**, so it no longer shares a namespace with the add-on's own files. Mounts keep their existing names. Prefixed is the default; `flat` remains available. Upgrading does not move anything - **Migrate Layout** in the Danger Zone does, after a dry run showing exactly what will move.
- **Files over 50 MB are skipped and listed by name** instead of failing the entire run with a 422, and are protected from Clean Repo deletion.
- **The free-text path box is removed.** Every file is reachable from the tree, which cannot be mistyped; `safe_config_paths` remains for globs.
- **A sync is now one commit instead of one per file.** Per-file commits cost three API calls a file, so a 224-file repository needed over 600 calls - enough to trip the rate limiter and, if a run failed partway, leave the repository in a state matching no plan the user had seen. Staging blobs and writing one tree, commit and ref update makes it N+3 and the run atomic. Deletes are staged in the same commit, a concurrent push is no longer overwritten, and the executable bit is preserved.

## 1.7.1

Fixes three bugs reported in [#44](https://github.com/MJP-76/GithubConfigSync/issues/44). This replaces 1.7.0, which is withdrawn.

- **Fix: changing the selection no longer deletes files from the repository.** Deletion was computed as "in the previous scan but not this one", which cannot tell a file removed from disk from a file the current selection no longer covers. Narrowing a selection therefore reclassified everything outside it as deleted and removed it. Out of scope now means leave alone: a previously synced path is removed only when it is genuinely absent from disk. **Clean Repo is unchanged** - it is an explicitly destructive action and keeps removing everything the scan does not cover.
- **Fix: dry run no longer writes the scan baseline.** The preview was persisting the very index the next sync diffs against, so the two stopped agreeing about what would change.
- **Fix: `/config` now selects the config root.** It normalised to the literal folder `config` and matched none of the keys it was meant to cover, so it silently synced nothing.

## 1.7.0

First stable release of the sync selection rework, consolidating the 1.6.16-1.6.21 pre-releases.

### Sync Selection

Mount points, recommended `.gitignore` entries and dry run are now one section, and its options follow the mode.

| Mode | What you pick | Security checks |
|---|---|---|
| **Whitelist** | files and folders you select - nothing selected syncs nothing | on |
| **Blacklist** | the default folders | on |
| **Override** | files and folders you select | **off** |

- **The sync picker replaces the drill-down browser.** Folders expand and collapse in place, mount points are browsable, and every row can be selected wholesale or individually. A path or glob can also be typed directly.
- **The mount tick boxes are gone.** The picker is now the single selector; `include_*` is derived from the selection on save.
- **Breaking:** the built-in `esphome/*.yaml` / `zigbee2mqtt/*.yaml` allowlist is removed. It bypassed the security checks in every mode, which contradicted what the modes are for. To sync credential-bearing config, select it under **Override**.
- The Danger Zone's security override moved to the mode dropdown; the card now points there and keeps its destructive operations.

### Security

- **The runtime floor is absolute.** Databases, WAL/SHM, logs, lockfiles, caches, `.storage`, `.git` and `node_modules` are excluded in every mode - no mode can re-enable them, because this add-on syncs configuration rather than backing it up.
- **`.gitignore` always wins**, in every mode.
- `.ssh` was reclassified from runtime to credential, so Override reaches it consistently with `id_rsa`.
- The sensitive-file report covers only paths you selected, so it describes what was blocked rather than everything on disk that looks sensitive.

### Fixes

- Selecting a whole mount in the tree did nothing - `_mount_has_selection` matched only the slash form, so the exact name never counted and the root was never walked.
- Picking paths never saved them: there is no Save button, so the 900ms debounce meant a reload inside that window discarded the pick.
- Rapid selection changes were lost on reload, because a reload cancels any fetch still in flight. Options now flush with `sendBeacon` on `pagehide`/`beforeunload`.
- An unselected `/config` was hashed and then discarded; a mount-only selection used to SHA-256 the whole config tree.
- `/config/www` was walked twice - once as part of `/config`, once as its own root.
- `/api/sync/tree` was bound to a helper rather than the endpoint view, so the picker could not load at all.

### Migration

Existing installs are seeded with the config root so their sync does not silently go quiet, saved mount ticks become explicit selections, and the Danger Zone checkbox becomes Override mode.

## 1.6.15

- **Fix**: Safe config paths were still dropped by the content-based secret scan. ESPHome and Zigbee2MQTT configs embed `password:`/`api_key:` inline, so allowlisted files were excluded despite matching the allowlist. Allowlisted paths now bypass both name and content checks and are no longer reported as sensitive.
- **Fix**: The "Override all security filters" option did not actually bypass hard excludes. The `override` flag was accepted but never applied, so `secrets.yaml`, `*.pem` and similar stayed blocked even with the option enabled. The security override now works as documented.
- **Feature**: Safe config paths are now user-editable via **Settings -> 6. Safe config paths** (new `safe_config_paths` option, one glob per line, case-insensitive, `*` matches across directories). Built-in entries are always active.
- **Hardening**: Runtime artifacts (databases, WAL/SHM, logs, lockfiles, caches, `.storage`, `.git`, `node_modules`) are now a distinct tier that neither the allowlist nor the security override can re-enable.
- **Docs**: Documented the `/config/.gitignore` location and how it interacts with the allowlist.

## 1.6.14

- **Feature**: Add targeted allowlist for safe config paths (esphome/*.yaml, esphome/**/*.yaml, zigbee2mqtt/configuration.yaml, zigbee2mqtt/*.yaml) so ESPHome/Zigbee2MQTT configs bypass sensitive-file heuristics without requiring a global override. Runtime artifacts (DBs/WAL/SHM, logs, locks, caches) remain excluded.

## 1.6.13

- **Feature**: Added a Danger Zone option to override all security filters (hard-excludes, name/content secret detection). When enabled, the sync bypasses security filters; audit trail and private-repo gating groundwork in place. This is strictly opt-in and carries the risks stated in the documentation disclaimer.

## 1.6.12

- **Docs**: Added a Safety & Liability Disclaimer to clarify this is a config sync tool (not a backup), users assume all risks, and the maintainer accepts no responsibility for data loss/credential exposure from using advanced features.

## 1.6.11

- **Chore**: Removed the Stable/Dev version pills from the header and the `repo_versions` payload they read (they only echoed the installed version). The update badge now shows the version: "Up to date: v1.6.x" or "Update available: v1.6.10"

## 1.6.10

- **Chore**: Removed the "Installed / Latest / Latest stable / Available" detail line from the updates section — the panel now shows the status badge plus the "Show pre-release build updates" toggle

## 1.6.9

- **Reliability**: Rate-limit watchdog — `429` and secondary/abuse limits retry until they clear (or the sync is cancelled), honouring `Retry-After`/`X-RateLimit-Reset`, with a shared gate so parallel workers back off as one and the UI shows "waiting" instead of freezing
- **Reliability**: When the core rate-limit budget is nearly exhausted the engine pauses before sending
- **Fix**: "Show pre-release build updates" and sync-mode controls auto-save like every other option (they were missing from the auto-save listener list, so their changes were never persisted on their own)
- **Test**: 429/Retry-After waits, unbounded retries until success, cancel-during-wait, cancel surfaces as a cancelled sync

## 1.6.8

- **Feature**: Update check reports how many new versions exist and names every candidate (pre-releases too when `include_pre_releases` is on) instead of only the newest
- **Safety**: "Clean Repo" is now a diff-clean — it deletes only files that exist remotely but are missing from the local config, with per-file progress and cancel; it never wipes the repository
- **Feature**: New "Reset Repo" action replaces the remote repository with an empty tree on an orphan commit (whole history dropped) and deletes every release and tag; it is a handful of git-data API calls, restores the skeleton, and needs a typed `RESET <repository>` confirmation
- **Safety**: The engine refuses to delete remote files when the local scan found no files
- **Reliability**: Rate-limit backoff capped at 60 s per retry (was 300 s)

## 1.6.7

- **Fix**: Key and certificate material — SSL/TLS keys and certs (`.pem`, `.key`, `.crt`, `.cer`, `.der`, `.p12`, `.pfx`, `.p8`, `.pub`, `.asc`), SSH keys (`id_rsa`, `id_ed25519`, …) and `.ssh/` folders — is hard-excluded from sync in every mode, so private keys can never be uploaded
- **Fix**: Removed bogus `include_ssl` / `include_addon_configs` ignored-directory entries
- **Test**: key/SSH hard-ignore coverage and hash-index exclusion

## 1.6.6

- **Feature**: `sync_mode` is now honored by the sync engine — `whitelist` (default) syncs only the enabled mount points, `blacklist` syncs every mounted path except `.gitignore` patterns. Previously the option was stored but had no effect
- **Test**: whitelist/blacklist root-selection tests

## 1.6.5

- **Fix**: `include_backups` now reads the actual Supervisor `backup` mount (`/backup`) instead of the never-mounted `/backups` path, so the toggle can finally sync backups
- **Chore**: Add-on `map` uses valid, non-deprecated Supervisor mount types (`homeassistant_config` pinned to `/config`, `all_addon_configs`, `backup`); deprecated 32-bit `arch` values removed
- **Test**: Add-on `map` and `arch` regression checks plus the backup-root scan test

## 1.6.4

- **Fix**: The repository marker is rewritten before every sync without the current file SHA, so an already-marked repo failed the nightly sync with GitHub 422 `"sha" wasn't supplied` (or a 409 stale-SHA conflict). The marker writer now reads the existing SHA before updating, and 422 missing-SHA responses are treated as SHA conflicts for the refresh-and-retry path
- **Test**: Marker SHA passthrough, fresh-repo omit, and 422 missing-SHA recovery

## 1.6.3

- **Fix**: `auto_sync_days` schema is now a nested optional integer list (`["int?"]`). The earlier `list?` form was rejected by the Supervisor's schema parser and dropped the add-on from the store; the interim `list(str)` form elsewhere caused `Failed to sync options to Supervisor: HTTP Error 400` on every save because a flat `list(...)` schema element is an enum
- **Fix**: `sync_mode` schema uses pipe-separated enum values without quotes (`list(whitelist|blacklist)?`); the quoted form rejected real values with an options-sync 400
- **Fix**: Supervisor options-sync failures now log the Supervisor response body instead of the generic `HTTP Error 400: Bad Request`
- **Test**: Add-on schema values are regression-checked against the Supervisor element regex and must match the synced option keys

## 1.6.2

- **Feature**: New `include_pre_releases` option — when enabled, the add-on reports pre-release builds (not just stable ones) in its update check, so a candidate version is visible before it reaches the stable line
- **Feature**: Added `/api/update-check` endpoint and an "Add-on updates" section in the web UI that compares the installed version against the add-on's GitHub releases (server-cached for 5 minutes; fails soft) and points users to install updates from Home Assistant → Add-ons

## 1.6.1

- **Fix**: Sync no longer fails with "Path escapes allowed sync roots" when the `www` mount point is excluded — `www` files are resolved from the config root instead of the container's `/www` path (regression from the mount-point controls)
- **Fix**: `.gitignore` patterns in the config root are now honored during scanning, so UI-managed defaults (e.g. HACS `www/community/`) are excluded
- **Fix**: Removed the vestigial `sync_interval_minutes` option — scheduled sync still uses day-of-week + time selection
- **Fix**: Options pushed to Supervisor are filtered to the add-on schema, fixing `Failed to sync options to Supervisor: HTTP Error 400`
- **Fix**: Scheduled-sync timer can no longer double-schedule when settings are saved while a poll is in flight
- **Chore**: `include_www` now defaults consistently to off across the schema, UI and engine

## 1.6.0

- **Feature**: Reset to Defaults button for ignore patterns in web UI
- **Fix**: Reset to Defaults button for ignore patterns was missing event handler (Uncaught TypeError)
- **Fix**: Add-on rebuild via Supervisor API now works correctly

## 1.5.22

- **Fix**: "Token missing" badge no longer appears when the token is actually fine — a transient GitHub check failure (`error` state) now shows as an amber "Token check failed" badge instead of the red "Token missing", and `/api/status` degrades it back to "Checking token..." so the status poll can never misreport a lost token
- **Fix**: One slow or timed-out GitHub call no longer poisons the token badge for 5 minutes — transient `error` health results are cached for 30s (stable states keep the 5-minute cache), so the badge self-corrects quickly
- **Fix**: Device Flow completion no longer reports "request timed out" mid-authorization — the UI now waits up to 130s for the exchange (server polls GitHub up to 120s) instead of aborting at 10s while the token was still being saved in the background
- **Fix**: Live token health check now uses a bounded 20s GitHub call with a 30s client timeout, so the real result reaches the UI instead of being aborted client-side at 10s
- **Fix**: Auth section no longer expands/collapses confusingly after login — it collapses once a token is present (rate-limited/check-error included), and only stays open for a genuinely missing or expired token
- **Fix**: `_save_state()` is now serialized with a lock so concurrent status polls / sync-progress writes can no longer race and drop the token-health cache entry

## 1.5.21

- **Fix**: Options now actually persist across add-on restarts — Supervisor sync POSTs `{"options": ...}` to `/addons/self/options` (self-alias, no slug needed) so it works for any `hassio_role`, fixing the previously wrong slug (`github_config_sync_web`) and unwrapped payload shape
- **Fix**: `hassio_api: true` added to `config.yaml` so `SUPERVISOR_TOKEN` is injected into the container — without it the Supervisor sync silently skipped and the token was lost on reboot
- **Fix**: `set_options()` guards against a client echoing the masked `********` token placeholder, so a settings save can never overwrite the real saved token with the mask

## 1.5.20

- **Fix**: `/api/status` no longer performs a live GitHub call — it reads token health only from the state cache, so the 2-second status poll (and page-load render) can never be blocked by a slow or failing GitHub API request
- **Fix**: Added dedicated public `/api/token/health` endpoint for the live GitHub token check
- **Fix**: Frontend calls `/api/token/health` on a 60-second throttle (page load, visibility change, settings save, device-flow completion) instead of every status poll; `fetchJson` now aborts hung requests after 10s

## 1.5.19

- **Fix**: `_via_ingress_proxy()` now checks `X-Hass-Source: core.ingress` + private IP FIRST (primary), Supervisor IP fallback — works regardless of Docker networking changes
- **Fix**: Frontend fetches version from `/api/health` BEFORE Promise.allSettled — version shows instantly, no waiting for GitHub API call in `/api/status`
- **Fix**: `/api/health` now returns `repo_versions` for early fetch
- **Fix**: Removed dead code in `_token_health()`, IPv6 support in `_is_private_ip()`, visibility change loads both status + options

## 1.5.18

- **Fix**: Removed dead code in `_token_health()` (three unreachable return blocks from merge conflict)
- **Fix**: Page-load Promise.allSettled no longer bails on `loadOptions()` auth failure — versions now display before auth
- **Fix**: Visibility change handler now calls both `loadStatus()` and `loadOptions()` to restore full UI state
- **Fix**: IPv6 support in `_is_private_ip()` (ULA fc00::/7, link-local fe80::/10, loopback ::1)
- **Fix**: Supervisor sync token persistence across restarts

## 1.5.17

- **Fix**: `/api/status` is public (no auth) — returns version info so versions display on UI load before authentication

## 1.5.16

- **Fix**: `/api/status` is now public (no auth required) — returns version info, repo versions, and token_health so versions display before user authenticates

## 1.5.15

- **Fix**: Removed duplicate `_persist_options` function definition (second definition was overwriting the first)
- **Fix**: Token now persists across restarts via both Supervisor config store and webui_options.json

## 1.5.14

- **Fix**: Re-added Supervisor option sync with graceful error handling — token now synced to Supervisor config store after device flow completion and settings update, surviving add-on restarts
- **Fix**: Graceful Supervisor API error handling (logs warning on 403/other errors, doesn't crash)

## 1.5.13

- **Fix**: Token health check cache key now uses stable SHA256 (not Python's randomized hash()) — cache now persists across restarts, stopping 2s polling from hitting GitHub rate limits after the first successful check

## 1.5.12

- **Fix**: Token health check cache key uses hash(token) to avoid issues with short tokens
- **Fix**: Improved rate limit detection in token health check — checks for multiple keywords (rate limit, secondary rate limit, abuse detection, x-ratelimit-remaining, x-ratelimit-reset) in error body
- **Fix**: Added warning log for failed token health checks to aid debugging

## 1.5.11

- **Fix**: Token health check now caches results (5 min valid / 30s errors), distinguishes rate limits from auth failures, and returns a `rate_limited` state instead of collapsing into `expired`
- **Fix**: Frontend handles `rate_limited` state — shows "Rate limited" badge, doesn't auto-collapse auth section, pauses polling when tab/iframe hidden (visibilitychange), resumes on visibility restore

## 1.5.10

- **Fix**: Removed failing Supervisor API sync call (403 Forbidden) — token persists via webui_options.json which _merge_options() already reads

## 1.5.9

- **Debug**: Added detailed logging for Supervisor option sync and ingress auth checks to diagnose token persistence issues

## 1.5.8

- **Fix**: Token from device flow now synced to Supervisor — persists across add-on restarts and UI navigation

## 1.5.7

- **Fix**: Device flow endpoints (`/api/auth/device*`) no longer require authentication — they bootstrap the GitHub token (regression in 1.5.6 where device login was broken)
- **Fix**: `sync_mode` validation in payload (must be `whitelist` or `blacklist`)
- **Fix**: Device flow token exchange caps `slow_down` retries at 10 (previously unbounded)

## 1.5.6

- **Security fix**: API authentication now works. Requests are trusted as ingress-authenticated only when they originate from the Supervisor proxy (peer-address check) — the legacy IngressSession header check, which no Home Assistant version sets, was removed
- All GET API endpoints now require authentication (via ingress or Bearer github_token); previously only POST endpoints were guarded
- Fixed sync_versions.py: now updates hacs.json and PROJECT.md, and no longer rewrites a stale APP_VERSION constant in server.py (version is auto-read from config.yaml)
- Removed duplicated 1.5.4 entries from this changelog

## 1.5.5

- **Security fix**: Sensitive file scanning now actually blocks uploads (was previously report-only after sync)
- Added is_sensitive_candidate() name-pattern check to is_ignored() in build_hash_index
- Added content scanning (_is_file_sensitive) to build_hash_index to detect embedded secrets in file contents
- Fixed misleading SECURITY_UPLOAD_WARNINGS.md message (now accurate since files are actually skipped)
- scan_sensitive_files() now finds all sensitive files regardless of ignore status (for warning purposes)
- Removed dead code: _require_ingress decorator and SyncEngine._delete_remote_tree_except
- Added _require_auth guard on all POST endpoints (ingress token or configured github_token Bearer)
- Path safety checks now use is_relative_to instead of string prefix matching
- Retry with exponential backoff on transient GitHub 5xx errors (500/502/503/504)
- Pinned base image to ghcr.io/home-assistant/base:3.24-2026.06.1 (reproducible builds)
- Version read failure now logs a warning instead of silently falling back to 0.0.0
- Legacy custom_components stripped to redirect-only (no parallel sync implementation)

## 1.5.3

- Security hardening: all include_* options (include_ssl, include_addon_configs, etc.) now default to false
- Added include_ssl and include_addon_configs to built-in ignore directories
- Added core.config_entries and .env to built-in ignore patterns
- Token now syncs from HA config entry to add-on via Supervisor API (fixes auth persistence issue)
- Version auto-read from config.yaml via regex — single source of truth
- Reset to Defaults button for .gitignore patterns in web UI

## 1.5.2

- Moved sync mode to its own separate section in web UI (between scheduled sync and mount points)
- All settings moved to web UI (config page only has github_repository/branch/token)
- Dry run mode now default ON with explanatory description text
- SHA conflict retries with backoff (up to 3 attempts)

## 1.5.1

- Security fix: removed token from URL query params, use Authorization header only
- Added path ancestry checks on filesystem operations
- Diagnostics log redaction strips tokens, secrets, and URLs
- Fixed add-on marker file path for non-root config dirs

## 1.5.0

- Feature: whitelist/blacklist sync mode selection
- Feature: optional include_* directory flags for fine-grained sync control
- Restructured config.yaml: only github_repository/branch/token in options
- All settings moved to web UI config page
- Updated SyncConfig with new sync_mode and include_* fields

## 1.4.2

- Security hardening: ingress header validation on mutating API endpoints
- Path ancestry checks on filesystem operations
- Sensitive file scanning reports skipped files in SECURITY_UPLOAD_WARNINGS.md

## 1.4.1

- Moved Scheduled sync, Mount points, .gitignore, and Dry run into Installation and Usage card as numbered sub-sections 4–7
- Removed standalone Sync options card
- Dry run mode now includes explanatory description text

## 1.4.0

- Restructured UI: Installation card now contains Device Login, Repository Setup, Target Repository, and action buttons
- Sections auto-expand when not configured, stay collapsed when configured
- Renamed "Installation" to "Installation and Usage"
- Moved "Keep versions on GitHub" into Scheduled sync section
- Removed "Auto-sync pushes changes" toggle — scheduled sync always pushes when enabled
- Removed Troubleshooting options section
- Added Skipped (unchanged) count to sync activity display
- SHA conflict retries with backoff (up to 3 attempts)
- Version auto-read from config.yaml — single source of truth
- Reworded skeleton README

## 1.3.3

- Merged safety notes into single block at top of config card
- Moved .gitignore entries under Mount points section
- Moved runtime status into Diagnostics section with download button
- Renamed Danger Zone to collapsible red section, removed duplicate security text
- Added Safety & Security Recommendations section

## 1.3.2

- Moved "Keep versions on GitHub" into the Scheduled sync section
- Removed "Auto-sync pushes changes (ignores dry run)" — scheduled sync always pushes when enabled

## 1.3.1

- Removed snapshot/versioning system — replaced by GitHub releases
- Removed sync_interval_minutes and manual_version_retention_days options
- Renamed "Run Sync Now" to "Sync Now"

## 1.3.0

- Feature: scheduled sync with day-of-week and time-of-day selection
- Feature: optional dated release creation before each scheduled sync (tagged dd/mm/yy hh:mm:ss)
- Feature: auto-prune old sync releases based on "Keep versions on GitHub" count
- Feature: new GitHub API methods for release management (create, list, delete)
- Scheduler polls every 30 seconds and matches against configured days and time
- Scheduler uses local time of the Home Assistant server

## 1.2.0

- Feature: auto-sync scheduler — runs sync on a configurable interval in the background
- Scheduler re-reads settings each cycle, so interval/token/branch changes take effect immediately

## 1.1.3

- Fix: removed ingress header validation — breaks when HA is behind a reverse proxy that strips headers. HA ingress URL token alone is sufficient authentication.

## 1.1.2

- Fix: removed ingress requirement from device auth endpoints. Device flow was blocked by the security hardening in 1.1.1, preventing GitHub login from completing.

## 1.1.1

- Security hardening: ingress header validation on mutating API endpoints.
- Security hardening: path ancestry checks on filesystem operations.
- Security hardening: diagnostics log redaction strips tokens, secrets, and URLs.
- Consolidated project documentation into single PROJECT.md.
- Rewrote README for user-facing clarity.
- Added experimental status badge and My Home Assistant install button.

---

## Older Releases

## 1.0.50

- Always verify managed repo status against the live GitHub marker file, never trust the cache.
- Removed stale cache entries from keeping unmanaged repos in the list.

## 1.0.49

- Fixed cache default: `managed` now defaults to `False` instead of `True`.
- Repos without a marker file no longer show as managed.

## 1.0.48

- Removed `_repo_safety_state` and `_existing_repo_confirmation_error` checks from the clean-repo endpoint.
- Clean-repo now only requires the confirmation dialog.

## 1.0.47

- Removed addon marker file (`.github-config-sync-addon.json`) from source repos.
- Cleaned `.gitignore` (removed stale HA config entries).
- Added cancel checks to clean-repo.
- Added atomic-operation warning to Clean Upload/Repo confirmation dialogs.
- UI loads live repos on init instead of stale cache.
- Fixed `_repo_safety_state()` missing return values.

## 1.0.46

- Added atomic-operation warning to Clean Upload and Clean Repo confirmation dialogs.
- Both now warn that the operation cannot be cancelled once started.

---

## Older Releases

## 1.0.40

- Added `hacs_frontend` and `node_modules` to the built-in ignore directories so compiled frontend bundles are no longer synced.
- Added `*.js.map` to the built-in ignore patterns to skip JavaScript source maps.
- Added automatic retry with backoff when the GitHub API returns a rate-limit error (HTTP 403).
- Rate-limit retries parse the `X-RateLimit-Reset` header to wait exactly until the window resets, with exponential backoff as fallback.

## 1.0.35

- Stable release 1.0.35 promoting the current dev repository-management flow.
- Stable keeps the adopted-repos-first picker, explicit repository adoption, and opt-in expansion to other accessible repos.
- Stable also keeps the newer upload-progress cleanup so finished or failed runs do not stay pinned on a stale file name.

## 1.0.34

- Stable release 1.0.34 for the stuck upload progress fix.
- Cleared stale sync progress when a run completes, fails, or starts a fresh run.
- Upload and delete progress now switches from the last submitted filename to a waiting state while parallel GitHub calls finish.
- Version snapshot uploads now report their own phase instead of leaving the UI pinned on the last config file name.

## 1.0.33

- Stable release 1.0.33 for the repository adoption flow.
- Load Repositories now shows adopted or marker-managed repos by default.
- Ticking the existing-repo checkbox expands the picker to show other accessible repos for adoption.
- Existing unmanaged repos must be explicitly adopted before write actions can target them.
- Clean Upload and Clean Repo both restore the starter skeleton and refresh the add-on marker.

## 1.0.32

- Add compatibility support for the managed repo picker endpoint.

## 1.0.26

- Renamed the defaults button and made it preserve user-selected ignore entries.

## 1.0.25

- Added a Select All toggle to the grouped ignore suggestions UI.

## 1.0.24

- Default-selected ignore recommendations now start checked when no local `.gitignore` exists.

## 1.0.23

- Added a Select All checkbox for the ignore recommendations list.

## 1.0.22

- Grouped the ignore suggestions into labeled sections for easier scanning.

## 1.0.21

- Added a one-click button to write the built-in `.gitignore` defaults.

## 1.0.20

- Added `.ruff.toml` to the built-in ignore defaults.

## 1.0.19

- Made repository selection auto-save with the rest of the settings and removed the separate Save Settings button.

## 1.0.18

- Clean Repo now emits live delete counts in the activity panel while it wipes the remote tree.

## 1.0.17

- Startup now falls back to a supported-repo refresh if the cache is empty.

## 1.0.16

- Removed the all-repos button and fixed the supported-repo picker refresh path.

## 1.0.15

- Startup now loads cached supported repos, and the manual button refreshes the supported repo list.

## 1.0.14

- Added a startup repo list plus an on-demand add-on repo filter to avoid probing on load.

## 1.0.13

- Published a fresh dev release for the repo picker fix.

## 1.0.12

- Restored a safe repo picker filter that only shows add-on-style repositories without probing repo contents.

## 1.0.11

- Bumped the dev lane again so Home Assistant gets a fresh add-on index entry.

## 1.0.10

- Synced the embedded app version with the published add-on version so HA stops showing the old build number.

## 1.0.9

- Moved the live activity status into a single panel for both upload and delete work.
- Added clean repo status details to the same activity panel.

## 1.0.8

- Cleared stale startup sync state on app boot.
- Removed the repo list contents probe so the picker no longer burns GitHub rate limit on load.

## 1.0.7

- Fixed the stale running upload state so rebuilds clear canceled runs.
- Added a retry for DELETE content requests when GitHub returns a stale SHA conflict.

## 1.0.6

- Fixed startup flicker by only showing Ready after startup loads finish successfully.
- Fixed repo picker rate-limit errors so they no longer crash the page.
- Made the repo picker header stay on one line with the load button beside it.

## 1.0.5

- Added default ignore rules for common Home Assistant runtime, editor, and secret files.
- Added sensitive-file scanning so suspicious files are skipped and reported in a root warning file.
- Kept the repo picker and load button on one line in the UI.

## 1.0.4

- Added repo marker support so clean actions can verify add-on-managed repositories.
- Filtered unsafe repositories out of the repo picker.
- Made Clean Repo do a full remote reset, then restore the skeleton and refresh the marker.
- Made Clean Upload refresh the repo marker after the live upload finishes.

## 1.0.3

- Removed the Latest changes panel from the app UI.
- Fixed stale state so a new sync clears the previous result and scan.

## 1.0.2

- Fixed upload progress so the remaining counters count down during the run.
- Kept the repo picker and load button on one line.

## 1.0.1

- Fixed the startup crash caused by the new sensitive upload warning path.

## 1.0.0

- Promoted the main repo to the first stable release.
