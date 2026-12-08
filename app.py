"""Dashboard harga rumah; jalankan dengan streamlit run app.py."""
from pathlib import Path
from zipfile import BadZipFile

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from dashboard_components import budget_slider, kpi_counter, region_bars, region_ranking
from housing_model import BASELINE, CITY_BASELINE, NUMERIC_FEATURES, ROOM_FEATURES, evaluate_models, prepare_model_data

ROOT = Path(__file__).resolve().parent
DATA_PATH = ROOT / "data" / "Data_Rumah_Jabodetabek.xlsx"
EXPLORATION = ("Anggaran", "Spesifikasi")
DEFAULT_BUDGET = 1_000_000_000
PRESETS = [500_000_000, 750_000_000, DEFAULT_BUDGET, 1_500_000_000]
NAVIGATION = [
    ("Ringkasan", ":material/dashboard:"),
    ("Eksplorasi", ":material/search:"),
    ("Model", ":material/device_hub:"),
    ("Temuan", ":material/description:"),
]
REGION_ORDER = ("Jakarta", "Bogor", "Depok", "Tangerang", "Bekasi")
CHART_ACCENT = "#FFB277"
CHART_SECONDARY = "#8FA6AE"
CHART_MUTED = "#C0C6CA"
CHART_GRID = "#465259"
CHART_SURFACE = "#29343A"
SMALL_SAMPLE = 10
BUDGET_CEILING = 2e9
BUDGET_TIERS = (("Rp0–250 juta", 0, 250e6), ("Rp250–500 juta", 250e6, 500e6),
                ("Rp500–750 juta", 500e6, 750e6), ("Rp750 juta–Rp1 miliar", 750e6, 1e9),
                ("Rp1–1,25 miliar", 1e9, 1.25e9), ("Rp1,25–1,5 miliar", 1.25e9, 1.5e9),
                ("Rp1,5–1,75 miliar", 1.5e9, 1.75e9), ("Rp1,75–2 miliar", 1.75e9, BUDGET_CEILING))
DATA_SOURCE_NAME = "pashouses.id"
DATA_SOURCE_URL = "https://pashouses.id/"
DATA_SCRAPE_DATE = "2 September 2026"
DATA_SOURCE_LOGO = ROOT / "static" / "pashouses_icon.png"


def number(value):
    return f"{value:,.0f}".replace(",", ".")


def rupiah(value, compact=True):
    if pd.isna(value):
        return "Tidak tersedia"
    if not compact:
        return f"Rp{number(value)}"
    unit, suffix = (1e9, "miliar") if abs(value) >= 1e9 else (1e6, "juta")
    if abs(value) < 1e6:
        return f"Rp{number(value)}"
    amount = f"{value / unit:.2f}".rstrip("0").rstrip(".").replace(".", ",")
    return f"Rp{amount} {suffix}"


@st.cache_data(show_spinner=False)
def load_data(path, modified_ns):
    # The modification timestamp invalidates the cache when the Excel source changes.
    data = pd.read_excel(path, sheet_name="Data", engine="openpyxl")
    required = {"Kota", "Nama", "Lokasi", "Harga_Rp", "Luas_Tanah_m2",
                "Luas_Bangunan_m2", "Kamar_Tidur", "Kamar_Mandi"}
    if missing := required.difference(data.columns):
        raise ValueError(f"Kolom wajib tidak tersedia: {', '.join(sorted(missing))}")
    data["Kota"] = data["Kota"].astype("string").str.strip()
    data["Harga_Rp"] = pd.to_numeric(data["Harga_Rp"], errors="coerce")
    for col in ["Luas_Tanah_m2", "Luas_Bangunan_m2", "Kamar_Tidur", "Kamar_Mandi"]:
        data[col] = pd.to_numeric(data[col], errors="coerce")
    return data


def style_chart(fig, height):
    fig.update_layout(template="plotly_dark", height=height, paper_bgcolor="rgba(0,0,0,0)",
                      plot_bgcolor="rgba(0,0,0,0)", font=dict(color="#F5F6F7", size=13),
                      margin=dict(l=12, r=18, t=24, b=40), showlegend=False,
                      hoverlabel=dict(bgcolor="#151A1E", bordercolor=CHART_GRID, font_color="#F5F6F7"))
    axis = dict(automargin=True, gridcolor=CHART_GRID, zeroline=False,
                tickfont=dict(color=CHART_MUTED), title_font=dict(color=CHART_MUTED))
    fig.update_xaxes(**axis)
    fig.update_yaxes(**axis)
    return fig


LISTING_COLUMNS = ["Nama", "Kota", "Lokasi", "Harga_Rp", "Luas_Tanah_m2",
                   "Luas_Bangunan_m2", "Kamar_Tidur", "Kamar_Mandi"]


def positive(series):
    return series.gt(0) & np.isfinite(series)


def area_text(value):
    if pd.isna(value):
        return "Tidak tersedia"
    return f"{value:,.1f}".rstrip("0").rstrip(".").replace(",", "_").replace(".", ",").replace("_", ".") + " m²"


def room_counts(data):
    valid = (positive(data.Kamar_Tidur) & positive(data.Kamar_Mandi)
             & data.Kamar_Tidur.mod(1).eq(0) & data.Kamar_Mandi.mod(1).eq(0))
    return data.loc[valid].groupby(["Kamar_Tidur", "Kamar_Mandi"]).size().sort_values(ascending=False)


def room_grid(data):
    grid = pd.DataFrame(0, index=range(1, 7), columns=range(1, 7))
    for (bed, bath), count in room_counts(data).items():
        if 1 <= bed <= 6 and 1 <= bath <= 6:
            grid.loc[int(bath), int(bed)] = int(count)
    return grid


def heatmap_chart(grid, total):
    z = grid.values.tolist()
    percent = [[f"{100 * v / total:.1f}%".replace(".", ",") for v in row] for row in z]
    fig = go.Figure(go.Heatmap(x=list(grid.columns), y=list(grid.index), z=z,
        text=[[number(v) for v in row] for row in z], texttemplate="%{text}",
        textfont=dict(color="#F5F6F7", size=12),
        customdata=percent, colorscale=[[0, "#313D44"], [.5, "#48636D"], [1, "#875435"]],
        zmin=0, xgap=3, ygap=3, showscale=False,
        hovertemplate="%{x} KT · %{y} KM<br>%{text} listing<br>%{customdata} dari hasil filter<extra></extra>"))
    fig = style_chart(fig, 240)
    fig.update_layout(margin=dict(l=10, r=10, t=10, b=42))
    fig.update_xaxes(title="Kamar tidur", dtick=1, showgrid=False)
    fig.update_yaxes(title="Kamar mandi", dtick=1, showgrid=False)
    return fig


