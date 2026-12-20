# Noctalia template for OpenTeX

`opentex.json` is a Noctalia user template. Noctalia renders it with the active
palette whenever the palette changes; OpenTeX's **Desktop** theme reads the result
and follows it live.

Add it to Noctalia's config (`~/.config/noctalia/config.toml` or a drop-in):

```toml
[theme.templates.user.opentex]
input_path  = "/path/to/opentex/data/noctalia/opentex.json"
output_path = "$XDG_CONFIG_HOME/OpenTeX/desktop-palette.json"
```

`opentex doctor` prints the template's installed path. The Nix package also puts
it at `share/opentex/noctalia-template.json`.
