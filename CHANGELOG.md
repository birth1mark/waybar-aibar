# Changelog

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
