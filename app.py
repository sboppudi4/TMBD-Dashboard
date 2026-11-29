"""Interactive TMDB movie dashboard."""

from __future__ import annotations

import math
from pathlib import Path

import dash
import dash_bootstrap_components as dbc
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from dash import Input, Output, State, ctx, dcc, html, no_update


ROOT = Path(__file__).resolve().parent
DATA_PATH = ROOT / "data" / "movies_cleaned.csv"


# Load the prepared dataset once when the application starts so callbacks can
# reuse the same in-memory frame for consistent filtering and chart updates.
def load_movies() -> pd.DataFrame:
    movies = pd.read_csv(DATA_PATH)
    movies["id"] = movies["id"].astype(str)
    for column in [
        "budget_millions",
        "revenue_millions",
        "revenue_2017_millions",
        "popularity",
        "vote_average",
        "release_year",
        "return_multiple",
    ]:
        movies[column] = pd.to_numeric(movies[column], errors="coerce")
    return movies


# Group less frequent primary genres into one readable category for the chart.
MOVIES = load_movies()
TOP_GENRES = (
    MOVIES["primary_genre"]
    .dropna()
    .value_counts()
    .head(6)
    .index
    .tolist()
)
GENRES = TOP_GENRES + ["Other"]
MOVIES["genre_group"] = MOVIES["primary_genre"].apply(
    lambda genre: genre if genre in TOP_GENRES else "Other"
)
MAX_BUDGET = math.ceil(MOVIES["budget_millions"].max())
MAX_REVENUE = math.ceil(MOVIES["revenue_millions"].max())
MIN_YEAR = int(MOVIES["release_year"].min())
MAX_YEAR = int(MOVIES["release_year"].max())
# Track the financial-data coverage shown in the dashboard status message.
COMPLETE_FINANCIAL_IDS = set(
    MOVIES.loc[
        MOVIES[["budget_millions", "revenue_millions"]].notna().all(axis=1),
        "id",
    ]
)
MISSING_FINANCIAL_COUNT = MOVIES["id"].nunique() - len(COMPLETE_FINANCIAL_IDS)


def full_filter_state() -> dict:
    """Return the default state used by the initial view and reset button."""
    return {
        "genre": None,
        "budget": [0, MAX_BUDGET],
        "revenue": [0, MAX_REVENUE],
        "year": [MIN_YEAR, MAX_YEAR],
        "rating": [0, 10],
        "rating_bin": None,
        "selected_ids": None,
    }


def ids_from_scatter(selection: dict | None) -> set[str]:
    """Extract stable movie IDs from a Plotly box or lasso selection."""
    if not selection:
        return set()
    return {
        str(point["customdata"][0])
        for point in selection.get("points", [])
        if point.get("customdata")
    }


def ids_from_genre(click_data: dict | None) -> set[str]:
    """Return movie IDs belonging to the genre bar that was clicked."""
    if not click_data or not click_data.get("points"):
        return set()
    genre = click_data["points"][0].get("y")
    if not genre:
        return set()
    return set(MOVIES.loc[MOVIES["genre_group"] == genre, "id"])


def ids_from_timeline(selection: dict | None) -> set[str]:
    """Return movie IDs from the release decades selected on the timeline."""
    if not selection:
        return set()
    decades = {
        int(point["x"])
        for point in selection.get("points", [])
        if point.get("x") is not None
    }
    return set(
        MOVIES.loc[
            MOVIES["release_year"].notna()
            & MOVIES["release_year"].astype(int).map(
                lambda year: year // 10 * 10
            ).isin(decades),
            "id",
        ]
    )


def ids_from_rating(click_data: dict | None) -> set[str]:
    """Extract the movie IDs stored in a clicked rating bin."""
    if not click_data:
        return set()
    ids: set[str] = set()
    for point in click_data.get("points", []):
        customdata = point.get("customdata")
        if isinstance(customdata, list):
            values = customdata[0] if len(customdata) == 1 else customdata
            if isinstance(values, list):
                ids.update(str(movie_id) for movie_id in values)
            else:
                ids.add(str(values))
        elif customdata is not None:
            ids.add(str(customdata))
    return ids


