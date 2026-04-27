from __future__ import annotations


def theme_css(theme_name: str) -> str:
    if theme_name != "Mörkt":
        return ""
    return """
<style>
[data-testid="stAppViewContainer"] {
    background: #111827;
    color: #f9fafb;
}
[data-testid="stHeader"],
[data-testid="stToolbar"] {
    background: #111827;
}
[data-testid="stSidebar"] {
    background: #0f172a;
}
.stTabs [data-baseweb="tab-list"] {
    background: #111827;
}
.stDataFrame,
[data-testid="stDataFrame"],
[data-testid="stMetric"],
[data-testid="stExpander"] {
    color: #f9fafb;
}
div[data-testid="stMarkdownContainer"],
label,
p,
span {
    color: inherit;
}
</style>
"""
