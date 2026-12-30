# waybar-aibar

Configurable AI quota and API balance monitor for [Waybar](https://github.com/Alexays/Waybar), built with Python 3.11+ standard library only (zero third-party runtime dependencies).

Each enabled provider renders as its own Waybar module with an SVG brand icon, hover progress bars, reset countdowns, and shared caching so parallel Waybar modules trigger only one batch of requests.

## Supported Providers

| Provider ID | Source | Displayed Metric | Requirements |
| :--- | :--- | :--- | :--- |
| `antigravity` | `agy usage --json` | Remaining % (5h & weekly) | Antigravity CLI (`agy`) logged in |
| `claude` | Anthropic OAuth usage endpoint | Remaining % (5h & weekly) | `~/.claude/.credentials.json` |
| `deepseek` | `api.deepseek.com/user/balance` | Account balance (USD) | `DEEPSEEK_API_KEY` |
| `openrouter` | `openrouter.ai/api/v1/credits` | Remaining credits (USD) | `OPENROUTER_API_KEY` |

## Installation

```bash
git clone https://github.com/birth1mark/waybar-aibar.git
cd waybar-aibar
./install.sh
```

Ensure `~/.local/bin` is in your `PATH`, or install via `pip install --user .`.

## Configuration

Edit `~/.config/waybar-aibar/config.toml` (copied from [`config.example.toml`](config.example.toml)):

```toml
enabled = ["antigravity", "claude", "deepseek"]
display_mode = "remaining" # "remaining" | "used"
timezone = ""              # IANA timezone (empty = system local)
cache_ttl = 25
bar_width = 10
locale = "en"              # "en" | "pt"
signal = 9

[thresholds]
warn_pct = 20
crit_pct = 10
warn_usd = 2.00
crit_usd = 0.50
```

## Waybar Integration

Generate the JSONC and CSS blocks matching your `enabled` list:

```bash
waybar-aibar --print-waybar-snippet
```

Ready-to-edit snippets are also available in [`waybar/config.snippet.jsonc`](waybar/config.snippet.jsonc) and [`waybar/style.snippet.css`](waybar/style.snippet.css).

## Privacy & Security

- No telemetry or external analytics.
- Reads credentials only from local environment variables, shell rc files (optional via `scan_shell_rc`), or `~/.claude/.credentials.json`.
- Tokens and API keys are never written to the shared cache file (`$XDG_RUNTIME_DIR/waybar-aibar-cache.json`, created with `0600` permissions); only numeric percentages, balances, and reset timestamps are cached.

## Adding a Provider

1. Create `src/waybar_aibar/providers/<name>.py` implementing `fetch(cfg: dict) -> ProviderResult`.
2. Register the provider in `src/waybar_aibar/providers/__init__.py`.
3. Add an SVG icon in `icons/<name>.svg` and default settings in `config.py` / `config.example.toml`.

## License

[MIT](LICENSE)
