# Configuration Reference

`waybar-aibar` looks for its configuration at:

1. `--config <path>` (if passed on the CLI)
2. `$XDG_CONFIG_HOME/waybar-aibar/config.toml`
3. `~/.config/waybar-aibar/config.toml`

If no file exists, built-in defaults are used. See [`../config.example.toml`](../config.example.toml) for a ready-to-edit template.

## Top-Level Keys

| Key | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `enabled` | `list[str]` | `["antigravity", "claude", "deepseek"]` | Ordered list of active providers. Controls `--all` and `--print-waybar-snippet`. |
| `display_mode` | `str` | `"remaining"` | `"remaining"` shows available quota %; `"used"` shows consumed quota %. |
| `bar_metric` | `str` | `"lowest"` | Which window shows on the bar: `"lowest"` (most constrained), `"primary"`, `"5h"`, or `"weekly"`. |
| `timezone` | `str` | `""` | IANA timezone name (for example `"Europe/Lisbon"` or `"UTC"`). Empty uses the local system timezone. |
| `cache_ttl` | `int` | `25` | Shared cache lifetime in seconds. Prevents parallel Waybar modules from duplicating network requests. Failed results are kept for at most 5 seconds. Each provider has its own cache and lock, and each `--config` path has its own set of files. |
| `bar_width` | `int` | `10` | Number of Unicode blocks (`█` / `░`) in tooltip progress bars. |
| `locale` | `str` | `"en"` | Tooltip labels language (`"en"` or `"pt"`). |
| `signal` | `int` | `9` | Real-time signal offset (`RTMIN+<signal>`) sent to `waybar` when running `waybar-aibar --refresh`. |
| `tooltip_scope` | `str` | `"all"` | `"all"` shows all enabled providers on hover over any icon; `"provider"` shows only the hovered provider. |
| `rich_tooltip` | `bool` | `true` | Render Pango colored progress bars and headings inside `<tt>...</tt>`. |

## Shell rc Scanning

With `scan_shell_rc = true`, the last valid `VAR=value` or `export VAR=value` line of the first matching file wins. Commented lines are ignored. Values are parsed with shell quoting rules and rejected when they contain `$`, a backtick, `;`, or whitespace, because no shell expansion is performed. Files owned by another user or writable by group or others are skipped.

## Config Errors

An unreadable or invalid `config.toml` produces `{"text": "!", "class": "crit"}` with the error in the tooltip in Waybar mode; other modes print the error to stderr and exit with code 1.

Invalid values raise `ConfigError`, handled the same way:

- `enabled` must be a list of non-empty strings (not a single string).
- `display_mode`, `bar_metric`, `tooltip_scope`, and `locale` must be strings.
- `cache_ttl` (`>= 0`), `bar_width` (`>= 1`), and `signal` (1 to 31) must be integers.
- `rich_tooltip` and the `[notifications]` keys must be booleans.
- Thresholds must be numbers with `0 <= crit <= warn` (and `<= 100` for percentages). The check applies after merging with the defaults, so `warn_pct` below 10 requires `crit_pct` too.
- Each `[providers.<id>]` `timeout` must be greater than 0.

## `[thresholds]`

Alerts are always evaluated against remaining quota percentage and remaining balance regardless of `display_mode`.

| Key | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `warn_pct` | `float` | `20` | Emit `"class": "warn"` when any enabled quota drops below this remaining %. |
| `crit_pct` | `float` | `10` | Emit `"class": "crit"` when any enabled quota drops below this remaining %. |
| `warn_usd` | `float` | `2.00` | Emit `"class": "warn"` when any enabled balance drops below this USD amount. |
| `crit_usd` | `float` | `0.50` | Emit `"class": "crit"` when any enabled balance drops below this USD amount. |

| `warn_cny` | `float` | unset | Optional warning level for CNY balances. |
| `crit_cny` | `float` | unset | Optional critical level for CNY balances. |

The `*_usd` thresholds apply to USD balances only. CNY balances use the `*_cny` keys when set; other currencies have no balance thresholds. A balance of zero or less is critical in any currency.

When every provider in the rendered payload fails or has no local credentials, `waybar-aibar` emits `"class": "offline"`.

## `[notifications]`

Sends desktop notifications via `notify-send` only on state transitions (stored in `$XDG_RUNTIME_DIR/waybar-aibar-state.json`, or `waybar-aibar-state-<hash>.json` with `--config`, with `0600` permissions). A provider that is temporarily unavailable keeps its previous state, and `--check` never sends notifications.

| Key | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `enabled` | `bool` | `false` | Master switch for desktop notifications. |
| `on_warn` | `bool` | `true` | Notify once when a provider crosses into `warn`. |
| `on_crit` | `bool` | `true` | Notify once when a provider crosses into `crit`. |
| `on_reset` | `bool` | `true` | Notify when any window goes from `<= 70%` back to `>= 98%`. |

