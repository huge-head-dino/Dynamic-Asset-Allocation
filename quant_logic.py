# quant_logic.py
import pandas as pd
from pykrx import stock
from datetime import datetime
import yfinance as yf
import bt
import matplotlib.pyplot as plt
from functools import lru_cache # functools 라이브러리 추가
import custom_backtest_engine
import os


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
# <<< 핵심 변경 1: screen_value_stocks 함수가 가중치(weights)를 받도록 수정 >>>
def screen_value_stocks(base_date=None, top_n=30, weights=None):
    if base_date is None: base_date = datetime.now().strftime("%Y%m%d")
    print(f"--- 1단계: 가치주 스크리닝 시작 (기준일: {base_date}) ---")
    
    # 기본 가중치 설정
    if weights is None:
        weights = {'per': 0.25, 'pbr': 0.25, 'roe': 0.25, 'div': 0.25}
    
    # (데이터 로드 및 병합 부분은 이전과 동일)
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
        
        df['PER_Rank'] = df['PER'].rank(ascending=True)
        df['PBR_Rank'] = df['PBR'].rank(ascending=True)
        df['ROE_Rank'] = df['ROE'].rank(ascending=False)
        df['DIV_Rank'] = df['DIV'].rank(ascending=False)
        
        # <<< 핵심 변경 2: 가중치를 사용하여 Value_Score 계산 >>>
        df['Value_Score'] = (
            df['PER_Rank'] * weights.get('per', 0) +
            df['PBR_Rank'] * weights.get('pbr', 0) +
            df['ROE_Rank'] * weights.get('roe', 0) +
            df['DIV_Rank'] * weights.get('div', 0)
        )
        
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
def score_momentum(tickers, momentum_weights=None):
    print("\n--- 2단계: 모멘텀 스코어링 시작 ---")

    # 기본 가중치 설정
    if momentum_weights is None:
        momentum_weights = {'12m': 0.4, '6m': 0.3, '3m': 0.3}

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

    # <<< 핵심 변경 2: 가중치를 사용하여 Momentum_Score 계산 >>>
    df['Momentum_Score'] = (
        df['12M_Return'].rank(ascending=False) * momentum_weights.get('12m', 0) +
        df['6M_Return'].rank(ascending=False) * momentum_weights.get('6m', 0) +
        df['3M_Return'].rank(ascending=False) * momentum_weights.get('3m', 0)
    )
    df['Momentum_Rank'] = df['Momentum_Score'].rank()
    
    names = {ticker: stock.get_market_ticker_name(ticker) for ticker in df.index}
    df['name'] = df.index.map(names)
    
    result = df.sort_values(by='Momentum_Rank')
    print("모멘텀 스코어링 완료.")
    return result


# =============================================================================
# 메인 로직
# =============================================================================
def create_rankings(base_date, top_n=30, value_weights=None, momentum_weights=None):
    """1, 2, 3단계(가치+모멘텀 순위 생성)만 실행하고 결과를 반환합니다."""
    top_value_stocks = screen_value_stocks(base_date=base_date, top_n=top_n, weights=value_weights)
    if top_value_stocks is None:
        return None, f"{base_date}의 가치주 스크리닝 데이터가 없습니다."

    value_tickers = top_value_stocks.index.tolist()
    momentum_on_value = score_momentum(value_tickers, momentum_weights=momentum_weights)
    if momentum_on_value is None:
        return None, f"{base_date}의 모멘텀 스코어링 중 오류 발생"

    # <<< 핵심 변경 1: fundamental_data에 'Value_Rank' 추가 >>>
    fundamental_data = top_value_stocks[['Value_Rank', 'Price', 'Volume', '시가총액', 'PER', 'PBR', 'ROE', 'EPS', 'BPS', 'DIV']]
    final_result = momentum_on_value.join(fundamental_data)

    # <<< 핵심 변경 1: 종합 점수 및 최종 종합 순위 계산 >>>
    final_result['Total_Score'] = final_result['Momentum_Rank'] + final_result['Value_Rank']
    final_result['Total_Rank'] = final_result['Total_Score'].rank()
    
    # 최종 결과 정렬 기준을 새로운 Total_Rank로 변경
    final_result = final_result.sort_values(by='Total_Rank')
    
    # <<< 핵심 변경 2: final_cols 리스트에 'Total_Rank' 추가 >>>
    final_cols = ['name', 'Total_Rank', 'Momentum_Rank', 'Value_Rank', 'Price', 'Volume', '시가총액', '12M_Return', '6M_Return', '3M_Return', 'PER', 'PBR', 'ROE', 'DIV', 'EPS', 'BPS']
    final_result_df = final_result[final_cols].dropna()


    # 컬럼명을 DB 스키마와 일치하도록 소문자로 통일
    final_result_df.columns = [
        'name', 'total_rank', 'momentum_rank', 'value_rank', 'price', 'volume', 'market_cap_raw', 
        'return_12m', 'return_6m', 'return_3m', 'per', 'pbr', 'roe', 
        'div_yield', 'eps', 'bps'
    ]
    final_result_df['market_cap'] = final_result_df['market_cap_raw'].apply(format_market_cap)
    
    return final_result_df, None


