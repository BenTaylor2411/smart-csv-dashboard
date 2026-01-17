import os
import sys
import math
import threading
import subprocess
from datetime import datetime

import pandas as pd
import customtkinter as ctk
import tkinter as tk
from tkinter import filedialog, messagebox

from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg


THEME = {
    "bg": "#0B1220",
    "panel": "#0F1A2B",
    "card": "#111F35",
    "card2": "#0E1B2E",
    "border": "#1B2A44",
    "text": "#E6EDF6",
    "muted": "#9AA8BD",
    "blue":  "#2D7FF9",
    "cyan":  "#2ED3EA",
    "amber": "#FBBF24",
    "red":   "#EF4444",
    "green": "#22C55E",
    "purple":"#A855F7",
    "grid": "#1A2A46",
}

KPI_COLORS = [
    ("Recipients", THEME["card"], THEME["cyan"]),
    ("Rows",       THEME["card"], THEME["blue"]),
    ("Missing %",  THEME["card"], THEME["amber"]),
    ("Numeric",    THEME["card"], THEME["purple"]),
    ("Categorical",THEME["card"], THEME["green"]),
    ("Dates",      THEME["card"], THEME["red"]),
]


def open_path(path: str):
    try:
        if sys.platform.startswith("win"):
            if hasattr(os, "startfile"):
                os.startfile(path)
            else:
                subprocess.run(["explorer", path], check=False)
        elif sys.platform == "darwin":
            subprocess.run(["open", path], check=False)
        else:
            subprocess.run(["xdg-open", path], check=False)
    except Exception:
        messagebox.showinfo("Open", f"Couldn't open automatically:\n\n{path}")


def safe_read_csv(path: str, sep: str = ",", encoding: str | None = None) -> pd.DataFrame:
    if encoding:
        return pd.read_csv(path, sep=sep, encoding=encoding)
    try:
        return pd.read_csv(path, sep=sep, encoding="utf-8")
    except UnicodeDecodeError:
        return pd.read_csv(path, sep=sep, encoding="latin-1")


def pct(x: float) -> str:
    return f"{x*100:.1f}%"


def fmt_int(n: int) -> str:
    return f"{n:,}"


def fmt_float(x: float) -> str:
    try:
        x = float(x)
        if math.isnan(x) or math.isinf(x):
            return "-"
    except Exception:
        return str(x)
    if abs(x) >= 1_000_000:
        return f"{x:,.2g}"
    if abs(x) >= 10_000:
        return f"{x:,.0f}"
    if abs(x) >= 100:
        return f"{x:,.1f}"
    return f"{x:,.3g}"


def detect_date_candidates(df: pd.DataFrame, max_cols: int = 8):
    cands = []
    for c in df.columns:
        name = str(c).lower()
        if any(k in name for k in ["date", "time", "timestamp", "created", "updated", "sent_at"]):
            cands.append(c)
    cands = cands[:max_cols]

    parsed = []
    for c in cands:
        s = df[c]
        if pd.api.types.is_datetime64_any_dtype(s):
            parsed.append(c)
            continue
        try:
            dt = pd.to_datetime(s, errors="coerce", infer_datetime_format=True)
            ok = dt.notna().mean()
            if ok >= 0.6 and dt.notna().sum() >= 10:
                parsed.append(c)
        except Exception:
            pass
    return parsed


def smart_column_sets(df: pd.DataFrame):
    numeric = list(df.select_dtypes(include=["number"]).columns)
    categorical = list(df.select_dtypes(include=["object", "string", "category", "bool"]).columns)
    date_cols = detect_date_candidates(df)

    cat_info = []
    for c in categorical:
        try:
            nunique = int(df[c].nunique(dropna=True))
        except Exception:
            nunique = 0
        cat_info.append((c, nunique))

    cat_info.sort(key=lambda x: x[1])
    low_card = [c for c, n in cat_info if 2 <= n <= 20]
    mid_card = [c for c, n in cat_info if 21 <= n <= 80]

    missing_counts = df.isna().sum().sort_values(ascending=False)
    missing_cols = list(missing_counts[missing_counts > 0].index)

    return {
        "numeric": numeric,
        "categorical": categorical,
        "date": date_cols,
        "low_card": low_card,
        "mid_card": mid_card,
        "missing_cols": missing_cols,
        "missing_counts": missing_counts,
    }


