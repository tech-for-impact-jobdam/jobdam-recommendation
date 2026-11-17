# Jobdam recommendation

FastAPI 서버의 실행과 통신만 확인하는 초기 구성입니다. 모델·추천 로직·DB 연결은 아직 없습니다.

`GET /health`는 `{"status":"ok","service":"jobdam-recommendation"}`을 반환합니다. Swagger·OpenAPI 경로는 현재 제공하지 않습니다.

## 로컬 실행 (Windows)

Docker Desktop을 실행한 뒤 저장소에서 다음 명령을 사용합니다.

```powershell
docker build -t jobdam-recommendation:local .
docker run --rm --name jobdam-recommendation-local -p 127.0.0.1:8000:8000 jobdam-recommendation:local
```

다른 터미널에서 `Invoke-RestMethod http://localhost:8000/health`로 확인합니다. Python 3.13을 직접 사용할 경우 가상환경에서 `pip install -r requirements.txt`, `python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000`으로 실행할 수도 있습니다.

## Dev 통신

| 호출 위치 | 주소 | API 키 |
|---|---|---|
| 로컬 BE → Dev recommendation | `https://jobdam-api-dev.duckdns.org/recommendation/health` | `X-Dev-Api-Key` 필수 |
| EC2 BE → recommendation | `http://recommendation:8000/health` | 없음 |
| 로컬 BE → 로컬 recommendation | `http://localhost:8000/health` | 없음 |

외부 요청은 Nginx에서 키를 검사한 뒤 `/recommendation/` 접두사를 제거해 전달합니다. recommendation 컨테이너는 호스트 포트를 공개하지 않습니다. 키 검증은 Nginx가 담당하며 이 앱에 키를 넣지 않습니다.

BE에는 `RECOMMENDATION_BASE_URL`과 선택적 `RECOMMENDATION_API_KEY`를 설정합니다. BE의 `GET /api/health/recommendation`으로 실제 연결을 확인할 수 있습니다. 키는 실행 모드와 관계없이 값이 있을 때만 전송합니다.

## 배포

GitHub Actions의 `Deploy recommendation to dev`를 main에서 수동 실행합니다. 이미지를 검사해 ECR에 커밋 SHA 태그로 올리고 SSM으로 EC2의 `/opt/jobdam/scripts/deploy-recommendation.sh`를 실행합니다. infra 레포가 Compose·Nginx·배포 스크립트를 관리합니다.

최초 infra 구성 전에는 `deploy=false`로 이미지만 게시합니다. 이후 배포는 성공한 이미지 주소를 보관하고 검증 실패 시 이전 이미지로 복원합니다.

기존 FE·BE와 동일하게 Actions Secrets의 `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `ECR_REGISTRY`, `EC2_INSTANCE_ID`를 사용합니다. 이 배포 주체에는 recommendation ECR 게시와 Dev EC2 SSM 실행 권한이 필요합니다. Nginx API 키는 이미지나 Actions에 넣지 않습니다.
