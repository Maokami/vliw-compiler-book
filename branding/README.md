# 달빛 도서관의 고래 사서

VLIW Compiler Book의 제안 로고. 짙은 남색 고래가 노란 책을 읽고, 보라색 꼬리가 위로 휘는 작은 도서관 사서 캐릭터다. 원형 아바타에서도 책과 표정이 남도록 단순한 형태를 사용했다.

- `vliw-whale-librarian-upload.jpg`: 권장 GitHub 업로드용, 512×512, 18,613 bytes. 같은 그림을 축소하고 JPEG로 저장해 용량 제한에 여유를 두었다.
- `vliw-whale-librarian.png`: 큰 PNG, 1254×1254, 850,246 bytes.
- `vliw-whale-librarian-original.png`: 내장 이미지 생성 도구의 원본 PNG.
- 큰 PNG는 원본의 IDAT 압축만 다시 했다. 압축 해제한 모든 scanline bytes와 다른 chunk bytes를 보존했다. 이 PNG의 배치·색상·크기는 수정하지 않았다.
- 앱 배지나 교재 화면에는 아직 연결하지 않았다. 로고 변경은 인증 권한이나 서버 설정과 별개다.

GitHub의 [OAuth App 배지 안내](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/creating-a-custom-badge-for-your-oauth-app)는 1 MB 미만의 PNG/JPG/GIF를 요구한다. 앱 설정의 **Upload new logo → Set new application logo → Update application**에서 `vliw-whale-librarian-upload.jpg`를 선택한다. 생성 원본은 1,144,064 bytes이므로 원본 파일 대신 이 업로드용을 선택한다. 배경색을 지정할 때는 `#fbfaf7`을 쓴다.

## 생성 기록

2026-11-13, 내장 `image_gen`으로 생성했다. 최종 프롬프트:

> Use case: logo-brand. Create a NEW original cute mascot logo for the VLIW Compiler Book with the cohesive theme 'the whale librarian of a moonlit library'. One finished square app logo, not a sheet or mockup. Warm solid ivory background #fbfaf7. A small plump DEEP INDIGO whale sitting upright in a three-quarter FRONT view, its two tiny flippers holding and reading a small open BUTTER-YELLOW book close to its belly. Its rounded body makes a compact almost circular silhouette, with a little curling tail peeking upward behind one side in a CRESCENT-MOON shape. Two tiny simple eyes looking peacefully down at the book and one tiny contented mouth. Broad soft curves, pleasantly imperfect handmade geometric proportions, friendly studious personality, sophisticated cute independent bookshop mascot. The book has just two broad tiny indigo horizontal lines on its pages suggesting instructions; no symbols or readable text. Very limited palette: midnight indigo #283253, soft periwinkle #929fe0 accents on flippers and tail, buttery warm yellow #efc76a book, ivory belly and backdrop. Smooth solid flat color fills, bold carefully considered silhouette, generous negative space and 18 percent safe margins, recognizable at 48px, not a sticker sheet. No cargo, no containers, no blocks stacked on its back, no Docker-like side-profile whale, no robot or chip, no glasses, no hat, no floating moon, no stars, no bubbles, no waves, no extra scenery, no lettering, numbers, gradients, texture, grain, shadows, 3D, outer border, watermark. Make it feel like a memorable calm little librarian character, not a generic animal illustration.