def listing_results(data, search):
    query = search.strip()
    if query:
        mask = (data.Nama.astype("string").str.contains(query, case=False, regex=False, na=False)
                | data.Lokasi.astype("string").str.contains(query, case=False, regex=False, na=False))
        data = data.loc[mask]
    return data[LISTING_COLUMNS].copy()


def similar_area_summary(data, cities, low, high):
    subset = data.loc[positive(data.Luas_Bangunan_m2)
                      & data.Luas_Bangunan_m2.between(low, high)]
    result = subset.groupby("Kota").Harga_Rp.agg(n="size", median="median").reindex(cities)
    result["n"] = result["n"].fillna(0).astype(int)
    return result


def render_similar_area(data, cities):
    with st.container(border=True, key="similar_panel"):
        left, right = st.columns(2)
        st.session_state.setdefault("similar_min", 50)
        st.session_state.setdefault("similar_max", 75)
        low = left.number_input("Luas bangunan minimum (m²)", min_value=0, key="similar_min")
        high = right.number_input("Luas bangunan maksimum (m²)", min_value=0, key="similar_max")
        if low > high:
            st.warning("Luas minimum melebihi maksimum. Perbaiki rentang luas panel ini.")
        results = similar_area_summary(data, cities, low, high)
        comparison = results.reset_index().rename(columns={"Kota": "Wilayah"})
        st.dataframe(
            comparison.style.set_properties(subset=["median"], **PRICE_CELL_STYLE),
            hide_index=True, width="stretch", column_config={
                "Wilayah": st.column_config.TextColumn("Wilayah", width="medium"),
                "median": st.column_config.NumberColumn("Median penawaran (Rp)", format="localized", width="medium"),
                "n": st.column_config.NumberColumn("Jumlah listing", format="localized"),
            },
        )
        st.caption("Hanya panel ini memakai rentang luas bangunan positif dengan batas inklusif. "
                   "Rumah dengan luas serupa masih bisa berbeda lokasi, kondisi, dan spesifikasi.")



def budget_breakdown(market, affordable):
    totals = market.groupby("Kota").size().rename("total")
    matches = affordable.groupby("Kota").size().reindex(totals.index, fill_value=0)
    result = totals.to_frame().assign(matches=matches)
    result["share"] = result.matches / result.total
    return result.reset_index().sort_values(
        ["share", "matches", "Kota"], ascending=[False, False, True]
    )


def coverage_note(market):
    counts = market.Kota.value_counts()
    most, least = counts.index[0], counts.index[-1]
    return (f"Jumlah listing belum merata antarwilayah: {most} {number(counts.iloc[0])} listing "
            f"({percent(counts.iloc[0] / len(market))}), sedangkan {least} hanya {number(counts.iloc[-1])} "
            f"({percent(counts.iloc[-1] / len(market))}). Perbandingan antarwilayah, terutama yang listingnya "
            "sedikit, perlu dibaca dengan hati-hati.")


def percent(value):
    return f"{value:.1%}".replace(".0%", "%").replace(".", ",")


def budget_chart_data(prices, budget, comparison=None):
    ceiling = max(PRESETS[-1], int(np.ceil(prices.quantile(.90) / 100_000_000)) * 100_000_000)
    upper = max(ceiling, budget, comparison or 0)
    price_counts = prices.loc[prices.le(upper)].value_counts().sort_index().cumsum()
    start, end = sorted((budget, comparison if comparison is not None else budget))
    extra = int((prices.gt(start) & prices.le(end)).sum())
    return {"budget": budget, "comparison": comparison, "upper": upper, "total": len(prices),
            "extra": extra,
            "points": [[float(price), int(total)] for price, total in price_counts.items()]}


def commit_chart_budget():
    budget = st.session_state.budget_curve.committed
    if isinstance(budget, int) and 0 <= budget <= 1_000_000_000_000_000:
        st.session_state.chart_previous_budget = st.session_state.budget
        st.session_state.budget = budget


def commit_chart_comparison():
    comparison = st.session_state.budget_curve.compared
    if (st.session_state.get("comparison_enabled") and isinstance(comparison, int)
            and 0 <= comparison <= 1_000_000_000_000_000):
        st.session_state.comparison_budget = comparison
        save_comparison_budget()


def save_comparison_budget():
    st.session_state.saved_comparison_budget = st.session_state.comparison_budget


def save_comparison_toggle():
    st.session_state.comparison_enabled = st.session_state.show_comparison


def building_summary(sizes):
    return (sizes.groupby("Kota").Luas_Bangunan_m2
            .agg(median="median", size="size", q1=lambda group: group.quantile(.25),
                 q3=lambda group: group.quantile(.75))
            .sort_values("median", ascending=False, kind="stable"))


def region_chart_data(sizes, selected, animate=False):
    stats = building_summary(sizes)
    comparison = sizes.Luas_Bangunan_m2.median()
    step = max(1, int(np.ceil(stats.q3.max() / 4)))
    rows = []
    for city, median, count, q1, q3 in stats.itertuples():
        delta = median - comparison
        difference = (f"{'+' if delta > 0 else '−'}{area_text(abs(delta))} dari nilai tengah seluruh pilihan"
                      if delta else "sama dengan nilai tengah seluruh pilihan")
        value = area_text(median)
        small_sample = count < 10
        samples = f"{number(count)} listing dengan luas valid"
        if small_sample:
            samples += " · Sampel kecil"
        middle = f"Rentang tengah {area_text(q1)}–{area_text(q3)}"
        rows.append(dict(city=city, value=value, median=float(median), count=number(count), smallSample=small_sample,
                         position=median / (4 * step) * 100, left=q1 / (4 * step) * 100,
                         right=q3 / (4 * step) * 100,
                         tooltip=f"{city} · Median {value} · {samples} · {middle}",
                         summary=f"{city} · Median {value} · {difference} · {middle} · {samples}"))
    return {"selected": selected, "rows": rows, "animate": animate,
            "ticks": [area_text(i * step) for i in range(5)]}