def ids_for_controls(state: dict) -> set[str]:
    """Apply explicit controls while excluding missing numeric values."""
    selected = MOVIES[
        MOVIES["budget_millions"].between(*state["budget"])
        & MOVIES["revenue_millions"].between(*state["revenue"])
        & MOVIES["release_year"].between(*state["year"])
        & MOVIES["vote_average"].between(*state["rating"])
    ]
    if state["genre"]:
        selected = selected[selected["genre_group"] == state["genre"]]
    return set(selected["id"])


def ids_for_context_controls(state: dict) -> set[str]:
    """Apply non-genre controls to preserve all genre bars as context."""
    context_state = dict(state)
    context_state["genre"] = None
    return ids_for_controls(context_state)


def ids_for_rating_context(state: dict) -> set[str]:
    """Apply explicit controls except the rating filter and chart selection."""
    context_state = dict(state)
    context_state["rating"] = [0, 10]
    context_state["genre"] = state.get("genre")
    return ids_for_controls(context_state)


def empty_figure(message: str) -> go.Figure:
    """Create a consistent placeholder when a chart has no matching data."""
    figure = go.Figure()
    figure.add_annotation(
        text=message,
        x=0.5,
        y=0.5,
        xref="paper",
        yref="paper",
        showarrow=False,
        font={"size": 16, "color": "#64748B"},
    )
    figure.update_layout(
        template="plotly_white",
        xaxis={"visible": False},
        yaxis={"visible": False},
        margin={"l": 20, "r": 20, "t": 20, "b": 20},
    )
    return figure


def scatter_figure(data: pd.DataFrame) -> go.Figure:
    """Build the primary financial comparison and its visual encodings."""
    data = data.dropna(
        subset=["budget_millions", "revenue_millions", "vote_average"]
    )
    data = data[
        (data["budget_millions"] > 0)
        & (data["revenue_millions"] > 0)
    ]
    if data.empty:
        return empty_figure("No complete financial and rating data matches the filters")
    figure = px.scatter(
        data,
        x="budget_millions",
        y="revenue_millions",
        color="vote_average",
        color_continuous_scale="Viridis",
        size="popularity",
        size_max=30,
        render_mode="svg",
        custom_data=["id"],
        hover_name="title",
        hover_data={
            "budget_millions": ":.1f",
            "revenue_millions": ":.1f",
            "vote_average": ":.1f",
            "popularity": ":.1f",
            "id": False,
        },
        labels={
            "budget_millions": "Budget ($ millions)",
            "revenue_millions": "Revenue ($ millions)",
            "vote_average": "Vote average",
            "popularity": "Popularity",
        },
        title="Budget vs. Revenue",
        template="plotly_white",
    )
    figure.update_traces(
        selected={"marker": {"opacity": 1}},
        unselected={"marker": {"opacity": 0.25}},
    )
    figure.update_layout(
        uirevision="dataset",
        dragmode="select",
        margin={"l": 55, "r": 20, "t": 50, "b": 50},
        xaxis={
            "type": "log",
            "title": "Budget ($ millions)",
            "tickprefix": "$",
        },
        yaxis={
            "type": "log",
            "title": "Revenue ($ millions)",
            "tickprefix": "$",
        },
        coloraxis_colorbar={
            "title": "Vote average",
            "tickmode": "array",
            "tickvals": [0, 2, 4, 6, 8, 10],
        },
        legend={"title": "Marker size = popularity"},
    )
    axis_min = max(
        0.1,
        min(data["budget_millions"].min(), data["revenue_millions"].min()),
    )
    axis_max = max(
        data["budget_millions"].max(),
        data["revenue_millions"].max(),
    )
    figure.add_shape(
        type="line",
        x0=axis_min,
        y0=axis_min,
        x1=axis_max,
        y1=axis_max,
        line={"color": "#64748B", "width": 1.5, "dash": "dash"},
    )
    return figure


