# database.py
import sqlite3
import pandas as pd
from datetime import datetime
import os

# <<< 핵심 변경: 데이터베이스 파일 경로를 Persistent Disk 경로로 변경 >>>
# Render의 Persistent Disk Mount Path와 동일해야 합니다.
DB_PATH = '/tmp/data/quant_app.db'

# 데이터베이스 디렉터리가 없으면 생성
db_dir = os.path.dirname(DB_PATH)
if not os.path.exists(db_dir):
    os.makedirs(db_dir)


def init_db():
    """데이터베이스와 테이블들을 초기화합니다."""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # 1. 분석 실행 기록을 저장할 테이블
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        base_date TEXT NOT NULL,
        run_timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
    )''')

    # 2. 가치+모멘텀 최종 순위 결과를 저장할 테이블
    # <<< 핵심 변경 1: rankings 테이블에 value_rank 컬럼 추가 >>>
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS rankings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id INTEGER,
        name TEXT,
        total_rank REAL,
        momentum_rank REAL,
        value_rank REAL, 
        price REAL,
        volume REAL,
        market_cap TEXT,
        return_12m REAL,
        return_6m REAL,
        return_3m REAL,
        per REAL,
        pbr REAL,
        roe REAL,
        div_yield REAL,
        eps REAL,
        bps REAL,
        FOREIGN KEY (run_id) REFERENCES runs (id)
    )''')
    
    # 3. 백테스팅 결과 통계를 저장할 테이블
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS backtest_stats (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id INTEGER,
        strategy_name TEXT,
        start_date TEXT,
        end_date TEXT,
        cagr REAL,
        mdd REAL,
        total_return REAL,
        ytd REAL,
        FOREIGN KEY (run_id) REFERENCES runs (id)
    )''')
    
    # <<< 핵심 변경: users 테이블 추가 >>>
    # 카카오에서 받은 고유 ID를 사용자의 기본 키로 사용합니다.
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY,
        nickname TEXT NOT NULL,
        email TEXT,
        profile_image TEXT,
        name TEXT,
        phone TEXT,
        organization TEXT,
        status TEXT NOT NULL DEFAULT 'pending', -- 'pending', 'approved', 'rejected'
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
    )''')
    
    conn.commit()
    conn.close()
    print("데이터베이스가 초기화되었습니다.")


def save_results(base_date, ranking_df, backtest_results):
    """분석 결과를 데이터베이스에 저장합니다."""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute("INSERT INTO runs (base_date) VALUES (?)", (base_date,))
    run_id = cursor.lastrowid
    
    # <<< 핵심 수정: 컬럼명 재지정 로직 제거 >>>
    # 이제 ranking_df의 컬럼명이 DB와 일치하므로 바로 저장할 수 있습니다.
    ranking_df_to_save = ranking_df.copy()
    ranking_df_to_save['run_id'] = run_id
    ranking_df_to_save.to_sql('rankings', conn, if_exists='append', index=False)
    
    # 백테스팅 결과 DB에 저장
    stats = backtest_results.stats
    print("백테스팅 결과 통계1:", stats)
    for strategy_name in stats.columns:
        stat = stats[strategy_name]
        print("백테스팅 결과 통계2:", stat)
        start_date_str = stat['start'].strftime('%Y-%m-%d')
        end_date_str = stat['end'].strftime('%Y-%m-%d')

        cursor.execute('''
        INSERT INTO backtest_stats (run_id, strategy_name, start_date, end_date, cagr, mdd, total_return, ytd)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (run_id, strategy_name, start_date_str, end_date_str, stat['cagr'], stat['max_drawdown'], stat['total_return'], stat['ytd']))

    conn.commit()
    conn.close()
    print(f"Run ID {run_id}의 결과가 데이터베이스에 저장되었습니다.")
    return run_id


def get_results_by_run_id(run_id):
    """특정 실행 ID의 결과를 DB에서 조회합니다."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    
    rankings = pd.read_sql(f"SELECT * FROM rankings WHERE run_id = {run_id}", conn)
    backtest_stats = pd.read_sql(f"SELECT * FROM backtest_stats WHERE run_id = {run_id}", conn)
    
    run_info = conn.execute(f"SELECT * FROM runs WHERE id = {run_id}").fetchone()

    conn.close()
    return {
        'run_info': dict(run_info) if run_info else {},
        'rankings': rankings.to_dict('records'),
        'backtest_stats': backtest_stats.to_dict('records')
    }


def get_run_id_by_date(base_date):
    """특정 날짜의 가장 최근 실행 ID를 조회합니다."""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM runs WHERE base_date = ? ORDER BY run_timestamp DESC LIMIT 1", (base_date,))
    result = cursor.fetchone()
    conn.close()
    if result:
        return result[0]
    return None


# <<< 핵심 변경: 사용자 관련 함수 추가 >>>
def find_user_by_id(user_id):
    """사용자 ID로 사용자를 찾습니다."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    user = cursor.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()
    return dict(user) if user else None


def create_or_update_application(user_info):
    """새로운 가입 신청을 생성하거나 기존 정보를 업데이트합니다."""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # 이미 신청 기록이 있는지 확인
    existing_user = find_user_by_id(user_info['id'])
    
    if existing_user:
        # 기존 신청 정보 업데이트
        cursor.execute('''
        UPDATE users SET name = ?, phone = ?, organization = ?, status = 'pending'
        WHERE id = ?
        ''', (
            user_info.get('name'),
            user_info.get('phone'),
            user_info.get('organization'),
            user_info['id']
        ))
    else:
        # 신규 가입 신청
        cursor.execute('''
        INSERT INTO users (id, nickname, email, profile_image, name, phone, organization)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (
            user_info['id'],
            user_info.get('nickname'),
            user_info.get('email'),
            user_info.get('profile_image'),
            user_info.get('name'),
            user_info.get('phone'),
            user_info.get('organization')
        ))
    conn.commit()
    conn.close()
    return find_user_by_id(user_info['id'])


# <<< 핵심 변경: 관리자용 함수 추가 >>>
def get_pending_applications():
    """'pending' 상태인 모든 가입 신청을 조회합니다."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    users = cursor.execute("SELECT * FROM users WHERE status = 'pending' ORDER BY created_at DESC").fetchall()
    conn.close()
    return [dict(user) for user in users]


def update_user_status(user_id, status):
    """특정 사용자의 가입 상태를 변경합니다."""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET status = ? WHERE id = ?", (status, user_id))
    conn.commit()
    conn.close()