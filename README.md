# TFT Deck Lab — MetaTFT 자동 티어 연동

기존 덱 빌더를 유지하면서 MetaTFT의 공개 챔피언 티어 표를 12시간마다 수집하도록 구성한 프로젝트입니다.

## 자동 갱신 방식

- GitHub Actions가 매일 UTC 03:00 / 15:00에 실행됩니다. 한국 시간으로는 매일 12:00 / 00:00입니다.
- `scripts/fetch_metatft_tiers.py`가 MetaTFT의 공개 유닛 티어 페이지에서 S/A/B/C/D 티어, 통계, Popular Items의 아이템 이름과 이미지 주소를 읽습니다.
- 덱 보드 옆에 메인 딜러·메인 탱커·서브 탱커·서브 딜러를 추정해 각 기물의 인기 아이템 이미지 최대 3개를 표시합니다.
- 역할 판별은 특성·인기 아이템 분류·티어·평균 등수를 이용한 자체 추정이며, MetaTFT 공식 Best-in-Slot 확정값이 아닙니다.
- 검증을 통과하면 `data/metatft_tiers.js`를 새로 만들고 Git 저장소에 커밋합니다.
- `index.html`은 이 파일의 티어를 읽어 덱 추천 점수에 반영합니다.
- 수집 실패 또는 유효한 기물 수가 부족하면 기존 데이터 파일을 덮어쓰지 않습니다.

## 처음 설정하기

1. 이 폴더의 파일을 본인 GitHub 저장소의 기본 브랜치에 올립니다.
2. **Settings → Actions → General → Workflow permissions**에서 `Read and write permissions`를 허용합니다.
3. **Settings → Pages → Build and deployment → Source**를 `GitHub Actions`로 설정합니다.
4. **Actions → Update MetaTFT tiers → Run workflow**로 최초 수집을 직접 실행합니다.
5. 수집이 끝나면 같은 워크플로가 최신 데이터 파일을 GitHub Pages에 배포합니다. 이후 예약 업데이트 때도 데이터 수집과 페이지 배포가 한 번에 진행됩니다. 페이지를 새로고침하면 최신 티어가 반영됩니다.

자동 갱신 스케줄은 GitHub Actions의 기본 브랜치에 워크플로가 올라간 뒤 작동합니다. GitHub 예약 작업은 실행 시각이 지연될 수 있습니다. 자동 갱신 커밋 후 GitHub Pages 재배포도 같은 워크플로에서 수행하므로 별도의 푸시 이벤트에 의존하지 않습니다.

## 실행 방법

- 로컬에서 단순 실행: `index.html`을 브라우저로 엽니다. 저장소 데이터가 최신으로 갱신되면 새 파일을 받아야 합니다.
- 로컬 서버 실행: 프로젝트 루트에서 `python -m http.server 8000` 실행 후 `http://localhost:8000`을 엽니다.
- 온라인 자동 반영: GitHub Pages에 배포합니다.

## 데이터 범위와 한계

- 자동 갱신 대상은 MetaTFT 챔피언 티어·페이지에 표시되는 일부 통계·Popular Items의 이름과 이미지 주소입니다.
- 챔피언 목록, 코스트, 특성, 해금 조건, 콜라보 조합 데이터는 기존 HTML에 정적으로 들어 있습니다. 이 정보까지 자동 갱신되는 것은 아닙니다.
- MetaTFT 페이지의 공개 화면을 정기적으로 읽습니다. 로그인, CAPTCHA, 접근 제한을 우회하지 않습니다.
- 사이트의 화면 구조가 바뀌면 수집기가 실패할 수 있으며, 이 경우 이전 데이터가 유지됩니다.
- 본 프로젝트는 개인용 비공식 팬 도구입니다. MetaTFT 또는 Riot Games가 제공·승인한 API가 아니며, 원본 서비스의 이용 조건과 데이터 재사용 정책을 준수해야 합니다.