def genre_figure(data: pd.DataFrame, selected_genre: str | None = None) -> go.Figure:
    """Build the grouped genre return comparison while preserving context."""
    summary = (
        data.dropna(subset=["return_multiple"])
        .groupby("genre_group", as_index=False)["return_multiple"]
        .median()
        .rename(columns={"return_multiple": "median_roi_multiple"})
        .set_index("genre_group")
        .reindex(GENRES, fill_value=0)
        .reset_index()
        .rename(columns={"genre_group": "genre_group"})
    )
    summary["median_roi_percent"] = (summary["median_roi_multiple"] - 1) * 100
    summary["genre_order"] = summary["genre_group"].map(
        {genre: index for index, genre in enumerate(GENRES)}
    )
    summary = summary.sort_values("genre_order")
    colors = [
        "#005A70" if genre == selected_genre else "#B8C2CC"
        for genre in summary["genre_group"]
    ]
    figure = px.bar(
        summary,
        x="median_roi_percent",
        y="genre_group",
        orientation="h",
        custom_data=["genre_group"],
        labels={
            "median_roi_percent": "Median ROI (%)",
            "genre_group": "",
        },
        title="Median ROI by Primary Genre",
        template="plotly_white",
    )
    figure.update_traces(marker={"color": colors})
    figure.add_vline(
        x=0,
        line_width=1,
        line_dash="dot",
        line_color="#64748B",
    )
    figure.update_layout(
        uirevision="dataset",
        clickmode="event+select",
        margin={"l": 90, "r": 20, "t": 50, "b": 50},
        yaxis={"categoryorder": "array", "categoryarray": GENRES},
    )
    return figure


def timeline_figure(data: pd.DataFrame) -> go.Figure:
    """Build the decade-level, inflation-adjusted revenue trend."""
    decade_data = data.dropna(subset=["revenue_2017_millions"]).copy()
    if decade_data.empty:
        return empty_figure("No inflation-adjusted revenue data matches the filters")
    decade_data["decade"] = (
        decade_data["release_year"].dropna().astype(int) // 10 * 10
    )
    summary = (
        decade_data.groupby("decade", as_index=False)
        .agg(
            median_revenue=("revenue_2017_millions", "median"),
            movie_count=("id", "size"),
        )
        .sort_values("decade")
    )
    if summary.empty:
        return empty_figure("No revenue data matches the filters")
    figure = px.line(
        summary,
        x="decade",
        y="median_revenue",
        markers=True,
        custom_data=["movie_count"],
        color_discrete_sequence=["#1B7837"],
        labels={
            "decade": "Release decade",
            "median_revenue": "Median revenue ($ millions, 2017 dollars)",
        },
        title="Median Inflation-Adjusted Revenue by Decade",
        template="plotly_white",
    )
    figure.update_traces(
        mode="lines+markers",
        marker={"size": 8},
        hovertemplate=(
            "<b>%{x}s</b><br>"
            "Median revenue: $%{y:.1f}M (2017 dollars)<br>"
            "Movies: %{customdata[0]}<extra></extra>"
        ),
        selected={"marker": {"opacity": 1}},
        unselected={"marker": {"opacity": 0.25}},
    )
    figure.update_layout(
        uirevision="dataset",
        margin={"l": 55, "r": 20, "t": 50, "b": 50},
        xaxis={"dtick": 10},
    )
    return figure


def rating_figure(
    data: pd.DataFrame,
    selected_bin: float | None = None,
) -> go.Figure:
    """Build the complete half-point vote-average distribution."""
    ratings = data.dropna(subset=["vote_average"]).copy()
    if ratings.empty:
        return empty_figure("No ratings match the filters")
    ratings["rating_bin"] = (ratings["vote_average"] * 2).round() / 2
    observed = (
        ratings.groupby("rating_bin", as_index=False)
        .agg(movie_count=("id", "size"), rating_ids=("id", list))
        .sort_values("rating_bin")
    )
    all_bins = [value / 2 for value in range(21)]
    summary = pd.DataFrame({"rating_bin": all_bins}).merge(
        observed,
        on="rating_bin",
        how="left",
    )
    summary["movie_count"] = summary["movie_count"].fillna(0).astype(int)
    summary["rating_ids"] = summary["rating_ids"].apply(
        lambda ids: ids if isinstance(ids, list) else []
    )
    colors = [
        "#542788" if rating_bin == selected_bin else "#B8C2CC"
        for rating_bin in summary["rating_bin"]
    ]
    figure = px.bar(
        summary,
        x="rating_bin",
        y="movie_count",
        custom_data=["rating_ids"],
        labels={"rating_bin": "Vote average", "movie_count": "Movie count"},
        title="Movie Rating Distribution",
        template="plotly_white",
    )
    figure.update_traces(marker={"color": colors})
    figure.update_layout(
        uirevision="dataset",
        clickmode="event+select",
        bargap=0.08,
        margin={"l": 55, "r": 20, "t": 50, "b": 50},
    )
    return figure