PRICE_CELL_STYLE = {"background-color": CHART_SURFACE, "color": "#F5F6F7", "font-weight": "600"}


def select_region():
    st.session_state.region_focus = st.session_state.region_bars.selected["city"]


def metrics(items, animate, previous=None):
    page = st.session_state.page_index
    columns = st.container(key="kpi-strip").columns(len(items), gap="small")
    for index, (column, (label, value, format_value)) in enumerate(zip(columns, items)):
        with column, st.container(key=f"kpi-{index}", height="stretch"):
            if format_value is None:
                st.metric(label, value)
                continue
            start = 0 if animate else previous[index] if previous is not None else value
            frames = ([format_value(start + (value - start) * step / 36) for step in range(37)]
                      if pd.notna(start) and pd.notna(value) and start != value else [])
            kpi_counter(key=f"kpi-counter-{page}-{index}", width="stretch",
                        data={"label": label, "value": format_value(value), "frames": frames})


def budget_metrics(market, affordable):
    return [
        (f"Dalam anggaran · dari {number(len(market))} listing", len(affordable), number),
        ("Persentase dalam anggaran", len(affordable) / len(market), percent),
        ("Harga tengah dalam anggaran", affordable.Harga_Rp.median(), rupiah),
    ]


def render_budget(market, affordable, budget, animate, previous_budget):
    previous = None if previous_budget is None else market.loc[market.Harga_Rp.le(previous_budget)]
    previous_values = None if previous is None else [value for _, value, _ in budget_metrics(market, previous)]
    with st.container(key="budget-chart"):
        title, compare = st.columns([2, 1], gap="small", vertical_alignment="center")
        title.subheader("Pilihan saat anggaran naik")
        comparison = None
        with compare, st.container(horizontal=True, horizontal_alignment="right", vertical_alignment="center", gap="small"):
            enabled = st.toggle("Tampilkan pembanding", value=st.session_state.get("comparison_enabled", False),
                                key="show_comparison", on_change=save_comparison_toggle)
            if enabled:
                with st.popover("Atur nominal"):
                    comparison = st.number_input(
                        "Anggaran pembanding (Rp)", min_value=0, max_value=1_000_000_000_000_000,
                        value=st.session_state.get("saved_comparison_budget", 750_000_000),
                        step=50_000_000, key="comparison_budget", on_change=save_comparison_budget,
                    )
        budget_slider(key="budget_curve",
                      data={**budget_chart_data(market.Harga_Rp, budget, comparison), "animate": animate},
                      on_committed_change=commit_chart_budget, on_compared_change=commit_chart_comparison,
                      width="stretch")
    with st.container(key="budget-ranking"):
        title, sort = st.columns([2, 1], gap="small", vertical_alignment="center")
        title.subheader("Pilihan per wilayah")
        sorting = sort.radio("Urutkan wilayah", ["Jumlah listing", "Persentase"], horizontal=True,
                             key="ranking_sort", label_visibility="collapsed")
        ranking = budget_breakdown(market, affordable)
        previous_ranking = ranking if previous is None else budget_breakdown(market, previous)
        by_count = sorting == "Jumlah listing"
        if by_count:
            ranking = ranking.sort_values(["matches", "share", "Kota"], ascending=[False, False, True])
        field = "matches" if by_count else "share"
        scale = max(1, ranking[field].max(), previous_ranking[field].max()) if by_count else 1
        old = previous_ranking.set_index("Kota")[field].to_dict()
        rows = [dict(city=city, value=value, label=number(value) if by_count else percent(value),
                     start=0 if animate else old[city],
                     samples=f"{percent(share)} dari {number(total)} listing"
                     if by_count else f"{number(matches)} dari {number(total)} listing")
                for city, matches, total, share, value in ranking.assign(value=ranking[field])[
                    ["Kota", "matches", "total", "share", "value"]].itertuples(index=False, name=None)]
        region_ranking(key="budget_ranking",
                       data={"rows": rows, "byCount": by_count, "scale": float(scale),
                             "animate": animate or previous is not None}, width="stretch")
    if affordable.empty:
        st.info("Belum ada listing dalam anggaran ini. Coba naikkan batas anggaran atau pilih wilayah lain.")
    metrics(budget_metrics(market, affordable), animate, previous_values)
    with st.expander("Bandingkan rumah dengan luas serupa"):
        render_similar_area(affordable, sorted(market.Kota.unique()))
    with st.expander("Cara membaca grafik anggaran"):
        st.write("Garis menghitung semua listing di wilayah terpilih dengan harga paling tinggi sebesar angka pada sumbu bawah. Titik pada garis menandai anggaran aktif.")
        st.write("Persentase wilayah memakai semua listing berharga valid di wilayah itu sebagai penyebut. "
                 "Anggaran pembanding memakai wilayah yang sama dan tidak mengubah filter aktif.")
        st.write("Harga tengah (median) membagi urutan harga menjadi dua. Harga yang ditampilkan adalah harga penawaran rumah sekunder.")


