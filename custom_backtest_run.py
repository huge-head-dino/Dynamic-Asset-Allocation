# 패키지 임포트
import custom_backtest_engine
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from scipy.stats import norm
from scipy.optimize import minimize
import yfinance as yf
import quantstats as qs
import os

def get_etf_price_data():
    tickers = ['XLB','XLE','XLF','XLI','XLK','XLP','XLU','XLV','XLY']
    start   = '2010-01-01'
    end     = pd.Timestamp.today().strftime('%Y-%m-%d')

    # ① 다중 티커 다운로드
    data = yf.download(
        tickers,
        start=start,
        end=end,
        actions=False,         # 배당/액면분할 제외
        auto_adjust=False,     # 조정가 적용 안 함
        threads=True
    )

    # ② ‘Close’ 만 추출 → 열 전개
    close = data['Close']
    close.ffill(inplace=True)

    # ③ 주간(W‑SUN) 종가
    weekly = close.resample('W').last()

    return weekly

df = get_etf_price_data()
print(df.shape)      # (≈800, 9) 가 정상
print(df.tail())

# 엔진 초기화
engine = custom_backtest_engine.PortOptimPy(df)

# 백테스팅 실행
res = engine.run(cs_model='EW', ts_model='VT', cost=0.0005)
qs_file_name = 'EW_VT_report.html'  # 리포트 파일 이름
qs_file_name = os.path.join('static', qs_file_name)

port_weights = res[0]
port_asset_rets = res[1]
port_rets = res[2]

# 백테스팅 결과 시각화
engine.performance_analytics(port_weights, port_asset_rets, port_rets, qs_file_name, qs_report=True)

res2 = engine.run(cs_model='EW', ts_model='CVT', cost=0.0005)
qs_file_name = 'EW_CVT_report.html'  # 리포트 파일 이름
qs_file_name = os.path.join('static', qs_file_name)
port_weights = res2[0]
port_asset_rets = res2[1]
port_rets = res2[2]

# 백테스팅 결과 시각화
engine.performance_analytics(port_weights, port_asset_rets, port_rets, qs_file_name, qs_report=True)