def metric_card(label: str, component_id: str) -> dbc.Col:
    """Return a reusable KPI card with a callback-populated value."""
    return dbc.Col(
        dbc.Card(
            dbc.CardBody(
                [
                    html.P(label, className="text-muted mb-1"),
                    html.H3(id=component_id, className="mb-0"),
                ]
            ),
            className="h-100 shadow-sm",
        ),
        xs=12,
        md=4,
    )


app = dash.Dash(
    __name__,
    external_stylesheets=[dbc.themes.FLATLY],
    title="TMDB Movie Financial & Reception Dashboard",
)

# The layout follows an overview-to-details hierarchy: controls, KPIs, then
# coordinated analytical views.
app.layout = dbc.Container(
    [
        dbc.Row(
            [
                dbc.Col(
                    [
                        html.H1(
                            "TMDB Movie Financial & Reception Dashboard",
                            className="mt-3 mb-1",
                        ),
                        html.P(
                            "Explore how budget, revenue, genre, release year, and ratings relate.",
                            className="text-muted",
                        ),
                    ],
                    md=8,
                ),
            ],
            className="align-items-start",
        ),
        dbc.Card(
            dbc.CardBody(
                [
                    dbc.Row(
                        [
                            dbc.Col(
                                html.H4("Filters", className="card-title mb-0"),
                                md=8,
                            ),
                            dbc.Col(
                                dbc.Button(
                                    "Reset All Filters",
                                    id="reset-btn",
                                    color="danger",
                                    className="w-100 w-md-auto",
                                ),
                                md=4,
                                className="text-md-end mt-2 mt-md-0",
                            ),
                        ],
                        className="align-items-center filter-card-header",
                    ),
                    dbc.Row(
                        [
                            dbc.Col(
                                [
                                    html.Label(
                                        "Primary genre",
                                        className="filter-label",
                                    ),
                                    dcc.Dropdown(
                                        id="genre-filter",
                                        options=[{"label": g, "value": g} for g in GENRES],
                                        placeholder="All genres",
                                        clearable=True,
                                        className="filter-dropdown",
                                    ),
                                ],
                                lg=3,
                                className="filter-control",
                            ),
                            dbc.Col(
                                [
                                    html.Label(
                                        "Budget ($ millions)",
                                        className="filter-label",
                                    ),
                                    dcc.RangeSlider(
                                        id="budget-filter",
                                        min=0,
                                        max=MAX_BUDGET,
                                        value=[0, MAX_BUDGET],
                                        marks=None,
                                        tooltip={"placement": "top", "always_visible": False},
                                        className="filter-slider",
                                    ),
                                ],
                                lg=3,
                                className="filter-control",
                            ),
                            dbc.Col(
                                [
                                    html.Label(
                                        "Revenue ($ millions)",
                                        className="filter-label",
                                    ),
                                    dcc.RangeSlider(
                                        id="revenue-filter",
                                        min=0,
                                        max=MAX_REVENUE,
                                        value=[0, MAX_REVENUE],
                                        marks=None,
                                        tooltip={"placement": "top", "always_visible": False},
                                        className="filter-slider",
                                    ),
                                ],
                                lg=3,
                                className="filter-control",
                            ),
                            dbc.Col(
                                [
                                    html.Label(
                                        "Release year",
                                        className="filter-label",
                                    ),
                                    dcc.RangeSlider(
                                        id="year-filter",
                                        min=MIN_YEAR,
                                        max=MAX_YEAR,
                                        value=[MIN_YEAR, MAX_YEAR],
                                        marks=None,
                                        tooltip={"placement": "top", "always_visible": False},
                                        className="filter-slider",
                                    ),
                                ],
                                lg=3,
                                className="filter-control",
                            ),
                        ],
                        className="g-3 filter-grid",
                    ),
                    html.P(
                        "Movies without recorded or positive budget/revenue values "
                        "are excluded from financial charts and range filters.",
                        className="text-muted small mb-0 mt-3",
                    ),
                    dbc.Row(
                        [
                            dbc.Col(
                                [
                                    html.Label(
                                        "Vote average",
                                        className="filter-label",
                                    ),
                                    dcc.RangeSlider(
                                        id="rating-filter",
                                        min=0,
                                        max=10,
                                        step=0.1,
                                        value=[0, 10],
                                        marks=None,
                                        tooltip={"placement": "top", "always_visible": False},
                                        className="filter-slider",
                                    ),
                                ],
                                lg=12,
                                className="filter-control",
                            ),
                        ],
                        className="g-3 filter-grid filter-grid-secondary",
                    ),
                ]
            ),
            className="shadow-sm mb-4 filter-card",
        ),
        dbc.Row(
            [
            metric_card("Movies with Complete Financial Data", "kpi-count"),
                metric_card("Median Return on Investment", "kpi-revenue"),
                metric_card("Average Vote Rating", "kpi-rating"),
            ],
            className="g-3 mb-4",
        ),
        dbc.Row(
            [
                dbc.Col(
                    dbc.Card(
                        dbc.CardBody(
                            [
                                html.H4("Budget vs. Revenue", className="card-title"),
                                html.P(
                                    "Log axes compare financial scale; marker size encodes popularity. The dashed line marks revenue = budget.",
                                    className="text-muted small",
                                ),
                                dcc.Graph(
                                    id="scatter-plot",
                                    config={"displayModeBar": True},
                                ),
                            ]
                        ),
                        className="shadow-sm h-100",
                    ),
                    lg=7,
                ),
                dbc.Col(
                    dbc.Card(
                        dbc.CardBody(
                            [
                                html.H4(
                                    "Median ROI by Primary Genre",
                                    className="card-title",
                                ),
                                html.P(
                                    "The six largest primary genres are shown individually; the rest are grouped into Other. Bars remain visible when one genre is selected.",
                                    className="text-muted small",
                                ),
                                dcc.Graph(
                                    id="genre-bar-chart",
                                    config={"displayModeBar": False},
                                ),
                            ]
                        ),
                        className="shadow-sm h-100",
                    ),
                    lg=5,
                ),
            ],
            className="g-3 mb-4",
        ),
        dbc.Row(
            [
                dbc.Col(
                    dbc.Card(
                        dbc.CardBody(
                            [
                                html.H4(
                                    "Median Inflation-Adjusted Revenue by Decade",
                                    className="card-title",
                                ),
                                html.P(
                                    "Values are median revenues in 2017 dollars; hover for decade film counts.",
                                    className="text-muted small",
                                ),
                                dcc.Graph(
                                    id="timeline-chart",
                                    config={"displayModeBar": True},
                                ),
                            ]
                        ),
                        className="shadow-sm h-100",
                    ),
                    lg=7,
                ),
                dbc.Col(
                    dbc.Card(
                        dbc.CardBody(
                            [
                                html.H4(
                                    "Movie Rating Distribution",
                                    className="card-title",
                                ),
                                html.P(
                                    "Use the vote-average filter to isolate ratings.",
                                    className="text-muted small",
                                ),
                                dcc.Graph(
                                    id="rating-histogram",
                                    config={"displayModeBar": False},
                                ),
                            ]
                        ),
                        className="shadow-sm h-100",
                    ),
                    lg=5,
                ),
            ],
            className="g-3 pb-4",
        ),
        dcc.Store(id="filter-store", data=full_filter_state()),
        html.P(id="selection-status", className="text-muted small"),
    ],
    fluid=True,
    className="px-3 px-md-4",
)


