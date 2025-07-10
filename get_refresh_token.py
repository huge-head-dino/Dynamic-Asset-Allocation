# get_refresh_token.py
import requests

# .env 파일에서 KAKAO_CLIENT_ID를 직접 붙여넣으세요
CLIENT_ID = "07bc8f6ac2c533a7ac562d117883e91d"
REDIRECT_URI = "http://127.0.0.1:5000/oauth/kakao" # 등록된 Redirect URI

# 1. 인가 코드 받기 (웹 브라우저에서 실행)
auth_url = f"https://kauth.kakao.com/oauth/authorize?client_id={CLIENT_ID}&redirect_uri={REDIRECT_URI}&response_type=code&scope=talk_message"
print("아래 URL에 접속하여 로그인하고, 'code=' 뒷부분을 복사하세요:")
print(auth_url)

# 2. 인가 코드를 터미널에 붙여넣기
authorization_code = input("붙여넣은 인가 코드: ")

# 3. 토큰 받기
token_url = "https://kauth.kakao.com/oauth/token"
token_data = {
    'grant_type': 'authorization_code',
    'client_id': CLIENT_ID,
    'redirect_uri': REDIRECT_URI,
    'code': authorization_code,
}
response = requests.post(token_url, data=token_data)
tokens = response.json()
print("tokens:", tokens)

print("\n--- 토큰 정보 ---")
print(f"Access Token: {tokens.get('access_token')}")
print(f"Refresh Token: {tokens.get('refresh_token')}")
print("\n>>> 중요: .env 파일에 아래 내용을 추가하세요 <<<")
print(f"KAKAO_REFRESH_TOKEN={tokens.get('refresh_token')}")