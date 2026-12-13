# 선택적 GitHub 로그인

읽기와 표시 이름만으로 참여하는 기능은 로그인 없이 계속 사용할 수 있다. 서버 설정이 완료된 공식 사이트에서만 ‘GitHub으로 로그인’ 또는 ‘GitHub 계정 연결’ 버튼이 나타난다. 로그인은 본인 메모·답글·수정 제안을 여러 기기에서 관리하는 기능이다. 교재 원본 수정과 제안 채택은 계속 Git 검토를 거친다.

GitHub으로 참여하면 메모에 GitHub 사용자명이 공개된다. 기존 브라우저 세션을 계정에 연결하면 그 세션으로 작성한 메모·답글·수정 제안도 GitHub 계정과 공개적으로 연결된다. 연결 버튼 앞에서 이 사실을 안내하며, 이름만으로 계속 참여할 수도 있다. OAuth를 사용해도 이 공개 연결과 개인정보 처리를 고려해야 한다. 교재 DB에는 GitHub 숫자 ID·사용자명·교재 표시 이름과 글의 작성권 연결을 저장한다. GitHub API 응답에 공개 이메일이 포함될 수 있지만 이메일은 저장하지 않으며, GitHub 비밀번호나 access/refresh token도 저장하지 않는다.

## 운영 설정

GitHub 로그인 구현은 main `8342bf9` 기준으로 Sites v13에 게시되었다. 2026-11-13 사용자가 등록한 GitHub Client ID·Client Secret을 서버 secret에 적용하고 환경 설정 revision 2로 다시 배포했다. 공식 사이트의 `githubReady=true`, 인증 시작 URL의 고정 callback·빈 scope·S256, 취소 응답과 state 재사용 거부를 실제 서버에서 확인했다. 브라우저에서 GitHub 승인 후 돌아오는 실제 로그인과 기기 간 재로그인은 아직 확인하지 않았다. 이름만으로 참여하는 기능도 계속 사용할 수 있다.

이전 판본의 호스팅에 HTTPS 원점 `ARCHIVE_ORIGIN`을 설정하고 아래 archive-host에 같은 호스트를 사용한다.

