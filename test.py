import numpy as np
import pandas as pd
import yfinance as yf
import pykrx
import matplotlib.pyplot as plt 

sec = yf.download("376980.KS", start="2025-01-01", end="2025-07-07", interval="1d", 
                  auto_adjust=False, progress=True, multi_level_index=False)
sec['before'] = sec['Adj Close'].shift(1)
sec = sec.dropna()
sec = sec[sec['Volume'] > 0]
sec['return'] = (sec['Adj Close'] - sec['before']) / sec['before']
sec['cumreturn'] = (sec['return'] + 1).cumprod() - 1
print(sec.head(10))
print(sec.tail(10))


# x값은 0부터 시작하는 인덱스 사용
x = range(len(sec))  # 0, 1, 2, ...
dates = sec.index.strftime('%Y-%m-%d')  # 문자열로 날짜 표시용

# plt.hist(sec['return'], bins=50, edgecolor='black')
# plt.show()


print('SUM:', (sec['return']+1).cumprod(), '%')
print('SUM2:', 100 + (5040-6250)/6250 * 100, '%')
# plot 그리기
fig, ax1 = plt.subplots(figsize=(24, 6))

# 선 그래프 (왼쪽 y축)
ax1.plot(x, sec['Adj Close'], color='blue', label='Adj Close')
ax1.set_ylabel('Adj Close Price', color='blue')
ax1.tick_params(axis='y', labelcolor='blue')

# 바 차트 (오른쪽 y축)
ax2 = ax1.twinx()
ax2.bar(x, sec['Volume'], color='gray', alpha=1, label='Volume', width=1)
ax2.set_ylabel('Volume', color='gray')
ax2.tick_params(axis='y', labelcolor='gray')


# x축 날짜 라벨 설정
ax1.set_xticks(x[::10])  # 10개 간격으로 표시
ax1.set_xticklabels(dates[::10], rotation=45)

# 제목 및 레전드
plt.title("Samsung Electronics: Adj Close & Volume")
fig.tight_layout()
plt.show()

data = {
    'ticker': ['005930.KS'],
    'name': ['Samsung Electronics'],
    'industry': ['Technology'],
}