@app.callback(
    Output("filter-store", "data"),
    Output("genre-filter", "value"),
    Output("budget-filter", "value"),
    Output("revenue-filter", "value"),
    Output("year-filter", "value"),
    Output("rating-filter", "value"),
    Output("scatter-plot", "selectedData"),
    Output("timeline-chart", "selectedData"),
    Output("genre-bar-chart", "clickData"),
    Output("rating-histogram", "clickData"),
    Input("genre-filter", "value"),
    Input("budget-filter", "value"),
    Input("revenue-filter", "value"),
    Input("year-filter", "value"),
    Input("rating-filter", "value"),
    Input("scatter-plot", "selectedData"),
    Input("genre-bar-chart", "clickData"),
    Input("timeline-chart", "selectedData"),
    Input("rating-histogram", "clickData"),
    Input("reset-btn", "n_clicks"),
    State("filter-store", "data"),
    prevent_initial_call=False,
)
def update_filter_state(
    genre: str | None,
    budget_range: list[float],
    revenue_range: list[float],
    year_range: list[float],
    rating_range: list[float],
    scatter_selection: dict | None,
    genre_click: dict | None,
    timeline_selection: dict | None,
    rating_click: dict | None,
    _reset_clicks: int,
    previous: dict | None,
) -> tuple:
    """Combine control and chart interactions into one persistent filter state."""
    if ctx.triggered_id == "reset-btn":
        defaults = full_filter_state()
        return (
            defaults,
            defaults["genre"],
            defaults["budget"],
            defaults["revenue"],
            defaults["year"],
            defaults["rating"],
            None,
            None,
            None,
            None,
        )

    state = {
        "genre": genre,
        "budget": budget_range,
        "revenue": revenue_range,
        "year": year_range,
        "rating": rating_range,
        "rating_bin": previous.get("rating_bin") if previous else None,
        "selected_ids": previous.get("selected_ids") if previous else None,
    }
    base_ids = ids_for_controls(state)
    if ctx.triggered_id == "scatter-plot":
        chart_ids = ids_from_scatter(scatter_selection)
        if chart_ids:
            state["selected_ids"] = sorted(base_ids & chart_ids)
    elif ctx.triggered_id == "genre-bar-chart":
        chart_ids = ids_from_genre(genre_click)
        if chart_ids:
            clicked_genre = genre_click["points"][0].get("y")
            state["genre"] = clicked_genre
            base_ids = ids_for_controls(state)
            state["selected_ids"] = sorted(base_ids & chart_ids)
    elif ctx.triggered_id == "timeline-chart":
        chart_ids = ids_from_timeline(timeline_selection)
        if chart_ids:
            state["selected_ids"] = sorted(base_ids & chart_ids)
    elif ctx.triggered_id == "rating-histogram":
        chart_ids = ids_from_rating(rating_click)
        if chart_ids:
            rating_points = rating_click.get("points", [])
            if rating_points:
                state["rating_bin"] = rating_points[0].get("x")
            state["selected_ids"] = sorted(base_ids & chart_ids)
    elif ctx.triggered_id in {
        "genre-filter",
        "budget-filter",
        "revenue-filter",
        "year-filter",
        "rating-filter",
    }:
        if ctx.triggered_id == "rating-filter":
            state["rating_bin"] = None
        if state["selected_ids"] is not None:
            state["selected_ids"] = sorted(
                set(state["selected_ids"]) & base_ids
            )
    return (
        state,
        state["genre"] if ctx.triggered_id == "genre-bar-chart" else no_update,
        no_update,
        no_update,
        no_update,
        no_update,
        no_update,
        no_update,
        no_update,
        no_update,
    )


