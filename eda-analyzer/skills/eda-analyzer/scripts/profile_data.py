"""Quick EDA profiler.

Usage:
    python profile_data.py data.csv [--target COL] [--out eda_output] [--sheet NAME]

Writes <out>/profile.json, <out>/summary.md and <out>/plots/*.png.
Needs: pandas, numpy, matplotlib (openpyxl for .xlsx, pyarrow for .parquet).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

PLOT_SAMPLE = 50_000  # rows used for plots only
MAX_NUMERIC_PLOTS = 12
MAX_CATEGORY_PLOTS = 8
HIGH_MISSING = 0.4
HIGH_CORR = 0.9


def load(path: Path, sheet: str | None) -> pd.DataFrame:
    ext = path.suffix.lower()
    if ext in {".csv", ".txt"}:
        try:
            return pd.read_csv(path, low_memory=False)
        except UnicodeDecodeError:
            return pd.read_csv(path, low_memory=False, encoding="latin-1")
    if ext == ".tsv":
        return pd.read_csv(path, sep="\t", low_memory=False)
    if ext in {".xlsx", ".xls"}:
        return pd.read_excel(path, sheet_name=sheet or 0)
    if ext == ".json":
        try:
            return pd.read_json(path)
        except ValueError:
            return pd.read_json(path, lines=True)
    if ext == ".parquet":
        return pd.read_parquet(path)
    sys.exit(f"Unsupported file type: {ext}")


def coerce_types(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Convert object columns that are really numbers or dates. Returns notes."""
    notes: list[str] = []
    df = df.copy()
    for col in df.select_dtypes(include="object").columns:
        s = df[col].dropna().astype(str).str.strip()
        if s.empty:
            continue
        cleaned = s.str.replace(r"[,$€£%\s]", "", regex=True)
        as_num = pd.to_numeric(cleaned, errors="coerce")
        if as_num.notna().mean() > 0.95:
            df[col] = pd.to_numeric(
                df[col].astype(str).str.strip().str.replace(r"[,$€£%\s]", "", regex=True),
                errors="coerce",
            )
            notes.append(f"`{col}`: text converted to numbers")
            continue
        if s.str.contains(r"\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}", regex=True).mean() > 0.9:
            parsed = pd.to_datetime(df[col], errors="coerce")
            if parsed.notna().mean() > 0.9:
                df[col] = parsed
                notes.append(f"`{col}`: text converted to dates")
    return df, notes


def numeric_stats(s: pd.Series) -> dict:
    s = s.dropna()
    if s.empty:
        return {}
    q1, q3 = s.quantile(0.25), s.quantile(0.75)
    iqr = q3 - q1
    outliers = int(((s < q1 - 1.5 * iqr) | (s > q3 + 1.5 * iqr)).sum()) if iqr > 0 else 0
    return {
        "mean": float(s.mean()),
        "std": float(s.std()) if len(s) > 1 else 0.0,
        "min": float(s.min()),
        "p25": float(q1),
        "median": float(s.median()),
        "p75": float(q3),
        "max": float(s.max()),
        "skew": float(s.skew()) if len(s) > 2 else 0.0,
        "zeros": int((s == 0).sum()),
        "negatives": int((s < 0).sum()),
        "outliers_iqr": outliers,
    }