## `[providers.<id>]`

Every provider table also accepts an optional `dashboard_url` string to override the URL opened by `waybar-aibar --open <id>`.

### `[providers.antigravity]`

| Key | Default | Description |
| :--- | :--- | :--- |
| `binary` | `"agy"` | Executable name or path for the Antigravity CLI. |
| `timeout` | `12` | Subprocess timeout in seconds. |

### `[providers.claude]`

| Key | Default | Description |
| :--- | :--- | :--- |
| `credentials_path` | `"~/.claude/.credentials.json"` | Path to Claude Code OAuth credentials JSON. |
| `binary` | `"claude"` | Executable name or path for the Claude Code CLI (used when `auto_refresh_cli = true`). |
| `auto_refresh_cli` | `false` | Opt-in: run a minimal `claude` CLI prompt to refresh expired OAuth tokens instead of touching single-use refresh tokens directly. Only one refresh runs at a time, with a 15 second cooldown that backs off up to 30 minutes after failures. |
| `timeout` | `10` | HTTP request timeout in seconds. |

### `[providers.deepseek]`

| Key | Default | Description |
| :--- | :--- | :--- |
| `env_var` | `"DEEPSEEK_API_KEY"` | Environment variable holding the API key. |
| `currency` | `""` | `"USD"` or `"CNY"`. Empty picks a balance above zero (USD first), else the first one returned. |
| `scan_shell_rc` | `true` | Fallback scan of `~/.bashrc`, `~/.zshrc`, and `~/.profile` when Waybar starts outside a login shell. |
| `timeout` | `10` | HTTP request timeout in seconds. |

### `[providers.openrouter]`

| Key | Default | Description |
| :--- | :--- | :--- |
| `env_var` | `"OPENROUTER_API_KEY"` | Environment variable holding the API key. |
| `scan_shell_rc` | `true` | Fallback scan of `~/.bashrc`, `~/.zshrc`, and `~/.profile`. |
| `timeout` | `10` | HTTP request timeout in seconds. |

### `[providers.codex]`

| Key | Default | Description |
| :--- | :--- | :--- |
| `auth_path` | `"~/.codex/auth.json"` | Path to Codex CLI OAuth JSON file. |
| `timeout` | `10` | HTTP request timeout in seconds. |

### `[providers.copilot]`

| Key | Default | Description |
| :--- | :--- | :--- |
| `env_var` | `"COPILOT_GITHUB_TOKEN"` | Primary environment variable. Falls back to `~/.config/github-copilot/` (`github.com` entries only), then `gh auth token`, then `GITHUB_TOKEN`. |
| `scan_shell_rc` | `true` | Fallback scan of shell rc files. |
| `timeout` | `10` | HTTP request timeout in seconds. |

### `[providers.moonshot]`

| Key | Default | Description |
| :--- | :--- | :--- |
| `env_var` | `"MOONSHOT_API_KEY"` | Environment variable holding the API key. |
| `base_url` | `"https://api.moonshot.ai"` | API base URL (`https://api.moonshot.cn` for China mainland). |
| `currency` | `""` | Balance currency (`"USD"` or `"CNY"`). Empty selects `CNY` when the `base_url` host ends in `.cn`, else `USD`. |
| `scan_shell_rc` | `true` | Fallback scan of shell rc files. |
| `timeout` | `10` | HTTP request timeout in seconds. |

### `[providers.siliconflow]`

| Key | Default | Description |
| :--- | :--- | :--- |
| `env_var` | `"SILICONFLOW_API_KEY"` | Environment variable holding the API key. |
| `base_url` | `"https://api.siliconflow.com"` | API base URL (`https://api.siliconflow.cn` for China mainland). |
| `currency` | `""` | Balance currency (`"USD"` or `"CNY"`). Empty selects `CNY` when the `base_url` host ends in `.cn`, else `USD`. |
| `scan_shell_rc` | `true` | Fallback scan of shell rc files. |
| `timeout` | `10` | HTTP request timeout in seconds. |

### `[providers.openai_costs]`

| Key | Default | Description |
| :--- | :--- | :--- |
| `env_var` | `"OPENAI_ADMIN_KEY"` | Organization Admin API key environment variable. |
| `monthly_budget_usd` | `0.0` | Optional monthly budget cap for progress bar and threshold alerts (`0` disables cap). |
| `scan_shell_rc` | `true` | Fallback scan of shell rc files. |
| `timeout` | `10` | HTTP request timeout in seconds. |

### `[providers.ollama]`

| Key | Default | Description |
| :--- | :--- | :--- |
| `host` | `"http://127.0.0.1:11434"` | Ollama API base URL. Plain `http://` is accepted only on loopback; remote hosts need `https://`. |
| `timeout` | `2` | HTTP request timeout in seconds. |
