# app.py
from flask import Flask, render_template, request, redirect, url_for
import quant_logic
import database
import matplotlib
matplotlib.use('Agg') # GUI 백엔드가 없는 서버 환경에서도 matplotlib 사용 가능하게 설정
import matplotlib.pyplot as plt
import os
from datetime import datetime

app = Flask(__name__)

# 애플리케이션 시작 시 DB 초기화
with app.app_context():
    database.init_db()

@app.route('/', methods=['GET', 'POST'])
def index():
    if request.method == 'POST':
        base_date = request.form['base_date']
        
        # <<< 핵심 변경: form에서 top_n 값을 받아 정수로 변환 >>>
        try:
            top_n = int(request.form['top_n'])
        except (ValueError, TypeError):
            # 사용자가 숫자가 아닌 값을 입력했을 경우 기본값 사용
            top_n = 30
        
        # <<< 핵심 변경: form에서 backtest_n 값을 받아 정수로 변환 >>>
        try:
            backtest_n = int(request.form['backtest_n'])
        except (ValueError, TypeError):
            backtest_n = 5 # 기본값 5

        # <<< 핵심 변경: 퀀트 분석 실행 시 top_n 전달 >>>
        results, error_msg = quant_logic.run_full_analysis(base_date, top_n, backtest_n)

        if error_msg:
            return f"오류 발생: {error_msg}. 이전 페이지로 돌아가 다시 시도해주세요."

        # 백테스트 그래프를 이미지 파일로 저장
        plot_fig = results['backtest_results'].plot(title="전략 성과 비교", figsize=(12, 7))
        # 파일명이 겹치지 않도록 타임스탬프 추가
        plot_filename = f"backtest_plot_{datetime.now().strftime('%Y%m%d%H%M%S')}.png"
        plot_filepath = os.path.join('static', plot_filename)
        plot_fig.get_figure().savefig(plot_filepath)
        plt.close(plot_fig.get_figure()) # 메모리에서 그래프 제거

        # print("BACKTEST results", results['backtest_results'])
        # 모든 결과를 DB에 저장하고 실행 ID를 받아옴
        run_id = database.save_results(
            base_date=base_date,
            ranking_df=results['ranking_df'],
            backtest_results=results['backtest_results']
        )
        
        # 저장된 결과를 다시 DB에서 불러와서 화면에 표시
        display_data = database.get_results_by_run_id(run_id)
        
        return render_template('results.html', 
                               plot_filename=plot_filename,
                               run_info=display_data['run_info'],
                               rankings=display_data['rankings'],
                               backtest_stats=display_data['backtest_stats']
                               )

    return render_template('index.html')


# app.py의 index 함수 아래에 추가
@app.route('/compare', methods=['GET', 'POST'])
def compare():
    if request.method == 'POST':
        date1 = request.form['date1']
        date2 = request.form['date2']
        
        # 각 날짜에 대해 분석 기록을 찾거나, 없으면 새로 실행
        results = {}
        errors = {}
        for i, date in enumerate([date1, date2]):
            run_id = database.get_run_id_by_date(date)
            if run_id:
                print(f"{date}의 기존 분석 결과(Run ID: {run_id})를 사용합니다.")
                results[i] = database.get_results_by_run_id(run_id)
            else:
                print(f"{date}의 분석 기록이 없어 새로 실행합니다.")
                ranking_df, error_msg = quant_logic.create_rankings(base_date=date, top_n=30)
                if error_msg:
                    errors[i] = error_msg
                    results[i] = None
                    continue
                # DB에 저장하지 않고 순위만 임시로 사용
                results[i] = {'rankings': ranking_df.to_dict('records')}
        
        # 종목 변동 분석
        rankings1 = results.get(0, {}).get('rankings')
        rankings2 = results.get(1, {}).get('rankings')
        
        names1 = set(r['name'] for r in rankings1) if rankings1 else set()
        names2 = set(r['name'] for r in rankings2) if rankings2 else set()

        common_stocks = sorted(list(names1.intersection(names2)))
        new_stocks = sorted(list(names2 - names1))
        old_stocks = sorted(list(names1 - names2))

        return render_template('compare_results.html', 
                               date1=date1, 
                               date2=date2,
                               rankings1=rankings1,
                               rankings2=rankings2,
                               error1=errors.get(0),
                               error2=errors.get(1),
                               common_stocks=common_stocks,
                               new_stocks=new_stocks,
                               old_stocks=old_stocks
                               )

    return render_template('compare_form.html')


if __name__ == '__main__':
    # static 폴더가 없으면 생성
    if not os.path.exists('static'):
        os.makedirs('static')
    app.run(debug=True)