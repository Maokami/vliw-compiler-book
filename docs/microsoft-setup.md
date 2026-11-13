# 회사 Microsoft 로그인 연결

교재 읽기는 공개로 유지한다. 팀 메모의 조회·작성·답글·수정 제안·AI 요청은 회사 Microsoft Entra 계정으로 인증한다. Sites의 ChatGPT 로그인과 별도로 팀 API가 Microsoft access token을 검사한다. 클라이언트 비밀 키는 사용하지 않는 SPA의 authorization code + PKCE 방식이다.

## 앱 등록

회사 Entra 앱 등록 권한이 있는 사람에게 다음 설정을 요청한다.

1. [Entra 관리 센터](https://entra.microsoft.com/) → **앱 등록 → 새 등록**에서 이름을 `VLIW 교재 팀 협업`으로 정한다.
2. 지원되는 계정 유형은 **이 조직 디렉터리의 계정만**으로 설정한다.
3. 플랫폼은 **단일 페이지 애플리케이션(SPA)**, 리디렉션 URI는 다음 두 개다.
   - 운영: `https://vliw-compiler-book.moonlitwhale2.chatgpt.site/auth/redirect.html`
   - 로컬 검증: `http://localhost:9160/auth/redirect.html`
4. 개요에서 **디렉터리(테넌트) ID**와 **애플리케이션(클라이언트) ID**를 기록한다. 두 ID는 비밀 키가 아니다.
5. **API 표시 → 애플리케이션 ID URI**를 `api://<클라이언트 ID>`로 정하고 `access_as_user`라는 위임 범위를 추가한다. 관리자가 동의하도록 설정하고, 표시 이름은 `교재에 메모와 수정안 남기기`로 정한다.
6. **API 권한 → 내 API**에서 방금 등록한 API의 `access_as_user` 위임 권한을 추가한다. 회사 정책에 따라 관리자 동의를 부여한다.
7. 앱 매니페스트의 `api.requestedAccessTokenVersion`을 **2**로 지정한다. API는 v2 토큰의 GUID audience를 검사한다.
8. 필요하면 엔터프라이즈 애플리케이션에서 사용자 할당을 요구하고 참가할 팀원을 할당한다. 게스트 계정 허용 여부도 회사 정책에 맞춰 정한다.

앱 암호나 인증서를 생성할 필요는 없다. Graph의 메일·파일 읽기 권한도 필요하지 않다.

## 운영 환경 변수

Sites의 서버 환경 변수에 다음을 연결한다. 키 이름만 저장소에 남기고 실제 값은 원본에 커밋하지 않는다.

| 이름 | 값 |
|---|---|
| `MS_TENANT_ID` | 회사 디렉터리 ID |
| `MS_CLIENT_ID` | 위 앱의 클라이언트 ID |
| `MS_API_AUDIENCE` | 위와 같은 클라이언트 ID |
| `MS_API_SCOPE` | `api://<클라이언트 ID>/access_as_user` |
| `REVIEWER_IDS` | 수정안 채택·해결 권한을 줄 사용자의 Entra 개체 ID를 쉼표로 연결 |

개체 ID는 Entra의 **사용자 → 대상 사용자 → 개요 → 개체 ID**에서 확인한다. 사용자 이름이나 이메일로 검토자를 판정하지 않는다. 댓글 작성자는 인증 토큰의 회사 ID와 개체 ID 조합으로 식별한다.

연결 후 회사 계정으로 로그인하고 메모·답글·제안을 각각 작성한다. 다른 회사 계정과 변조·만료 토큰은 거부되는지 확인한다. 일반 구성원은 제안을 채택할 수 없고 지정한 검토자만 채택할 수 있어야 한다.

## 공식 근거

- [단일 테넌트 계정 범위](https://learn.microsoft.com/en-us/entra/identity-platform/single-and-multi-tenant-apps)
- [웹 API의 위임 범위 설정](https://learn.microsoft.com/en-us/entra/identity-platform/quickstart-configure-app-expose-web-apis)
- [MSAL Browser 초기화](https://learn.microsoft.com/en-us/entra/msal/javascript/browser/initialization)
- [MSAL v5 리디렉션 브리지](https://learn.microsoft.com/en-us/entra/msal/javascript/browser/v4-migration)
