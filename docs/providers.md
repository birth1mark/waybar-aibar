# Providers Guide

Each provider lives in its own module under `src/waybar_aibar/providers/` and fails gracefully (`available = false`, rendering `--`) when offline or unconfigured.

## Built-in Providers

### `antigravity`
- Runs `agy usage --json` via `subprocess`.
- Reads `command.data.groups` (`Gemini Models` and `Claude and GPT models`), extracting `5h` and `weekly` `remaining_fraction` values and `reset_time` timestamps.

### `claude`
- Reads `claudeAiOauth.accessToken` from `~/.claude/.credentials.json` (configurable via `credentials_path`).
- Sends an authenticated `GET` to `https://api.anthropic.com/api/oauth/usage` with header `anthropic-beta: oauth-2025-04-20`.
- Reads `five_hour` and `seven_day` utilization percentages and `resets_at` timestamps.

### `deepseek`
- Resolves `DEEPSEEK_API_KEY` from the process environment or, if `scan_shell_rc = true`, from `~/.bashrc`, `~/.zshrc`, or `~/.profile`.
- Sends an authenticated `GET` to `https://api.deepseek.com/user/balance` and extracts `total_balance`, `topped_up_balance`, `granted_balance`, and `currency`.

### `openrouter`
- Resolves `OPENROUTER_API_KEY` using the same lookup helper.
- Sends an authenticated `GET` to `https://openrouter.ai/api/v1/credits` and computes remaining balance (`total_credits - total_usage`).

## Adding a New Provider

1. Create `src/waybar_aibar/providers/<id>.py` exporting `fetch(cfg: dict[str, Any]) -> ProviderResult`.
2. Return `ProviderResult(id=..., name=..., available=True, sections=[...], balance=...)` on success, or `ProviderResult(id=..., name=..., available=False)` on error.
3. Register the provider in `src/waybar_aibar/providers/__init__.py` inside `PROVIDERS`.
4. Add default provider settings in `src/waybar_aibar/config.py` and `config.example.toml`.
5. Place a 24x24 SVG brand icon at `icons/<id>.svg` and add unit tests using synthetic fixtures in `tests/test_aibar.py`.
