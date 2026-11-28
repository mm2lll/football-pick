# Football Pick ⚽

UEFA 챔피언스리그 경기 정보를 조회하고 승부를 예측하는 웹 서비스입니다.

## 1. 프로젝트 소개

- 프로젝트명: Football Pick
- 개발 목적: 축구 경기 조회 및 승부 예측 서비스 구현
- 배포 환경: AWS EC2 (Ubuntu)
- 배포 주소: http://43.201.36.117
- GitHub: https://github.com/mm2lll/football-pick

## 2. 주요 기능

### 기능 1. 경기 정보 조회
- 챔피언스리그 경기 일정 및 팀 정보 표시
- football-data.org API를 통한 경기 데이터 조회
- 팀 로고 및 경기 정보 제공

### 기능 2. 승부 예측
- 홈 승리, 무승부, 원정 승리 선택
- 예측 결과 저장
- 사용자별 예측 기록 조회

### 기능 3. 통계 및 기록
- 경기별 투표 통계 조회
- 예측 결과 시각화
- 사용자 예측 기록 확인

## 3. 사용 기술

| 구분 | 기술 |
|------|------|
| Frontend | HTML, CSS, JavaScript |
| Backend | Python, Flask |
| Database | SQLite |
| Web Server | Nginx |
| WSGI Server | Gunicorn |
| Cloud | AWS EC2 |
| External API | football-data.org |
| Version Control | Git, GitHub |

## 4. AWS 시스템 구성

사용자 브라우저
    |
    | HTTP (Port 80)
    v
AWS EC2 (Ubuntu)
    |
    v
Nginx
    |
    | Reverse Proxy
    v
Gunicorn (127.0.0.1:8000)
    |
    v
Flask Application
    |
    +-- SQLite Database
    |
    +-- football-data.org API

### AWS EC2 선택 이유

Flask 웹 애플리케이션을 직접 배포하고,
서버 설정과 프로세스 관리를 실습하기 위해 EC2를 선택했습니다.

### ELB 및 Auto Scaling

현재 프로젝트는 소규모 수업 실습용 서비스이므로
단일 EC2 인스턴스를 사용했습니다.

ELB와 Auto Scaling은 추가 비용과 관리 복잡도를 고려하여
적용하지 않았습니다.

향후 사용자가 증가하면 다중 EC2 인스턴스와
로드 밸런서를 도입할 수 있습니다.

## 5. 로컬 실행 방법

Python 설치 후 다음 명령어를 실행합니다.

pip install -r requirements.txt

환경변수 FOOTBALL_API_KEY를 설정한 뒤:

python app.py

접속 주소:
http://127.0.0.1:5000

## 6. AWS 배포 방법

1. AWS EC2 Ubuntu 인스턴스 생성
2. GitHub 저장소 Clone
3. Python 가상환경 생성
4. requirements.txt 의존성 설치
5. .env 파일에 API 키 설정
6. Gunicorn으로 Flask 애플리케이션 실행
7. Nginx 리버스 프록시 설정
8. systemd 서비스 등록 및 자동 실행 설정
9. HTTP 포트 80 접속 확인

## 7. 기능 테스트

| 테스트 항목 | 정상 동작 확인 |
|-------------|----------------|
| 경기 목록 조회 | 성공 |
| 경기 승부 예측 | 성공 |
| 예측 저장 및 조회 | 성공 |
| 통계 화면 표시 | 성공 |
| 사용자 예측 기록 | 성공 |
| AWS 웹사이트 접속 | 성공 |
| 이미지 표시 | 성공 |

실패 및 예외 상황 테스트 결과는 별도 제출 보고서에 기록합니다.

## 8. 보안 및 운영

- API 키는 .env 환경변수로 관리
- .env 파일은 GitHub에 업로드하지 않음
- Nginx를 통해 Flask 서비스에 접근
- systemd를 통한 서비스 자동 실행

## 9. 향후 개선 사항

- HTTPS 적용
- 사용자 인증 기능 강화
- API 응답 캐싱 및 오류 처리 개선
- ELB 및 Auto Scaling 도입 검토