# run_full_analysis 함수도 반환되는 데이터의 컬럼명이 변경되었으므로 수정합니다.
def run_full_analysis(base_date, start_date, end_date, top_n=30, backtest_n=5, value_weights=None, momentum_weights=None):
    # create_rankings 함수가 이제 소문자 컬럼명을 가진 데이터프레임을 반환합니다.
    final_result_df, error_msg = create_rankings(base_date, top_n, value_weights=value_weights, momentum_weights=momentum_weights)
    if error_msg:
        return None, error_msg

    # 4단계: 백테스팅
    top_backtest_tickers = final_result_df.head(backtest_n).index.tolist()
    strategy_name = f'Final_Top_{backtest_n}_Strategy'
    backtest = run_simple_backtest(top_backtest_tickers, start_date, end_date, name=strategy_name)
    
    # benchmark_data = yf.download('069500.KS', start='2020-01-01', progress=False, auto_adjust=False)['Close'].dropna()
    benchmark_bt = run_simple_backtest(['069500'], start_date, end_date, name='KOSPI200 Benchmark')  # KOSPI200 ETF를 벤치마크로 사용
    
    backtest_results = bt.run(backtest, benchmark_bt)

    # 5. 결과 반환
    return {
        # <<< 핵심 변경 3: 반환하는 데이터프레임에 'total_rank' 'value_rank' 포함 >>>
        "ranking_df": final_result_df[['name', 'total_rank', 'momentum_rank', 'value_rank', 'price', 'volume', 'market_cap', 'return_12m', 'return_6m', 'return_3m', 'per', 'pbr', 'roe', 'div_yield', 'eps', 'bps']],
        "backtest_results": backtest_results,
        "backtest_top_n_names": final_result_df.head(backtest_n)['name'].tolist()
    }, None



# run_simple_backtest 함수의 매개변수 수정
def run_simple_backtest(tickers, start_date, end_date, name='my_strategy'):
    print(f"\n--- 백테스팅 실행 (대상: {name}, 기간: {start_date} ~ {end_date}) ---")
    
    # yfinance는 한국 종목에 .KS를 붙여야 함
    yf_tickers = [f"{ticker}.KS" if not ticker.endswith('.KS') else ticker for ticker in tickers]
    
    # 데이터 다운로드 시 end_date도 지정
    data = yf.download(yf_tickers, start=start_date, end=end_date, progress=False)['Close'].dropna()

    if data.empty:
        print(f"오류: {name}에 대한 데이터를 다운로드하지 못했습니다.")
        return None

    # 매월 동일 비중 리밸런싱 전략
    strategy = bt.Strategy(name, [
        bt.algos.RunMonthly(),
        bt.algos.SelectAll(),
        bt.algos.WeighEqually(),
        bt.algos.Rebalance()
    ])
    
    return bt.Backtest(strategy, data)


@lru_cache(maxsize=1)
def get_all_tickers_list():
    """
    KOSPI, KOSDAQ, ETF의 모든 종목 티커와 이름을 올바른 함수를 사용해 가져옵니다.
    """
    print("Fetching all stock and ETF tickers and names from pykrx...")
    all_tickers_data = []
    
    # <<< 핵심 수정: 주식과 ETF를 구분하여 처리 >>>
    
    # 1. KOSPI와 KOSDAQ 주식 처리
    for market in ["KOSPI", "KOSDAQ"]:
        tickers = stock.get_market_ticker_list(market=market)
        for ticker in tickers:
            try:
                # 주식용 이름 조회 함수 사용
                name = stock.get_market_ticker_name(ticker)
                all_tickers_data.append({'id': ticker, 'text': f"{name} ({ticker})"})
            except:
                continue

    # 2. ETF 처리
    etf_tickers = stock.get_etf_ticker_list()
    for ticker in etf_tickers:
        try:
            # ETF용 이름 조회 함수 사용
            name = stock.get_etf_ticker_name(ticker)
            all_tickers_data.append({'id': ticker, 'text': f"{name} ({ticker})"})
        except:
            continue
            
    print(f"Finished fetching {len(all_tickers_data)} tickers.")
    return all_tickers_data


