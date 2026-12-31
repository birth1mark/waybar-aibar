# Waybar Setup

`waybar-aibar` supports two layouts: a grouped multi-module strip with individual SVG brand icons (recommended) or a single combined text module.

## 1. Grouped Modules with SVG Icons (Recommended)

Generate the exact JSONC and CSS for your `enabled` list:

```bash
waybar-aibar --print-waybar-snippet
```

Add `"group/ai-quota"` to `"modules-right"` (or `"modules-left"`) in `~/.config/waybar/config.jsonc`, then paste the generated `group/ai-quota` and `custom/ai-*` blocks. See [`../waybar/config.snippet.jsonc`](../waybar/config.snippet.jsonc) for the full example.

- **Unified hover tooltip:** With `tooltip_scope = "all"` (the default), hovering over any icon displays all enabled providers together, with the hovered provider marked by `▸`.
- **Left-click:** Runs `waybar-aibar --refresh` to invalidate the shared cache and refresh every module at once.
- **Right-click:** Runs `waybar-aibar --open <provider>` to open the provider's usage/billing dashboard in your default browser.

Paste the CSS rules from [`../waybar/style.snippet.css`](../waybar/style.snippet.css) into `~/.config/waybar/style.css` to wrap `group/ai-quota` in a subtle capsule and render `url("icons/<id>.svg")` relative to `~/.config/waybar/`.

Because all `custom/ai-*` modules share the same per-provider caches (`cache_ttl`, 25 seconds by default) protected by `fcntl.flock`, Waybar spawns them in parallel on startup or click without duplicating API calls.

### Optional Expandable Drawer

If you enable many providers on a narrow monitor, add `"drawer"` inside `"group/ai-quota"` so Waybar shows only the first module until you hover over it:

```jsonc
"group/ai-quota": {
  "orientation": "horizontal",
  "drawer": {
    "transition-duration": 250,
    "transition-left-to-right": false
  },
  "modules": [
    "custom/ai-antigravity",
    "custom/ai-claude",
    "custom/ai-codex",
    "custom/ai-deepseek"
  ]
}
```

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
- **Click to refresh:** Clicking any module runs `waybar-aibar --refresh`, which deletes the cache files and sends `SIGRTMIN+9` to `waybar`. If you change `signal` in `config.toml`, update `"signal"` in `config.jsonc` to match.