GitHub의 [공식 OAuth App 등록 화면](https://github.com/settings/applications/new)에서 이 로그인 전용 OAuth App을 만든다. 기존의 저장소 접근용 앱을 재사용하지 않는다.

| 등록 필드 | 값 |
| --- | --- |
| Application name | `VLIW Compiler Book` |
| Homepage URL | `https://<archive-host>/course/` |
| Application description | `공개 교재의 메모와 수정 제안을 여러 기기에서 관리합니다.` |
| Authorization callback URL | `https://<archive-host>/api/auth/github/callback` |
| Callback wildcard matching | 사용하지 않음; 정확한 URL만 허용 |
| Enable Device Flow | 사용하지 않음 |
| Expire user access tokens | 기본값 유지 가능; 이 구현은 토큰 갱신이나 장기 보관을 하지 않음 |

GitHub 문서의 [OAuth App 등록](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/creating-an-oauth-app)과 [callback URL·PKCE 규칙](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/authorizing-oauth-apps)을 따른다. OAuth App 등록 정보는 공개될 수 있으므로 내부 URL이나 비밀 정보를 입력하지 않는다.

설정 보조도구 `tools/setup_github_login.py`를 작업자가 전용 터미널에서 시작하면 사용자는 파일을 편집하거나 명령어를 입력할 필요가 없다. 도구가 안내하는 공개 필드 네 개를 공식 등록 화면에 입력하고 **Register application → Generate a new client secret**을 누른 뒤, Client ID와 새 Client Secret을 터미널의 숨김 입력란에 붙여 넣는다. 둘 다 화면에 표시하지 않으며 값이 잘못되었을 때도 입력값을 출력하지 않는다. GitHub 등록을 private API나 브라우저 쿠키로 대신 처리하지 않고, 확인되지 않은 prefill URL도 사용하지 않는다.

보조도구는 이 기준 저장소의 Git에서 제외된 `.dev.vars`에 두 key만 갱신하고 기존 다른 설정을 보존한다. 파일은 권한 `0600`인 임시 파일로 작성한 뒤 원자 교체하며, 심볼릭 링크·동시 파일 변경·TTY가 아닌 입력을 거부한다. 공백·따옴표·줄바꿈이 포함된 입력은 저장하지 않는다. 저장 완료는 로컬 준비 상태이며 실제 자격 증명의 유효성 검사나 서버 적용을 의미하지 않는다. 서버 환경 변수 등록과 배포는 별도로 진행한다.

호스팅의 **서버 전용 환경 변수/secret 저장소**에 다음 두 값을 등록한다. 값은 채팅·Git·Artifact·브라우저 소스·빌드 산출물에 넣지 않는다.

| 서버 binding | 용도 |
| --- | --- |
| `GITHUB_CLIENT_ID` | 등록한 OAuth App의 Client ID |
| `GITHUB_CLIENT_SECRET` | 등록한 OAuth App의 Client Secret; 반드시 secret으로 보관 |

`DB` D1 binding은 기존과 동일하다. `drizzle/0004_github_auth.sql`을 기존 마이그레이션 뒤에 **추가 적용**한 다음 서버와 메모 UI를 함께 게시한다. 기존 댓글 테이블이나 D1 데이터를 초기화하지 않는다. 자격 증명 중 하나라도 없거나 요청 호스트가 공식 사이트와 다르면 GitHub 로그인은 비활성화된다. 설정 없이도 공개 읽기와 익명 참여는 동작한다. 운영 callback은 고정되어 있으며, localhost/preview 호스트에서 실제 OAuth를 시작하지 않는다.

## 인증과 작성권

GitHub의 숫자 `id`를 계정 키로 사용한다. 변경 가능한 `login`은 배지와 프로필 링크에만 사용하며, GitHub 이름·이메일·교재 표시 이름을 이용해 계정을 찾거나 합치지 않는다. 배지의 login은 마지막으로 로그인할 때 확인한 값이며 GitHub에서 이름이 바뀌면 다음 로그인 때 갱신된다. 인증 성공마다 `GET https://api.github.com/user`로 실제 로그인 계정을 확인한다. 이 경로와 [scope 없는 공개 사용자 응답](https://docs.github.com/en/rest/users/users#get-the-authenticated-user)은 GitHub 공식 REST 문서에 설명되어 있다.

- 처음 계정을 연결하면 현재 브라우저의 **유효한 익명 세션**이 소유한 작성자 ID를 계정에 연결한다. 계정의 기본 작성자 ID와 기존 메모의 색상을 유지한다.
- 이미 존재하는 계정으로 다른 브라우저에서 로그인하면 그 계정으로 돌아간다. 그 브라우저에 유효한 익명 세션이 있다면 해당 작성자 ID도 연결한다. 다른 브라우저의 글은 이름이 같아도 연결하지 않는다.
- 메모·답글의 작성자 ID, 내용, 인용문, 수정 시각은 바꾸지 않는다. 연결된 별도 작성자 ID를 계정이 관리하므로 원래 글의 색상도 유지한다. 표시 이름은 계정의 기존 표시 이름으로 맞춘다.
- 연결을 마치면 새 30일 브라우저 세션을 발급하고 연결에 사용한 익명 작성자의 기존 세션을 모두 폐기한다. 이미 계정에 연결된 ID를 가진 익명 세션은 유효한 인증으로 취급하지 않는다.
- 로그인된 계정에서 다른 계정으로 곧바로 바꾸는 흐름은 제공하지 않는다. 먼저 로그아웃한 뒤 새 로그인을 시작해야 한다. 다른 계정에 이미 연결된 작성자 ID는 재연결할 수 없다.
- ‘이름 변경’은 계정의 연결된 글 전체에 반영한다. 이름을 바꾸어도 작성권과 작성자 ID는 유지된다. 이전 수정 시각을 보낸 수정 요청은 계속 `409`로 거부한다. 삭제한 본문은 비우고 다른 독자의 답글은 남긴다.
- ‘로그아웃’은 현재 기기의 서버 세션을 삭제한다. ‘모든 기기에서 로그아웃’은 해당 계정의 교재 세션을 모두 삭제한다. 계정과 글은 남으며 이후 같은 GitHub 계정으로 로그인해 다시 관리한다.

`@login · GitHub 인증` 표시는 연결된 GitHub 계정의 로그인 확인을 의미한다. 자유롭게 정한 교재 표시 이름, 실명, 회사 소속이나 익명 시절의 모든 발언을 별도로 인증하는 표시는 아니다. 계정을 연결하기 전에 익명 쿠키를 잃으면 그 익명 작성권은 복구하지 않는다. 작성권 연결을 해제하거나 계정끼리 합치는 UI는 제공하지 않는다.

GitHub.com의 [관리형 계정 이름](https://docs.github.com/en/enterprise-cloud%40latest/admin/managing-iam/iam-configuration-reference/username-considerations-for-external-authentication)에는 `mona-cat_octo`처럼 밑줄이 포함될 수 있다. 이 형식도 허용하지만 계정 식별은 계속 숫자 ID를 사용한다.

## OAuth 보안 경계

브라우저는 같은 출처의 `POST /api/auth/github`로 로그인을 시작한다. 서버는 Origin을 확인하고 무작위 state와 별도 브라우저 바인딩 쿠키를 만들며, S256 PKCE challenge를 GitHub로 보낸다. 유효기간은 10분이다. 돌아갈 URL은 같은 공식 호스트의 `/course/` 아래만 허용한다.

callback은 state, HttpOnly 브라우저 쿠키, 시작 당시 세션을 함께 대조한다. state는 외부 토큰 교환 전에 한 번만 소비하며 재사용·만료·세션 변경을 거부한다. code 교환에는 서버 Client Secret과 원래 PKCE verifier를 사용한다. 세션이 도중에 만료·폐기되면 익명 작성권을 연결하지 않는다. 작성권 연결과 새 세션 발급·기존 익명 세션 폐기는 하나의 D1 batch transaction에서 조건부로 수행한다.

인가 요청의 `scope`는 명시적인 빈 문자열이다. `repo`, `user`, `read:user`, `user:email`, `offline_access`를 요청하지 않는다. [OAuth scope 문서](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/scopes-for-oauth-apps)에 따라 공개 정보만 사용한다. GitHub가 이전의 넓은 권한을 가진 토큰을 반환하면 로그인에 사용하지 않고 실패 처리한다. `/user` 응답에서도 숫자 ID와 login만 계정 식별에 사용하며 이메일·프로필 이름은 저장하지 않는다.

OAuth access token과 refresh token은 DB·쿠키·클라이언트·로그에 저장하지 않는다. access token은 서버 메모리에서 `/user` 호출에만 쓰고 버린다. GitHub 측 발급 토큰을 별도 API로 폐기하지는 않는다. 앱은 저장된 토큰을 다시 사용할 수 없고, GitHub 연결 자체의 해제는 사용자가 GitHub 설정에서 할 수 있다. 교재의 로그아웃은 **교재 세션**을 폐기하며 GitHub 자체에서 로그아웃하는 기능은 아니다.

토큰 교환과 사용자 정보 요청은 `redirect: 'manual'`로 보내고 3xx를 포함한 비성공 응답을 거부한다. Cloudflare workerd가 지원하지 않는 `redirect: 'error'` 때문에 발생하던 예외를 수정한 것이다. 다른 주소로 Client Secret이나 access token을 전달하지 않는다. 실패 기록은 고정된 단계 코드와 HTTP 상태만 남기며 응답 원문·자격 증명·프로필·예외 메시지는 기록하지 않는다.

공식 HTTPS 세션과 OAuth 쿠키는 `__Host-` 접두사, `Secure`, `HttpOnly`, `SameSite=Lax`, `Path=/`를 사용한다. 세션 토큰과 state·브라우저 바인딩은 SHA-256 해시로 저장한다. PKCE verifier는 10분짜리 OAuth 시도 레코드에만 저장되고, callback 소비 또는 다음 로그인 시작 시 만료 레코드 정리로 제거된다. 로그인 후 session token을 교체하며, 세션 유효성은 매 API 요청에서 D1과 대조한다. 익명 참여의 기존 30일 세션도 유지한다. 자격 증명을 제거해도 이미 발급된 교재 세션은 만료·로그아웃 전까지 유효하므로 긴급 폐기가 필요하면 운영자가 D1의 해당 계정 세션을 삭제해야 한다.

## 로컬 검증

```sh
node --test tests/github-auth.test.mjs tests/api.test.mjs
npm run build
npm run test:ui
```

테스트는 로컬 Miniflare D1과 주입한 모의 GitHub 응답을 사용한다. 실제 GitHub·유료 API·운영 DB에 요청하지 않는다. 전체 journal 마이그레이션을 적용한 뒤 다음을 확인한다.

- 고정 callback, 빈 scope, S256 PKCE, 서버 전용 토큰 교환과 `/user` 식별.
- 첫 연결·재로그인·GitHub login 변경·다른 기기의 익명 글 연결, 원래 작성자 ID·색상 입력값·수정 시각 보존.
- 같은 표시 이름을 쓴 다른 계정의 작성권 분리, 이미 연결된 ID와 익명 세션이 충돌할 때 계정 탈취 방지.
- 연결된 글·답글의 수정·삭제·이름 변경, 다른 독자의 답글 보존과 기존 수정 충돌 검사.
- state 누락·브라우저 불일치·세션 변경·만료·재사용, 사용자 취소, 외부 오류·잘못된 사용자 응답·넓은 scope 거부.
- 현재 기기·모든 기기 로그아웃에 따른 서버 세션 폐기, OAuth 도중 세션 폐기, 미설정 상태의 공개 읽기·익명 참여.

추가 브라우저 검사는 데스크톱과 모바일 touch emulation에서 익명 메모 작성 → GitHub 연결 → 다른 브라우저에서 수정 → 모든 기기 로그아웃을 수행한다. 이 검사는 브라우저를 offline으로 두고 모든 요청을 로컬 handler와 모의 GitHub 응답으로 처리한다. 외부 로그인 화면이나 실제 callback 통신을 검증한 것은 아니다. `build/qa/github-ui.json`과 screenshot에 결과를 남긴다. 기존 로컬 DB를 새 스키마로 올릴 때 메모·세션이 보존되는 검사도 별도로 수행한다.

`tests/github-runtime.test.mjs`는 실제 workerd 안에서 handler와 global fetch를 실행하고 외부 전송만 로컬 provider로 대체한다. 이를 통해 RequestInit 호환성, 성공 응답 뒤 세션 발급, 토큰 교환과 프로필 조회 각각의 redirect 차단을 검사한다. GitHub 계정의 실제 승인을 모의 검사로 대체했다고 설명하지 않는다.

실제 앱의 자격 증명을 서버에 적용한 뒤에는 관리자가 새 브라우저에서 GitHub 승인 화면의 권한, 정확한 callback, 계정 연결, 별도 기기 재로그인, 모든 기기 로그아웃을 실제로 확인해야 한다. 이 운영 확인은 아직 수행하지 않았다.
