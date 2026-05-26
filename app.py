import os
import datetime

import streamlit as st
import plotly.graph_objects as go
import plotly.express as px
import pandas as pd
from dotenv import load_dotenv

load_dotenv()

from src.config import STATIONS
from src.api_client import fetch_year
from src.analyzer import clean_tide, hours_above_threshold, overview_table, monthly_climatology


def _get_default_api_key() -> str:
    """Read API key from st.secrets (Streamlit Cloud) or .env (local)."""
    try:
        return st.secrets.get("TIDAL_API_KEY", os.getenv("TIDAL_API_KEY", ""))
    except Exception:
        return os.getenv("TIDAL_API_KEY", "")


@st.cache_data(show_spinner=False, ttl=3600)
def _cached_fetch(obs_code: str, year: int, api_key: str) -> pd.DataFrame:
    """Fetch + clean tidal data, cached in memory for the session."""
    df_raw = fetch_year(obs_code, year, api_key)
    return clean_tide(df_raw)

st.set_page_config(page_title="조위 분석", page_icon="🌊", layout="wide")
st.title("🌊 조위관측소 연간 조위 분석")


def render_tab1(df: pd.DataFrame) -> None:
    st.markdown("### 임계값별 연간 초과 시간 일람")
    ov_df = overview_table(df, step=100)
    if ov_df.empty:
        st.warning("분석 가능한 데이터가 없습니다.")
        return

    col_tbl, col_chart = st.columns([1, 2])
    with col_tbl:
        st.dataframe(ov_df, use_container_width=True, hide_index=True)
    with col_chart:
        fig = px.bar(
            ov_df,
            x="임계값(cm)",
            y="연간 초과시간(h)",
            text="비율(%)",
            labels={"임계값(cm)": "임계 조위 (cm)", "연간 초과시간(h)": "연간 초과시간 (h)"},
            title="임계 조위별 연간 초과시간",
            color="연간 초과시간(h)",
            color_continuous_scale="Blues_r",
        )
        fig.update_traces(texttemplate="%{text}%", textposition="outside")
        fig.update_layout(showlegend=False, coloraxis_showscale=False)
        st.plotly_chart(fig, use_container_width=True)

    st.markdown("### 음력 월별 평년 조위 프로파일")
    clim = monthly_climatology(df, lunar=True)
    if clim.empty:
        return

    fig2 = go.Figure()
    fig2.add_trace(go.Scatter(
        x=clim["음력 월"], y=clim["최고조위"], name="최고", mode="lines+markers",
        line=dict(dash="dot", color="crimson"),
    ))
    fig2.add_trace(go.Scatter(
        x=clim["음력 월"], y=clim["평균조위"], name="평균", mode="lines+markers",
        line=dict(color="royalblue"),
    ))
    fig2.add_trace(go.Scatter(
        x=clim["음력 월"], y=clim["최저조위"], name="최저", mode="lines+markers",
        line=dict(dash="dot", color="steelblue"),
    ))
    fig2.update_layout(
        xaxis=dict(
            title="음력 월",
            tickmode="array",
            tickvals=list(range(1, 13)),
            ticktext=[f"{m}월" for m in range(1, 13)],
        ),
        yaxis_title="조위 (cm)",
        title="음력 월별 조위 통계 (평년 프로파일)",
        legend=dict(orientation="h"),
    )
    st.plotly_chart(fig2, use_container_width=True)
    st.dataframe(clim, use_container_width=True, hide_index=True)


