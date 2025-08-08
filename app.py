# app.py
from flask import Flask, render_template, request, redirect, url_for, session, g, jsonify
import quant_logic, delete_old_plot
import database
import matplotlib
import matplotlib.pyplot as plt
import os
import bt # 백테스팅을 위한 라이브러리
import io
from contextlib import redirect_stdout
from datetime import datetime
import requests 
from dotenv import load_dotenv # .env 파일 로드를 위한 라이브러리

# .env 파일에서 환경 변수 로드
load_dotenv()
# GUI 백엔드가 없는 서버 환경에서도 matplotlib 사용 가능하게 설정
matplotlib.use('Agg') 

app = Flask(__name__)
# 세션을 사용하기 위해 시크릿 키 설정 (.env 파일에서 가져옴)
app.secret_key = os.getenv('FLASK_SECRET_KEY')

# 카카오 API 정보
KAKAO_CLIENT_ID = os.getenv('KAKAO_CLIENT_ID')
KAKAO_SECRET_KEY = os.getenv('KAKAO_SECRET_KEY')
KAKAO_REDIRECT_URI = os.getenv('KAKAO_REDIRECT_URI')
ADMIN_USER1 = 4323738974 # 정성일
ADMIN_USER2 = 4330913045 # 신준호

# 애플리케이션 시작 시 DB 초기화
with app.app_context():
    database.init_db()

# 파일을 삭제할 대상 디렉토리
BACKTEST_DIRECTORY = "static"
# 1일 이상 된 플롯 파일 삭제
delete_old_plot.delete_old_plot_files(BACKTEST_DIRECTORY, days=1)

# 모든 요청 전에 실행되어, 로그인된 사용자 정보를 g.user에 저장
@app.before_request
def load_logged_in_user():
    user_id = session.get('user_id')
    g.user = None
    if user_id is not None:
        user = database.find_user_by_id(user_id)
        # 승인된 사용자만 g.user에 할당
        if user and ( user['status'] == 'approved' or user['id'] == ADMIN_USER1 or user['id'] == ADMIN_USER2):
            g.user = user
        else:
            # 승인되지 않은 사용자가 세션에 남아있으면 세션 클리어
            session.clear()


# <<< 핵심 변경 1: 새로운 랜딩 페이지를 위한 라우트 >>>
@app.route('/')
def index():
    """초기 랜딩 페이지를 보여줍니다."""
    return render_template('landing.html')


# <<< 핵심 변경 1: 카카오 로그인 시작 라우트 >>>
@app.route('/login')
def login():
    kakao_auth_url = f"https://kauth.kakao.com/oauth/authorize?client_id={KAKAO_CLIENT_ID}&redirect_uri={KAKAO_REDIRECT_URI}&client_secret={KAKAO_SECRET_KEY}&response_type=code&scope=profile_nickname,profile_image&prompt=login"
    return redirect(kakao_auth_url)


