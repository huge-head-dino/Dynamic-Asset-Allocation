import time
import os

def delete_old_plot_files(dir_path, days=1):
    """
    지정된 디렉토리에서 특정 기간이 지난 플롯 파일을 삭제합니다.

    :param dir_path: 파일을 검색할 디렉토리 경로
    :param days: 파일을 보관할 기간 (일 단위)
    """
    # 디렉토리가 존재하는지 확인
    if not os.path.isdir(dir_path):
        print(f"오류: 디렉토리를 찾을 수 없습니다 - {dir_path}")
        return

    print(f"'{dir_path}' 디렉토리에서 오래된 플롯 파일 정리를 시작합니다...")

    # 기준 시간 설정 (현재 시간으로부터 'days'일 이전)
    # 1일 = 24 * 60 * 60 = 86400초
    cutoff_time = time.time() - (days * 3600)
    print(f"기준 시간: {time.ctime(cutoff_time)}")
    # 디렉토리 내의 모든 항목을 순회
    for filename in os.listdir(dir_path):

        # 파일 이름이 'plot_'으로 시작하는 경우에만 처리
        if filename.startswith("custom_backtest_plot_"):
            file_path = os.path.join(dir_path, filename)
            try:
                # 파일인 경우에만 처리 (디렉토리 등은 제외)
                if os.path.isfile(file_path):
                    # 파일의 마지막 수정 시간을 가져옴
                    print(f"처리 중: {filename}", {'file_path': file_path})
                    file_mod_time = os.path.getmtime(file_path)
                    print(f"파일 수정 시간: {time.ctime(file_mod_time)}")
                    # 파일 수정 시간이 기준 시간보다 오래되었는지 확인
                    if file_mod_time < cutoff_time:
                        os.remove(file_path)
                        print(f"삭제됨: {file_path}")

            except OSError as e:
                print(f"'{file_path}' 파일 삭제 중 오류 발생: {e}")

    print("파일 정리 작업이 완료되었습니다.")