# quant_logic.py
import pandas as pd
from pykrx import stock
from datetime import datetime
import yfinance as yf
import bt
import matplotlib.pyplot as plt


# =============================================================================
# 유틸리티 함수: 시가총액 가독성 좋게 변환
# =============================================================================
def format_market_cap(cap):
    if pd.isna(cap): return ""
    trillion = int(cap / 1_000_000_000_000)
    billion = int((cap % 1_000_000_000_000) / 100_000_000)
    if trillion > 0 and billion > 0: return f"{trillion}조 {billion:,}억"
    elif trillion > 0: return f"{trillion}조"
    elif billion > 0: return f"{billion:,}억"
    else: return f"{int(cap / 1_000_000):,}백만"


# =============================================================================
# 1단계: 가치투자 스크리닝
# =============================================================================
def screen_value_stocks(base_date=None, top_n=30):
    if base_date is None: base_date = datetime.now().strftime("%Y%m%d")
    print(f"--- 1단계: 가치주 스크리닝 시작 (기준일: {base_date}) ---")
    
    try:
        df_ohlcv = stock.get_market_ohlcv(base_date, market="KOSPI")
        df_fund = stock.get_market_fundamental(base_date, market="KOSPI")
        
        # <<< 핵심 변경 1-1: '거래량'도 함께 결합 >>>
        df_merged = pd.merge(df_fund, df_ohlcv[['종가', '시가총액', '거래량']], left_index=True, right_index=True)
        # <<< 핵심 변경 1-2: 컬럼명 변경 >>>
        df_merged = df_merged.rename(columns={'종가': 'Price', '거래량': 'Volume'})

        df_merged['ROE'] = (df_merged['EPS'] / df_merged['BPS']).replace([float('inf'), -float('inf')], None) * 100
        df_merged = df_merged[df_merged['DIV'] >= 0]
        
        # <<< 핵심 변경 1-3: 필요한 컬럼 리스트에 'Volume' 추가 >>>
        value_cols = ['EPS', 'BPS', 'PER', 'PBR', 'DIV', 'ROE', 'Price', 'Volume', '시가총액']
        df = df_merged[value_cols].dropna()
        df = df[(df['PER'] > 0) & (df['PBR'] > 0) & (df['BPS'] > 0)]
        
        if df.empty:
            print("오류: 가치 평가에 사용할 유효 데이터가 없습니다.")
            return None
        
        print(f"유효 데이터 종목 수: {len(df)}개")

        df['PER_Rank'] = df['PER'].rank(ascending=True)
        df['PBR_Rank'] = df['PBR'].rank(ascending=True)
        df['ROE_Rank'] = df['ROE'].rank(ascending=False)
        df['DIV_Rank'] = df['DIV'].rank(ascending=False)
        
        df['Value_Score'] = df['PER_Rank'] + df['PBR_Rank'] + df['ROE_Rank'] + df['DIV_Rank']
        df['Value_Rank'] = df['Value_Score'].rank()

        names = {ticker: stock.get_market_ticker_name(ticker) for ticker in df.index}
        df['name'] = df.index.map(names)
        
        result = df.sort_values(by='Value_Rank')
        print(f"가치 평가 완료. 상위 {top_n}개 종목 선정.")
        return result.head(top_n)
    except Exception as e:
        print(f"가치 평가 중 오류 발생: {e}")
        return None


# =============================================================================
# 2단계: 모멘텀 스코어링
# =============================================================================
def score_momentum(tickers):
    print("\n--- 2단계: 모멘텀 스코어링 시작 ---")
    yf_tickers = [f"{ticker}.KS" for ticker in tickers]
    data = yf.download(yf_tickers, period="13mo", progress=False)['Close']
    
    if data.empty:
        print("모멘텀 데이터 다운로드에 실패했습니다.")
        return None
        
    monthly_prices = data.resample('M').last()
    ret_3m = monthly_prices.pct_change(3).iloc[-1]
    ret_6m = monthly_prices.pct_change(6).iloc[-1]
    ret_12m = monthly_prices.pct_change(12).iloc[-1]

    df = pd.DataFrame({'3M_Return': ret_3m, '6M_Return': ret_6m, '12M_Return': ret_12m}).dropna()
    df.index = [ticker.replace('.KS', '') for ticker in df.index]

    df['Momentum_Score'] = (df['12M_Return'].rank(ascending=False) * 0.4) + \
                          (df['6M_Return'].rank(ascending=False) * 0.3) + \
                          (df['3M_Return'].rank(ascending=False) * 0.3)
    df['Momentum_Rank'] = df['Momentum_Score'].rank()
    
    names = {ticker: stock.get_market_ticker_name(ticker) for ticker in df.index}
    df['name'] = df.index.map(names)
    
    result = df.sort_values(by='Momentum_Rank')
    print("모멘텀 스코어링 완료.")
    return result


