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
        
        try:
            top_n = int(request.form['top_n'])
            backtest_n = int(request.form['backtest_n'])
            # <<< 핵심 변경 1: form에서 가중치 값을 받아 딕셔너리 생성 >>>
            value_weights_input = {
                'per': float(request.form.get('weight_per', 25)),
                'pbr': float(request.form.get('weight_pbr', 25)),
                'roe': float(request.form.get('weight_roe', 25)),
                'div': float(request.form.get('weight_div', 25))
            }

            # <<< 핵심 변경 1: form에서 모멘텀 가중치 값을 받아 딕셔너리 생성 >>>
            momentum_weights_input = {
                '12m': float(request.form.get('weight_12m', 40)),
                '6m': float(request.form.get('weight_6m', 30)),
                '3m': float(request.form.get('weight_3m', 30))
            }

            # 가중치의 합으로 나누어 정규화 (총합이 1이 되도록)
            total_value_weight = sum(value_weights_input.values())
            value_weights = {k: v / total_value_weight for k, v in value_weights_input.items()} if total_value_weight > 0 else {}

            total_momentum_weight = sum(momentum_weights_input.values())
            momentum_weights = {k: v / total_momentum_weight for k, v in momentum_weights_input.items()} if total_momentum_weight > 0 else {}

        except (ValueError, TypeError):
            # 숫자가 아닌 값이 들어왔을 때의 예외 처리
            return render_template('index.html', error="입력값이 올바르지 않습니다. 숫자를 입력해주세요.")

        # <<< 핵심 변경: backtest_n과 top_n의 크기 비교 >>>
        if backtest_n > top_n:
            error_message = f"백테스팅 종목 수({backtest_n})는 가치주 스크리닝 개수({top_n})보다 클 수 없습니다."
            # 에러 메시지와 함께, 사용자가 입력했던 값을 그대로 담아 다시 렌더링
            return render_template( 'index.html', 
                                    error=error_message,
                                    base_date=base_date,
                                    top_n=top_n,
                                    backtest_n=backtest_n,
                                    weight_per=value_weights_input['per'],
                                    weight_pbr=value_weights_input['pbr'],
                                    weight_roe=value_weights_input['roe'],
                                    weight_div=value_weights_input['div'],
                                    weight_12m=momentum_weights_input['12m'],
                                    weight_6m=momentum_weights_input['6m'],
                                    weight_3m=momentum_weights_input['3m']
                                    )

        # <<< 핵심 변경 2: 퀀트 분석 실행 시 weights 전달 >>>
        results, error_msg = quant_logic.run_full_analysis(base_date, top_n, backtest_n, value_weights, momentum_weights)
        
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

        try:
            top_n = int(request.form['top_n'])
            # <<< 핵심 변경 1: form에서 가중치 값을 받아 딕셔너리 생성 >>>
            value_weights_input = {
                'per': float(request.form.get('weight_per', 25)),
                'pbr': float(request.form.get('weight_pbr', 25)),
                'roe': float(request.form.get('weight_roe', 25)),
                'div': float(request.form.get('weight_div', 25))
            }

            # <<< 핵심 변경 1: form에서 모멘텀 가중치 값을 받아 딕셔너리 생성 >>>
            momentum_weights_input = {
                '12m': float(request.form.get('weight_12m', 40)),
                '6m': float(request.form.get('weight_6m', 30)),
                '3m': float(request.form.get('weight_3m', 30))
            }

            # 가중치의 합으로 나누어 정규화 (총합이 1이 되도록)
            total_value_weight = sum(value_weights_input.values())
            value_weights = {k: v / total_value_weight for k, v in value_weights_input.items()} if total_value_weight > 0 else {}

            total_momentum_weight = sum(momentum_weights_input.values())
            momentum_weights = {k: v / total_momentum_weight for k, v in momentum_weights_input.items()} if total_momentum_weight > 0 else {}

        except (ValueError, TypeError):
            # 숫자가 아닌 값이 들어왔을 때의 예외 처리
            return render_template('compare_form.html', error="입력값이 올바르지 않습니다. 숫자를 입력해주세요.")

        # 새로 실행
        results = {}
        errors = {}
        for i, date in enumerate([date1, date2]):

            ranking_df, error_msg = quant_logic.create_rankings(base_date=date, top_n=top_n, value_weights=value_weights, momentum_weights=momentum_weights)
            if error_msg:
                errors[i] = error_msg
                results[i] = None
                continue
            # DB에 저장하지 않고 순위만 임시로 사용
            results[i] = {'rankings': ranking_df.to_dict('records')}

        
        # 종목 변동 분석
        rankings1 = results.get(0, {}).get('rankings')
        rankings2 = results.get(1, {}).get('rankings')

        # 종목명을 key로, 해당 종목의 모든 데이터를 value로 갖는 딕셔너리를 만듭니다.
        names1_map = {r['name']: r for r in rankings1} if rankings1 else {}
        names2_map = {r['name']: r for r in rankings2} if rankings2 else {}

        # 딕셔너리의 key들(종목명)을 set으로 만들어 비교합니다.
        names1_set = set(names1_map.keys())
        names2_set = set(names2_map.keys())

        common_stock_names = sorted(list(names1_set.intersection(names2_set)))
        new_stocks_names = sorted(list(names2_set - names1_set))
        old_stocks_names = sorted(list(names1_set - names2_set))

        # <<< 핵심 변경: 유지된 종목들의 상세 데이터 결합 >>>
        common_stocks_data = []
        for name in common_stock_names:
            data1 = names1_map[name]
            data2 = names2_map[name]
            common_stocks_data.append({
                'name': name,
                'total_rank1': data1.get('total_rank'),
                'total_rank2': data2.get('total_rank'),
                'momentum_rank1': data1.get('momentum_rank'),
                'momentum_rank2': data2.get('momentum_rank'),
                'value_rank1': data1.get('value_rank'),
                'value_rank2': data2.get('value_rank'),
                'price1': data1.get('price'),
                'price2': data2.get('price'),
            })

        # <<< 핵심 변경 1: 신규 진입 종목의 상세 데이터 생성 >>>
        new_stocks_data = [names2_map[name] for name in new_stocks_names]

        # <<< 핵심 변경 2: 이탈 종목의 상세 데이터 생성 >>>
        old_stocks_data = [names1_map[name] for name in old_stocks_names]

        return render_template('compare_results.html', 
                                date1=date1, 
                                date2=date2,
                                rankings1=rankings1,
                                rankings2=rankings2,
                                error1=errors.get(0),
                                error2=errors.get(1),
                                # 기존 종목명 리스트 대신 상세 데이터 전달
                                common_stocks_data=common_stocks_data, 
                                new_stocks_data=new_stocks_data, # 상세 데이터 전달
                                old_stocks_data=old_stocks_data  # 상세 데이터 전달
                                )

    return render_template('compare_form.html')


if __name__ == '__main__':
    # static 폴더가 없으면 생성
    if not os.path.exists('static'):
        os.makedirs('static')
    app.run(debug=True)