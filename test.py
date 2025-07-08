import delete_old_plot


# 파일을 삭제할 대상 디렉토리
BACKTEST_DIRECTORY = "static"
# 1일 이상 된 플롯 파일 삭제
delete_old_plot.delete_old_plot_files(BACKTEST_DIRECTORY, days=1)