def render_specs(affordable, animate):
    if affordable.empty:
        st.info("Belum ada rumah dalam anggaran ini. Naikkan batas anggaran untuk melihat spesifikasinya.")
        return
    sizes = affordable.loc[positive(affordable.Luas_Bangunan_m2)]
    focus = st.session_state.get("region_focus")
    if focus is not None:
        affordable = affordable.loc[affordable.Kota.eq(focus)]
    focused_sizes = affordable.loc[positive(affordable.Luas_Bangunan_m2)]
    counts = room_counts(affordable)
    leaders = counts[counts.eq(counts.max())]
    if len(leaders) == 1:
        bed, bath = leaders.index[0]
        bedrooms = f"{int(bed)} KT · {int(bath)} KM"
    elif len(leaders) > 1:
        bedrooms = f"{number(len(leaders))} kombinasi seri"
    else:
        bedrooms = "Tidak tersedia"
    grid = room_grid(affordable)
    coverage = int(grid.values.sum())
    with st.container(key="spec-charts"):
        left, right = st.columns(2, gap="small")
        with left, st.container(key="size-chart", height="stretch"):
            st.subheader("Luas bangunan per wilayah")
            if sizes.empty:
                st.info("Belum ada luas bangunan yang tercatat untuk pilihan ini.")
            else:
                with st.container(key="size-plot"):
                    region_bars(key="region_bars", data=region_chart_data(sizes, focus, animate),
                                on_selected_change=select_region, width="stretch")
        with right, st.container(key="room-chart", height="stretch"):
            st.subheader("Kombinasi kamar")
            if coverage:
                with st.container(key="room-reveal" if animate else "room-steady"):
                    st.plotly_chart(heatmap_chart(grid, len(affordable)), key="spec_heatmap",
                                    width="stretch", config={"displayModeBar": False},
                                    theme=None, alt="Jumlah listing menurut jumlah kamar tidur dan kamar mandi")
            else:
                st.info("Tidak ada kombinasi 1–6 kamar tidur dan kamar mandi.")
    with st.container(key="listing-panel"):
        title, search_box, export_box = st.columns([2, 1, .62], gap="small", vertical_alignment="center")
        title.subheader("Daftar listing")
        search = search_box.text_input("Cari listing", key="listing_search", label_visibility="collapsed",
                                       placeholder="Cari listing")
        table = listing_results(affordable, search)
        export_box.download_button("Unduh CSV", data=table.to_csv(index=False).encode("utf-8-sig"),
                                   file_name="listing_jabodetabek.csv", mime="text/csv",
                                   key="listing_csv", width="stretch", disabled=table.empty, on_click="ignore")
        st.caption(f"{number(len(table))} dari {number(len(affordable))} listing")
        if table.empty:
            st.info("Tidak ada listing yang cocok. Coba nama atau lokasi lain.")
        st.dataframe(
            table.style.set_properties(subset=["Harga_Rp"], **PRICE_CELL_STYLE),
            hide_index=True, width="stretch", height=218, row_height=34, alt="Hasil pencarian listing rumah",
            column_order=["Nama", "Kota", "Harga_Rp", "Luas_Bangunan_m2", "Lokasi",
                          "Kamar_Tidur", "Kamar_Mandi", "Luas_Tanah_m2"],
            column_config={
                "Nama": st.column_config.TextColumn("Nama listing", width="medium"),
                "Kota": "Wilayah",
                "Harga_Rp": st.column_config.NumberColumn("Harga (Rp)", format="localized", width=145),
                "Luas_Tanah_m2": "Luas tanah (m²)", "Luas_Bangunan_m2": "Luas bangunan (m²)",
                "Kamar_Tidur": "Kamar tidur", "Kamar_Mandi": "Kamar mandi",
            },
        )
    metrics([
        ("Luas bangunan tengah", focused_sizes.Luas_Bangunan_m2.median(), area_text),
        ("Kamar paling umum", bedrooms, None),
        ("Dalam anggaran", len(affordable), number),
    ], animate)
    with st.expander("Cara membaca grafik rumah"):
        st.write("Luas tengah (median) membagi urutan luas bangunan menjadi dua. Perhitungan memakai luas bangunan positif dan terhingga.")
        st.write(f"KT berarti kamar tidur dan KM berarti kamar mandi. Grid menghitung {number(coverage)} listing dengan kombinasi 1–6 pada kedua ukuran.")
        if len(leaders) > 1:
            ties = ", ".join(f"{int(b)} KT · {int(m)} KM" for b, m in leaders.index)
            st.write(f"Kombinasi terbanyak yang seri: {ties}.")
        st.write("Ringkasan kamar memakai semua pasangan bilangan bulat positif, termasuk kombinasi di luar grid.")


def apply_preset(preset):
    st.session_state.budget = preset


def reset_filters(regions):
    st.session_state.budget = DEFAULT_BUDGET
    st.session_state.regions = regions
    st.session_state.region_focus = None


def select_page(index):
    st.session_state.page_index = index


def open_budget_exploration():
    select_page(1)
    st.session_state.explore_view = "Anggaran"


def render_navigation(index):
    with st.container(key="nav-rail"):
        expanded = st.session_state.get("nav_expanded", True)
        st.html('''<div class="dash-brand">
            <span class="dash-brand-mark" aria-hidden="true"></span>
            <span class="dash-brand-name">Potret Harga<br class="dash-brand-break"> Rumah Jabodetabek</span>
        </div>''')
        with st.container(key="nav-menu"):
            for position, (label, icon) in enumerate(NAVIGATION):
                st.button(label, icon=icon, key=f"nav-{position}", width="stretch",
                          type="primary" if index == position else "secondary",
                          on_click=select_page, args=(position,))
        st.button("Ringkas sidebar" if expanded else "Lebarkan sidebar",
                  icon=":material/chevron_left:" if expanded else ":material/chevron_right:",
                  key="nav-toggle", type="tertiary", width="stretch", on_click=toggle_navigation)


def toggle_navigation():
    st.session_state.nav_expanded = not st.session_state.get("nav_expanded", True)


