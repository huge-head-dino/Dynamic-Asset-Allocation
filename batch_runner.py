# batch_runner.py
import requests
import json
import os
from dotenv import load_dotenv
import database
import quant_logic
import bt
import pandas as pd
from datetime import datetime

# .env 파일에서 환경 변수 로드
load_dotenv()

# <<< 핵심 변경 1: 카카오 관련 변수 대신 슬랙 변수 사용 >>>
SLACK_WEBHOOK_URL = os.getenv('SLACK_WEBHOOK_URL')


# <<< 핵심 변경 2: 카카오톡 메시지 함수를 슬랙 메시지 함수로 교체 >>>
def send_slack_notification(message_blocks):
    """주어진 메시지 블록을 슬랙 웹훅으로 전송합니다."""
    if not SLACK_WEBHOOK_URL:
        print("슬랙 웹훅 URL이 설정되지 않았습니다.")
        return

    payload = {"blocks": message_blocks}
    response = requests.post(
        SLACK_WEBHOOK_URL, 
        data=json.dumps(payload),
        headers={'Content-Type': 'application/json'}
    )
    
    if response.status_code != 200:
        print(f"슬랙 메시지 전송 실패: {response.text}")
    else:
        print("슬랙 메시지 전송 성공!")


def run_batch_backtest_and_notify():
    print("배치 작업을 시작합니다...")
    
    # 알림을 받을 사용자 ID 지정 (예시)
    user_id = 4323738974 # ADMIN_USER_ID
    
    portfolios = database.get_user_portfolios(user_id)
    if not portfolios:
        print("알림을 보낼 포트폴리오가 없습니다.")
        return

    # <<< 핵심 변경 3: 카카오 토큰 갱신 로직 제거 >>>
    
    for p in portfolios:
        print(f"'{p['name']}' 포트폴리오 백테스팅 중...")
        tickers = database.get_portfolio_tickers(p['id'], user_id)
        
        end_date = datetime.now()
        start_date = pd.to_datetime(p['created_at']) - pd.DateOffset(days=7)  # 포트폴리오 생성일로부터 7일 전
        
        my_backtest = quant_logic.run_simple_backtest(tickers, start_date.strftime('%Y-%m-%d'), end_date.strftime('%Y-%m-%d'), p['name'])
        if not my_backtest:
            continue

        # 벤치마크 백테스트 실행
        benchmark_backtest = quant_logic.run_simple_backtest(['069500'], start_date.strftime('%Y-%m-%d'), end_date.strftime('%Y-%m-%d'), 'benchmark')
        
        if benchmark_backtest is None:
            return "벤치마크 데이터 다운로드에 실패했습니다. 티커와 날짜를 다시 확인해주세요."

        # 결과 종합 및 그래프 생성
        results = bt.run(my_backtest, benchmark_backtest)        
        my_backtest_stats = results.stats.iloc[:, 0]
        benchmark_backtest_stats = results.stats.iloc[:, 1]

        # <<< 핵심 변경 4: 카카오톡 메시지 대신 슬랙 메시지 블록 생성 >>>
        # 슬랙의 'Block Kit'을 사용하여 메시지를 더 보기 좋게 만듭니다.
        message = [
            {
                "type": "header",
                "text": {
                    "type": "plain_text",
                    "text": f"📈 포트폴리오 '{p['name']}' 일일 리포트",
                    "emoji": True
                }
            },
            {
                "type": "section",
                "fields": [
                    {"type": "mrkdwn", "text": f"*기간:*\n {my_backtest_stats['start'].strftime('%Y-%m-%d')} ~ {my_backtest_stats['end'].strftime('%Y-%m-%d')}"},
                    {"type": "mrkdwn", "text": f"*Total Return:*\n`{my_backtest_stats['total_return']:.2%}` ~ BM (`{benchmark_backtest_stats['total_return']:.2%}`)"},
                    {"type": "mrkdwn", "text": f"*연평균수익률(CAGR):*\n`{my_backtest_stats['cagr']:.2%}` ~ BM (`{benchmark_backtest_stats['cagr']:.2%}`)"},
                    {"type": "mrkdwn", "text": f"*최대낙폭(MDD):*\n`{my_backtest_stats.get('max_drawdown', 0):.2%}` ~ BM (`{benchmark_backtest_stats.get('max_drawdown', 0):.2%}`)"},
                    {"type": "mrkdwn", "text": f"*샤프지수(일간):*\n`{my_backtest_stats.get('daily_sharpe', 0):.2f}` ~ BM (`{benchmark_backtest_stats.get('daily_sharpe', 0):.2f}`)"}
                ]
            },
            {
                "type": "divider"
            }
        ]
        
        # 6. 슬랙으로 메시지 전송
        send_slack_notification(message)

if __name__ == '__main__':
    run_batch_backtest_and_notify()