def compute_kpis(df: pd.DataFrame, sets: dict):
    rows = int(len(df))
    cols = int(df.shape[1])
    total_cells = rows * cols if rows and cols else 0
    missing_total = int(df.isna().sum().sum())
    missing_ratio = (missing_total / total_cells) if total_cells else 0.0

    recipient_like = None
    for c in df.columns:
        lc = str(c).lower()
        if lc in ["recipient", "email", "user", "name", "player", "customer"]:
            recipient_like = c
            break

    recipients = "-"
    if recipient_like:
        try:
            recipients = fmt_int(int(df[recipient_like].nunique(dropna=True)))
        except Exception:
            recipients = "-"

    return {
        "rows": rows,
        "cols": cols,
        "missing_total": missing_total,
        "missing_ratio": missing_ratio,
        "numeric_count": len(sets["numeric"]),
        "categorical_count": len(sets["categorical"]),
        "date_count": len(sets["date"]),
        "recipients": recipients,
    }


def choose_time_series(df: pd.DataFrame, sets: dict):
    if not sets["date"] or not sets["numeric"]:
        return None, None
    date_col = sets["date"][0]

    preferred = []
    for c in sets["numeric"]:
        name = str(c).lower()
        score = 0
        for kw in ["count", "click", "open", "phish", "amount", "sales", "revenue", "score", "minutes", "time", "cost"]:
            if kw in name:
                score += 1
        preferred.append((score, c))
    preferred.sort(reverse=True, key=lambda x: x[0])
    value_col = preferred[0][1] if preferred else sets["numeric"][0]
    return date_col, value_col


def choose_category_for_pie(df: pd.DataFrame, sets: dict):
    candidates = sets["low_card"] + sets["mid_card"] + sets["categorical"]
    for c in candidates:
        try:
            nunique = int(df[c].nunique(dropna=True))
            if 2 <= nunique <= 10:
                return c
        except Exception:
            pass
    return None


def style_axes(ax, title: str):
    ax.set_title(title, fontsize=11, fontweight="bold", color=THEME["text"], pad=10)
    ax.set_facecolor(THEME["card2"])
    ax.grid(True, color=THEME["grid"], linewidth=0.8, alpha=0.7)
    ax.set_axisbelow(True)

    for spine in ["top", "right"]:
        ax.spines[spine].set_visible(False)
    ax.spines["left"].set_color(THEME["border"])
    ax.spines["bottom"].set_color(THEME["border"])

    ax.tick_params(colors=THEME["muted"], labelsize=9)
    ax.yaxis.label.set_color(THEME["muted"])
    ax.xaxis.label.set_color(THEME["muted"])


def new_fig(w=5.4, h=3.2, dpi=120):
    fig = Figure(figsize=(w, h), dpi=dpi)
    fig.patch.set_facecolor(THEME["card2"])
    return fig


def chart_line_time(df: pd.DataFrame, date_col: str, value_col: str, title: str):
    d = df[date_col]
    if not pd.api.types.is_datetime64_any_dtype(d):
        d = pd.to_datetime(d, errors="coerce", infer_datetime_format=True)

    v = df[value_col]
    mask = d.notna() & v.notna()

    fig = new_fig(w=11.3, h=3.3, dpi=120)
    ax = fig.add_subplot(111)
    style_axes(ax, title)

    if mask.sum() < 5:
        ax.text(0.5, 0.5, "Not enough time-series data", ha="center", va="center", color=THEME["muted"])
        ax.set_axis_off()
        fig.tight_layout()
        return fig

    tmp = pd.DataFrame({"d": d[mask], "v": v[mask]}).sort_values("d").set_index("d")
    points = len(tmp)
    freq = "D" if points <= 500 else "W"
    series = tmp["v"].resample(freq).mean()

    ax.plot(series.index, series.values, color=THEME["cyan"], linewidth=2.2)
    ax.fill_between(series.index, series.values, color=THEME["cyan"], alpha=0.12)

    ax.set_xlabel(date_col)
    ax.set_ylabel(value_col)

    fig.tight_layout(pad=1.1)
    return fig


