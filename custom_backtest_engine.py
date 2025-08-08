# 패키지 임포트
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from scipy.stats import norm
from scipy.optimize import minimize
import yfinance as yf
import quantstats as qs


# 포트폴리오 백테스팅 엔진 클래스
class PortOptimPy:
    # 초기화 함수
    def __init__(self, price, param=52):

        # 연율화 패러미터
        self.param = param

        # 일별 수익률
        self.rets = price.pct_change().dropna()

        # 기대수익률 |   <연율화 : * self.param>
        self.er = np.array(self.rets * self.param)

        # 변동성 |   <연율화 : * np.sqrt(self.param)>
        self.vol = np.array(self.rets.rolling(self.param).std() * np.sqrt(self.param))

        # 공분산행렬 <연율화 : * self.param>
        # 공분산 행렬을 3차원으로 바꿔야함
        cov = self.rets.rolling(self.param).cov().dropna() * self.param
        self.cov = cov.values.reshape(int(cov.shape[0]/cov.shape[1]), cov.shape[1], cov.shape[1])

        # 거래비용 : 거래소 별로 수수료 % 적어넣기
        self.cost = 0.0005

    # 횡적 배분 모델 클래스
    # 6가지 모델, 블랙-리터만처럼 주관적인 모델을 만들기는 어려움
    class CrossSectional:

        # EW : equal weight
        def ew(self, er):
            noa = er.shape[0] # number of asset
            weights = np.ones_like(er) * (1/noa)
            return weights
        
        # MSR : maximum sharpe ratio
        # 단위 리스크당 수익률이 가장 높은 pf 탐색 
        def msr(self, er, cov):
            noa = er.shape[0]
            init_guess = np.repeat(1/noa, noa)

            bounds = ((0.0, 1.0), ) * noa
            weights_sum_to_1 = {'type': 'eq',
                                'fun': lambda weights: np.sum(weights) - 1}

            # 목적함수 : negative sharpe ratio = 샤프지수를 최대로 만드는 자산 비중 찾기
            def neg_sharpe(weights, er, cov):
                # 포트폴리오 수익률
                r = weights.T @ er
                # 변동성
                vol = np.sqrt(weights.T @ cov @ weights)
                return - r / vol

            weights = minimize(neg_sharpe,
                            init_guess,
                            args=(er, cov),
                            method='SLSQP',
                            constraints=(weights_sum_to_1,), 
                            bounds=bounds)

            return weights.x
        
        # GMV : 가장 낮은 변동성을 갖는 자산 비중을 계산하기
        # 수익률보다 오직 리스크를 최소화 하는 모델
        def gmv(self, cov):
            noa = cov.shape[0]
            init_guess = np.repeat(1/noa, noa)

            bounds = ((0.0, 1.0), ) * noa
            weights_sum_to_1 = {'type': 'eq',
                                'fun': lambda weights: np.sum(weights) - 1}


            # 목적함수 : 포트폴리오 변동성을 최소로
            def port_vol(weights, cov):
                vol = np.sqrt(weights.T @ cov @ weights)
                return vol

            weights = minimize(port_vol,
                            init_guess,
                            args=(cov),
                            method='SLSQP',
                            constraints=(weights_sum_to_1,),
                            bounds=bounds)

            return weights.x
        
        # MDP : most diversified portfolio
        # 분산 비율 (diversified ratio) = 가중평균 표편 / pf 표편
        # 다양한 자산을 활용하여 분산효과를 극대화
        def mdp(self, vol, cov):
            noa = vol.shape[0]
            init_guess = np.repeat(1/noa, noa)
            bounds = ((0.0, 1.0), ) * noa
            
            weights_sum_to_1 = {'type': 'eq',
                                'fun': lambda weights: np.sum(weights) - 1}
            
            # 목적함수 : 분산비율을 최대로 [그래서 return이 -]
            def neg_div_ratio(weights, vol, cov):
                weighted_vol = weights.T @ vol
                port_vol = np.sqrt(weights.T @ cov @ weights)
                return - weighted_vol / port_vol
            
            weights = minimize(neg_div_ratio, 
                               init_guess, 
                               args=(vol, cov),
                               method='SLSQP',
                               constraints=(weights_sum_to_1,), 
                               bounds=bounds)
            
            return weights.x
        
        # RP : Risk parity 모델
        # 모든 자산이 동일한 리스크 비중을 갖도록 조정하기
        def rp(self, cov):
            noa = cov.shape[0]
            init_guess = np.repeat(1/noa, noa)
            bounds = ((0.0, 1.0), ) * noa
            # 타겟리스크 추가
            target_risk = np.repeat(1/noa, noa)
            
            weights_sum_to_1 = {'type': 'eq',
                        'fun': lambda weights: np.sum(weights) - 1}
            # 목적함수 : risk contribution - target risk의 제곱의 합을 최소화
            def msd_risk(weights, target_risk, cov):
                
                port_var = weights.T @ cov @ weights
                marginal_contribs = cov @ weights
                
                risk_contribs = np.multiply(marginal_contribs, weights.T) / port_var
                
                w_contribs = risk_contribs
                return ((w_contribs - target_risk)**2).sum()
            
            weights = minimize(msd_risk, 
                               init_guess,
                               args=(target_risk, cov), 
                               method='SLSQP',
                               constraints=(weights_sum_to_1,),
                               bounds=bounds)
            return weights.x
        
        # EMV : efficient mean-variance
        # 평균-분산 효율성
        # markowitz의 MVO에 따라 위험 대비 수익률이 가장 높은 pf 추출
        def emv(self, vol):
            inv_vol = 1 / vol
            weights = inv_vol / inv_vol.sum()
    
            return weights
        
    # 종적 배분 모델 클래스
    class TimeSeries: 

        # VT : Volatility targeting
        # 포트폴리오 목표변동성 수준 달성을 위해 자산 비중 조절
        def vt(self, port_rets, param, vol_target=0.1):
            vol = port_rets.rolling(param).std().fillna(0) * np.sqrt(param)
            weights = (vol_target / vol).replace([np.inf, -np.inf], 0).shift(1).fillna(0)
            weights[weights > 1] = 1
            return weights
        
        # CVT : condition volatility
        # VT 모델의 확장형, 단순 변동성만이 아니라 시장상황 조건에 따라 리스크조정
        def cvt(self, port_rets, param, delta=0.01, cvar_target=0.05):
            def calculate_CVaR(rets, delta=0.01):
                VaR = rets.quantile(delta)    
                return rets[rets <= VaR].mean()
            
            rolling_CVaR = -port_rets.rolling(param).apply(calculate_CVaR, args=(delta,)).fillna(0)
            weights = (cvar_target / rolling_CVaR).replace([np.inf, -np.inf], 0).shift(1).fillna(0)
            weights[weights > 1] = 1
            return weights
        
        # KL : kelly criterion
        # 투자자산의 성장률을 극대화하기 위한 자산 비중 결정
        def kl(self, port_rets, param):
            sharpe_ratio = (port_rets.rolling(param).mean() * np.sqrt(param) / port_rets.rolling(param).std())
            weights = pd.Series(2 * norm.cdf(sharpe_ratio) - 1, index=port_rets.index).fillna(0)
            weights[weights < 0] = 0
            weights = weights.shift(1).fillna(0)
            return weights
        
        # CPPI : constant proportion pf insurance
        # 투자자의 최소 보장자산을 지키면서 남은 자산을 공격적으로 운용 
        def cppi(self, port_rets, m=3, floor=0.7, init_val=1):
            n_steps = len(port_rets)
            port_value = init_val
            floor_value = init_val * floor
            peak = init_val

            port_history = pd.Series(dtype=np.float64).reindex_like(port_rets)
            weight_history = pd.Series(dtype=np.float64).reindex_like(port_rets)
            floor_history = pd.Series(dtype=np.float64).reindex_like(port_rets)

            for step in range(n_steps):
                peak = np.maximum(peak, port_value)
                floor_value = peak * floor

                cushion = (port_value - floor_value) / port_value
                weight = m * cushion

                risky_alloc = port_value * weight
                safe_alloc = port_value * (1 - weight)
                port_value = risky_alloc * (1 + port_rets.iloc[step]) + safe_alloc

                port_history.iloc[step] = port_value
                weight_history.iloc[step] = weight
                floor_history.iloc[step] = floor_value

            return weight_history.shift(1).fillna(0)
    
    # 거래비용 함수
    def transaction_cost(self, weights_df, rets_df, cost=0.0005):
        # 이전 기의 투자 가중치
        prev_weights_df = (weights_df.shift(1).fillna(0) * (1 + rets_df.iloc[self.param-1:,:])) \
        .div((weights_df.shift(1).fillna(0) * (1 + rets_df.iloc[self.param-1:,:])).sum(axis=1), axis=0)

        # 거래비용 데이터프레임
        cost_df = abs(weights_df - prev_weights_df) * cost
        cost_df.fillna(0, inplace=True)

        return cost_df

    # 백테스팅 실행 함수
    def run(self, cs_model, ts_model, cost):
        # 빈 딕셔너리
        backtest_dict = {}
        
        # 일별 수익률 데이터프레임
        rets = self.rets
        
        # 횡적 배분 모델 선택 및 실행
        for i, index in enumerate(rets.index[self.param-1:]):
            if cs_model == 'EW':
                backtest_dict[index] = self.CrossSectional().ew(self.er[i])
            elif cs_model == 'MSR':
                backtest_dict[index] = self.CrossSectional().msr(self.er[i], self.cov[i])
            elif cs_model == 'GMV':
                backtest_dict[index] = self.CrossSectional().gmv(self.cov[i])
            elif cs_model == 'MDP':
                backtest_dict[index] = self.CrossSectional().mdp(self.vol[i], self.cov[i])
            elif cs_model == 'EMV':
                backtest_dict[index] = self.CrossSectional().emv(self.vol[i])
            elif cs_model == 'RP':
                backtest_dict[index] = self.CrossSectional().rp(self.cov[i])
        
        # 횡적 가중치 데이터프레임
        cs_weights = pd.DataFrame(list(backtest_dict.values()), index=backtest_dict.keys(), columns=rets.columns)
        cs_weights.fillna(0, inplace=True)

        # 횡적 배분 모델 자산 수익률
        cs_rets = cs_weights.shift(1) * rets.iloc[self.param-1:,:]

        # 횡적 배분 모델 포트폴리오 수익률
        cs_port_rets = cs_rets.sum(axis=1)
        
        # 종적 배분 모델 선택 및 실행
        if ts_model == 'VT':
            ts_weights = (self.TimeSeries().vt(cs_port_rets, self.param))
        elif ts_model == 'CVT':
            ts_weights = (self.TimeSeries().cvt(cs_port_rets, self.param))
        elif ts_model == 'KL':
            ts_weights = (self.TimeSeries().kl(cs_port_rets, self.param))
        elif ts_model == 'CPPI':
            ts_weights = (self.TimeSeries().cppi(cs_port_rets))
        elif ts_model == None:
            ts_weights = 1

        # 최종 포트폴리오 투자 가중치
        port_weights = cs_weights.multiply(ts_weights, axis=0)

        # 거래비용 데이터프레임
        cost = self.transaction_cost(port_weights, rets)

        # 최종 포트폴리오 자산별 수익률
        port_asset_rets = port_weights.shift() * rets - cost

        # 07_25 추가
        port_asset_rets = port_asset_rets.fillna(0)      # ← 추가

        # 최종 포트폴리오 수익률 
        port_rets = port_asset_rets.sum(axis=1)
        
        # 07_25 추가
        port_rets = port_rets.fillna(0)                  # ← 추가


        # port_rets.index = pd.to_datetime(port_rets.index).strftime("%Y-%m-%d")
        port_rets.index = pd.to_datetime(port_rets.index)

        return port_weights, port_asset_rets, port_rets

    # 성과분석 수행 함수
    def performance_analytics(self, port_weights, port_asset_rets, port_rets, qs_file_name, qs_report=False):
        
        # 1. 인덱스는 날짜형으로 유지
        x = pd.to_datetime(port_weights.index)

        # 2. 각 자산의 가중치 행(=port_weights.T) 을 NumPy 배열로 바꾼 뒤
        #    *연산자로 하나씩 풀어서 넘긴다
        y = port_weights.T.fillna(0).to_numpy()  # shape: (num_assets, num_dates)

        # 자산별 투자 가중치
        plt.figure(figsize=(12, 7))
        port_weights['Cash'] = 1 - port_weights.sum(axis=1)
        
        plt.stackplot(port_weights.index, port_weights.T, labels=port_weights.columns)
        # 아래 코드로 교체하기
        plt.stackplot(x, *y, labels=port_weights.columns)
        plt.title('Portfolio Weights')
        plt.xlabel('Date')
        plt.ylabel('Weights')
        plt.legend(loc='upper left')
        plt.show()

        # 자산별 누적 수익률
        plt.figure(figsize=(12, 7))
        plt.plot((1 + port_asset_rets).cumprod() - 1)
        plt.title('Underlying Asset Performance')
        plt.xlabel('Date')
        plt.ylabel('Returns')
        plt.legend(port_asset_rets.columns, loc='upper left')
        plt.show()

        # 포트폴리오 누적 수익률
        # plt.figure(figsize=(12, 7))
        # plt.plot((1 + port_rets).cumprod() - 1)
        # plt.title('Portfolio Performance')
        # plt.xlabel('Date')
        # plt.ylabel('Returns')
        # plt.show()

        # QuantStats 성과분석 리포트 작성
        # if qs_report == True:
        #     port_rets.index = pd.to_datetime(port_rets.index)
        #     qs.reports.html(port_rets, output='./file-name.html')

        if qs_report:
            # 1) DatetimeIndex 보장
            port_rets = pd.to_datetime(port_rets.index).to_series(index=port_rets.index, dtype=float) \
                        if isinstance(port_rets, pd.Index) else port_rets
            port_rets.index = pd.to_datetime(port_rets.index)

            # 2) DataFrame → Series 자동 변환
            if isinstance(port_rets, pd.DataFrame):
                if port_rets.shape[1] == 1:               # 단일 전략이면
                    port_rets = port_rets.squeeze()       # Series 로 변환
                else:                                     # 다중 전략이면
                    qs.reports.html(
                        port_rets,
                        strategy_title=port_rets.columns.tolist(),   # 리스트로 넘기면 OK
                        output=qs_file_name
                    )
                    

            # 3) Series 처리
            port_rets.name = 'Strategy'
            qs.reports.html(port_rets, output=qs_file_name)

            cum_rets = qs.stats.comp(port_rets)
            sharpe = qs.stats.sharpe(port_rets)
            m_dd = qs.stats.max_drawdown(port_rets)
            print("**********************", cum_rets)  # Summary 출력
            return cum_rets, sharpe, m_dd  # ← 상단에 출력할 Summary 전달