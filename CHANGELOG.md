# Changelog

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
