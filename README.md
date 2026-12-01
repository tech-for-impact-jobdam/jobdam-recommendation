# Jobdam recommendation

FastAPI 서버의 실행과 통신만 확인하는 초기 구성입니다. 모델·추천 로직·DB 연결은 아직 없습니다.

`GET /health`는 `{"status":"ok","service":"jobdam-recommendation"}`을 반환합니다. Swagger·OpenAPI 경로는 현재 제공하지 않습니다.

## 매칭 계산 API

현재는 연동 테스트를 위한 mock 계산기를 제공합니다.

- `POST /matching/check`: 전달받은 시니어·일자리의 모든 조합을 후보로 반환
- `POST /matching/optimize`: 시니어별 일자리를 순서대로 배정한 mock 결과 반환

응답에는 `mock: true`와 `algorithmVersion: "mock-v1"`가 포함됩니다. 이 결과는 DB에 저장하지 않으며, 실제 알고리즘으로 교체할 때 같은 요청·응답 계약을 유지합니다.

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

GitHub Actions의 `Deploy recommendation to dev`에서 `Run workflow`를 누르고 `Branch`에 배포할 브랜치(main 또는 feature)를 선택합니다. `deploy=true`로 수동 실행하면 main 병합 전에도 feature 브랜치를 공용 Dev에서 테스트할 수 있습니다.

변경을 먼저 커밋하고 GitHub에 푸시합니다. 브랜치 선택 배포를 지원하기 전에 만든 feature 브랜치는 최신 main의 변경을 가져와 푸시해야 합니다. 선택 브랜치에 이전 main 전용 workflow가 남아 있으면 배포 job이 건너뛰어집니다.

이미지를 검사해 ECR에 선택한 커밋의 SHA 태그로 올리고 SSM으로 EC2의 `/opt/jobdam/scripts/deploy-recommendation.sh`를 실행합니다. 실행 기록의 브랜치와 커밋, `Deploy image to EC2` 단계의 성공 여부를 확인합니다. infra 레포가 Compose·Nginx·배포 스크립트를 관리합니다.

공용 Dev recommendation은 하나이므로 마지막 성공 배포를 팀 전체가 사용합니다. 배포 전에 팀원과 사용 브랜치를 공유합니다. main 버전으로 복귀하려면 main을 선택해 다시 실행합니다. feature별 서버가 새로 생기는 것은 아니며 BE 배포 버전은 그대로 유지됩니다.

최초 infra 구성 전에는 `deploy=false`로 이미지만 게시합니다. 이후 배포는 성공한 이미지 주소를 보관하고 검증 실패 시 이전 이미지로 복원합니다.

기존 FE·BE와 동일하게 Actions Secrets의 `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `ECR_REGISTRY`, `EC2_INSTANCE_ID`를 사용합니다. 이 배포 주체에는 recommendation ECR 게시와 Dev EC2 SSM 실행 권한이 필요합니다. Nginx API 키는 이미지나 Actions에 넣지 않습니다.