# <<< 핵심 변경 2: 카카오 로그인 콜백 처리 라우트 >>>
@app.route('/oauth/kakao')
def kakao_callback():
    code = request.args.get('code')
    if not code:
        return "Authorization code not found.", 400
    
    # Access Token 요청
    token_url = "https://kauth.kakao.com/oauth/token"
    token_data = {
        'grant_type': 'authorization_code',
        'client_id': KAKAO_CLIENT_ID,
        'redirect_uri': KAKAO_REDIRECT_URI,
        'client_secret': KAKAO_SECRET_KEY,
        'code': code,
    }
    token_response = requests.post(token_url, data=token_data)
    token_json = token_response.json()
    
    access_token = token_json.get('access_token')
    if not access_token:
        return "Failed to get access token.", 400
        
    # 사용자 정보 요청
    user_info_url = "https://kapi.kakao.com/v2/user/me"
    headers = {'Authorization': f'Bearer {access_token}'}
    user_info_response = requests.get(user_info_url, headers=headers)
    user_info_json = user_info_response.json()
    
    user_id = user_info_json.get('id')
    user_nickname = user_info_json.get('kakao_account', {}).get('profile', {}).get('nickname')
    user_profile_image = user_info_json.get('kakao_account', {}).get('profile', {}).get('profile_image_url')
    print(f"User Info: {user_id}, {user_nickname}, {user_profile_image}")
    
    # DB에서 사용자 조회 또는 생성
    user = database.find_user_by_id(user_id)
    if user:
        if user['status'] == 'approved' or user['id'] == ADMIN_USER1 or user['id'] == ADMIN_USER2:
            # 승인된 사용자는 바로 로그인
            session['user_id'] = user['id']
            return redirect(url_for('index'))
        else:
            # 승인 대기중이거나 거절된 사용자는 상태 안내
            return f"가입 상태: {user['status']}. 관리자 승인을 기다려주세요."
    else:
        # 신규 사용자는 가입 신청 페이지로 이동시키기 위해 세션에 임시 정보 저장
        session['kakao_info'] = {
            'id': user_id,
            'nickname': user_nickname,
            'profile_image': user_profile_image
        }
        return redirect(url_for('signup'))


# <<< 핵심 변경 3: 로그아웃 라우트 >>>
@app.route('/logout')
def logout():
    session.pop('user_id', None)
    return redirect(url_for('index'))


# <<< 핵심 변경 3: 가입 신청 라우트 추가 >>>
@app.route('/signup', methods=['GET', 'POST'])
def signup():
    # 카카오 로그인 정보가 세션에 없으면 로그인 페이지로
    if 'kakao_info' not in session:
        return redirect(url_for('login'))

    if request.method == 'POST':
        user_info = session['kakao_info']
        user_info['name'] = request.form['name']
        user_info['phone'] = request.form['phone']
        user_info['organization'] = request.form['organization']
        
        database.create_or_update_application(user_info)
        
        # 신청 정보 제출 후 세션 클리어
        session.pop('kakao_info', None)
        return "가입 신청이 완료되었습니다. 관리자 승인 후 이용 가능합니다."
        
    return render_template('signup_form.html')


# <<< 핵심 변경 4: 관리자 페이지 라우트 추가 >>>
@app.route('/admin')
def admin_page():
    # 관리자만 접근 가능
    if not g.user or g.user['id'] != ADMIN_USER1 and g.user['id'] != ADMIN_USER2:
        return "접근 권한이 없습니다.", 403
    
    pending_users = database.get_pending_applications()
    return render_template('admin.html', users=pending_users)


# <<< 핵심 변경 5: 사용자 승인/거절 라우트 추가 >>>
@app.route('/admin/approve/<int:user_id>', methods=['POST'])
def approve_user(user_id):
    if not g.user or g.user['id'] != ADMIN_USER1 and g.user['id'] != ADMIN_USER2:
        return "접근 권한이 없습니다.", 403
    database.update_user_status(user_id, 'approved')
    return redirect(url_for('admin_page'))


@app.route('/admin/reject/<int:user_id>', methods=['POST'])
def reject_user(user_id):
    if not g.user or g.user['id'] != ADMIN_USER1 and g.user['id'] != ADMIN_USER2:
        return "접근 권한이 없습니다.", 403
    database.update_user_status(user_id, 'rejected')
    return redirect(url_for('admin_page'))


