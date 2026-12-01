# alskit

**저장된 에이블톤 라이브 세트(.als)를 명령 한 줄로 정리합니다. Claude Code에 말로 시켜도 됩니다.**

![alskit 개요](demo/overview.png)

![데모](demo/demo.gif)

| 명령 | 하는 일 |
|---|---|
| `alskit stems build` | 스템 폴더 → 새 라이브 세트. 템포(지정·파일명·자동 검출), 첫 다운비트를 마디에 맞춤, 무음 구간 삭제, 무음 스템 삭제, 킥·스네어·클랩은 타격마다 클립으로 분리(페이드 없음). |
| `alskit stems run` | 이미 스템이 올라간 세트의 무음 정리. |
| `alskit stem-export` | *Export All Individual Tracks* 준비: 그룹을 풀면서 그룹 게인과 이펙트 체인을 각 트랙에 복사하고(버스 컴프·새츄레이션은 합산 결과가 달라 표시함), 보컬은 Raw로, 트랙명을 스템 파일명으로, 내보낼 범위 지정. |
| `alskit mix` | 믹싱 전 정리: 죽은 트랙 삭제, 폴더 그룹 해제, 실제 버스는 유지, 보컬 / 킥 / 베이스 / 드럼 / 악기 / FX 순으로 정렬해 킥과 베이스를 나란히. |
| `alskit voice` | 보컬의 코러스·리버브를 지우거나(`--lead`, `--dereverb`) 원하는 보이스 변환기(RVC 등 파일을 받아 파일을 쓰는 도구)로 바꿔 트랙 복사본에 클립 단위로 넣음. 위치·편집·워프·페이드·컴프가 그대로 유지되고 원본은 A/B용으로 꺼짐. |
| `alskit relink` | 누락 샘플을 로컬 폴더나 NAS(SSH)에서 찾아 프로젝트로 복사하고 경로를 고침. |
| `alskit doctor` | 환경 점검. |

`stems`·`stem-export`·`mix`는 **새 파일**(`Song STEM.als`, `Song mix.als`, `Song CLEAN.als`)만 만들고 덮어쓰지 않습니다. `relink`만 예외로 세트를 직접 고치며, 고치기 전에 `Backup/pre-relink_<시각>/`에 원본을 복사합니다. 샘플은 복사만 하고 옮기거나 지우지 않습니다.

## 처음 설정

설치 후 `alskit doctor`를 한 번 실행하기 전까지는 플러그인이 세션 시작 때 클로드에게 설정 점검을 제안하라고 알려 줍니다. 직접 실행해도 됩니다. 기능별로 무엇이 준비됐고 무엇이 필요한지 보여 줍니다.

- `stems`·`voice`용 오디오 패키지: [uv](https://docs.astral.sh/uv/)가 있으면 자동, 없으면 `pip install "alskit[audio]"`.
- `voice`용 보이스 변환기: 파일 하나를 읽어 같은 길이의 파일을 쓰는 명령이면 됩니다. `alskit voice setup --cmd '변환기 ... {in} ... {out}'`으로 한 번 저장합니다(`{voice}`·`{pitch}` 선택).
- 열린 세트 조작·구간 렌더: Live MCP 서버(ableton-mcp 또는 Producer Pal).

## 설치

Claude Code 플러그인(권장):
```
/plugin marketplace add gyujeongion/alskit
/plugin install alskit@alskit
```
설치 후 "이 스템 폴더로 세트 만들어줘", "믹싱할 거니까 Song.als 정리해놔", "스템 뽑게 정리해줘", "미싱 파일 12개 떴어", "리드 보컬을 내 RVC 모델로 바꿔서 같은 위치에 넣어줘"처럼 말하면 됩니다. `stems`·`voice`는 numpy·soundfile·librosa가 필요하며 [uv](https://docs.astral.sh/uv/)가 있으면 자동으로 받습니다. 나머지는 Python 3.9+만 있으면 됩니다.

명령줄 도구:
```bash
pipx install "alskit[audio] @ git+https://github.com/gyujeongion/alskit"
alskit doctor
```

사용 전 라이브에서 저장하세요. 도구는 디스크에 저장된 마지막 상태를 읽습니다.

자세한 동작 원리·한계·호환성은 [영문 README](README.md)를 참고하세요.

MIT 라이선스. Ableton AG와 무관한 비공식 도구입니다.