@app.callback(
    Output("scatter-plot", "figure"),
    Output("genre-bar-chart", "figure"),
    Output("timeline-chart", "figure"),
    Output("rating-histogram", "figure"),
    Output("kpi-count", "children"),
    Output("kpi-revenue", "children"),
    Output("kpi-rating", "children"),
    Output("selection-status", "children"),
    Input("filter-store", "data"),
)
def update_dashboard(
    filter_state: dict,
) -> tuple:
    """Redraw all views and KPIs from the current persistent filter state."""
    selected_ids = filter_state.get("selected_ids")
    if selected_ids is None:
        selected = MOVIES[MOVIES["id"].isin(ids_for_controls(filter_state))]
    else:
        selected = MOVIES[MOVIES["id"].isin(selected_ids)]

    context_ids = ids_for_context_controls(filter_state)
    context_selected = MOVIES[MOVIES["id"].isin(context_ids)]
    rating_context_ids = ids_for_rating_context(filter_state)
    rating_context_selected = MOVIES[MOVIES["id"].isin(rating_context_ids)]
    median_roi_multiple = selected["return_multiple"].median()
    average_rating = selected["vote_average"].mean()
    roi_text = (
        f"{(median_roi_multiple - 1) * 100:,.1f}%"
        if pd.notna(median_roi_multiple)
        else "N/A"
    )
    rating_text = f"{average_rating:.2f}" if pd.notna(average_rating) else "N/A"
    complete_financial_count = len(
        selected[
            selected[["budget_millions", "revenue_millions"]]
            .notna()
            .all(axis=1)
        ]
    )

    return (
        scatter_figure(selected),
        genre_figure(context_selected, filter_state.get("genre")),
        timeline_figure(selected),
        rating_figure(
            rating_context_selected,
            filter_state.get("rating_bin"),
        ),
        f"{complete_financial_count:,}",
        roi_text,
        rating_text,
        (
            f"Showing {len(selected):,} movies "
            f"of {MOVIES['id'].nunique():,} released movies "
            f"({complete_financial_count:,} with complete budget and revenue)"
        ),
    )


if __name__ == "__main__":
    app.run(debug=True)
