import dash
from dash import dcc, html, Input, Output, State, exceptions
import plotly.graph_objects as go
import yfinance as yf
import pandas as pd
import numpy as np
import io
from datetime import datetime  # [해결] missing import 추가

# 1. Dash 앱 초기화
app = dash.Dash(__name__)

# [기능] 1% / 0.1% 정밀 제어 및 React 상태 강제 동기화 스크립트
app.index_string = '''
<!DOCTYPE html>
<html>
    <head>{%metas%}<title>Stock Price Simulator</title>{%favicon%}{%css%}</head>
    <body>
        {%app_entry%}
        <footer>{%config%}{%scripts%}{%renderer%}</footer>
        <script>
            window.addEventListener('keydown', function(e) {
                if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
                if (e.target.tagName === 'INPUT' && e.target.type === 'text') return;
                const sliderDiv = document.getElementById('idx-slider');
                if (!sliderDiv) return;
                const sliderInput = sliderDiv.querySelector('input');
                if (!sliderInput) return;
                e.preventDefault(); e.stopImmediatePropagation();
                const max = parseFloat(sliderInput.max) || 0;
                const current = parseFloat(sliderInput.value) || 0;
                const step = e.shiftKey ? Math.max(1, max * 0.001) : Math.max(1, max * 0.01);
                let newVal = (e.key === 'ArrowRight') ? current + step : current - step;
                newVal = Math.round(Math.min(max, Math.max(0, newVal)));
                if (current !== newVal && window.dash_clientside) {
                    window.dash_clientside.set_props('idx-slider', {value: newVal});
                }
            }, true);
        </script>
    </body>
</html>
'''

# 주요 역사적 이벤트 정의
HISTORICAL_EVENTS = [
    {'name': '닷컴 버블', 'start': '2000-03-10', 'end': '2002-10-09', 'color': 'rgba(255, 0, 0, 0.1)'},
    {'name': '금융위기', 'start': '2007-10-09', 'end': '2009-03-09', 'color': 'rgba(255, 165, 0, 0.1)'},
    {'name': '팬데믹', 'start': '2020-02-19', 'end': '2020-03-23', 'color': 'rgba(255, 255, 255, 0.1)'},
    {'name': '금리인상 쇼크', 'start': '2022-01-03', 'end': '2022-10-12', 'color': 'rgba(0, 204, 255, 0.1)'}
]

# 2. UI 레이아웃 설계 (박스 박멸 CSS + 종료일 추가)
app.layout = html.Div(style={'backgroundColor': '#111', 'color': 'white', 'padding': '15px', 'height': '100vh', 'fontFamily': 'sans-serif', 'display': 'flex', 'flexDirection': 'column', 'overflow': 'hidden', 'boxSizing': 'border-box'}, children=[
    
    html.Div([dcc.Markdown('''<style>
        html, body { margin: 0; padding: 0; height: 100vh; overflow: hidden; }
        .rc-slider-handle { border: solid 3px #00CCFF !important; background-color: #00CCFF !important; box-shadow: none !important; width: 18px !important; height: 18px !important; margin-top: -7px !important; }
        /* 잔상 박스 및 유령 요소 물리적 제거 */
        .rc-slider-mark, .rc-slider-dot, .rc-slider-tooltip, .rc-slider-tooltip-inner, .rc-slider-tooltip-arrow, .rc-slider-mark-text { 
            display: none !important; visibility: hidden !important; opacity: 0 !important; height: 0 !important; width: 0 !important;
        }
    </style>''', dangerously_allow_html=True)]),

    html.H2("📈 Stock Price Simulator", style={'textAlign': 'center', 'marginBottom': '10px', 'marginTop': '0', 'color': '#00CCFF', 'fontSize': '22px'}),
    
    # 상단 제어판 (시작일 + 종료일)
    html.Div(style={'display': 'flex', 'gap': '12px', 'justifyContent': 'center', 'alignItems': 'center', 'backgroundColor': '#222', 'padding': '10px', 'borderRadius': '10px', 'marginBottom': '10px', 'flexShrink': '0'}, children=[
        html.Div([html.Label("종목", style={'fontSize': '11px', 'color': '#888'}), dcc.Input(id='ticker-input', value='QLD', style={'backgroundColor': '#333', 'color': 'white', 'border': 'none', 'padding': '8px', 'borderRadius': '5px', 'width': '70px', 'display': 'block'})]),
        html.Div([html.Label("시작일", style={'fontSize': '11px', 'color': '#888'}), dcc.Input(id='start-date-input', value='2000-01-01', style={'backgroundColor': '#333', 'color': 'white', 'border': 'none', 'padding': '8px', 'borderRadius': '5px', 'width': '110px', 'display': 'block'})]),
        html.Div([html.Label("종료일", style={'fontSize': '11px', 'color': '#888'}), dcc.Input(id='end-date-input', value=datetime.now().strftime('%Y-%m-%d'), style={'backgroundColor': '#333', 'color': 'white', 'border': 'none', 'padding': '8px', 'borderRadius': '5px', 'width': '110px', 'display': 'block'})]),
        html.Div([
            html.Label("벤치마크", style={'fontSize': '11px', 'color': '#888'}),
            dcc.Checklist(id='benchmark-toggle', options=[{'label': ' S&P 500 비교', 'value': 'ON'}], value=[], style={'padding': '8px', 'color': '#aaa', 'fontSize': '12px'})
        ]),
        html.Button("데이터 불러오기", id='load-btn', n_clicks=0, style={'backgroundColor': '#00CCFF', 'color': 'black', 'border': 'none', 'padding': '8px 15px', 'borderRadius': '5px', 'cursor': 'pointer', 'fontWeight': 'bold', 'marginTop': '12px'})
    ]),

    dcc.Graph(id='main-chart', config={'displayModeBar': False}, style={'flex': '1', 'minHeight': '0'}),
    
    # 하단 시뮬레이션 제어판
    html.Div(style={'padding': '15px', 'backgroundColor': '#222', 'borderRadius': '12px', 'marginTop': '10px', 'flexShrink': '0'}, children=[
        html.Div(style={'display': 'flex', 'justifyContent': 'space-between', 'marginBottom': '8px'}, children=[
            html.P("⌨️ 방향키: 1% | Shift+방향키: 0.1% 정밀 이동", style={'color': '#00CCFF', 'fontSize': '12px', 'margin': '0'}),
            html.P(id='slider-value-display', style={'color': '#aaa', 'fontSize': '12px', 'margin': '0'})
        ]),
        dcc.Slider(id='idx-slider', min=0, max=100, step=1, value=0, marks=None, updatemode='drag'),
        # 지표 출력 (수직 정렬 그리드)
        html.Div(id='stats-display', style={'marginTop': '15px', 'borderTop': '1px solid #444', 'paddingTop': '15px'})
    ]),
    dcc.Store(id='full-data-store')
])

