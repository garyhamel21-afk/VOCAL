# VOCAL 프로젝트 메모

## 구성
- `index.html`: 브라우저 단일 파일 노래방 (v2, 2026-11-29 재작성). 사용법은 `README.md`.
  - 사용자는 파일을 더블클릭(file://)해서 쓴다. 외부 파일을 불러오는 구조로 바꾸지 않는다.
  - `<script id="stlib">`: 내장 SoundTouchJS(한 줄, 14KB). 오디오 스레드에도 이 텍스트를 그대로 넘기므로 id와 내용을 건드리지 않는다.
  - `/*CORE-BEGIN*/ … /*CORE-END*/`: 엔진 계산부(`makeCore`). AudioWorklet과 ScriptProcessor 대체 경로가 같이 쓴다. 문자열로 바꿔 넘기므로 바깥 변수를 참조하면 안 된다.
  - file://에서는 Blob 주소의 워크릿이 막혀서 data: 주소로 다시 시도한다(2026-11-29 헤드리스 크롬으로 확인). 이 재시도를 지우지 않는다.
  - 가사 본문 형식: `@m:ss.xx`(줄 시작), `<m:ss.xx>`(어절 시각·줄 끝), `[코드]`, `# 구간`, 시각만 있는 빈 줄(간주). `parseLine`/`serLine`이 왕복한다.
  - 녹음(2026-11-29 추가): 같은 워크릿 모듈의 `vocal-rec`가 마이크 샘플을 오디오 시계 프레임과 함께 넘기고, `Engine.startAt`이 반주 첫 소리의 프레임(F0)을 알려 준다. 목소리 위치 = Fm − F0 − 녹음 지연. 믹스용 반주는 `renderBacking`이 같은 `makeCore`로 다시 만든다(녹음 때 나간 소리와 같아야 하므로 Core의 결정성을 깨지 않는다).
  - 목소리 크기 자동 맞춤(2026-12-10 추가): `vocalNorm`이 노래하는 구간의 목소리 세기를 반주 세기에 맞추는 배율(`take.norm`, 0.5~40배)을 구하고 `tkOpts().v`에 곱한다. 목소리 경로 끝의 WaveShaper(`softClip`)가 0.6 위만 눌러 0.98을 넘지 않게 한다. 사용자의 UFO Mini는 윈도우 입력 볼륨이 52%(+3dB, 범위 −8~+20dB)라 작게 녹음되던 것이 발단.
  - 보컬 제거(2026-11-30 추가): `/*CUT-BEGIN*/ … /*CUT-END*/`의 `centerCutCore`가 "빼야 할 가운데 소리"를 돌려준다. `origBuf`(원곡)·`cutBuf`(반주)·`audioBuf`(지금 엔진에 실린 것)를 구분한다. 녹음 믹스와 길이 계산은 `audioBuf`, 코드 추출은 `origBuf`. DSP 방식이라 실제 음반에서는 목소리 대역 가운데 성분이 6~8dB 주는 정도(사용자 FLAC 1곡 측정).
  - AI 분리(2026-11-30 추가): 앱의 [✨ AI 분리]가 `http://127.0.0.1:8770`의 도우미(`tools/sep_server.py`, Demucs htdemucs)에 음원을 보내고 반주 FLAC을 받아 `song.inst`에 저장한다. `makeCutBuf`는 `song.inst`가 있으면 그것을(`alignToOrig`로 원곡과 정렬), 없으면 DSP를 쓴다. 도우미는 `AI분리_시작.bat`으로 켠다. 환경은 `.sep/`(venv + 모델, 약 800MB, git 제외)이고 `tools/setup_ai.bat`으로 다시 만들 수 있다. 프로토콜: `GET /ping`, `POST /separate`(음원 바이트) → `{id}`, `GET /status?id`, `GET /result?id`. 출처는 `null`(file://)과 localhost만 허용.
  - 곡 데이터는 IndexedDB `vocaldb/songs` (v1과 같은 저장소). 필드를 바꿀 때는 기존 곡이 깨지지 않게 한다.
- `recording/`: INFRASONIC UFO Mini 마이크로 노래를 녹음해 유튜브에 올리는 작업 공간. 순서는 `recording/README.md`.
  - `01_MR` → `02_녹음` → `03_믹스` → `04_영상` 순으로 파일이 흐른다.
  - `recording/make_video.ps1`: 커버 이미지 + 음원 → 업로드용 MP4 (ffmpeg).
- `push.bat`: 사용자가 직접 실행하는 GitHub 업로드 스크립트. 원격은 github.com/garyhamel21-afk/VOCAL.

## 검증 방법
- 화면: 미리보기 설정 `vocal`(포트 8766, `.claude/launch.json`). 미리보기 창이 숨겨져 있으면 화면 갱신(rAF)이 멈추니 `frame(performance.now())`를 직접 불러 상태를 본다.
- 엔진 시계: Node로 `makeCore`를 꺼내 클릭음 위치를 대조한다(키·템포를 바꿔도 오차 50ms 이내가 기준).
- 녹음 정렬: 헤드리스 크롬에서 `getUserMedia`를 엔진 출력의 MediaStreamDestination으로 바꿔 끼우는 루프백으로 잰다. 다시 만든 반주와 녹음의 상관이 1.0, 지연은 `calibrateLatency` 값과 같아야 한다(루프백 경로 자체가 열 때마다 ±10ms 흔들림). 실제 권한 경로는 `--use-fake-device-for-media-stream --use-fake-ui-for-media-stream`로 file://에서 확인.
- 보컬 제거: Node로 `fftRadix2`와 `centerCutCore`를 꺼내, 가운데 보컬 + 좌우 악기 합성 믹스에서 보컬·악기·베이스가 각각 몇 dB 남는지 잰다.
- AI 분리: 도우미를 켜고 `curl --data-binary @곡 http://127.0.0.1:8770/separate` → `/status` → `/result`로 확인한다. 앱 연동은 헤드리스 크롬(file://)에서 예시곡으로 [✨ AI 분리]를 눌러 `song.inst`와 `vocalMode==='cut'`을 본다. 한글 이름 배치 파일은 Git Bash의 `cmd //c`로는 이름이 깨지므로 PowerShell에서 `& cmd /c "…\AI분리_시작.bat"`으로 실행한다. 시험이 끝나면 8770 포트의 프로세스를 끈다.
- Bash 도구의 heredoc 안에서는 역슬래시 두 개(`\\`)가 하나로 줄어든다. 윈도우 경로가 든 파일(.bat 등)은 Write 도구로 쓴다.
- `?engine=sp`를 붙이면 ScriptProcessor 대체 경로를 강제로 쓴다.

## 규칙
- 음원·영상·Audacity 프로젝트 파일은 GitHub에 올리지 않는다 (`.gitignore`가 확장자로 막는다). 사용자가 폴더에 넣어 둔 음원은 읽기만 하고 옮기거나 지우지 않는다. README와 스크립트만 올라간다.
- 커밋·푸시는 사용자가 `push.bat`으로 한다. 요청 없이 커밋하지 않는다.
- Audacity 등 프로그램 설치는 사용자 터미널 탭에서 한다 (도구 셸은 샌드박스).