def render_overview(market):
    with st.container(key="page-intro"):
        st.title("Potret Harga Rumah Jabodetabek")
        st.caption("Harga penawaran rumah sekunder")
        st.button("Jelajahi anggaran", type="primary", key="explore-cta", on_click=open_budget_exploration)
        with st.container(key="data-source", horizontal=True, vertical_alignment="center", gap="small"):
            if DATA_SOURCE_LOGO.exists():
                st.image(str(DATA_SOURCE_LOGO), width=32)
            st.caption(
                f"Sumber: [{DATA_SOURCE_NAME}]({DATA_SOURCE_URL}), data dikumpulkan (scraping) pada {DATA_SCRAPE_DATE}. "
                "Satu baris mewakili satu listing rumah sekunder. Harga adalah harga penawaran, bukan harga transaksi."
            )
    metrics([
        ("Listing berharga valid", len(market), number),
        ("Wilayah", market.Kota.nunique(), number),
        ("Median harga penawaran", market.Harga_Rp.median(), rupiah),
    ], False)
    counts = market.Kota.value_counts()
    with st.container(key="overview-charts"):
        chart, coverage = st.columns([2, 1], gap="small")
        with chart, st.container(key="data-distribution", height="stretch"):
            st.subheader("Jumlah listing per wilayah")
            fig = style_chart(go.Figure(go.Bar(
                x=counts.tolist(), y=counts.index.tolist(), orientation="h", width=.52,
                marker_color=[CHART_ACCENT, *([CHART_SECONDARY] * (len(counts) - 1))],
                text=[number(count) for count in counts], textposition="auto", insidetextanchor="end",
                insidetextfont=dict(color="#151A1E"),
                hovertemplate="%{y}: %{text} listing<extra></extra>",
            )), 264)
            fig.update_layout(margin=dict(l=8, r=24, t=12, b=34))
            fig.update_xaxes(range=[0, counts.max() * 1.2], rangemode="tozero")
            fig.update_yaxes(autorange="reversed", showgrid=False)
            st.plotly_chart(fig, key="overview-distribution", theme=None, config={"displayModeBar": False},
                            alt="Jumlah listing berharga valid di setiap wilayah")
            st.caption(coverage_note(market))
        with coverage, st.container(key="data-coverage", height="stretch"):
            st.subheader("Cakupan data")
            ordered_cities = sorted(counts.index, key=lambda city: (
                REGION_ORDER.index(city) if city in REGION_ORDER else len(REGION_ORDER), city))
            with st.container(key="coverage-cities", gap=None):
                for city in ordered_cities:
                    with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
                        st.text(city)
                        st.text(number(counts[city]))
    lower, upper = market.Harga_Rp.quantile([.25, .75])
    with st.container(key="overview-notes"):
        st.caption(f"50% harga tengah {rupiah(lower)}–{rupiah(upper)}")


@st.cache_resource(show_spinner=False, max_entries=2)
def load_evaluation(clean):
    return evaluate_models(clean)


def model_result(clean):
    try:
        with st.spinner("Mengevaluasi model harga penawaran…"):
            return load_evaluation(clean)
    except ValueError as error:
        st.info(f"Model belum bisa dievaluasi. {error}")
        return None


SCENARIO_LABELS = {
    "Luas_Tanah_m2": "Luas tanah (m²)", "Luas_Bangunan_m2": "Luas bangunan (m²)",
    "Kamar_Tidur": "Kamar tidur", "Kamar_Mandi": "Kamar mandi",
}


def render_scenario(evaluation, city_errors):
    with st.container(key="scenario-row"):
        form, result = st.columns(2, gap="small")
        with form, st.container(key="model-scenario", height="stretch"):
            st.subheader("Simulasi harga penawaran")
            city = st.selectbox("Wilayah simulasi", sorted(evaluation.train.Kota.unique()), key="scenario_city")
            bounds = evaluation.scenario_bounds(city)
            with st.form("price_scenario", border=False):
                values = {}
                for feature in NUMERIC_FEATURES:
                    cast = int if feature in ROOM_FEATURES else float
                    lower, middle, upper = (cast(bounds.loc[row, feature]) for row in ("min", "median", "max"))
                    values[feature] = st.number_input(
                        SCENARIO_LABELS[feature], min_value=lower, value=middle, max_value=upper,
                        step=cast(1), key=f"scenario-{city}-{feature}", disabled=lower == upper,
                        help=f"Rentang pada data latih {lower:g}–{upper:g}.",
                    )
                submitted = st.form_submit_button("Hitung estimasi", type="primary", width="stretch")
        with result, st.container(key="model-estimate", height="stretch"):
            st.subheader("Estimasi harga penawaran")
            with st.container(key="scenario-result", height="stretch", vertical_alignment="center"):
                if submitted:
                    try:
                        estimate = evaluation.estimate(city, values)
                        st.metric("Estimasi harga penawaran", rupiah(estimate), label_visibility="collapsed")
                        if city in city_errors.index:
                            error = city_errors.loc[city]
                            st.caption(f"Rata-rata selisih di {city} · {rupiah(error.mae)} dari {number(error['count'])} listing uji")
                    except ValueError as error:
                        st.warning(str(error))
                else:
                    st.html('<div class="estimate-placeholder" role="status" aria-label="Estimasi belum dihitung">−</div>')
    return city


def render_methods(data):
    with st.container(key="page-intro"):
        st.title("Model harga rumah")
        st.caption("Estimasi harga rumah di Jabodetabek menggunakan model prediksi.")
    clean, excluded = prepare_model_data(data)
    evaluation = model_result(clean)
    city = None
    if evaluation is not None:
        city = render_scenario(evaluation, evaluation.city_errors())
        with st.container(key="model-evaluation"):
            st.subheader("Seberapa jauh selisih estimasinya?")
            score = evaluation.scores.set_index("model").loc[evaluation.selected]
            errors, chart = st.columns([1, 3.4], gap="small")
            with errors, st.container(key="model-errors", height="stretch", vertical_alignment="center"):
                with st.container(key="validation-error"):
                    st.metric("Galat validasi", rupiah(score.cv_mae))
                with st.container(key="test-error"):
                    st.metric("Galat uji", rupiah(score.test_mae))
            with chart, st.container(key="model-scatter"):
                render_actual_vs_estimate(evaluation.predictions)
        if evaluation.selected == BASELINE:
            st.caption("Patokan terpilih memakai median seluruh data latih. Estimasi sama untuk semua masukan.")
        if evaluation.selected == CITY_BASELINE:
            st.caption("Patokan terpilih memakai median wilayah. Estimasi sama untuk semua spesifikasi di wilayah itu.")
        st.caption("Untuk gambaran harga penawaran. Harga transaksi bisa berbeda.")
    with st.expander("Cara model diuji"), st.container(key="model-testing-details"):
        render_model_details(data, clean, excluded, evaluation, city)


