from pykrx import stock


all_tickers = []

etf_tickers = stock.get_etf_ticker_list()

for ticker in etf_tickers:
    ticker_name = stock.get_etf_ticker_name(ticker)
    all_tickers.append({
        'ticker': ticker,
        'name': ticker_name
    })
    print(f"ETF Ticker: {ticker}, Name: {ticker_name}")


    