def chart_donut_category(df: pd.DataFrame, col: str, title: str):
    s = df[col].astype("string")
    vc_full = s.value_counts(dropna=True)
    vc = vc_full.head(6)
    other = vc_full.iloc[6:].sum() if vc_full.shape[0] > 6 else 0
    if other > 0:
        vc.loc["Other"] = other

    fig = new_fig(w=4.8, h=3.2, dpi=120)
    ax = fig.add_subplot(111)
    ax.set_facecolor(THEME["card2"])
    ax.set_title(title, fontsize=11, fontweight="bold", color=THEME["text"], pad=10)

    if len(vc) == 0:
        ax.text(0.5, 0.5, "No categories", ha="center", va="center", color=THEME["muted"])
        ax.set_axis_off()
        fig.tight_layout()
        return fig

    colors = [THEME["cyan"], THEME["blue"], THEME["amber"], THEME["purple"], THEME["green"], THEME["red"], THEME["muted"]]
    wedges, _ = ax.pie(vc.values, startangle=90, colors=colors[:len(vc)],
                       wedgeprops=dict(width=0.42, edgecolor=THEME["card2"]))

    ax.text(0, 0, f"{vc.sum():,}\nrows", ha="center", va="center", color=THEME["text"], fontsize=10, fontweight="bold")

    ax.legend(wedges, [str(x) for x in vc.index], loc="center left", bbox_to_anchor=(1.0, 0.5),
              frameon=False, labelcolor=THEME["muted"], fontsize=9)

    fig.tight_layout(pad=1.0)
    return fig


def chart_missing_bar(df: pd.DataFrame, title: str):
    missing = df.isna().sum().sort_values(ascending=False)
    missing = missing[missing > 0].head(12)

    fig = new_fig()
    ax = fig.add_subplot(111)
    style_axes(ax, title)

    if len(missing) == 0:
        ax.text(0.5, 0.5, "No missing values", ha="center", va="center", color=THEME["muted"])
        ax.set_axis_off()
    else:
        ax.bar(missing.index.astype(str), missing.values, color=THEME["amber"])
        ax.tick_params(axis="x", rotation=25)
        ax.set_ylabel("Count")

    fig.tight_layout(pad=1.0)
    return fig


def chart_top_categories_bar(df: pd.DataFrame, col: str, title: str):
    s = df[col].astype("string")
    vc = s.value_counts(dropna=True).head(10)

    fig = new_fig()
    ax = fig.add_subplot(111)
    style_axes(ax, title)

    if len(vc) == 0:
        ax.text(0.5, 0.5, "No categories", ha="center", va="center", color=THEME["muted"])
        ax.set_axis_off()
    else:
        ax.bar(vc.index.astype(str), vc.values, color=THEME["blue"])
        ax.tick_params(axis="x", rotation=25)
        ax.set_ylabel("Count")

    fig.tight_layout(pad=1.0)
    return fig


def chart_scatter(df: pd.DataFrame, x: str, y: str, title: str):
    dx = df[x]
    dy = df[y]
    mask = dx.notna() & dy.notna()

    fig = new_fig()
    ax = fig.add_subplot(111)
    style_axes(ax, title)

    if mask.sum() == 0:
        ax.text(0.5, 0.5, "No paired data", ha="center", va="center", color=THEME["muted"])
        ax.set_axis_off()
    else:
        ax.scatter(dx[mask], dy[mask], s=22, color=THEME["cyan"], alpha=0.75, edgecolors="none")
        ax.set_xlabel(x)
        ax.set_ylabel(y)

    fig.tight_layout(pad=1.0)
    return fig


def chart_corr_heatmap(df: pd.DataFrame, cols: list[str], title: str):
    data = df[cols].dropna()
    corr = data.corr(numeric_only=True)

    fig = new_fig(w=5.4, h=3.2, dpi=120)
    ax = fig.add_subplot(111)
    ax.set_facecolor(THEME["card2"])
    ax.set_title(title, fontsize=11, fontweight="bold", color=THEME["text"], pad=10)

    if corr.shape[0] < 2:
        ax.text(0.5, 0.5, "Not enough numeric data", ha="center", va="center", color=THEME["muted"])
        ax.set_axis_off()
        fig.tight_layout()
        return fig

    im = ax.imshow(corr.values)

    ax.set_xticks(range(len(cols)))
    ax.set_yticks(range(len(cols)))
    ax.set_xticklabels(cols, rotation=45, ha="right", fontsize=8, color=THEME["muted"])
    ax.set_yticklabels(cols, fontsize=8, color=THEME["muted"])

    cb = fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    cb.ax.yaxis.set_tick_params(color=THEME["muted"])
    for tick in cb.ax.get_yticklabels():
        tick.set_color(THEME["muted"])

    for spine in ["top", "right"]:
        ax.spines[spine].set_visible(False)
    ax.spines["left"].set_color(THEME["border"])
    ax.spines["bottom"].set_color(THEME["border"])

    fig.tight_layout(pad=1.0)
    return fig


