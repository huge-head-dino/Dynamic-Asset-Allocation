import pandas as pd
from pykrx import stock
from datetime import datetime
import yfinance as yf
import bt
import matplotlib.pyplot as plt

# =============================================================================
# 설정 및 유틸리티 함수
# =============================================================================
# 한글 폰트 설정
try:
    plt.rcParams['font.family'] = 'AppleGothic' # Mac
except:
    try:
        plt.rcParams['font.family'] = 'Malgun Gothic' # Windows
    except:
        pass
plt.rcParams['axes.unicode_minus'] = False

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
        df['Name'] = df.index.map(names)
        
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
    df['Name'] = df.index.map(names)
    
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
# 메인 실행부
# =============================================================================
if __name__ == "__main__":
    top_value_stocks = screen_value_stocks(top_n=30)

    if top_value_stocks is not None:
        value_tickers = top_value_stocks.index.tolist()
        momentum_on_value = score_momentum(value_tickers)

        if momentum_on_value is not None:
            # 3단계: 결과 통합 및 출력
            fundamental_data = top_value_stocks[['Price', 'Volume', '시가총액', 'PER', 'PBR', 'ROE', 'EPS', 'BPS', 'DIV']]
            final_result = momentum_on_value.join(fundamental_data)
            
            final_cols = ['Name', 'Momentum_Rank', 'Price', 'Volume', '시가총액', '12M_Return', '6M_Return', '3M_Return', 'PER', 'PBR', 'ROE', 'DIV', 'EPS', 'BPS']
            final_result_to_show = final_result[final_cols].dropna()

            formatted_result = final_result_to_show.copy()
            formatted_result['Price'] = formatted_result['Price'].map('{:,.0f}'.format)
            formatted_result['Volume'] = formatted_result['Volume'].map('{:,.0f}'.format) # 거래량 포맷팅 추가
            formatted_result['시가총액'] = formatted_result['시가총액'].map(format_market_cap)
            formatted_result['12M_Return'] = formatted_result['12M_Return'].map('{:.2%}'.format)
            formatted_result['6M_Return'] = formatted_result['6M_Return'].map('{:.2%}'.format)
            formatted_result['3M_Return'] = formatted_result['3M_Return'].map('{:.2%}'.format)
            formatted_result['ROE'] = formatted_result['ROE'].map('{:.2f}%'.format)
            formatted_result['DIV'] = formatted_result['DIV'].map('{:.2f}%'.format)
            
            print("\n--- 3단계: 최종 선정 결과 (가치 + 모멘텀) ---")
            print(formatted_result.to_string(index=False))
            
            today_date_str = datetime.now().strftime("%Y%m%d")
            filename = f"value_momentum_rank_{today_date_str}.csv"
            formatted_result.to_csv(filename, encoding='utf-8-sig', index=False)
            print(f"\n--- 최종 순위 결과가 '{filename}' 파일로 저장되었습니다. ---")

            # ===============================================================
            # <<< 핵심 수정 블록: 주가 및 거래량 추이 파일 저장 >>>
            # ===============================================================
            print("\n--- 추가 기능: 상위 10종목 주가/거래량 추이 CSV 저장 시작 ---")
            top_10_tickers_kr = final_result_to_show.head(10).index.tolist()
            yf_top_10_tickers = [f"{ticker}.KS" for ticker in top_10_tickers_kr]
            
            end_date = datetime.now()
            start_date_1y = end_date - pd.DateOffset(years=1)
            
            # 종가(Close) 뿐만 아니라 거래량(Volume) 데이터도 함께 다운로드
            price_trend_raw_data = yf.download(yf_top_10_tickers, start=start_date_1y, end=end_date, progress=False)
            
            # 'Close'와 'Volume' 데이터만 선택
            price_trend_data_wide = price_trend_raw_data[['Close', 'Volume']]
            
            # Wide 포맷 데이터를 Long 포맷으로 변환 (stack)
            price_trend_data_long = price_trend_data_wide.stack().reset_index()
            price_trend_data_long.columns = ['Date', 'Ticker', 'Price', 'Volume']
            
            # 티커 코드를 종목명으로 변경
            top_10_names = final_result_to_show.head(10).set_index(final_result_to_show.head(10).index + '.KS')['Name'].to_dict()
            price_trend_data_long['Name'] = price_trend_data_long['Ticker'].map(top_10_names)
            # 최종 컬럼 순서 정리
            price_trend_data_long = price_trend_data_long[['Date', 'Name', 'Price', 'Volume']]

            # CSV 파일로 저장
            trend_filename = f"top10_price_volume_trend_long_{today_date_str}.csv"
            price_trend_data_long.to_csv(trend_filename, encoding='utf-8-sig', index=False, float_format='%.0f')
            print(f"--- 상위 10개 종목의 지난 1년 주가/거래량 추이가 '{trend_filename}' 파일에 저장되었습니다. ---")


            # 4단계: 백테스팅 실행
            top_5_final_tickers = final_result_to_show.head(5).index.tolist()
            # 상위 5개 종목의 'Name' 컬럼을 가져와 리스트로 만듦
            top_5_names = final_result_to_show.head(5)['Name'].tolist()
            # join 함수를 이용해 콤마로 구분된 하나의 문자열로 만듦
            print(f"\n--- 백테스팅 대상 Top 5 종목명: {', '.join(top_5_names)} ---")
            
            backtest = run_simple_backtest(top_5_final_tickers, name='Final_Top_5_Strategy')
            results = bt.run(backtest)

            # 결과 출력
            print("\n--- 백테스트 결과 ---")
            results.display()
            results.plot(title='CSV 기반 종목 백테스트')
            # benchmark_data = yf.download('069500.KS', start='2022-01-01', progress=False)['Close'].dropna()
            # benchmark_bt = bt.Backtest(bt.Strategy('Benchmark', [bt.algos.RunOnce(), bt.algos.WeighEqually()]), pd.DataFrame(benchmark_data))
            
            # results = bt.run(backtest, benchmark_bt)
            # results.display()
            # results.plot(title="최종 전략 vs KOSPI 200")
            # plt.show()