# =============================================================================
# 4단계: 백테스팅
# =============================================================================
def run_simple_backtest(tickers, start_date='2022-01-01', name='my_strategy'):
    print(f"\n--- 4단계: 백테스팅 시작 (대상: {name}) ---")
    yf_tickers = [f"{ticker}.KS" for ticker in tickers]
    data = yf.download(yf_tickers, start=start_date, progress=False)['Close'].dropna()

    strategy = bt.Strategy(name, [
        bt.algos.RunMonthly(),
        bt.algos.SelectAll(),
        bt.algos.WeighEqually(),
        bt.algos.Rebalance()
    ])
    
    return bt.Backtest(strategy, data)


# =============================================================================
# 메인 로직
# =============================================================================
def create_rankings(base_date, top_n=30):
    """1, 2, 3단계(가치+모멘텀 순위 생성)만 실행하고 결과를 반환합니다."""
    # 1, 2단계 실행
    top_value_stocks = screen_value_stocks(base_date=base_date, top_n=top_n)
    if top_value_stocks is None:
        return None, f"{base_date}의 가치주 스크리닝 데이터가 없습니다."

    value_tickers = top_value_stocks.index.tolist()
    momentum_on_value = score_momentum(value_tickers)
    if momentum_on_value is None:
        return None, f"{base_date}의 모멘텀 스코어링 중 오류 발생"

    # 3단계: 결과 통합
    fundamental_data = top_value_stocks[['Price', 'Volume', '시가총액', 'PER', 'PBR', 'ROE', 'EPS', 'BPS', 'DIV']]
    final_result = momentum_on_value.join(fundamental_data)
    
    final_cols = ['name', 'Momentum_Rank', 'Price', 'Volume', '시가총액', '12M_Return', '6M_Return', '3M_Return', 'PER', 'PBR', 'ROE', 'DIV', 'EPS', 'BPS']
    final_result_df = final_result[final_cols].dropna()

    # <<< 핵심 수정: 컬럼명을 DB 스키마와 일치하도록 소문자로 통일 >>>
    final_result_df.columns = [
        'name', 'momentum_rank', 'price', 'volume', 'market_cap_raw', 
        'return_12m', 'return_6m', 'return_3m', 'per', 'pbr', 'roe', 
        'div_yield', 'eps', 'bps'
    ]
    # 시가총액은 포맷팅된 텍스트가 필요하므로 별도 생성
    final_result_df['market_cap'] = final_result_df['market_cap_raw'].apply(format_market_cap)
    
    return final_result_df, None

# run_full_analysis 함수도 반환되는 데이터의 컬럼명이 변경되었으므로 수정합니다.
def run_full_analysis(base_date, top_n=30, backtest_n=5):
    # create_rankings 함수가 이제 소문자 컬럼명을 가진 데이터프레임을 반환합니다.
    final_result_df, error_msg = create_rankings(base_date, top_n)
    if error_msg:
        return None, error_msg

    # 4단계: 백테스팅
    top_backtest_tickers = final_result_df.head(backtest_n).index.tolist()
    strategy_name = f'Final_Top_{backtest_n}_Strategy'
    backtest = run_simple_backtest(top_backtest_tickers, name=strategy_name)
    
    benchmark_data = yf.download('069500.KS', start='2020-01-01', progress=False, auto_adjust=False)['Close'].dropna()
    benchmark_bt = bt.Backtest(bt.Strategy('Benchmark', [bt.algos.RunOnce(), bt.algos.WeighEqually()]), pd.DataFrame(benchmark_data))
    
    # backtest_results = bt.run(backtest, benchmark_bt)
    backtest_results = bt.run(backtest)

    # 5. 결과 반환
    return {
        # 저장 및 표시할 최종 랭킹 데이터프레임
        "ranking_df": final_result_df[['name', 'momentum_rank', 'price', 'volume', 'market_cap', 'return_12m', 'return_6m', 'return_3m', 'per', 'pbr', 'roe', 'div_yield', 'eps', 'bps']],
        "backtest_results": backtest_results,
        "backtest_top_n_names": final_result_df.head(backtest_n)['name'].tolist()
    }, None