def get_ticker_details(tickers):
    """
    티커 코드 리스트를 받아, 주식과 ETF를 구분하여
    올바른 이름 정보가 포함된 딕셔너리 리스트를 반환합니다.
    """
    print(f"Fetching details for {len(tickers)} tickers...")
    details = []
    
    # <<< 핵심 수정: 전체 ETF 리스트를 미리 가져와서 set으로 만들어 빠른 조회를 준비 >>>
    try:
        etf_ticker_set = set(stock.get_etf_ticker_list())
    except Exception as e:
        print(f"Error fetching ETF list: {e}")
        etf_ticker_set = set()

    for ticker in tickers:
        name = "Unknown" # 기본값 설정
        try:
            # <<< 핵심 수정: 티커가 ETF 리스트에 있는지 확인 >>>
            if ticker in etf_ticker_set:
                # ETF이면 ETF 전용 이름 조회 함수 사용
                name = stock.get_etf_ticker_name(ticker)
            else:
                # ETF가 아니면 일반 주식 이름 조회 함수 사용
                name = stock.get_market_ticker_name(ticker)
        except Exception as e:
             print(f"Could not get name for ticker {ticker}: {e}")
             # 이름을 못찾아도 티커 코드를 이름으로 사용하도록 설정 (선택 사항)
             name = ticker
             
        details.append({'code': ticker, 'name': name})
        
    print("Finished fetching details.")
    return details


# =================================================================================
# 자산배분 전략 비교
# =================================================================================
def run_multi_backtests(tickers, strategy_types, time_str_types, start_date, end_date):
    """
    여러 자산배분 전략을 비교하는 백테스트를 실행합니다.
    """
    if strategy_types is None:
        strategy_types = ['EW', 'VT', 'CVT']
    
    results = []

    # ① 다중 티커 다운로드
    yf_tickers = [f"{ticker}.KS" for ticker in tickers]
    data = yf.download(
        yf_tickers,
        start=start_date,
        end=end_date,
        actions=False,         # 배당/액면분할 제외
        auto_adjust=False,     # 조정가 적용 안 함
        threads=True
    )

    # ② ‘Close’ 만 추출 → 열 전개
    close = data['Close']
    close.ffill(inplace=True)

    # ③ 주간(W‑SUN) 종가
    df = close.resample('W').last()

    # 엔진 초기화
    engine = custom_backtest_engine.PortOptimPy(df)

    for strategy in strategy_types:
        for time_str_type in time_str_types:
            print(f"\n--- 백테스트 실행: {strategy}, {time_str_type} 전략 ({start_date} ~ {end_date}) ---")
            res = engine.run(cs_model=strategy, ts_model=time_str_type, cost=0.0005)
            qs_file_name = strategy + '_' + time_str_type + '_report.html'  # 리포트 파일 이름
            qs_file_name = os.path.join('static', qs_file_name)

            port_weights = res[0]
            port_asset_rets = res[1]
            port_rets = res[2]

            # 백테스팅 결과 시각화
            cum_rets, sharpe, m_dd = engine.performance_analytics(port_weights, port_asset_rets, port_rets, qs_file_name, qs_report=True)
            print(f"*************백테스트 결과 요약: {cum_rets}")
            # 결과를 딕셔너리에 저장
            if cum_rets is not None:
                results.append({
                    'strategy': strategy,
                    'time_str': time_str_type,
                    'report_file': qs_file_name,
                    'cum_rets': cum_rets,
                    'sharpe': sharpe,
                    'm_dd': m_dd
                })
            else:
                print(f"백테스트 결과가 없습니다: {strategy}, {time_str_type}")
            
            # 리포트 파일이 생성되었는지 확인
            if os.path.exists(qs_file_name):
                print(f"Report generated: {qs_file_name}")
            else:
                print(f"Report file not found: {qs_file_name}")
    
    print(f"******** Total backtest results: {len(results)}")
    return results


