# Jobdam recommendation

FastAPI 기반의 매칭 계산 서비스입니다. 대상 조회와 결과 저장은 `jobdam-be`가 담당하고,
이 서비스는 전달받은 시니어·일자리 입력으로 필수조건 검사와 전역 배정을 수행합니다.

`GET /health`는 `{"status":"ok","service":"jobdam-recommendation"}`을 반환합니다. Swagger·OpenAPI 경로는 현재 제공하지 않습니다.

## 매칭 계산 API

현재는 외부 모델·지도 API 없이 재현 가능한 MVP 계산기를 제공합니다.

- `POST /matching/check`: 모든 시니어–일자리 조합의 필수조건 판정과 적합도 반환
- `POST /matching/optimize`: 정원·제외 조합을 반영한 전역 배정 결과 반환

응답에는 `mock: false`와 `algorithmVersion: "mvp-v1"`가 포함됩니다. 계산 결과를 DB에 저장하는 역할은 `jobdam-be`가 담당합니다.

## MVP 입력 규칙

BE는 `seniors[].values`와 `jobs[].values`에 DB에서 읽은 정규화 데이터를 넣습니다. 현재 계산기는 다음 필드를 해석합니다.

| 입력 | 주요 필드 | 용도 |
| --- | --- | --- |
| 시니어 | `programType`, `applicationStatus`, `seniorSelection` | 사업 유형·선발 상태·우선순위 |
| 시니어 | `answers`, `experiences`, `commuteModes` | 필수조건·통근·경험 기반 점수. 허용 교통수단이 없거나 provider 결과가 없으면 `REVIEW` |
| 시니어 | `preferredTasks`, `avoidedTasks`, `environmentPreferences` | 선호·근무환경 점수 |
| 일자리 | `programType`, `status`, `capacity`, `remainingCapacity` | 대상 유효성·정원 |
| 일자리 | `requirements`, `tasks`, `environment` | 필수조건·직무·환경 비교 |
| 일자리 | `commuteMinutes`, `regionId` | 캐시된 통근 결과와 선호 지역 기반 점수 |

필수조건 판정은 `FEASIBLE`, `REVIEW`, `INFEASIBLE`로 구분합니다. 통근 경로·필수 응답처럼 판단에 필요한 정보가 없으면 임의로 탈락시키지 않고 `REVIEW`로 반환합니다. `OPTIMIZE`는 `FEASIBLE` 조합만 사용합니다.

계단·경사 조건도 같은 원칙을 따릅니다. 도보·대중교통 경로에서 `stairs` 또는 `slope`가 `true`이고 시니어가 해당 이동을 할 수 없으면 `INFEASIBLE`, 값이 `null`이면 `REVIEW`입니다. `false`는 해당 요소가 확인되지 않음을 뜻하므로 통과합니다. 자동차 경로는 보행 경로가 아니므로 계단·경사 정보가 `null`이어도 해당 조건으로 `REVIEW`하지 않습니다.

적합도는 현재 `skill 0.40`, `preference 0.25`, `commute 0.25`, `environment 0.10` 가중치를 사용합니다. 경험–직무 의미 유사도는 임베딩 연동 전까지 토큰 겹침 기반으로 계산하며, 응답의 `detail.score.evidence`에 근거를 남깁니다.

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
