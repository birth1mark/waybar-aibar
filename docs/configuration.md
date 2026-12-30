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
| `timezone` | `str` | `""` | IANA timezone name (for example `"Europe/Lisbon"` or `"UTC"`). Empty uses the local system timezone. |
| `cache_ttl` | `int` | `25` | Shared cache lifetime in seconds. Prevents parallel Waybar modules from duplicating network requests. |
| `bar_width` | `int` | `10` | Number of Unicode blocks (`█` / `░`) in tooltip progress bars. |
| `locale` | `str` | `"en"` | Tooltip labels language (`"en"` or `"pt"`). |
| `signal` | `int` | `9` | Real-time signal offset (`RTMIN+<signal>`) sent to `waybar` when running `waybar-aibar --refresh`. |

## `[thresholds]`

Alerts are always evaluated against remaining quota percentage and remaining USD balance regardless of `display_mode`.

| Key | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `warn_pct` | `float` | `20` | Emit `"class": "warn"` when any enabled quota drops below this remaining %. |
| `crit_pct` | `float` | `10` | Emit `"class": "crit"` when any enabled quota drops below this remaining %. |
| `warn_usd` | `float` | `2.00` | Emit `"class": "warn"` when any enabled balance drops below this USD amount. |
| `crit_usd` | `float` | `0.50` | Emit `"class": "crit"` when any enabled balance drops below this USD amount. |

When every provider in the rendered payload fails or has no local credentials, `waybar-aibar` emits `"class": "offline"`.

## `[providers.<id>]`

### `[providers.antigravity]`

| Key | Default | Description |
| :--- | :--- | :--- |
| `binary` | `"agy"` | Executable name or path for the Antigravity CLI. |
| `timeout` | `12` | Subprocess timeout in seconds. |

### `[providers.claude]`

| Key | Default | Description |
| :--- | :--- | :--- |
| `credentials_path` | `"~/.claude/.credentials.json"` | Path to Claude Code OAuth credentials JSON. |
| `timeout` | `10` | HTTP request timeout in seconds. |

### `[providers.deepseek]`

| Key | Default | Description |
| :--- | :--- | :--- |
| `env_var` | `"DEEPSEEK_API_KEY"` | Environment variable holding the API key. |
| `scan_shell_rc` | `true` | Fallback scan of `~/.bashrc`, `~/.zshrc`, and `~/.profile` when Waybar starts outside a login shell. |
| `timeout` | `10` | HTTP request timeout in seconds. |

### `[providers.openrouter]`

| Key | Default | Description |
| :--- | :--- | :--- |
| `env_var` | `"OPENROUTER_API_KEY"` | Environment variable holding the API key. |
| `scan_shell_rc` | `true` | Fallback scan of `~/.bashrc`, `~/.zshrc`, and `~/.profile`. |
| `timeout` | `10` | HTTP request timeout in seconds. |
