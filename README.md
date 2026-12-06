# claude-plugins

Claude Code plugins.

## Plugins

| Plugin | What it does |
|---|---|
| `eda-analyzer` | Profiles a dataset (CSV, Excel, JSON, Parquet) and writes an EDA report with charts. |

## Install

```
/plugin marketplace add <github-user>/<repo-name>
/plugin install eda-analyzer@aman-plugins
```

The profiler script needs `pandas` and `matplotlib` (plus `openpyxl` for Excel, `pyarrow` for Parquet).