def generate_insights(df: pd.DataFrame, sets: dict, kpis: dict):
    notes = []
    insights = []

    if kpis["missing_ratio"] > 0.10:
        notes.append(f"Missing data is fairly high ({pct(kpis['missing_ratio'])}).")
    elif kpis["missing_ratio"] > 0.02:
        notes.append(f"There’s some missing data ({pct(kpis['missing_ratio'])}).")
    else:
        notes.append(f"Missing data is low ({pct(kpis['missing_ratio'])}).")

    if sets["missing_cols"]:
        top = sets["missing_counts"].head(5)
        cols_text = ", ".join([f"{c} ({int(top[c]):,})" for c in top.index if top[c] > 0])
        if cols_text:
            notes.append(f"Most missing values: {cols_text}")

    for c in sets["numeric"][:3]:
        s = df[c].dropna()
        if len(s) < 10:
            continue
        mean = float(s.mean())
        med = float(s.median())
        std = float(s.std()) if len(s) > 1 else 0.0
        if std > 0 and abs(mean - med) / (abs(std) + 1e-9) > 0.5:
            insights.append(f"{c} looks skewed (mean {fmt_float(mean)} vs median {fmt_float(med)}).")
        else:
            insights.append(f"{c} is fairly stable around {fmt_float(med)} (median).")

    cat = choose_category_for_pie(df, sets)
    if cat:
        vc = df[cat].astype("string").value_counts(dropna=True)
        if len(vc) > 0:
            share = float(vc.iloc[0] / vc.sum())
            insights.append(f"{cat}: top category is ~{pct(share)} of records.")

    if not insights:
        insights.append("Charts generated — explore the dashboard for patterns.")

    return {"notes": notes[:8], "insights": insights[:10]}


class DashboardApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.title("Smart CSV Dashboard")
        self.geometry("1480x900")
        self.minsize(1200, 720)
        self.configure(fg_color=THEME["bg"])

        self.csv_path = tk.StringVar(value="")
        self.sep = tk.StringVar(value=",")
        self.encoding = tk.StringVar(value="")
        self.status = tk.StringVar(value="Ready.")

        self.df = None
        self.kpis = None
        self.insight_pack = None
        self._last_dataset_name = None
        self._last_sets = None

        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self._build_sidebar()
        self._build_main()

    def _build_sidebar(self):
        self.sidebar = ctk.CTkFrame(self, corner_radius=22, fg_color=THEME["panel"], border_color=THEME["border"], border_width=1)
        self.sidebar.grid(row=0, column=0, sticky="nsw", padx=16, pady=16)
        self.sidebar.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(self.sidebar, text="Dashboard", font=ctk.CTkFont(size=18, weight="bold"), text_color=THEME["text"]).grid(row=0, column=0, sticky="w", padx=16, pady=(16, 4))
        ctk.CTkLabel(self.sidebar, text="CSV → visuals + insights", text_color=THEME["muted"]).grid(row=1, column=0, sticky="w", padx=16, pady=(0, 14))

        ctk.CTkLabel(self.sidebar, text="CSV File", text_color=THEME["muted"]).grid(row=2, column=0, sticky="w", padx=16)
        r = ctk.CTkFrame(self.sidebar, corner_radius=16, fg_color=THEME["card"], border_color=THEME["border"], border_width=1)
        r.grid(row=3, column=0, sticky="ew", padx=16, pady=(8, 10))
        r.grid_columnconfigure(0, weight=1)
        ctk.CTkEntry(r, textvariable=self.csv_path, fg_color=THEME["card2"], border_color=THEME["border"]).grid(row=0, column=0, sticky="ew", padx=10, pady=10)
        ctk.CTkButton(r, text="Browse", width=90, corner_radius=14, fg_color=THEME["blue"], hover_color="#1E64D6", command=self.browse_csv).grid(row=0, column=1, padx=(0, 10), pady=10)

        settings = ctk.CTkFrame(self.sidebar, corner_radius=18, fg_color=THEME["card"], border_color=THEME["border"], border_width=1)
        settings.grid(row=4, column=0, sticky="ew", padx=16, pady=(6, 10))
        settings.grid_columnconfigure((0, 1), weight=1)

        ctk.CTkLabel(settings, text="CSV Settings", text_color=THEME["text"], font=ctk.CTkFont(size=13, weight="bold")).grid(row=0, column=0, columnspan=2, sticky="w", padx=14, pady=(12, 6))

        ctk.CTkLabel(settings, text="Separator", text_color=THEME["muted"]).grid(row=1, column=0, sticky="w", padx=14)
        ctk.CTkEntry(settings, textvariable=self.sep, width=90, fg_color=THEME["card2"], border_color=THEME["border"]).grid(row=2, column=0, sticky="w", padx=14, pady=(6, 12))

        ctk.CTkLabel(settings, text="Encoding (optional)", text_color=THEME["muted"]).grid(row=1, column=1, sticky="w", padx=14)
        ctk.CTkEntry(settings, textvariable=self.encoding, fg_color=THEME["card2"], border_color=THEME["border"]).grid(row=2, column=1, sticky="ew", padx=14, pady=(6, 12))

        self.run_btn = ctk.CTkButton(self.sidebar, text="Generate Dashboard", height=44, corner_radius=16,
                                     fg_color=THEME["cyan"], hover_color="#1BB7CB", text_color="#001018",
                                     command=self.run)
        self.run_btn.grid(row=5, column=0, sticky="ew", padx=16, pady=(4, 10))

        self.progress = ctk.CTkProgressBar(self.sidebar, height=10, corner_radius=10, progress_color=THEME["cyan"])
        self.progress.grid(row=6, column=0, sticky="ew", padx=16, pady=(0, 8))
        self.progress.set(0)

        ctk.CTkLabel(self.sidebar, textvariable=self.status, text_color=THEME["muted"]).grid(row=7, column=0, sticky="w", padx=16, pady=(0, 10))

    def _build_main(self):
        self.main = ctk.CTkFrame(self, corner_radius=22, fg_color=THEME["bg"])
        self.main.grid(row=0, column=1, sticky="nsew", padx=(0, 16), pady=16)
        self.main.grid_columnconfigure(0, weight=1)
        self.main.grid_rowconfigure(2, weight=1)

        header = ctk.CTkFrame(self.main, corner_radius=18, fg_color=THEME["panel"], border_color=THEME["border"], border_width=1)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        header.grid_columnconfigure(0, weight=1)

        self.title_lbl = ctk.CTkLabel(header, text="Campaign / Dataset Name", font=ctk.CTkFont(size=16, weight="bold"), text_color=THEME["text"])
        self.title_lbl.grid(row=0, column=0, sticky="w", padx=16, pady=(14, 2))
        self.subtitle_lbl = ctk.CTkLabel(header, text="Upload a CSV to generate a dashboard-like report", text_color=THEME["muted"])
        self.subtitle_lbl.grid(row=1, column=0, sticky="w", padx=16, pady=(0, 14))

        self.kpi_row = ctk.CTkFrame(self.main, corner_radius=18, fg_color=THEME["bg"])
        self.kpi_row.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        for i in range(6):
            self.kpi_row.grid_columnconfigure(i, weight=1)

        self.kpi_vals = []
        for i, (name, bg, accent) in enumerate(KPI_COLORS):
            card = ctk.CTkFrame(self.kpi_row, corner_radius=18, fg_color=bg, border_color=THEME["border"], border_width=1)
            card.grid(row=0, column=i, sticky="ew", padx=8)

            top = ctk.CTkFrame(card, corner_radius=12, fg_color=accent)
            top.grid(row=0, column=0, sticky="ew", padx=12, pady=(12, 8))

            ctk.CTkLabel(top, text=name, text_color="#071422", font=ctk.CTkFont(size=11, weight="bold")).grid(row=0, column=0, sticky="w", padx=10, pady=6)

            val = ctk.CTkLabel(card, text="-", text_color=THEME["text"], font=ctk.CTkFont(size=16, weight="bold"))
            val.grid(row=1, column=0, sticky="w", padx=14, pady=(0, 12))
            self.kpi_vals.append(val)

        self.tabs = ctk.CTkTabview(self.main, corner_radius=18, fg_color=THEME["panel"],
                                  segmented_button_fg_color=THEME["card"],
                                  segmented_button_selected_color=THEME["blue"],
                                  segmented_button_unselected_color=THEME["card"],
                                  text_color=THEME["text"])
        self.tabs.grid(row=2, column=0, sticky="nsew", pady=(0, 12))

        self.tabs.add("Dashboard")
        self.tabs.add("Insights")
        self.tabs.add("Data Preview")

        dash = self.tabs.tab("Dashboard")
        dash.grid_rowconfigure(0, weight=1)
        dash.grid_columnconfigure(0, weight=1)
        self._build_dashboard_content(dash)

        ins = self.tabs.tab("Insights")
        ins.grid_rowconfigure(0, weight=1)
        ins.grid_columnconfigure(0, weight=1)
        self.insights_text = tk.Text(ins, wrap="word", relief="flat", bd=0, font=("Segoe UI", 10))
        self.insights_text.grid(row=0, column=0, sticky="nsew", padx=16, pady=16)
        self.insights_text.configure(bg=THEME["card2"], fg=THEME["text"], insertbackground=THEME["text"])

        prev = self.tabs.tab("Data Preview")
        prev.grid_rowconfigure(0, weight=1)
        prev.grid_columnconfigure(0, weight=1)
        self.preview_text = tk.Text(prev, wrap="none", relief="flat", bd=0, font=("Consolas", 10))
        self.preview_text.grid(row=0, column=0, sticky="nsew", padx=16, pady=16)
        self.preview_text.configure(bg=THEME["card2"], fg=THEME["text"], insertbackground=THEME["text"])

    def _build_dashboard_content(self, parent):
        parent.grid_rowconfigure(1, weight=1)
        parent.grid_columnconfigure(0, weight=1)

        top = ctk.CTkFrame(parent, corner_radius=18, fg_color=THEME["panel"])
        top.grid(row=0, column=0, sticky="ew", padx=12, pady=(12, 12))
        top.grid_columnconfigure(0, weight=2)
        top.grid_columnconfigure(1, weight=1)

        self.hero_holder = ctk.CTkFrame(top, corner_radius=18, fg_color=THEME["card"], border_color=THEME["border"], border_width=1)
        self.hero_holder.grid(row=0, column=0, sticky="nsew", padx=(0, 12), pady=0)
        self.hero_holder.grid_rowconfigure(1, weight=1)
        self.hero_holder.grid_columnconfigure(0, weight=1)
        self.hero_title = ctk.CTkLabel(self.hero_holder, text="Trend Over Time", text_color=THEME["text"], font=ctk.CTkFont(size=13, weight="bold"))
        self.hero_title.grid(row=0, column=0, sticky="w", padx=14, pady=(12, 6))
        self.hero_plot = ctk.CTkFrame(self.hero_holder, corner_radius=16, fg_color=THEME["card2"])
        self.hero_plot.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 14))
        self.hero_plot.grid_rowconfigure(0, weight=1)
        self.hero_plot.grid_columnconfigure(0, weight=1)

        self.donut_holder = ctk.CTkFrame(top, corner_radius=18, fg_color=THEME["card"], border_color=THEME["border"], border_width=1)
        self.donut_holder.grid(row=0, column=1, sticky="nsew", padx=0, pady=0)
        self.donut_holder.grid_rowconfigure(1, weight=1)
        self.donut_holder.grid_columnconfigure(0, weight=1)
        self.donut_title = ctk.CTkLabel(self.donut_holder, text="Category Breakdown", text_color=THEME["text"], font=ctk.CTkFont(size=13, weight="bold"))
        self.donut_title.grid(row=0, column=0, sticky="w", padx=14, pady=(12, 6))
        self.donut_plot = ctk.CTkFrame(self.donut_holder, corner_radius=16, fg_color=THEME["card2"])
        self.donut_plot.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 14))
        self.donut_plot.grid_rowconfigure(0, weight=1)
        self.donut_plot.grid_columnconfigure(0, weight=1)

        bottom = ctk.CTkFrame(parent, corner_radius=18, fg_color=THEME["panel"])
        bottom.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 12))
        bottom.grid_columnconfigure(0, weight=2)
        bottom.grid_columnconfigure(1, weight=1)
        bottom.grid_rowconfigure(0, weight=1)

        self.table_holder = ctk.CTkFrame(bottom, corner_radius=18, fg_color=THEME["card"], border_color=THEME["border"], border_width=1)
        self.table_holder.grid(row=0, column=0, sticky="nsew", padx=(0, 12), pady=0)
        self.table_holder.grid_rowconfigure(1, weight=1)
        self.table_holder.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(self.table_holder, text="Data Snapshot", text_color=THEME["text"], font=ctk.CTkFont(size=13, weight="bold")).grid(row=0, column=0, sticky="w", padx=14, pady=(12, 6))

        self.table_text = tk.Text(self.table_holder, wrap="none", relief="flat", bd=0, font=("Consolas", 10))
        self.table_text.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 14))
        self.table_text.configure(bg=THEME["card2"], fg=THEME["text"], insertbackground=THEME["text"])

        self.charts_holder = ctk.CTkFrame(bottom, corner_radius=18, fg_color=THEME["panel"])
        self.charts_holder.grid(row=0, column=1, sticky="nsew", padx=0, pady=0)
        self.charts_holder.grid_columnconfigure((0, 1), weight=1)
        self.charts_holder.grid_rowconfigure((0, 1), weight=1)

        self.chart_cards = []
        for idx in range(4):
            card = ctk.CTkFrame(self.charts_holder, corner_radius=18, fg_color=THEME["card"], border_color=THEME["border"], border_width=1)
            r = idx // 2
            c = idx % 2
            card.grid(row=r, column=c, sticky="nsew", padx=8, pady=8)
            card.grid_rowconfigure(1, weight=1)
            card.grid_columnconfigure(0, weight=1)

            title = ctk.CTkLabel(card, text=f"Chart {idx+1}", text_color=THEME["text"], font=ctk.CTkFont(size=12, weight="bold"))
            title.grid(row=0, column=0, sticky="w", padx=12, pady=(10, 6))

            plot = ctk.CTkFrame(card, corner_radius=16, fg_color=THEME["card2"])
            plot.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 12))
            plot.grid_rowconfigure(0, weight=1)
            plot.grid_columnconfigure(0, weight=1)

            self.chart_cards.append((title, plot))

    def _clear_plot_frame(self, frame: ctk.CTkFrame):
        for w in frame.winfo_children():
            w.destroy()

    def _draw_matplotlib(self, fig: Figure, frame: ctk.CTkFrame):
        self._clear_plot_frame(frame)
        frame.grid_rowconfigure(0, weight=1)
        frame.grid_columnconfigure(0, weight=1)
        canvas = FigureCanvasTkAgg(fig, master=frame)
        canvas.draw()
        canvas.get_tk_widget().grid(row=0, column=0, sticky="nsew")

    def browse_csv(self):
        path = filedialog.askopenfilename(title="Select CSV", filetypes=[("CSV Files", "*.csv"), ("All Files", "*.*")])
        if path:
            self.csv_path.set(path)

    def set_busy(self, busy: bool, msg: str):
        self.status.set(msg)
        if busy:
            self.run_btn.configure(state="disabled")
            self.progress.start()
        else:
            self.run_btn.configure(state="normal")
            self.progress.stop()
            self.progress.set(1)

    def run(self):
        csv_path = self.csv_path.get().strip()
        if not csv_path or not os.path.exists(csv_path):
            messagebox.showerror("Missing CSV", "Please select a valid CSV file.")
            return

        self.set_busy(True, "Loading CSV…")
        self.insights_text.delete("1.0", "end")
        self.table_text.delete("1.0", "end")
        self.preview_text.delete("1.0", "end")

        t = threading.Thread(target=self._worker, daemon=True)
        t.start()

    def _worker(self):
        try:
            csv_path = self.csv_path.get().strip()
            sep = self.sep.get().strip() or ","
            enc = self.encoding.get().strip() or None

            df = safe_read_csv(csv_path, sep=sep, encoding=enc)
            self.df = df

            dataset_name = os.path.splitext(os.path.basename(csv_path))[0]

            sets = smart_column_sets(df)
            kpis = compute_kpis(df, sets)
            insight_pack = generate_insights(df, sets, kpis)

            date_col, value_col = choose_time_series(df, sets)
            cat_for_pie = choose_category_for_pie(df, sets)

            if date_col and value_col:
                hero_title = f"Trend over time — {value_col}"
                hero_fig = chart_line_time(df, date_col, value_col, hero_title)
            else:
                hero_title = "Missing values (top columns)"
                hero_fig = chart_missing_bar(df, hero_title)

            if cat_for_pie:
                donut_title = f"Breakdown — {cat_for_pie}"
                donut_fig = chart_donut_category(df, cat_for_pie, donut_title)
            else:
                donut_title = "Breakdown (no suitable category)"
                donut_fig = chart_donut_category(pd.DataFrame({"None": []}), "None", donut_title)

            missing_fig = chart_missing_bar(df, "Missing values")

            bar_cat = (sets["low_card"] + sets["mid_card"] + sets["categorical"])
            bar_cat = bar_cat[0] if bar_cat else None
            top_cat_fig = chart_top_categories_bar(df, bar_cat, f"Top categories — {bar_cat}") if bar_cat else missing_fig

            if len(sets["numeric"]) >= 2:
                scatter_fig = chart_scatter(df, sets["numeric"][0], sets["numeric"][1], "Scatter (numeric)")
            else:
                scatter_fig = missing_fig

            if len(sets["numeric"]) >= 3:
                heat_fig = chart_corr_heatmap(df, sets["numeric"][:8], "Correlation (numeric)")
            else:
                heat_fig = missing_fig

            chart_pack = {
                "hero_title": hero_title, "hero_fig": hero_fig,
                "donut_title": donut_title, "donut_fig": donut_fig,
                "cards": [("Missing", missing_fig), ("Top Categories", top_cat_fig), ("Scatter", scatter_fig), ("Correlation", heat_fig)],
            }

            self.kpis = kpis
            self.insight_pack = insight_pack
            self._last_dataset_name = dataset_name
            self._last_sets = sets

            self.after(0, lambda: self._render_all(dataset_name, kpis, df, chart_pack, insight_pack))

        except Exception as ex:
            err = str(ex)
            self.after(0, lambda err=err: self._fail(err))

    def _fail(self, err_msg: str):
        self.set_busy(False, "Error.")
        messagebox.showerror("Error", err_msg)

    def _render_all(self, dataset_name, kpis, df, chart_pack, insight_pack):
        self.set_busy(False, "Done.")
        self.title_lbl.configure(text=dataset_name)
        self.subtitle_lbl.configure(text="Dashboard generated.")

        self.kpi_vals[0].configure(text=str(kpis["recipients"]))
        self.kpi_vals[1].configure(text=fmt_int(kpis["rows"]))
        self.kpi_vals[2].configure(text=pct(kpis["missing_ratio"]))
        self.kpi_vals[3].configure(text=str(kpis["numeric_count"]))
        self.kpi_vals[4].configure(text=str(kpis["categorical_count"]))
        self.kpi_vals[5].configure(text=str(kpis["date_count"]))

        self.hero_title.configure(text=chart_pack["hero_title"])
        self._draw_matplotlib(chart_pack["hero_fig"], self.hero_plot)

        self.donut_title.configure(text=chart_pack["donut_title"])
        self._draw_matplotlib(chart_pack["donut_fig"], self.donut_plot)

        for (title_lbl, plot_frame), (t, fig) in zip(self.chart_cards, chart_pack["cards"]):
            title_lbl.configure(text=t)
            self._draw_matplotlib(fig, plot_frame)

        self.table_text.delete("1.0", "end")
        self.table_text.insert("end", df.head(16).to_string(index=False))

        self.preview_text.delete("1.0", "end")
        self.preview_text.insert("end", df.head(80).to_string(index=False))

        self.insights_text.delete("1.0", "end")
        self.insights_text.insert("end", f"INSIGHTS — {dataset_name}\n\n")
        self.insights_text.insert("end", "KPI SUMMARY\n")
        self.insights_text.insert("end", f"- Rows: {fmt_int(kpis['rows'])}\n")
        self.insights_text.insert("end", f"- Columns: {fmt_int(kpis['cols'])}\n")
        self.insights_text.insert("end", f"- Missing: {fmt_int(kpis['missing_total'])} cells ({pct(kpis['missing_ratio'])})\n")
        self.insights_text.insert("end", f"- Numeric columns: {kpis['numeric_count']}\n")
        self.insights_text.insert("end", f"- Categorical columns: {kpis['categorical_count']}\n")
        self.insights_text.insert("end", f"- Date columns: {kpis['date_count']}\n")
        self.insights_text.insert("end", f"- Recipients (if detected): {kpis['recipients']}\n\n")

        self.insights_text.insert("end", "NOTES\n")
        for n in insight_pack["notes"]:
            self.insights_text.insert("end", f"- {n}\n")

        self.insights_text.insert("end", "\nINSIGHTS\n")
        for i in insight_pack["insights"]:
            self.insights_text.insert("end", f"- {i}\n")

    def mainloop(self, *args, **kwargs):
        try:
            super().mainloop(*args, **kwargs)
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    app = DashboardApp()
    app.mainloop()
