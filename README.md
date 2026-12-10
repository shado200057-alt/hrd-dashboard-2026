# 2026년 교육실적 대시보드 (자동 갱신)

노션 `[HRD] 교육 기획 > 연간교육현황` DB(3f2df434…)를 읽어 `index.html` 을 다시 만든다.
매일 07:10 KST에 GitHub Actions가 실행하고, 커밋이 Netlify 배포를 트리거한다.

## 구조

| 파일 | 역할 |
|---|---|
| `dashboard.template.html` | 원본 디자인. 값 자리는 `{{...}}` 자리표시자 |
| `scripts/build.py` | 노션 읽기 → 계산 → `index.html` 생성 |
| `data/latest.json` | 마지막 계산 결과(감사·디버그용) |
| `.github/workflows/daily.yml` | 매일 07:10 KST + 수동 실행 버튼 |

## 계산 규칙

- 전체 과정 수 / 완료율: 연간교육현황 전체 행, `진행 상태 = 완료` 기준
- 누적 수강 인원: `수강 인원` 합계 (입력된 과정 수 병기)
- 예산 집행률: **계획·실적이 모두 입력된 과정만**으로 계산 (일부만 입력된 과정이 분모를 왜곡하지 않도록)
- 누적 교육시간: `교육 시간` 합계
- 1인당 평균 교육비: 예산 실적 합계 ÷ 누적 수강 인원
- 진행 상태별 / 교육 영역별 / 월별: 시작일 월 기준
- 기준일은 실행일(Asia/Seoul)로 매번 갱신

## 수동 갱신

GitHub → Actions → `교육실적 대시보드 갱신` → **Run workflow**.

## 처음 설정

1. 저장소 Settings → Secrets and variables → Actions → `NOTION_TOKEN` 추가
2. Netlify에서 이 저장소를 연결 (publish 디렉터리는 `netlify.toml`이 지정)

## 운영 메모

- GitHub은 저장소에 60일간 커밋이 없으면 예약 실행을 자동으로 끈다. Actions에서 Run workflow를 한 번 누르면 다시 켜진다.
