# Changelog

## v0.7.0 (2027-01-01)

### Security

- HTTP requests go through `safe_urlopen`: HTTPS only (plain HTTP is accepted for Ollama on loopback), every redirect is blocked, and loopback requests bypass proxies.
- Shell rc files owned by another user or writable by group or others are ignored; values are parsed with shell quoting rules and rejected when they contain `$`, backticks, `;`, or whitespace.
- The `claude` refresh subprocess does not receive `ANTHROPIC_API_KEY` or `ANTHROPIC_AUTH_TOKEN`.
- `--open` only accepts `http` and `https` dashboard URLs; Waybar bar text is HTML escaped; `notify-send` arguments follow `--`.
- `install.sh` quotes the repository path, checks for Python 3.11, and replaces the wrapper atomically. CI runs with read-only permissions.

### Validation

- `config.toml` types and ranges are checked; errors raise `ConfigError` and are reported like TOML syntax errors.
- Cache entries with a timestamp in the future are fetched again.

### Notifications and display

- Notifications are sent only after the state file is written; a missing or hanging `notify-send` is ignored. State is kept per `--config` path.
- A balance of zero or less is critical in any currency.
- `bar_metric = "5h"` or `"weekly"` shows the most constrained matching window across sections.
- TLS failures are reported as `tls_error`.
- The "Updated" time prefers entries with an available provider.

### Providers and CLI

- `claude` CLI refresh backs off exponentially after failures, up to 30 minutes.
- `openai_costs` follows pagination (up to 5 pages) and shows the currency symbol.
- `ollama` shows `CPU` when no loaded model uses VRAM; `siliconflow` accepts `null` balances.
- `moonshot` and `siliconflow` use `CNY` and the `.cn` dashboards only when the `base_url` host ends in `.cn`.
- `antigravity` kills the whole process group on timeout.
- `--print-waybar-snippet` and `--refresh` honour `--config`; `--refresh` also signals `.waybar-wrapped`.
- `install.sh` honours `XDG_BIN_HOME`.

### Upgrade notes

- A remote Ollama `host` must use `https://`.
- Thresholds are validated after merging with the defaults: setting `warn_pct` below 10 also requires `crit_pct`, and `warn_usd` below 0.50 requires `crit_usd`.
- Run `./install.sh` again to update the wrapper.

## v0.6.0 (2026-12-31)

### Fixed

- Shell rc scanning ignores commented lines and names that only end in the requested variable, takes the last valid assignment, and rejects `$...` or backtick values.
- `--refresh` signals only processes named exactly `waybar` (`pkill -x`).
- Lock, cache, and state files refuse symlinks and files owned by other users; writes are atomic.
- Notifications keep the previous state while a provider is unavailable, detect resets per window, and are no longer sent by `--check`.
- Balances show their own currency symbol; USD thresholds no longer apply to CNY, EUR, or other currencies.
- Copilot token lookup ignores non `github.com` hosts, tries `GITHUB_TOKEN` last, and falls back to `quota_reset_date`.
- An invalid `config.toml` yields valid Waybar JSON instead of a traceback.
- The `install.sh` wrapper runs Python with `-P`, so modules in the current directory are not imported. Run `./install.sh` again to update the wrapper.

### Changed

- One cache and lock per provider and per `--config` path; failed results expire after at most 5 seconds.
- Every provider reports a `status_note` when the cause is known (`auth_error`, `network_error`, `cli_missing`, and the existing ones).
- `currency` for `deepseek`, `moonshot`, and `siliconflow` defaults to automatic selection. A `config.toml` that already sets `currency = "USD"` keeps that value; clear it to get `CNY` on `.cn` endpoints.
- Optional `warn_cny` and `crit_cny` thresholds.
- `auto_refresh_cli` runs one `claude` subprocess at a time, with a 15 second cooldown.
- `--print-waybar-snippet` includes `.warn`, `.crit`, and `.offline` CSS rules.
- Packaging uses the SPDX `license = "MIT"` field (`setuptools>=77`); CI covers Python 3.14 and tests the built wheel.

## v0.5.1 (2026-12-30)

- Added explicit `status_note` diagnostics (`token_expired`, `missing_creds`, `rate_limited`) to `ProviderResult`, rendered with localized hints in Waybar tooltips and `waybar-aibar --check`.
- Updated the `claude` provider to detect expired `expiresAt` timestamps and `HTTP 401`/`429` responses cleanly instead of showing generic `unavailable`.
- Added opt-in `auto_refresh_cli = false` (`binary = "claude"`) under `[providers.claude]` to delegate expired OAuth token refresh to the official `claude` CLI without racing single-use refresh tokens.

## v0.5.0 (2026-12-30)

- Added `waybar-aibar --init` (with `--force`) to initialize `~/.config/waybar-aibar/config.toml` and copy bundled SVG icons into `~/.config/waybar/icons/`, decoupling user setup from system/package installation.
- Added `waybar-aibar --check` for secret-safe verification of config, icons, and live provider reachability.
- Bundled SVG icons inside `waybar_aibar.assets` via `pyproject.toml` `package-data`.
- Replaced `antigravity.svg` with an original MIT-licensed geometric SVG and added `NOTICE.md` for full MIT packaging clarity.

## v0.4.0 (2026-12-30)

- Added `ollama` (local VRAM monitor via `/api/ps`) and `openai_costs` (Organization monthly spend via `/v1/organization/costs`), bringing total built-in providers to 10.
- Added `bar_metric` (`lowest`, `primary`, `5h`, `weekly`) and sorted `antigravity` windows so `5h` always precedes `weekly`.
- Added `[notifications]` support (`notify-send` on `warn`/`crit` transitions and window resets) backed by a `0600` state file.
- Added `--format` (`waybar`, `json`, `plain`, `polybar`) for Quickshell, eww, Polybar, tmux, and Starship.
- Added GitHub Actions CI matrix (Python 3.11, 3.12, 3.13) and `docs/preview.svg`.

## v0.3.0 (2026-12-30)

- Unified hover dashboard (`tooltip_scope = "all"` by default) across all enabled providers with active-module highlight (`▸`).
- Rich Pango tooltip markup (`rich_tooltip = true`) with status-colored progress bars (`ok`/`warn`/`crit`) and muted reset countdowns.
- Added `--open <provider>` CLI flag and right-click Waybar bindings to open each provider's usage/billing dashboard.
- Added subtle `#ai-quota` pill container styling and documented Waybar `"drawer"` support.

## v0.2.0 (2026-12-30)

- Added 4 new providers (`codex`, `copilot`, `moonshot`, `siliconflow`) bringing total built-in providers to 8.
- Added SVG brand icons for `codex`, `copilot`, `moonshot`, and `siliconflow`.
- Added unit tests for all 8 provider payload parsers and updated configuration docs.

## v0.1.0 (2026-12-30)

Initial public release.

- Modular provider architecture (`antigravity`, `claude`, `deepseek`, `openrouter`) using only Python 3.11+ standard library.
- Declarative TOML configuration (`config.toml`) with `display_mode`, `timezone`, `locale` (`en`/`pt`), `bar_width`, `cache_ttl`, `signal`, and `[thresholds]`.
- Shared file cache in `$XDG_RUNTIME_DIR` with advisory locking (`fcntl.flock`) and `0600` permissions, storing no credentials.
- CLI flags `--provider`, `--all`, `--refresh`, `--list-providers`, `--print-waybar-snippet`, and `--config`.
- Brand SVG icons (`icons/*.svg`), Waybar JSONC/CSS snippets, `./install.sh`, and unit test suite.
