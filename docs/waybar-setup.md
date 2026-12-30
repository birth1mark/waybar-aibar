# Waybar Setup

`waybar-aibar` supports two layouts: a grouped multi-module strip with individual SVG brand icons (recommended) or a single combined text module.

## 1. Grouped Modules with SVG Icons (Recommended)

Generate the exact JSONC and CSS for your `enabled` list:

```bash
waybar-aibar --print-waybar-snippet
```

Add `"group/ai-quota"` to `"modules-right"` (or `"modules-left"`) in `~/.config/waybar/config.jsonc`, then paste the generated `group/ai-quota` and `custom/ai-*` blocks. See [`../waybar/config.snippet.jsonc`](../waybar/config.snippet.jsonc) for the full example.

Paste the CSS rules from [`../waybar/style.snippet.css`](../waybar/style.snippet.css) into `~/.config/waybar/style.css`. Waybar resolves `url("icons/<id>.svg")` relative to `~/.config/waybar/`.

Because all `custom/ai-*` modules share the same `cache_ttl` (25 seconds by default) protected by `fcntl.flock`, Waybar spawns them in parallel on startup or click without duplicating API calls.

## 2. Single Combined Module

If you prefer one module without `group/ai-quota`:

```jsonc
"custom/ai-quota": {
  "exec": "waybar-aibar --all",
  "return-type": "json",
  "interval": 300,
  "signal": 9,
  "on-click": "waybar-aibar --refresh"
}
```

## 3. Tooltip Styling

Waybar tooltips render Pango markup inside `<tt>...</tt>`. To ensure monospace alignment and a dark background matching dark compositors:

```css
tooltip {
  background-color: rgba(22, 22, 24, 0.96);
  border: 1px solid rgba(255, 255, 255, 0.10);
  border-radius: 10px;
  color: #ececef;
}

tooltip label {
  color: #ececef;
  padding: 4px 6px;
}
```

## 4. Compositor Notes (Hyprland / Sway / Niri)

- **Environment variables:** Waybar started by a display manager or compositor often lacks variables defined only in `.bashrc` or `.zshrc`. Keep `scan_shell_rc = true` enabled for `deepseek` and `openrouter`, or export your keys in `~/.config/environment.d/*.conf`.
- **Click to refresh:** Clicking any module runs `waybar-aibar --refresh`, which deletes the cache file and sends `SIGRTMIN+9` to `waybar`. If you change `signal` in `config.toml`, update `"signal"` in `config.jsonc` to match.
