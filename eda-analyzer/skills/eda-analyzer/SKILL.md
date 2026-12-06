---
name: eda-analyzer
description: Analyze a dataset and run exploratory data analysis (EDA) on CSV, Excel, JSON, or Parquet files. Profiles shape, types, missing values, duplicates, distributions, outliers, correlations, and category balance, then writes a short findings report with charts. Use this skill whenever the user asks to explore, analyze, profile, summarize, understand, or "look at" a dataset, asks for EDA, data quality checks, or "what's in this data", or hands over a data file and wants insights before modeling, even if they never say "EDA".
---

# EDA Analyzer

Goal: help the user understand a dataset fast, and find the problems that would hurt later work (modeling, dashboards, decisions). A good EDA ends with findings and next steps, not a dump of statistics.

## Workflow

### 1. Confirm the data and the goal
- Find the file (ask for the path only if it is not obvious). Note the format and size.
- If the user mentioned a goal (for example "predict churn", "sales report"), note the **target column** and the **business question**. This decides which relationships matter. If no goal is given, do a general EDA and say so. Do not stop to ask.

### 2. Check the environment first
Run `python -c "import pandas, numpy, matplotlib"`. If it fails (for example a NumPy 1.x/2.x mismatch), do not fix the user's global environment silently. Make a throwaway venv in the scratchpad or `.eda-venv/`, install `pandas matplotlib openpyxl pyarrow`, and use that. Tell the user what you did.

### 3. Run the profiler
The bundled script does the repetitive work and prints a compact report:

```bash
python <skill_dir>/scripts/profile_data.py <data_file> [--target COL] [--out eda_output] [--sheet NAME]
```

`<skill_dir>` is the folder that contains this SKILL.md (the "Base directory" shown when the skill loads). The script is in its `scripts/` subfolder.

It writes `eda_output/profile.json`, `eda_output/summary.md`, and PNG charts in `eda_output/plots/`. Large files are sampled for plots only. All statistics use the full data.

Read `summary.md` and look at the main charts. Then go deeper by hand where the data asks for it (see step 4). Do not just paste the script output at the user.

### 4. Investigate what stands out
Use short, targeted pandas code for follow-ups. Common ones:

| Signal | Follow-up |
|---|---|
| Column is >40% missing | Is it missing at random? Compare other columns for rows with and without the value. Consider dropping. |
| Numeric column stored as `object` | Look for `"N/A"`, `"-"`, currency symbols, thousands separators. |
| Date-like strings | Parse them. Check range, gaps, and time trend of the target or row counts. |
| High skew or extreme outliers | Check if outliers are errors (negative age, 9999 codes) or real. Suggest log transform for modeling. |
| High-cardinality categories | Check top values, rare-level share, and typos (`"NY"`, `"ny "`, `"New York"`). |
| Two columns correlate > 0.9 | Flag as redundant. Check for leakage if one is close to the target. |
| Constant or near-constant columns | Flag for removal. |
| ID-like columns (unique per row) | Flag. Exclude from modeling. |
| Imbalanced target | Report class shares. Mention the effect on metrics. |
| Duplicate rows or duplicate keys | Report the count. Check if they are exact copies or conflicting records. |

If a target is given, check each feature against it: numeric vs numeric (correlation, scatter), categorical vs numeric target (group means), and any feature that looks too good (possible leakage).

### 5. Report
Keep it short and decision-oriented. Use this structure:

```
## Dataset overview
rows × columns, memory, column types, one-line description of what the data seems to be

## Data quality issues  (most serious first)
- issue, where, how big, suggested fix

## Key findings
- 3–6 bullets about distributions, relationships, and patterns that matter for the goal

## Recommended next steps
- concrete cleaning, feature, or modeling steps

## Files
- eda_output/summary.md, plots/...
```

Rules for the report:
- Give numbers, not adjectives ("23% missing in `income`", not "a lot missing").
- Separate **what the data shows** from **what you guess** (for example why a value is missing).
- Mention how you handled sampling, parsing, or dropped rows, so the user can trust the results.
- Do not modify or overwrite the user's source file. Write outputs to the output folder only.
- Do not claim causes from correlations.

## Things to watch for
- Treat the data as possibly sensitive. Do not print rows with personal details (emails, phones, names) into the report. Show column names and aggregates instead.
- Pass `--sheet` for multi-sheet Excel files, or run once per sheet if they are different tables.
- If the file is too big for memory (several GB), read a sample or use `pyarrow`/`polars` chunking and say that results are on a sample.
