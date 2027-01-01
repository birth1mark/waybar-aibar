# waybar-aibar

[![CI](https://github.com/birth1mark/waybar-aibar/actions/workflows/ci.yml/badge.svg)](https://github.com/birth1mark/waybar-aibar/actions/workflows/ci.yml)

Configurable AI quota, API balance, and local VRAM monitor for [Waybar](https://github.com/Alexays/Waybar) (plus Polybar, Quickshell, and tmux), built strictly with the Python 3.11+ standard library (zero third-party runtime dependencies).

![waybar-aibar preview](docs/preview.svg)

Each enabled provider renders with its own SVG brand icon, unified Pango-colored hover tooltip, reset countdowns, threshold notifications, and a shared `0600` cache.

## Supported Providers

| Provider ID | Source | Metric | Local Requirement |
| :--- | :--- | :--- | :--- |
| `antigravity` | `agy usage --json` | Remaining % (5h & weekly) | Antigravity CLI (`agy`) logged in |
| `claude` | Anthropic OAuth usage endpoint | Remaining % (5h & weekly) | `~/.claude/.credentials.json` |
| `codex` | `chatgpt.com/backend-api/wham/usage` | Remaining % (5h & weekly) | `~/.codex/auth.json` |
| `copilot` | `api.github.com/copilot_internal/user` | Premium quota % remaining | `COPILOT_GITHUB_TOKEN`, `~/.config/github-copilot/`, `gh`, or `GITHUB_TOKEN` |
| `deepseek` | `api.deepseek.com/user/balance` | Account balance (USD or CNY) | `DEEPSEEK_API_KEY` |
| `openrouter` | `openrouter.ai/api/v1/credits` | Remaining credits (USD) | `OPENROUTER_API_KEY` |
| `moonshot` | `api.moonshot.ai/v1/users/me/balance` | Available balance | `MOONSHOT_API_KEY` |
| `siliconflow` | `api.siliconflow.com/v1/user/info` | Total balance | `SILICONFLOW_API_KEY` |
| `openai_costs` | `api.openai.com/v1/organization/costs` | Monthly org spend (USD) | `OPENAI_ADMIN_KEY` |
| `ollama` | `127.0.0.1:11434/api/ps` | Loaded model VRAM | Local Ollama daemon |

## Quick Start

### Option 1: Install script (recommended)

```bash
git clone https://github.com/birth1mark/waybar-aibar.git
cd waybar-aibar
./install.sh
```

This installs `~/.local/bin/waybar-aibar`, copies the SVG brand icons to `~/.config/waybar/icons/`, and creates `~/.config/waybar-aibar/config.toml` if not already present. Ensure `~/.local/bin` is in your `PATH`.

### Option 2: Install via `pip` from release tag

```bash
pip install --user git+https://github.com/birth1mark/waybar-aibar.git@v0.7.0
waybar-aibar --init
```

### Option 3: Download release archive

Download the `v0.7.0` source tarball from the [Releases page](https://github.com/birth1mark/waybar-aibar/releases/tag/v0.7.0), extract it, and run `./install.sh`.

## CLI Usage

```bash
waybar-aibar --init                         # Copy config.toml and SVG icons to XDG config dirs
waybar-aibar --check                        # Verify config, icons, and live provider status
waybar-aibar --provider claude              # JSON for one module (unified tooltip by default)
waybar-aibar --all                          # Combined JSON for all enabled providers
waybar-aibar --all --format plain           # Compact text for tmux / Starship
waybar-aibar --all --format polybar         # Polybar colored output
waybar-aibar --all --format json            # Raw JSON export for Quickshell / eww
waybar-aibar --open claude                  # Open provider usage dashboard in default browser
waybar-aibar --refresh                      # Clear cache and send RTMIN+<signal> to Waybar
waybar-aibar --list-providers               # List built-in provider IDs
waybar-aibar --print-waybar-snippet         # Print JSONC + CSS matching your config.toml
```

## Status Notes

A provider that cannot be read shows `--`, with the reason in the tooltip and in `--check`: `missing_creds`, `auth_error`, `token_expired`, `rate_limited`, `network_error`, or `cli_missing`.

## Documentation

- [Configuration reference](docs/configuration.md): all `config.toml` keys, thresholds, display modes, locales, and timezones.
- [Providers guide](docs/providers.md): credential resolution, endpoints, and how to add a new provider.
- [Waybar setup](docs/waybar-setup.md): grouped SVG modules vs single-module layout, CSS states, and compositor tips.
- [Changelog](CHANGELOG.md): release notes.

## Privacy & Security

- Zero telemetry, zero analytics, and zero external state servers.
- Credentials are read locally from environment variables, optional shell rc files (`scan_shell_rc = true`), or `~/.claude/.credentials.json`.
- Tokens and API keys are never written to the cache files (`$XDG_RUNTIME_DIR/waybar-aibar-cache*.json`, one per provider, created with `0600` permissions); they hold quota percentages, balances, reset timestamps, status notes, and provider details such as loaded Ollama model names.

## License & Notices

Code and original artwork are licensed under [MIT](LICENSE). See [NOTICE.md](NOTICE.md) for third-party brand icon attributions.
