# waybar-aibar

Configurable AI quota and API balance monitor for [Waybar](https://github.com/Alexays/Waybar), built strictly with the Python 3.11+ standard library (zero third-party runtime dependencies).

Each enabled provider renders as its own Waybar module with an SVG brand icon, hover progress bars, reset countdowns, and a shared file cache so parallel Waybar modules trigger only one batch of requests.

```text
Antigravity · Gemini
  5h       █████░░░░░  52% (3h 15m · 01:36)
  Weekly   ███████░░░  67% (4d 12h · 04/01 10:21)

Claude Code
  5h       ██████████  97% (3h 08m · 01:30)
  Weekly   ██████████  99% (4d 12h · 04/01 10:00)

DeepSeek API
  Balance  8.21 USD

Updated: 22:15  (click to refresh)
```

## Supported Providers

| Provider ID | Source | Metric | Local Requirement |
| :--- | :--- | :--- | :--- |
| `antigravity` | `agy usage --json` | Remaining % (5h & weekly) | Antigravity CLI (`agy`) logged in |
| `claude` | Anthropic OAuth usage endpoint | Remaining % (5h & weekly) | `~/.claude/.credentials.json` |
| `codex` | `chatgpt.com/backend-api/wham/usage` | Remaining % (5h & weekly) | `~/.codex/auth.json` |
| `copilot` | `api.github.com/copilot_internal/user` | Premium quota % remaining | `COPILOT_GITHUB_TOKEN`, `GITHUB_TOKEN`, `~/.config/github-copilot/`, or `gh` |
| `deepseek` | `api.deepseek.com/user/balance` | Account balance (USD) | `DEEPSEEK_API_KEY` |
| `openrouter` | `openrouter.ai/api/v1/credits` | Remaining credits (USD) | `OPENROUTER_API_KEY` |
| `moonshot` | `api.moonshot.ai/v1/users/me/balance` | Available balance | `MOONSHOT_API_KEY` |
| `siliconflow` | `api.siliconflow.com/v1/user/info` | Total balance | `SILICONFLOW_API_KEY` |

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
pip install --user git+https://github.com/birth1mark/waybar-aibar.git@v0.3.0
```

Then copy `icons/*.svg` into `~/.config/waybar/icons/` and `config.example.toml` into `~/.config/waybar-aibar/config.toml`.

### Option 3: Download release archive

Download the `v0.3.0` source tarball from the [Releases page](https://github.com/birth1mark/waybar-aibar/releases/tag/v0.3.0), extract it, and run `./install.sh`.

## CLI Usage

```bash
waybar-aibar --provider claude         # JSON for one module (unified tooltip by default)
waybar-aibar --all                     # Combined JSON for all enabled providers
waybar-aibar --open claude             # Open provider usage dashboard in default browser
waybar-aibar --refresh                 # Clear cache and send RTMIN+<signal> to Waybar
waybar-aibar --list-providers          # List built-in provider IDs
waybar-aibar --print-waybar-snippet    # Print JSONC + CSS matching your config.toml
```

## Documentation

- [Configuration reference](docs/configuration.md): all `config.toml` keys, thresholds, display modes, locales, and timezones.
- [Providers guide](docs/providers.md): credential resolution, endpoints, and how to add a new provider.
- [Waybar setup](docs/waybar-setup.md): grouped SVG modules vs single-module layout, CSS states, and compositor tips.
- [Changelog](CHANGELOG.md): release notes.

## Privacy & Security

- Zero telemetry, zero analytics, and zero external state servers.
- Credentials are read locally from environment variables, optional shell rc files (`scan_shell_rc = true`), or `~/.claude/.credentials.json`.
- Tokens and API keys are never written to the cache file (`$XDG_RUNTIME_DIR/waybar-aibar-cache.json`, created with `0600` permissions); only numeric percentages, balances, and reset timestamps are stored.

## License

[MIT](LICENSE)