@app.route('/analysis', methods=['GET', 'POST'])
def analysis():
    if request.method == 'POST':
        base_date = request.form['base_date']
        start_date = request.form['start_date']
        end_date = request.form['end_date']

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
            return render_template('analysis.html', error="입력값이 올바르지 않습니다. 숫자를 입력해주세요.")

        # <<< 핵심 변경: backtest_n과 top_n의 크기 비교 >>>
        if backtest_n > top_n:
            error_message = f"백테스팅 종목 수({backtest_n})는 가치주 스크리닝 개수({top_n})보다 클 수 없습니다."
            # 에러 메시지와 함께, 사용자가 입력했던 값을 그대로 담아 다시 렌더링
            return render_template( 'analysis.html', 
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
        results, error_msg = quant_logic.run_full_analysis(base_date, start_date, end_date, top_n, backtest_n, value_weights, momentum_weights)
        
        if error_msg:
            return f"오류 발생: {error_msg}. 이전 페이지로 돌아가 다시 시도해주세요."

        # 백테스트 그래프를 이미지 파일로 저장
        plot_fig = results['backtest_results'].plot(title="Portfolio Backtest Results", figsize=(12, 7))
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
                                backtest_stats=display_data['backtest_stats'],
                                backtest_n = backtest_n
                                )

    return render_template('analysis.html')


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


# <<< 핵심 변경 1: 전체 종목 리스트를 반환하는 API 라우트 추가 >>>
@app.route('/api/tickers')
def get_tickers():
    # 로그인 여부와 상관없이 접근 가능하도록 g.user 체크 제거
    tickers = quant_logic.get_all_tickers_list()
    return jsonify(tickers)


# <<< 핵심 변경 1: 포트폴리오 티커를 반환하는 API 라우트 추가 >>>
@app.route('/api/portfolio/<int:portfolio_id>')
def get_portfolio(portfolio_id):
    if not g.user:
        return jsonify({'error': 'Unauthorized'}), 401
    
    tickers = database.get_portfolio_tickers(portfolio_id, g.user['id'])
    return jsonify(tickers)


# <<< 핵심 기능 추가: 커스텀 백테스팅 라우트 >>>
@app.route('/backtest', methods=['GET', 'POST'])
def custom_backtest():
    # 로그인한 사용자만 접근 가능하도록 설정 (선택 사항)
    # if not g.user:
    #     return redirect(url_for('login'))

    if request.method == 'POST':
        # <<< 핵심 변경 2: form에서 여러 개의 티커를 리스트로 받도록 수정 >>>
        # 기존: tickers_str = request.form.get('tickers')
        portfolio_tickers = request.form.getlist('tickers')
        benchmark_ticker = request.form.get('benchmark', '069500.KS')
        print(f'Benchmark Ticker: {benchmark_ticker}')
        start_date = request.form.get('start_date')
        end_date = request.form.get('end_date')

        if not portfolio_tickers:
            return render_template('backtest_form.html', error="백테스트할 종목을 하나 이상 선택해주세요.")

        # 내 포트폴리오 백테스트 실행
        my_backtest = quant_logic.run_simple_backtest(
            tickers=portfolio_tickers,
            start_date=start_date,
            end_date=end_date,
            name='My_Portfolio'
        )
        
        if my_backtest is None:
            return "포트폴리오 데이터 다운로드에 실패했습니다. 티커와 날짜를 다시 확인해주세요."

        # 벤치마크 백테스트 실행
        benchmark_backtest = quant_logic.run_simple_backtest(
            tickers=[benchmark_ticker],
            start_date=start_date,
            end_date=end_date,
            name='Benchmark'
        )
        
        if benchmark_backtest is None:
            return "벤치마크 데이터 다운로드에 실패했습니다. 티커와 날짜를 다시 확인해주세요."

        # 결과 종합 및 그래프 생성
        results = bt.run(my_backtest, benchmark_backtest)
        
        print(f"Backtest Results: {results.stats}")
        # <<< 핵심 변경: 상세 결과 데이터 추출 >>>
        # 1. 상세 통계표 추출 및 가공
        # 상세 통계표 추출 및 가공
        stats_df = results.stats
        print(f"Stats DataFrame: {stats_df}")
        stats_html = stats_df.to_html(classes='table table-sm table-striped table-hover')
        print(f"Stats HTML: {stats_html}")
        
        # <<< 핵심 변경 2: 월별 수익률표를 텍스트로 캡처 >>>
        # StringIO 객체를 만들어, print 출력을 파일처럼 메모리에 저장할 준비
        f = io.StringIO()
        # redirect_stdout을 사용해, print의 출력이 화면 대신 f에 저장되도록 함
        with redirect_stdout(f):
            results.display_monthly_returns()
        # f에 저장된 전체 텍스트를 문자열로 가져옴
        monthly_returns_text = f.getvalue()      

        # 거래 기록 추출 및 가공
        # transactions_df = results.get_transactions()
        # transactions_df.index = transactions_df.index.strftime('%Y-%m-%d')
        # transactions_html = transactions_df.to_html(classes='table table-sm table-striped table-hover', float_format='%.2f')

        # 그래프 생성
        plot_fig = results.plot(title="Custom Portfolio vs Benchmark", figsize=(12, 7))
        plot_filename = f"custom_backtest_plot_{datetime.now().strftime('%Y%m%d%H%M%S')}.png"
        plot_filepath = os.path.join('static', plot_filename)
        plot_fig.get_figure().savefig(plot_filepath)
        plt.close(plot_fig.get_figure())

        return render_template('backtest_results.html',
                               portfolio_tickers=portfolio_tickers,
                               start_date=start_date,
                               end_date=end_date,
                               plot_filename=plot_filename,
                               # 추출한 상세 결과들을 html로 전달
                               stats_html=stats_html,
                               monthly_returns_text=monthly_returns_text
                               )
    # GET 요청 시, 오늘 날짜를 미리 계산해서 전달
    now_date = datetime.now().strftime('%Y-%Y-%m-%d')
    return render_template('backtest_form.html', now_date=now_date)


