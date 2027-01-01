# Providers Guide

Each provider lives in its own module under `src/waybar_aibar/providers/` and reports failures as `available = false` (rendered `--`) with a `status_note` when the cause is known: `missing_creds`, `auth_error` (HTTP 401/403), `rate_limited` (HTTP 429), `network_error`, `tls_error` (certificate or TLS handshake failure), `cli_missing`, or, for `claude`, `token_expired`.

## HTTP Requests

All HTTP providers use `safe_urlopen`. It requires `https://` (plain `http://` is accepted only for `ollama` on `127.0.0.1`, `localhost`, or `::1`), blocks every HTTP redirect (301, 302, 303, 307, 308), and never sends loopback requests through a proxy. Set `base_url` to the final API address.

## Built-in Providers

### `antigravity`
- Runs `agy usage --json` via `subprocess`.
- Reads `command.data.groups` (`Gemini Models` and `Claude and GPT models`), extracting `5h` and `weekly` `remaining_fraction` values and `reset_time` timestamps.

### `claude`
- Reads `claudeAiOauth.accessToken` and `expiresAt` from `~/.claude/.credentials.json` (configurable via `credentials_path`).
- Detects expired OAuth tokens (`expiresAt` in the past or `HTTP 401`) and surfaces `token_expired` in the tooltip (`token expired (run claude)`) and `--check` output, or `rate_limited` on `HTTP 429`.
- When `auto_refresh_cli = true` (disabled by default), delegates token refresh to the official `claude` CLI (`claude -p ok --model haiku --no-session-persistence`) so single-use refresh tokens stay managed by Claude Code. A lock (`claude-refresh.lock`) prevents concurrent `claude` subprocesses. The 15 second cooldown grows by a factor of 4 after each failed refresh (60 s, 240 s, 960 s, then 1800 s) and resets after a success. `ANTHROPIC_API_KEY` and `ANTHROPIC_AUTH_TOKEN` are removed from the subprocess environment.
- Sends an authenticated `GET` to `https://api.anthropic.com/api/oauth/usage` with header `anthropic-beta: oauth-2025-04-20`.
- Reads `five_hour` and `seven_day` utilization percentages and `resets_at` timestamps.

### `deepseek`
- Resolves `DEEPSEEK_API_KEY` from the process environment or, if `scan_shell_rc = true`, from `~/.bashrc`, `~/.zshrc`, or `~/.profile`.
- Sends an authenticated `GET` to `https://api.deepseek.com/user/balance` and extracts `total_balance`, `topped_up_balance`, `granted_balance`, and `currency`. When the account has several balances, `currency` in the config selects one.

### `openrouter`
- Resolves `OPENROUTER_API_KEY` using the same lookup helper.
- The credits endpoint requires an OpenRouter Management Key in `OPENROUTER_API_KEY` (or the variable named by `env_var`).
- Sends an authenticated `GET` to `https://openrouter.ai/api/v1/credits` and computes remaining balance (`total_credits - total_usage`).

### `codex`
- Reads `access_token` and `account_id` (falling back to the JWT `id_token` claim `https://api.openai.com/auth.chatgpt_account_id`) from `~/.codex/auth.json`.
- Sends an authenticated `GET` to `https://chatgpt.com/backend-api/wham/usage` and extracts primary and secondary rate-limit windows.

### `copilot`
- Resolves a GitHub token from, in order: `COPILOT_GITHUB_TOKEN`, the `github.com` entries of `~/.config/github-copilot/{apps,hosts}.json`, `gh auth token --hostname github.com`, and `GITHUB_TOKEN`.
- Sends an authenticated `GET` to `https://api.github.com/copilot_internal/user` and reads `quota_snapshots` (`premium_interactions`, `chat`, `completions`), using `quota_reset_date` when a snapshot has no `reset_date`.

### `moonshot`
- Resolves `MOONSHOT_API_KEY` and queries `<base_url>/v1/users/me/balance` (`available_balance`, `cash_balance`, `voucher_balance`). The currency is `CNY` when the `base_url` host ends in `.cn`, unless set explicitly.

### `siliconflow`
- Resolves `SILICONFLOW_API_KEY` and queries `<base_url>/v1/user/info` (`totalBalance`, `chargeBalance`, `balance`). The currency is `CNY` when the `base_url` host ends in `.cn`, unless set explicitly.

### `openai_costs`
- Resolves `OPENAI_ADMIN_KEY` and queries `https://api.openai.com/v1/organization/costs` from the first day of the current UTC month (`bucket_width=1d`).
- Follows `has_more` and `next_page` for up to 5 pages.
- Sums billed `amount.value` across buckets and optionally computes remaining percentage against `monthly_budget_usd`.

### `ollama`
- Queries `<host>/api/ps` on the Ollama daemon (default `http://127.0.0.1:11434`). A host outside loopback must use `https://`.
- Reports loaded model VRAM (`size_vram`) in GiB and GPU offload percentage per model, `CPU` when no loaded model uses VRAM, or `idle` when no models are loaded.

## Adding a New Provider

1. Create `src/waybar_aibar/providers/<id>.py` exporting `fetch(cfg: dict[str, Any]) -> ProviderResult`.
2. Return `ProviderResult(id=..., name=..., available=True, sections=[...], balance=...)` on success, or `ProviderResult(id=..., name=..., available=False, status_note=status_note_for_exception(exc))` on error.
3. Register the provider in `src/waybar_aibar/providers/__init__.py` inside `PROVIDERS`.
4. Add default provider settings in `src/waybar_aibar/config.py` and `config.example.toml`.
5. Place a 24x24 SVG brand icon at `src/waybar_aibar/assets/icons/<id>.svg` and add unit tests using synthetic fixtures in `tests/test_aibar.py`.