@st.fragment
def render_actual_vs_estimate(predictions):
    title, control = st.columns([2, 1], gap="small", vertical_alignment="center")
    title.markdown("#### Harga aktual dibanding estimasi")
    all_cities = "Pilih kota"
    selected = control.selectbox("Sorot kota", [all_cities, *sorted(predictions.Kota.unique())],
                                 key="scatter-city", label_visibility="collapsed")
    actual, predicted = predictions.actual, predictions.predicted
    low, high = min(actual.min(), predicted.min()), max(actual.max(), predicted.max())
    fig = go.Figure()
    groups = [(predictions, dict(color=CHART_SECONDARY, opacity=.76, size=7))]
    if selected != all_cities:
        matches = predictions.Kota.eq(selected)
        groups = [
            (predictions.loc[~matches], dict(color=CHART_SECONDARY, opacity=.28, size=6)),
            (predictions.loc[matches], dict(color=CHART_ACCENT, size=9, symbol="diamond")),
        ]
    for rows, marker in groups:
        fig.add_scatter(
            x=rows.actual.tolist(), y=rows.predicted.tolist(), mode="markers", marker=marker,
            text=[f"{city} · Aktual {rupiah(a)} · Estimasi {rupiah(p)}"
                  for city, a, p in zip(rows.Kota, rows.actual, rows.predicted)],
            hovertemplate="%{text}<extra></extra>",
        )
    fig.add_shape(type="line", x0=low, x1=high, y0=low, y1=high, line=dict(color=CHART_ACCENT, dash="dot"))
    style_chart(fig, 212)
    fig.update_layout(margin=dict(l=10, r=14, t=12, b=28))
    ticks = [100e6, 500e6, 1e9, 5e9, 10e9, 50e9]
    scale = dict(type="log", tickvals=ticks, ticktext=[rupiah(value) for value in ticks],
                 range=[float(np.log10(low)) - .06, float(np.log10(high)) + .06])
    fig.update_xaxes(title="Harga aktual (log)", **scale)
    fig.update_yaxes(title="Estimasi (log)", **scale)
    st.plotly_chart(fig, key="actual-vs-estimate", theme=None, config={"displayModeBar": False},
                    alt="Harga aktual dan estimasi untuk setiap listing uji pada skala log")


def render_city_errors(city_errors, city):
    rows = city_errors.sort_values("mae", ascending=False)
    fig = style_chart(go.Figure(go.Bar(
        x=rows.mae.tolist(), y=rows.index.tolist(), orientation="h", width=.48,
        marker_color=[CHART_ACCENT if region == city else CHART_SECONDARY for region in rows.index],
        text=rows.mae.map(rupiah).tolist(), textposition="outside",
        customdata=[number(count) for count in rows["count"]],
        hovertemplate="%{y} · %{text}<br>%{customdata} listing uji<extra></extra>",
    )), 252)
    fig.update_layout(margin=dict(l=0, r=12, t=8, b=8))
    fig.update_xaxes(range=[0, max(1, rows.mae.max() * 1.65)], visible=False)
    fig.update_yaxes(autorange="reversed", showgrid=False)
    st.plotly_chart(fig, key="city-model-errors", theme=None, config={"displayModeBar": False},
                    alt="Rata-rata galat absolut harga penawaran pada data uji per wilayah")
    if city in rows.index:
        st.caption(f"{city} dipilih · {number(rows.loc[city, 'count'])} listing uji di wilayah ini")


def render_model_details(data, clean, excluded, evaluation, city):
    st.header("Penyiapan data")
    st.caption(f"{number(len(data))} listing awal · {number(len(clean))} layak untuk model")
    st.table(pd.DataFrame({"Aturan": excluded.keys(), "Listing dikeluarkan": excluded.values()}),
             hide_index=True, border="horizontal")
    st.caption("Aturan berurutan menghitung setiap pengecualian sekali. Simulasi memakai rentang tiap fitur "
               "di data latih, meskipun kombinasinya mungkin belum pernah tercatat.")
    if evaluation is None:
        return
    predictions = evaluation.predictions
    city_errors = evaluation.city_errors()
    metrics([
        ("Rata-rata galat", predictions.error.mean(), rupiah),
        ("Median galat", predictions.error.median(), rupiah),
        ("Listing uji", len(predictions), number),
    ], False)
    st.caption(f"{number(len(evaluation.train))} listing latih · "
               f"{number(predictions.location_group.nunique())} kelompok lokasi uji")
    st.markdown(f"**Terpilih dari validasi data latih:** {evaluation.selected}")
    st.subheader("Perbandingan galat model")
    scores = evaluation.scores
    st.table(pd.DataFrame({
        "Model": scores.model,
        "Rata-rata validasi": scores.cv_mae.map(rupiah),
        "Rentang 4 pembagian": [f"{rupiah(low)}–{rupiah(high)}" for low, high in zip(scores.cv_min, scores.cv_max)],
        "Rata-rata uji": scores.test_mae.map(rupiah),
    }), hide_index=True, border="horizontal")
    st.caption("Galat dihitung dari selisih absolut. Nilai lebih kecil berarti estimasi lebih dekat ke harga penawaran.")
    with st.container():
        st.subheader("Galat per wilayah")
        render_city_errors(city_errors, city)
        by_city = city_errors.reset_index().rename(columns={"Kota": "Wilayah", "count": "Listing uji"})
        by_city["Rata-rata galat"] = by_city.pop("mae").map(rupiah)
        st.table(by_city, hide_index=True, border="horizontal")
        st.subheader("Contoh estimasi dengan selisih terbesar")
        worst = predictions.nlargest(3, "error")[["Kota", "actual", "predicted", "error"]]
        amounts = {"actual": "Harga aktual", "predicted": "Estimasi", "error": "Galat"}
        st.table(worst.assign(**{col: worst[col].map(rupiah) for col in amounts})
                 .rename(columns={"Kota": "Wilayah", **amounts}), hide_index=True, border="horizontal")
    with st.container():
        st.subheader("Cara pemilihan model")
        st.write("Model dipilih dari MAE validasi berkelompok pada data latih. Kelompok adalah pasangan wilayah "
                 "dan lokasi yang dinormalisasi. Data uji memakai kelompok lokasi yang tidak dipakai saat pelatihan.")
        st.write("Ridge dan gradient boosting dilatih pada log harga lalu dikembalikan ke rupiah. Dua patokan "
                 "menggunakan median seluruh data latih dan median per wilayah. Jika wilayah belum ada pada data latih "
                 "suatu pembagian, patokan per wilayah memakai median global.")
        st.write("Cicilan, kondisi, nama listing, dan lokasi rinci tidak digunakan sebagai fitur.")
        st.write("Luas dan jumlah kamar ditransformasi dengan log(1 + nilai) sebelum penskalaan. "
                 "Penskalaan dan pengodean wilayah dipelajari hanya dari data latih masing-masing pembagian.")