@app.route('/strategy', methods=['GET', 'POST'])
def strategy():
    # 로그인한 사용자만 접근 가능하도록 설정 (선택 사항)
    # if not g.user:
    #     return redirect(url_for('login'))

    if request.method == 'POST':
        # <<< 핵심 변경 2: form에서 여러 개의 티커를 리스트로 받도록 수정 >>>
        portfolio_tickers = request.form.getlist('tickers')
        strategy_types = request.form.getlist('strategy_type')
        time_str_types = request.form.getlist('strategy_time')
        start_date = request.form.get('start_date')
        end_date = request.form.get('end_date')

        if not portfolio_tickers:
            return render_template('backtest_form.html', error="백테스트할 종목을 하나 이상 선택해주세요.")
        if not strategy_types:
            return render_template('backtest_form.html', error="하나 이상의 전략을 선택해주세요.")
        if not time_str_types:
            return render_template('backtest_form.html', error="하나 이상의 기간 배분 전략을 선택해주세요.")
        
        results = quant_logic.run_multi_backtests(
            tickers=portfolio_tickers,
            strategy_types=strategy_types,
            time_str_types=time_str_types,
            start_date=start_date,
            end_date=end_date,
        )

        # HTML로 표시할 수 있는 형태로 가공
        if results is None:
            return "포트폴리오 데이터 다운로드에 실패했습니다. 티커와 날짜를 다시 확인해주세요."  
        # 결과에서 리포트 파일 이름과 요약 정보 추출
        result_files = [item['report_file'] for item in results]
        time_strategies = sorted(list(set(item['time_str'] for item in results)))
        strategies = sorted(list(set(item['strategy'] for item in results)))

        # grid_data를 초기화
        grid_data = {ttype: {} for ttype in time_strategies}
        for item in results:
            cagr_str = f"누적수익률: {(item['cum_rets'] * 100):.2f}%"
            mdd_str = f"최대낙폭: {(item['m_dd'] * 100):.2f}%"
            sharpe_val = item['sharpe'].item()
            sharpe_str = f"샤프지수: {sharpe_val:.2f}"
            print("***************", item['sharpe'], sharpe_str)
            # 줄바꿈(\n) 문자로 합쳐서 하나의 셀에 들어갈 최종 문자열을 만듭니다.
            cell_content = f"{cagr_str}\n{mdd_str}\n{sharpe_str}"
            grid_data[item['time_str']][item['strategy']] = cell_content

        if results is None:
            return "포트폴리오 데이터 다운로드에 실패했습니다. 티커와 날짜를 다시 확인해주세요."
        else:
            no_files = len(result_files) == 0

        return render_template('strategy_results.html', results=results, time_strategies=time_strategies, strategies=strategies, grid_data=grid_data, result_files=result_files, no_files=no_files, start_date=start_date, end_date=end_date, portfolio_tickers=portfolio_tickers )

    # GET 요청 시, 오늘 날짜를 미리 계산해서 전달
    now_date = datetime.now().strftime('%Y-%Y-%m-%d')
    return render_template('strategy_form.html', now_date=now_date)