# 3. 데이터 로딩 콜백
@app.callback(
    [Output('full-data-store', 'data'), Output('idx-slider', 'max'), Output('idx-slider', 'value')],
    [Input('load-btn', 'n_clicks')], [State('ticker-input', 'value'), State('start-date-input', 'value'), State('end-date-input', 'value')]
)
def load_new_data(n_clicks, ticker, start_date, end_date):
    if n_clicks == 0: raise exceptions.PreventUpdate
    try:
        m_df = yf.download(ticker, start=start_date, end=end_date)
        s_df = yf.download("^GSPC", start=start_date, end=end_date)
        if m_df.empty: return None, 0, 0
        
        if isinstance(m_df.columns, pd.MultiIndex): m_df.columns = m_df.columns.get_level_values(0)
        if isinstance(s_df.columns, pd.MultiIndex): s_df.columns = s_df.columns.get_level_values(0)

        return {
            'main': m_df['Close'].tolist(),
            'spy': s_df.reindex(m_df.index).ffill()['Close'].tolist(),
            'dates': m_df.index.strftime('%Y-%m-%d').tolist(),
            'ticker': ticker.upper()
        }, len(m_df) - 1, 0
    except: return None, 0, 0

# 4. 업데이트 및 성과 계산 콜백
@app.callback(
    [Output('main-chart', 'figure'), Output('stats-display', 'children'), Output('slider-value-display', 'children')],
    [Input('idx-slider', 'value'), Input('benchmark-toggle', 'value')], [State('full-data-store', 'data')]
)
def update_view(current_idx, benchmark_on, combined_data):
    if not combined_data: return go.Figure().update_layout(template="plotly_dark"), "", ""
    
    dates = pd.to_datetime(combined_data['dates'])
    main_prices = combined_data['main']
    spy_prices = combined_data['spy']
    
    safe_idx = int(min(current_idx, len(dates) - 1))
    t_dates, t_main, t_spy = dates[:safe_idx + 1], main_prices[:safe_idx + 1], spy_prices[:safe_idx + 1]
    
    # 헬퍼: 성과 지표 계산
    def calc_metrics(prices, d_range):
        curr, start = prices[-1], prices[0]
        ret = (curr - start) / start * 100
        mdd = ((np.array(prices) - np.maximum.accumulate(prices)) / np.maximum.accumulate(prices)).min() * 100
        # CAGR 계산용 기간 (년 단위)
        yrs = max(0.001, (d_range[-1] - d_range[0]).days / 365.25)
        cagr = ((curr / start) ** (1 / yrs) - 1) * 100 if yrs > 0.1 else 0
        gap = ((max(prices) - min(prices)) / min(prices)) * 100
        return curr, start, ret, cagr, mdd, gap

    # 수직 정렬 행 렌더링
    def render_row(label, curr, start, ret, cagr, mdd, gap, is_spy=False):
        color = 'white' if is_spy else '#00CCFF'
        return html.Div(style={'display': 'flex', 'alignItems': 'center', 'marginBottom': '8px'}, children=[
            html.Div(f"[{label}]", style={'color': color, 'fontWeight': 'bold', 'width': '100px', 'fontSize': '13px'}),
            html.Div([html.P("시작가", style={'color': '#888', 'fontSize': '10px', 'margin': '0'}), html.H3(f"${start:,.2f}", style={'fontSize': '20px', 'margin': '0'})], style={'width': '120px'}),
            html.Div([html.P("현재가", style={'color': '#888', 'fontSize': '10px', 'margin': '0'}), html.H3(f"${curr:,.2f}", style={'fontSize': '20px', 'margin': '0'})], style={'width': '120px'}),
            html.Div([html.P("수익률", style={'color': '#888', 'fontSize': '10px', 'margin': '0'}), html.H3(f"{ret:+.2f}%", style={'color': '#00ff88' if ret > 0 else '#ff4444', 'fontSize': '20px', 'margin': '0'})], style={'width': '150px'}),
            html.Div([html.P("CAGR", style={'color': '#888', 'fontSize': '10px', 'margin': '0'}), html.H3(f"{cagr:.2f}%", style={'color': '#00ff88' if cagr > 0 else '#ff4444', 'fontSize': '20px', 'margin': '0'})], style={'width': '130px'}),
            html.Div([html.P("MDD", style={'color': '#888', 'fontSize': '10px', 'margin': '0'}), html.H3(f"{mdd:.2f}%", style={'color': '#ff4444', 'fontSize': '20px', 'margin': '0'})], style={'width': '130px'}),
            html.Div([html.P("전고/전저 GAP", style={'color': '#888', 'fontSize': '10px', 'margin': '0'}), html.H3(f"{gap:.2f}%", style={'color': color, 'fontSize': '20px', 'margin': '0'})], style={'width': '160px'}),
            html.Div([html.P("날짜", style={'color': '#888', 'fontSize': '10px', 'margin': '0'}), html.H3(t_dates[-1].strftime('%Y-%m-%d'), style={'fontSize': '20px', 'margin': '0'})] if not is_spy else [], style={'width': '150px'})
        ])

    m_metrics = calc_metrics(t_main, t_dates)
    rows = [render_row(combined_data['ticker'], *m_metrics)]

    fig = go.Figure()
    y_min, y_max = min(main_prices), max(main_prices)
    spy_full_norm = [(p / spy_prices[0]) * main_prices[0] for p in spy_prices]

    if 'ON' in benchmark_on:
        s_metrics = calc_metrics(t_spy, t_dates)
        rows.append(render_row("S&P 500", *s_metrics, is_spy=True))
        t_spy_norm = spy_full_norm[:safe_idx + 1]
        fig.add_trace(go.Scatter(x=t_dates, y=t_spy_norm, mode='lines', line=dict(color='rgba(255, 255, 255, 0.2)', dash='dot')))
        y_min, y_max = min(y_min, min(spy_full_norm)), max(y_max, max(spy_full_norm))

    # 주가 라인 및 이벤트 표시
    fig.add_trace(go.Scatter(x=t_dates, y=t_main, mode='lines', line=dict(color='#00CCFF', width=2.5)))
    for ev in HISTORICAL_EVENTS:
        ev_s = pd.to_datetime(ev['start'])
        if ev_s <= t_dates[-1]:
            ev_e = min(pd.to_datetime(ev['end']), t_dates[-1])
            fig.add_vrect(x0=ev_s, x1=ev_e, fillcolor=ev['color'], opacity=0.4, layer="below", line_width=0,
                          annotation_text=ev['name'] if ev_e >= ev_s + pd.Timedelta(days=30) else "")

    # 고정 스케일 적용
    fig.update_layout(template="plotly_dark", margin=dict(l=40, r=40, t=10, b=10), uirevision='constant', hovermode='x unified',
                      xaxis=dict(range=[dates[0], dates[-1]], showgrid=False),
                      yaxis=dict(type='log', range=[np.log10(y_min*0.95), np.log10(y_max*1.05)], showgrid=True))

    return fig, rows, f"{safe_idx + 1} / {len(dates)}"

if __name__ == '__main__':
    app.run(debug=True, port=8050)
