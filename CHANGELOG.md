# Changelog

## 0.1.0 — first preview

- Desktop app (PySide6) for Linux, macOS and Windows: project dashboard, template gallery, LaTeX editor,
  PDF viewer with two-way SyncTeX, problems panel with errors linked to the source.
- Compiles with the TeX already installed: latexmk, Tectonic, or pdfLaTeX / XeLaTeX / LuaLaTeX with BibTeX or Biber.
- 15 templates, Overleaf-compatible `.zip` import and export, saved versions with diffs and restore.
- Completion for 900 commands, 100 environments, 190 packages, labels, citations and files; snippets; symbol palette.
- Optional AI assistant (local models through Ollama, any OpenAI-compatible endpoint, or Anthropic).
- Plugins (built-in: word count, symbol palette), command palette, light and dark themes.
- `opentex` command line: `new`, `templates`, `compile`, `import`, `export`, `doctor`.
- Nix flake (`opentex`, `opentex-full` with TeX Live), PyInstaller builds in GitHub Actions.