@app.route('/portfolios', methods=['GET', 'POST'])
def manage_portfolios():
    if not g.user:
        return redirect(url_for('login'))

    if request.method == 'POST':
        # 새 포트폴리오 저장 로직
        portfolio_name = request.form.get('portfolio_name')
        tickers = request.form.getlist('tickers')
        if portfolio_name and tickers:
            database.save_portfolio(g.user['id'], portfolio_name, tickers)
        return redirect(url_for('manage_portfolios'))
    
    # GET 요청: 저장된 포트폴리오 목록을 불러와서 페이지 렌더링
    user_portfolios = database.get_user_portfolios(g.user['id'])
    return render_template('portfolios.html', portfolios=user_portfolios)


@app.route('/portfolios/delete/<int:portfolio_id>', methods=['POST'])
def delete_portfolio(portfolio_id):
    if not g.user:
        return redirect(url_for('login'))
    
    # 여기에 portfolio_id가 현재 로그인한 유저의 것인지 확인하는 로직 추가 필요 (보안 강화)
    database.delete_portfolio(portfolio_id, g.user['id']) # delete_portfolio 함수는 새로 만들어야 함
    return redirect(url_for('manage_portfolios'))


@app.route('/portfolio/edit/<int:portfolio_id>', methods=['GET', 'POST'])
def edit_portfolio(portfolio_id):
    """포트폴리오 상세 보기 및 수정 페이지"""
    if not g.user:
        return redirect(url_for('login'))

    if request.method == 'POST':
        # <<< 핵심 변경 1: 수정된 포트폴리오 저장 로직 >>>
        
        # 1. '유지'하기로 선택된 기존 종목들을 가져옴 (체크박스)
        kept_tickers = request.form.getlist('kept_tickers')
        
        # 2. '추가'하기로 선택된 새로운 종목들을 가져옴 (Tom-Select)
        new_tickers_to_add = request.form.getlist('new_tickers')
        
        # 3. 두 리스트를 합치고 중복 제거
        final_tickers = sorted(list(set(kept_tickers + new_tickers_to_add)))
        
        # 4. DB 업데이트
        if final_tickers:
            database.update_portfolio_items(portfolio_id, g.user['id'], final_tickers)
        else:
            # 모든 종목을 삭제한 경우도 처리
            database.update_portfolio_items(portfolio_id, g.user['id'], [])

        return redirect(url_for('manage_portfolios'))

    # <<< 핵심 변경 2: GET 요청 시, 종목 상세 정보를 템플릿에 전달 >>>
    portfolio_info = database.get_portfolio_by_id(portfolio_id, g.user['id'])
    if not portfolio_info:
        return "포트폴리오를 찾을 수 없거나 접근 권한이 없습니다.", 404

    current_tickers = database.get_portfolio_tickers(portfolio_id, g.user['id'])
    # 이름 정보를 포함한 상세 리스트로 변환
    ticker_details = quant_logic.get_ticker_details(current_tickers)
    
    return render_template('edit_portfolio.html', 
                           portfolio=portfolio_info,
                           ticker_details=ticker_details)


if __name__ == '__main__':
    # static 폴더가 없으면 생성
    if not os.path.exists('static'):
        os.makedirs('static')
    app.run(debug=True)