def render_tab2(df: pd.DataFrame, valid_rows: pd.DataFrame, meta: dict) -> None:
    st.markdown("### 임계값 직접 입력")
    max_val = int(valid_rows["bscTdlvHgt"].max()) if not valid_rows.empty else 1000
    min_val = int(valid_rows["bscTdlvHgt"].min()) if not valid_rows.empty else 0

    threshold = st.number_input(
        "임계 조위 (cm)",
        min_value=-2000,
        max_value=2000,
        value=300,
        step=1,
        help=f"관측 범위: {min_val} ~ {max_val} cm",
    )

    result = hours_above_threshold(df, threshold)

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("연간 초과시간", f"{result['total_hours']:,.1f} h")
    m2.metric("비율", f"{result['annual_pct']} %")
    m3.metric("최장 연속 초과", f"{result['longest_streak_hours']:.1f} h")
    m4.metric("이벤트 횟수", f"{result['event_count']} 회")

    st.divider()

    col_solar, col_lunar = st.columns(2)
    with col_solar:
        st.markdown("**양력 월별 초과시간**")
        solar_df = pd.DataFrame([
            {"월": f"{m}월", "초과시간(h)": v}
            for m, v in result["monthly_solar"].items()
        ])
        st.dataframe(solar_df, use_container_width=True, hide_index=True)
    with col_lunar:
        st.markdown("**음력 월별 초과시간**")
        lunar_df = pd.DataFrame([
            {"음력 월": f"{m}월", "초과시간(h)": v}
            for m, v in result["monthly_lunar"].items()
        ])
        st.dataframe(lunar_df, use_container_width=True, hide_index=True)

    st.markdown("#### 연간 조위 시계열")
    df_plot = df.dropna(subset=["obsrvnDt", "bscTdlvHgt"]).copy()
    df_plot = (
        df_plot.set_index("obsrvnDt")
        .resample("1h")["bscTdlvHgt"]
        .mean()
        .reset_index()
    )

    fig3 = go.Figure()
    fig3.add_trace(go.Scatter(
        x=df_plot["obsrvnDt"],
        y=df_plot["bscTdlvHgt"],
        mode="lines",
        name="조위",
        line=dict(color="royalblue", width=0.8),
    ))
    fig3.add_hline(
        y=threshold,
        line_dash="dash",
        line_color="crimson",
        annotation_text=f"임계값 {threshold} cm",
        annotation_position="top right",
    )
    above_mask = df_plot["bscTdlvHgt"] >= threshold
    fig3.add_trace(go.Scatter(
        x=df_plot["obsrvnDt"],
        y=df_plot["bscTdlvHgt"].where(above_mask),
        fill="tozeroy",
        mode="none",
        fillcolor="rgba(220,50,50,0.2)",
        name=f"≥ {threshold} cm",
    ))
    fig3.update_layout(
        yaxis_title="조위 (cm)",
        xaxis_title="날짜",
        title=f"{meta.get('station')} {meta.get('year')}년 조위 시계열 (시간 평균)",
        legend=dict(orientation="h"),
        height=400,
    )
    st.plotly_chart(fig3, use_container_width=True)


# ── 사이드바 ──────────────────────────────────────────────────────────────
with st.sidebar:
    st.header("설정")

    api_key = st.text_input(
        "API 키 (공공데이터포털)",
        value=_get_default_api_key(),
        type="password",
        help="Streamlit Cloud 배포 시 Secrets에 TIDAL_API_KEY 등록",
    )

    station_options = [f"{name} ({code})" for code, name in STATIONS.items()]
    station_index = st.selectbox(
        "관측소 선택",
        range(len(station_options)),
        format_func=lambda i: station_options[i],
    )
    selected_code = list(STATIONS.keys())[station_index]
    selected_name = list(STATIONS.values())[station_index]

    current_year = datetime.date.today().year
    year = st.selectbox("분석 연도", list(range(current_year, current_year - 6, -1)))

    fetch_btn = st.button("📥 데이터 수집 / 불러오기", use_container_width=True)

# ── 세션 상태 ─────────────────────────────────────────────────────────────
if "df" not in st.session_state:
    st.session_state["df"] = None
if "meta" not in st.session_state:
    st.session_state["meta"] = {}

# ── 데이터 수집 ───────────────────────────────────────────────────────────
if fetch_btn:
    if not api_key:
        st.error("API 키를 입력해 주세요.")
    else:
        with st.spinner(f"{selected_name} {year}년 데이터 수집 중... (최대 수 분 소요)"):
            try:
                df_clean = _cached_fetch(selected_code, year, api_key)
                st.session_state["df"] = df_clean
                st.session_state["meta"] = {
                    "station": selected_name,
                    "code": selected_code,
                    "year": year,
                }
                st.sidebar.success(f"총 {len(df_clean):,}개 레코드 로드 완료")
            except Exception as exc:
                st.error(f"데이터 수집 오류: {exc}")

# ── 메인 분석 영역 ────────────────────────────────────────────────────────
df = st.session_state.get("df")
meta = st.session_state.get("meta", {})

if df is None or df.empty:
    st.info("사이드바에서 관측소와 연도를 선택하고 **데이터 수집** 버튼을 클릭하세요.")
else:
    st.subheader(f"📍 {meta.get('station')} ({meta.get('code')})  |  {meta.get('year')}년")

    valid_rows = df.dropna(subset=["bscTdlvHgt"])
    valid_hours = len(valid_rows) / 60
    missing_pct = max(0, round((1 - valid_hours / (365 * 24)) * 100, 1))

    col1, col2, col3 = st.columns(3)
    col1.metric("유효 관측 시간", f"{valid_hours:,.0f} h")
    col2.metric("결측률", f"{missing_pct} %")
    col3.metric(
        "최고 조위",
        f"{valid_rows['bscTdlvHgt'].max():.0f} cm" if not valid_rows.empty else "—",
    )

    st.divider()

    tab1, tab2 = st.tabs(["📊 개략 검토 (100 cm 단위)", "🎯 정밀 분석 (직접 입력)"])
    with tab1:
        render_tab1(df)
    with tab2:
        render_tab2(df, valid_rows, meta)