def common_value(series):
    modes = series.dropna().mode()
    return f"{modes.iloc[0]:.0f}" if len(modes) else "Tidak tersedia"


def tier_profile(market):
    rows = []
    for label, low, high in BUDGET_TIERS:
        tier = market.loc[market.Harga_Rp.gt(low) & market.Harga_Rp.le(high)]
        valid = lambda column: tier[column].where(positive(tier[column]))
        rows.append({
            "Rentang anggaran": label,
            "Listing": number(len(tier)),
            "Median harga": rupiah(tier.Harga_Rp.median()),
            "Median luas bangunan": area_text(valid("Luas_Bangunan_m2").median()),
            "Median luas tanah": area_text(valid("Luas_Tanah_m2").median()),
            "Kamar tidur paling umum": common_value(valid("Kamar_Tidur")),
        })
    return pd.DataFrame(rows)


def price_per_sqm(market, ceiling=BUDGET_CEILING):
    cheap = market.loc[market.Harga_Rp.le(ceiling) & positive(market.Luas_Bangunan_m2)]
    per_m2 = (cheap.Harga_Rp / cheap.Luas_Bangunan_m2).rename("per_m2")
    stats = per_m2.groupby(cheap.Kota).agg(median="median", count="size")
    return stats.sort_values("median", ascending=False, kind="stable")


def render_price_per_sqm(market):
    stats = price_per_sqm(market)
    if stats.empty:
        st.caption("Belum ada listing dengan luas bangunan valid di bawah Rp2 miliar.")
        return
    small = stats["count"].lt(SMALL_SAMPLE)
    reliable = stats.index[~small]
    colors = [CHART_MUTED if small[city] else CHART_ACCENT if len(reliable) and city == reliable[-1] else CHART_SECONDARY
              for city in stats.index]
    labels = [rupiah(median) + (" · sampel kecil" if small[city] else "") for city, median in stats["median"].items()]
    fig = style_chart(go.Figure(go.Bar(
        x=stats["median"].tolist(), y=stats.index.tolist(), orientation="h", width=.52,
        marker_color=colors, text=labels, textposition="auto", insidetextanchor="end",
        insidetextfont=dict(color="#151A1E"), customdata=stats["count"].tolist(),
        hovertemplate="%{y} · %{text} · %{customdata} listing<extra></extra>",
    )), 90 + 46 * len(stats))
    fig.update_layout(margin=dict(l=12, r=16, t=12, b=30))
    fig.update_xaxes(range=[0, stats["median"].max() * 1.5], rangemode="tozero")
    fig.update_yaxes(autorange="reversed", showgrid=False)
    st.plotly_chart(fig, key="price-per-sqm", theme=None, config={"displayModeBar": False},
                    alt="Median harga per meter persegi luas bangunan di setiap wilayah, listing sampai Rp2 miliar")
    counts = ", ".join(f"{city} {number(count)}" for city, count in stats["count"].items())
    st.caption(f"Median harga per m² luas bangunan, hanya listing sampai Rp2 miliar dengan luas valid. "
               f"Jumlah listing: {counts}. Wilayah dengan kurang dari {SMALL_SAMPLE} listing belum cukup untuk dibandingkan.")


def render_budget_ranking(market, low, high, title, suffix):
    in_range = market.loc[market.Harga_Rp.gt(low) & market.Harga_Rp.le(high)]
    breakdown = budget_breakdown(market, in_range)
    by_share = breakdown.iloc[0]
    by_count = breakdown.sort_values("matches", ascending=False, kind="stable").iloc[0]
    with st.container(key=f"insight-ranking{suffix}"):
        st.subheader(title)
        count, share = st.columns(2, gap="small")
        with count, st.container(key=f"insight-count{suffix}", height="stretch"):
            st.markdown("#### Menurut jumlah")
            st.metric(by_count.Kota, f"{number(by_count.matches)} listing")
            st.caption(f"Dari {number(by_count.total)} listing di {by_count.Kota}.")
        with share, st.container(key=f"insight-share{suffix}", height="stretch"):
            st.markdown("#### Menurut persentase")
            st.metric(by_share.Kota, percent(by_share.share))
            st.caption(f"{number(by_share.matches)} dari {number(by_share.total)} listing di {by_share.Kota}.")


def render_findings(market):
    with st.container(key="page-intro"):
        st.title("Temuan")
        st.caption("Bagaimana pilihan rumah berubah saat anggaran bertambah.")
    prices = market.Harga_Rp
    at_500, at_1000, at_2000 = (int(prices.le(price).sum()) for price in (500e6, 1e9, BUDGET_CEILING))
    ranges = [label for label, _, _ in BUDGET_TIERS]
    gains = [int((prices.gt(low) & prices.le(high)).sum()) for _, low, high in BUDGET_TIERS]
    with st.container(key="insight-budget"):
        st.subheader("Tambahan pilihan tiap kenaikan Rp250 juta")
        labels = [f"+{number(gain)} listing" for gain in gains]
        colors = [CHART_ACCENT if gain == max(gains) else CHART_SECONDARY for gain in gains]
        fig = style_chart(go.Figure(go.Bar(
            x=gains, y=ranges, orientation="h", width=.52,
            marker_color=colors, text=labels, textposition="auto", insidetextanchor="end",
            insidetextfont=dict(color="#151A1E"),
            hovertemplate="%{y} · %{text}<extra></extra>",
        )), 90 + 46 * len(ranges))
        fig.update_layout(margin=dict(l=12, r=16, t=12, b=30))
        fig.update_xaxes(range=[0, max(1, max(gains) * 1.35)], rangemode="tozero")
        fig.update_yaxes(autorange="reversed", showgrid=False)
        st.plotly_chart(fig, key="budget-gains", theme=None, config={"displayModeBar": False},
                        alt="Tambahan listing pada setiap kenaikan anggaran Rp250 juta, dari Rp0 sampai Rp2 miliar")
        st.caption(f"Sampai Rp500 juta ada {number(at_500)} listing ({percent(at_500 / len(market))} dari semua listing). "
                   f"Sampai Rp1 miliar jumlahnya menjadi {number(at_1000)} ({percent(at_1000 / len(market))}) "
                   f"dan sampai Rp2 miliar {number(at_2000)} ({percent(at_2000 / len(market))}). "
                   f"Sebanyak {number(len(market) - at_2000)} listing di atas Rp2 miliar tidak ditampilkan.")
    render_budget_ranking(market, 0, 500e6, "Pilihan terbanyak Rp0–500 juta", "")
    render_budget_ranking(market, 500e6, 1e9, "Pilihan terbanyak Rp500 juta–Rp1 miliar", "-mid")
    render_budget_ranking(market, 1e9, BUDGET_CEILING, "Pilihan terbanyak Rp1–2 miliar", "-high")
    with st.container(key="insight-tiers"):
        st.subheader("Seperti apa rumah di tiap rentang anggaran")
        st.table(tier_profile(market), hide_index=True, border="horizontal")
        st.caption("Rentang tidak tumpang tindih. Luas dan jumlah kamar dihitung dari listing dengan nilai valid saja.")
    with st.container(key="insight-sqm"):
        st.subheader("Harga per m² di bawah Rp2 miliar")
        render_price_per_sqm(market)
    with st.container(key="insight-notes"):
        st.subheader("Catatan membaca temuan")
        missing_area = int((~positive(market.Luas_Bangunan_m2)).sum())
        st.caption(f"Sumber: {DATA_SOURCE_NAME}, data dikumpulkan pada {DATA_SCRAPE_DATE}. "
                   "Harga adalah harga penawaran, bukan harga transaksi.")
        st.caption(coverage_note(market))
        st.caption(f"Temuan mencakup listing sampai Rp2 miliar ({percent(at_2000 / len(market))} dari semua listing). "
                   f"{number(len(market) - at_2000)} listing di atas itu tidak dibahas.")
        st.caption(f"{number(missing_area)} listing tanpa luas bangunan valid tidak ikut dihitung pada luas "
                   "dan harga per m².")
    st.markdown(f"**Saran:** Pilih wilayah dengan banyak opsi dalam anggaran, lalu bandingkan rumah yang luasnya serupa. "
                f"Pilihan bertambah paling banyak pada kenaikan ke {ranges[int(np.argmax(gains))]} "
                f"(+{number(max(gains))} listing).")


