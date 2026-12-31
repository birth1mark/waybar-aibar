# Providers Guide

Each provider lives in its own module under `src/waybar_aibar/providers/` and reports failures as `available = false` (rendered `--`) with a `status_note` when the cause is known: `missing_creds`, `auth_error` (HTTP 401/403), `rate_limited` (HTTP 429), `network_error`, `cli_missing`, or, for `claude`, `token_expired`.

## Built-in Providers

### `antigravity`
- Runs `agy usage --json` via `subprocess`.
- Reads `command.data.groups` (`Gemini Models` and `Claude and GPT models`), extracting `5h` and `weekly` `remaining_fraction` values and `reset_time` timestamps.

### `claude`
- Reads `claudeAiOauth.accessToken` and `expiresAt` from `~/.claude/.credentials.json` (configurable via `credentials_path`).
- Detects expired OAuth tokens (`expiresAt` in the past or `HTTP 401`) and surfaces `token_expired` in the tooltip (`token expired (run claude)`) and `--check` output, or `rate_limited` on `HTTP 429`.
- When `auto_refresh_cli = true` (disabled by default), delegates token refresh to the official `claude` CLI (`claude -p ok --model haiku --no-session-persistence`) so single-use refresh tokens stay managed by Claude Code. A lock (`claude-refresh.lock`) and a 15 second cooldown prevent concurrent `claude` subprocesses.
- Sends an authenticated `GET` to `https://api.anthropic.com/api/oauth/usage` with header `anthropic-beta: oauth-2025-04-20`.
- Reads `five_hour` and `seven_day` utilization percentages and `resets_at` timestamps.

### `deepseek`
- Resolves `DEEPSEEK_API_KEY` from the process environment or, if `scan_shell_rc = true`, from `~/.bashrc`, `~/.zshrc`, or `~/.profile`.
- Sends an authenticated `GET` to `https://api.deepseek.com/user/balance` and extracts `total_balance`, `topped_up_balance`, `granted_balance`, and `currency`. When the account has several balances, `currency` in the config selects one.

### `openrouter`
- Resolves `OPENROUTER_API_KEY` using the same lookup helper.
- Sends an authenticated `GET` to `https://openrouter.ai/api/v1/credits` and computes remaining balance (`total_credits - total_usage`).

### `codex`
- Reads `access_token` and `account_id` (falling back to the JWT `id_token` claim `https://api.openai.com/auth.chatgpt_account_id`) from `~/.codex/auth.json`.
- Sends an authenticated `GET` to `https://chatgpt.com/backend-api/wham/usage` and extracts primary and secondary rate-limit windows.

### `copilot`
- Resolves a GitHub token from, in order: `COPILOT_GITHUB_TOKEN`, the `github.com` entries of `~/.config/github-copilot/{apps,hosts}.json`, `gh auth token --hostname github.com`, and `GITHUB_TOKEN`.
- Sends an authenticated `GET` to `https://api.github.com/copilot_internal/user` and reads `quota_snapshots` (`premium_interactions`, `chat`, `completions`), using `quota_reset_date` when a snapshot has no `reset_date`.

### `moonshot`
- Resolves `MOONSHOT_API_KEY` and queries `<base_url>/v1/users/me/balance` (`available_balance`, `cash_balance`, `voucher_balance`). The currency is `CNY` for `.cn` endpoints unless set explicitly.

### `siliconflow`
- Resolves `SILICONFLOW_API_KEY` and queries `<base_url>/v1/user/info` (`totalBalance`, `chargeBalance`, `balance`). The currency is `CNY` for `.cn` endpoints unless set explicitly.

### `openai_costs`
- Resolves `OPENAI_ADMIN_KEY` and queries `https://api.openai.com/v1/organization/costs` from the first day of the current UTC month (`bucket_width=1d`).
- Sums billed `amount.value` across buckets and optionally computes remaining percentage against `monthly_budget_usd`.

### `ollama`
- Queries `<host>/api/ps` on the local Ollama daemon (default `http://127.0.0.1:11434`).
- Reports loaded model VRAM (`size_vram`) in GiB and GPU offload percentage per model, or `idle` when no models are loaded.

## Adding a New Provider

1. Create `src/waybar_aibar/providers/<id>.py` exporting `fetch(cfg: dict[str, Any]) -> ProviderResult`.
2. Return `ProviderResult(id=..., name=..., available=True, sections=[...], balance=...)` on success, or `ProviderResult(id=..., name=..., available=False, status_note=status_note_for_exception(exc))` on error.
3. Register the provider in `src/waybar_aibar/providers/__init__.py` inside `PROVIDERS`.
4. Add default provider settings in `src/waybar_aibar/config.py` and `config.example.toml`.
5. Place a 24x24 SVG brand icon at `src/waybar_aibar/assets/icons/<id>.svg` and add unit tests using synthetic fixtures in `tests/test_aibar.py`.
