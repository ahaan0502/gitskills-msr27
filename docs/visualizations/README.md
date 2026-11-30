# D3 results explorer

This directory contains the aggregate-only GitHub Pages visualization site for experiments E0–E6.

To host it with GitHub Pages, set the Pages source to the repository's `/docs` directory. The visualization is then available at `/visualizations/` (or open `index.html` directly from this directory). The page loads D3 v7 from jsDelivr and reads the compact snapshot in `data/figures.json`.

The snapshot is generated from ignored experiment outputs with:

```text
python scripts/55_build_visualization_data.py
```

It contains aggregate measures only. Raw skill text, repository identifiers, author identities, commit messages, and identifying n-grams are intentionally excluded.