def profile(df: pd.DataFrame, target: str | None) -> dict:
    n = len(df)
    cols = {}
    for c in df.columns:
        s = df[c]
        info = {
            "dtype": str(s.dtype),
            "missing": int(s.isna().sum()),
            "missing_pct": round(float(s.isna().mean() * 100), 2),
            "unique": int(s.nunique(dropna=True)),
        }
        if pd.api.types.is_bool_dtype(s):
            info["kind"] = "boolean"
        elif pd.api.types.is_numeric_dtype(s):
            info["kind"] = "numeric"
            info.update(numeric_stats(s))
        elif pd.api.types.is_datetime64_any_dtype(s):
            info["kind"] = "datetime"
            if s.notna().any():
                info["min"], info["max"] = str(s.min()), str(s.max())
        else:
            info["kind"] = "categorical"
            vc = s.value_counts(dropna=True).head(5)
            info["top_values"] = {str(k): int(v) for k, v in vc.items()}
            # whitespace/case variants hint at typos
            raw = s.dropna().astype(str)
            norm = raw.str.strip().str.lower()
            info["case_whitespace_variants"] = int(raw.nunique() - norm.nunique())
        info["constant"] = info["unique"] <= 1
        info["id_like"] = bool(n > 20 and info["unique"] == n - info["missing"] and info["kind"] != "numeric")
        cols[c] = info

    num_cols = [c for c, i in cols.items() if i["kind"] == "numeric"]
    corr_pairs = []
    if len(num_cols) >= 2:
        corr = df[num_cols].corr(numeric_only=True)
        for i, a in enumerate(num_cols):
            for b in num_cols[i + 1:]:
                v = corr.loc[a, b]
                if pd.notna(v) and abs(v) >= HIGH_CORR:
                    corr_pairs.append({"a": a, "b": b, "corr": round(float(v), 3)})

    result = {
        "rows": n,
        "columns": len(df.columns),
        "memory_mb": round(float(df.memory_usage(deep=True).sum() / 1e6), 2),
        "duplicate_rows": int(df.duplicated().sum()),
        "columns_detail": cols,
        "high_correlation_pairs": corr_pairs,
    }

    if target and target in df.columns:
        t = df[target]
        tinfo: dict = {"column": target, "kind": cols[target]["kind"]}
        if cols[target]["kind"] == "numeric" and cols[target]["unique"] > 10:
            c = df[num_cols].corr(numeric_only=True)[target].drop(target, errors="ignore")
            tinfo["top_correlations"] = {
                k: round(float(v), 3) for k, v in c.reindex(c.abs().sort_values(ascending=False).index).head(10).items()
            }
        else:
            shares = t.value_counts(normalize=True, dropna=False)
            tinfo["class_share_pct"] = {str(k): round(float(v * 100), 2) for k, v in shares.items()}
        result["target"] = tinfo
    return result


def save_plots(df: pd.DataFrame, prof: dict, out: Path) -> list[str]:
    plots = out / "plots"
    plots.mkdir(parents=True, exist_ok=True)
    files: list[str] = []
    d = df.sample(PLOT_SAMPLE, random_state=0) if len(df) > PLOT_SAMPLE else df
    cols = prof["columns_detail"]
    num = [c for c, i in cols.items() if i["kind"] == "numeric" and i["unique"] > 1]
    cat = [c for c, i in cols.items() if i["kind"] == "categorical" and 1 < i["unique"] <= 30]

    # missing values
    miss = df.isna().mean().sort_values(ascending=False)
    miss = miss[miss > 0].head(30)
    if not miss.empty:
        fig, ax = plt.subplots(figsize=(8, max(2, 0.3 * len(miss) + 1)))
        (miss[::-1] * 100).plot.barh(ax=ax, color="#d9534f")
        ax.set_xlabel("% missing")
        ax.set_title("Missing values by column")
        fig.tight_layout()
        p = plots / "missing.png"
        fig.savefig(p, dpi=110)
        plt.close(fig)
        files.append(str(p))

    # numeric histograms
    for c in num[:MAX_NUMERIC_PLOTS]:
        fig, axes = plt.subplots(1, 2, figsize=(9, 3))
        d[c].dropna().plot.hist(bins=40, ax=axes[0], color="#4c78a8")
        axes[0].set_title(f"{c}: distribution")
        d[c].dropna().plot.box(ax=axes[1], vert=False)
        axes[1].set_title("boxplot")
        fig.tight_layout()
        p = plots / f"num_{_safe(c)}.png"
        fig.savefig(p, dpi=100)
        plt.close(fig)
        files.append(str(p))

    # category counts
    for c in cat[:MAX_CATEGORY_PLOTS]:
        vc = d[c].value_counts().head(15)
        fig, ax = plt.subplots(figsize=(7, max(2, 0.3 * len(vc) + 1)))
        vc[::-1].plot.barh(ax=ax, color="#59a14f")
        ax.set_title(f"{c}: top values")
        fig.tight_layout()
        p = plots / f"cat_{_safe(c)}.png"
        fig.savefig(p, dpi=100)
        plt.close(fig)
        files.append(str(p))

    # correlation heatmap
    if len(num) >= 2:
        use = num[:25]
        corr = d[use].corr(numeric_only=True)
        fig, ax = plt.subplots(figsize=(0.5 * len(use) + 3, 0.5 * len(use) + 2))
        im = ax.imshow(corr, cmap="coolwarm", vmin=-1, vmax=1)
        ax.set_xticks(range(len(use)), use, rotation=90)
        ax.set_yticks(range(len(use)), use)
        fig.colorbar(im, ax=ax, shrink=0.8)
        ax.set_title("Correlation (numeric columns)")
        fig.tight_layout()
        p = plots / "correlation.png"
        fig.savefig(p, dpi=110)
        plt.close(fig)
        files.append(str(p))
    return files


def _safe(name: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in str(name))[:60]