def main():
    st.set_page_config(page_title="Potret Harga Rumah Jabodetabek", layout="wide",
                       page_icon=":material/house:")
    st.html(ROOT / "dashboard.css")
    index = st.session_state.setdefault("page_index", 0)
    st.session_state.setdefault("budget", DEFAULT_BUDGET)
    # Mark saved widget values as retained when their views are unmounted.
    for key in ("budget", "explore_view", "ranking_sort", "listing_search", "similar_min", "similar_max"):
        if key in st.session_state:
            if index != 1 or key in ("ranking_sort", "listing_search", "similar_min", "similar_max"):
                st.session_state[key] = st.session_state[key]

    shell_key = "dash-shell" if st.session_state.get("nav_expanded", True) else "dash-shell-compact"
    with st.container(key=shell_key):
        sidebar, content = st.columns([1, 5], gap="small")
        with sidebar:
            render_navigation(index)
        with content, st.container(key="dash-main"):
            try:
                with st.spinner("Memuat listing rumah…"):
                    data = load_data(str(DATA_PATH), DATA_PATH.stat().st_mtime_ns)
            except (OSError, ValueError, ImportError, BadZipFile):
                st.error("Data listing tidak bisa dibaca. Periksa file Excel sumber.")
                return
            market = data.loc[positive(data.Harga_Rp) & data.Kota.notna() & data.Kota.ne("")]
            if market.empty:
                st.error("Tidak ada listing dengan wilayah dan harga yang valid.")
                return
            if index != 1:
                st.session_state.rendered_page = index
            if index == 0:
                render_overview(market)
            elif index == 1:
                render_exploration(market, sorted(market.Kota.unique()))
            elif index == 2:
                render_methods(data)
            else:
                render_findings(market)


def render_exploration(market, regions):
    previous_budget = st.session_state.pop("chart_previous_budget", None)
    with st.container(key="page-intro"):
        st.title("Eksplorasi")
        st.caption("Telusuri pilihan rumah di Jabodetabek sesuai anggaran dan spesifikasi.")
        view = st.radio("Tampilan eksplorasi", EXPLORATION, horizontal=True, key="explore_view",
                        label_visibility="collapsed")
    page = (1, view)
    animate = st.session_state.get("rendered_page") != page
    st.session_state.rendered_page = page
    with st.container(key="explore-filters"):
        budget_column, region_column, reset_column = st.columns([1.35, 1.45, .55], gap="medium",
                                                                 vertical_alignment="bottom")
        with budget_column, st.container(key="budget-filter"):
            amount, presets = st.columns([3, 1.3], gap="small", vertical_alignment="bottom")
            budget = amount.number_input("Anggaran maksimal (Rp)", min_value=0, max_value=1_000_000_000_000_000,
                                         step=50_000_000, key="budget")
            with presets, st.popover("Pintasan", key="budget-presets", width="stretch"):
                for preset in PRESETS:
                    st.button(rupiah(preset), key=f"preset-{preset}", on_click=apply_preset, args=(preset,),
                              width="stretch")
        default_regions = regions if "regions" not in st.session_state else None
        chosen = region_column.multiselect("Wilayah", regions, default=default_regions, key="regions",
                                          placeholder="Pilih wilayah", wrap=True, persist_state="session")
        reset_column.button("Reset filter", key="reset_filters", on_click=reset_filters,
                            args=(regions,), width="stretch")

    scope = "Semua wilayah" if len(chosen) == len(regions) else ", ".join(chosen)
    if not chosen:
        st.session_state.region_focus = None
        st.info("Pilih setidaknya satu wilayah untuk melihat listing.")
        return
    market = market.loc[market.Kota.isin(chosen)]
    affordable = market.loc[market.Harga_Rp.le(budget)]
    if st.session_state.get("region_focus") not in affordable.loc[
            positive(affordable.Luas_Bangunan_m2), "Kota"].unique():
        st.session_state.region_focus = None
    with st.container(key=f"view-{EXPLORATION.index(view)}"):
        if view == "Anggaran":
            render_budget(market, affordable, budget, animate, previous_budget)
        else:
            render_specs(affordable, animate)
    st.caption(f"{scope} · Anggaran hingga {rupiah(budget)}")


if __name__ == "__main__":
    main()