def write_summary(prof: dict, notes: list[str], plot_files: list[str], out: Path, src: Path) -> str:
    cols = prof["columns_detail"]
    L = [f"# EDA summary: {src.name}", ""]
    L.append(f"- Rows: **{prof['rows']:,}**, columns: **{prof['columns']}**, memory: {prof['memory_mb']} MB")
    L.append(f"- Duplicate rows: **{prof['duplicate_rows']:,}**")
    kinds: dict[str, int] = {}
    for i in cols.values():
        kinds[i["kind"]] = kinds.get(i["kind"], 0) + 1
    L.append("- Column types: " + ", ".join(f"{k}={v}" for k, v in kinds.items()))
    if notes:
        L += ["", "## Type fixes applied (in memory only)"] + [f"- {n}" for n in notes]

    issues = []
    for c, i in cols.items():
        if i["missing_pct"] >= HIGH_MISSING * 100:
            issues.append(f"`{c}`: {i['missing_pct']}% missing")
        if i["constant"]:
            issues.append(f"`{c}`: constant or empty column")
        if i["id_like"]:
            issues.append(f"`{c}`: looks like an ID (unique per row)")
        if i.get("case_whitespace_variants", 0) > 0:
            issues.append(f"`{c}`: {i['case_whitespace_variants']} values differ only by case/spaces")
        if i.get("negatives", 0) > 0 and i["kind"] == "numeric":
            issues.append(f"`{c}`: {i['negatives']} negative values (check if valid)")
        if i.get("outliers_iqr", 0) > 0 and prof["rows"] and i["outliers_iqr"] / prof["rows"] > 0.05:
            issues.append(f"`{c}`: {i['outliers_iqr']} IQR outliers ({i['outliers_iqr'] / prof['rows']:.0%})")
        if abs(i.get("skew", 0)) > 2:
            issues.append(f"`{c}`: highly skewed (skew={i['skew']:.1f})")
    for p in prof["high_correlation_pairs"]:
        issues.append(f"`{p['a']}` and `{p['b']}`: correlation {p['corr']}")
    if prof["duplicate_rows"]:
        issues.append(f"{prof['duplicate_rows']:,} duplicate rows")
    L += ["", "## Flags"] + ([f"- {x}" for x in issues] or ["- none found by the automatic checks"])

    if "target" in prof:
        t = prof["target"]
        L += ["", f"## Target: `{t['column']}`"]
        if "class_share_pct" in t:
            L += [f"- `{k}`: {v}%" for k, v in t["class_share_pct"].items()]
        if "top_correlations" in t:
            L += [f"- corr with `{k}`: {v}" for k, v in t["top_correlations"].items()]

    L += ["", "## Columns", "", "| column | kind | missing % | unique | notes |", "|---|---|---|---|---|"]
    for c, i in cols.items():
        note = ""
        if i["kind"] == "numeric" and "median" in i:
            note = f"median {i['median']:.4g}, range {i['min']:.4g} to {i['max']:.4g}"
        elif i["kind"] == "categorical":
            note = "top: " + ", ".join(f"{k} ({v})" for k, v in list(i["top_values"].items())[:3])
        elif i["kind"] == "datetime":
            note = f"{i.get('min', '')[:10]} to {i.get('max', '')[:10]}"
        L.append(f"| {c} | {i['kind']} | {i['missing_pct']} | {i['unique']} | {note} |".replace("\n", " "))

    if plot_files:
        L += ["", "## Plots"] + [f"- {Path(p).as_posix()}" for p in plot_files]
    text = "\n".join(L) + "\n"
    (out / "summary.md").write_text(text, encoding="utf-8")
    return text


def main() -> None:
    ap = argparse.ArgumentParser(description="Quick EDA profiler")
    ap.add_argument("path", type=Path)
    ap.add_argument("--target", help="target column (optional)")
    ap.add_argument("--out", type=Path, default=Path("eda_output"))
    ap.add_argument("--sheet", help="Excel sheet name (default: first)")
    ap.add_argument("--no-plots", action="store_true")
    args = ap.parse_args()

    if not args.path.exists():
        sys.exit(f"File not found: {args.path}")
    df = load(args.path, args.sheet)
    if df.empty:
        sys.exit("The file loaded but has no rows.")
    if args.target and args.target not in df.columns:
        print(f"Warning: target '{args.target}' not in columns: {list(df.columns)}", file=sys.stderr)

    df, notes = coerce_types(df)
    args.out.mkdir(parents=True, exist_ok=True)
    prof = profile(df, args.target)
    plot_files = [] if args.no_plots else save_plots(df, prof, args.out)
    (args.out / "profile.json").write_text(json.dumps(prof, indent=2, default=str), encoding="utf-8")
    print(write_summary(prof, notes, plot_files, args.out, args.path))


if __name__ == "__main__":
    main()
