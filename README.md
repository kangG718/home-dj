# Home DJ

Mac에서 날짜·날씨와 카메라에 잡힌 물체로 플레이리스트를 고른다. Django 서버는 사진과 추천을 저장하고, Android 앱은 변경 여부와 반려 의견을 전달한다. 음악은 Mac과 연결된 블루투스 스피커로 재생된다.

서비스와 소스코드 저장소 주소는 [url.txt](./url.txt)에 있다. 사진 블로그 조회에는 로그인이 필요하지 않다. 사진 게시, 추천 응답과 재생 제어에는 Django 계정이 필요하며, Android 앱과 Mac에서 같은 서버·계정을 사용한다. Django 서버를 새로 설치하려면 아래 1절부터 진행한다.

## 저장소 구조

| 시스템 | 구현 위치 |
|---|---|
| Edge · Mac | `Edge_System/`에 맥 실행 코드와 YOLOv5를 모았다. `Edge_System/check_first_selection.py`가 실행 진입점이다. 같은 폴더의 `photo_objects.py`는 촬영·검출, `selection_context.py`와 `playlists.json`은 선곡 입력·후보, `recommendation_publisher.py`는 게시·알림, `recommendation_player.py`와 `recommendation_player.html`, `playback_session.py`는 재생을 담당한다. |
| Service · PythonAnywhere | `Service_System/`에 Django 프로젝트, 사진·추천 API, 관리자 화면과 배포 설정이 있다. |
| Client · Android | `Client_System/`에 Gradle 프로젝트가 있다. 사진 목록, 추천 응답, 푸시 알림 Java 코드는 `app/src/main/java/com/example/photoviewer/`에 있다. |

Git 저장소에는 소스코드와 실행 안내를 포함한다. 제출 폴더에는 위 세 시스템 폴더, `README.md`, `url.txt`, `FinalTerm 보고서.pptx`를 함께 둔다. 보고서는 별도 제출 파일이며 Git에는 올리지 않는다.

## 1. Django 서버

저장소 최상위에서 Python 3.13 환경을 준비한다. 새 설치에서는 아래 명령으로 DB와 관리자 계정을 준비한다.

```sh
cd Service_System
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
if [ ! -s .django-secret-key ]; then
  (umask 077; .venv/bin/python -c 'from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())' > .django-secret-key)
fi
.venv/bin/python manage.py migrate
.venv/bin/python manage.py createsuperuser
.venv/bin/python manage.py collectstatic --noinput
.venv/bin/python manage.py check
```

- PythonAnywhere의 Web 탭에서 `Service_System`을 소스 경로로, 위에서 만든 Python 3.13 가상환경을 가상환경 경로로 설정한다. 연결된 비공개 WSGI 설정에 `deploy/pythonanywhere_wsgi.py` 내용을 적용하고, `DJANGO_PROJECT_PATH`에는 `Service_System`의 절대 경로, `DJANGO_ALLOWED_HOSTS`에는 서비스 호스트명을 설정한다. `DJANGO_SECRET_KEY`를 환경변수로 주거나 위에서 생성한 서버의 `.django-secret-key`를 사용한다. WSGI는 `DJANGO_DEBUG=False`를 적용한다.
- Web 탭의 정적 파일 경로에 `/static/` → `Service_System/staticfiles`, `/media/` → `Service_System/media`의 절대 경로를 등록하고 웹 앱을 다시 불러온다. 기존 배포를 갱신할 때는 `migrate`, `collectstatic --noinput`, `check`를 실행한 뒤 다시 불러온다.
- 서비스 첫 화면은 사진 블로그다. 로그인은 `/api-token-auth/`, 이미지 게시와 조회는 `/api_root/Post/`, 추천 기록은 `/api_root/recommendations/`를 사용한다.
- Mac에서 Django만 확인할 때는 `Service_System`에서 `.venv/bin/python manage.py runserver 127.0.0.1:8000`을 실행한다.

## 2. Android 앱

Android Studio에서 `Client_System`을 열고 Android SDK 37을 준비한다. `Client_System/local.properties`에 기존 `sdk.dir` 줄을 유지하고 `cloudUrl=https://garamkang.pythonanywhere.com`을 별도 줄로 추가한다. 자체 서버를 쓸 경우 이 값을 해당 서버 주소로 바꾼다. 푸시 알림은 Mac 발송 계정과 같은 Firebase 프로젝트에서 `com.example.photoviewer` 앱을 등록한 뒤 `Client_System/app/google-services.json`을 두고 빌드한다.

```sh
cd Client_System
export JAVA_HOME="/Applications/Android Studio.app/Contents/jbr/Contents/Home"
export ANDROID_HOME="$HOME/Library/Android/sdk"
./gradlew :app:assembleDebug
```

디버그 APK는 `app/build/outputs/apk/debug/app-debug.apk`에 생성된다. 앱을 설치한 뒤 클라우드 서버를 선택하고, ‘Home DJ 연결’에서 Mac과 동일한 Django 계정으로 로그인한다. 사진 목록과 추천 응답은 Django에 연결되면 사용할 수 있다. 백그라운드 푸시에는 위 Firebase 설정과 Android 알림 권한, 아래 Mac 발송 키가 필요하다.

## 3. Mac에서 Home DJ 실행

저장소 최상위에서 실행한다. 터미널에 Mac 카메라 접근 권한을 주고, 블루투스 스피커를 시스템 소리 출력으로 선택한다. Mac에 Chrome과 Ollama를 설치한다. Ollama가 실행 중이어야 한다. 직접 `ollama serve`로 시작했다면 해당 터미널은 열어 두고 다른 탭에서 아래 명령을 실행한다.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r Edge_System/requirements.txt -r Edge_System/requirements-fcm.txt
ollama pull qwen2.5:3b
curl --fail --location https://github.com/ultralytics/yolov5/releases/download/v7.0/yolov5s.pt \
  --output Edge_System/yolov5s.pt
```

서비스 접속 값은 터미널에서 입력한다. Firebase 푸시를 시연할 때는 `GOOGLE_APPLICATION_CREDENTIALS`에 같은 Firebase 프로젝트의 발송 권한이 있는 서비스 계정 키 파일 경로를 입력한다. 키 파일은 저장소 밖에 둔다.

```sh
printf 'Django HTTPS 주소: '; IFS= read -r PHOTO_BLOG_HOST
printf 'Django 사용자 이름: '; IFS= read -rs PHOTO_BLOG_USERNAME; printf '\n'
printf 'Django 비밀번호: '; IFS= read -rs PHOTO_BLOG_PASSWORD; printf '\n'
printf 'Firebase 키 파일 절대 경로: '; IFS= read -r GOOGLE_APPLICATION_CREDENTIALS
export PHOTO_BLOG_HOST PHOTO_BLOG_USERNAME PHOTO_BLOG_PASSWORD GOOGLE_APPLICATION_CREDENTIALS
.venv/bin/python -B Edge_System/check_first_selection.py --watch --publish --interval 1800 \
  --weights Edge_System/yolov5s.pt
```

위 명령은 현재 서울 날짜·시각과 조회한 날씨를 사용하고, 촬영 간격은 30분(1,800초)이다. 빠른 시연은 `--interval 1800`만 `--interval 15`로 바꾸면 된다. 현재 정보로 확인할 때는 `--demo-date`를 넣지 않는다.

날짜를 고정한 시나리오를 재현할 때만 `--demo-date 2026-12-12`를 추가한다. 이 옵션은 서울의 겨울 토요일 저녁 7시·맑음 조건을 사용하며 실제 현재 시각·날씨와 다르다. 카메라 촬영·알림·사용자 응답·재생은 실제로 동작한다. 보고서에는 날짜를 고정한 시나리오와 현재 정보로 실행한 단계 연결 증빙이 함께 있다.

`--interval`을 생략하면 코드 기본값은 30초이다. 응답 대기 중에는 추가 촬영·추천을 보류하고, 5분 동안 응답이 없는 추천은 조회 시 종료 처리한다. `Ctrl+C`로 실행을 종료한다. 보유한 YOLOv5 COCO 가중치를 쓸 때는 `--weights`에 해당 `.pt` 경로를 입력한다.

## 4. 필요한 환경변수와 로컬 설정

비밀번호·토큰·키 값은 기록하지 않는다. 다음 이름에 해당하는 값은 실행 환경에서 설정한다.

| 환경변수 | 사용 위치와 용도 |
|---|---|
| `PHOTO_BLOG_HOST` | Mac에서 접속할 Django 서버 주소 |
| `PHOTO_BLOG_USERNAME`, `PHOTO_BLOG_PASSWORD` | 사진 게시·추천·재생 제어에 사용할 Django 계정 |
| `GOOGLE_APPLICATION_CREDENTIALS` | 푸시 발송용 Firebase 서비스 계정 키의 절대 경로. 푸시를 사용하지 않을 때는 생략 가능 |
| `DJANGO_PROJECT_PATH` | PythonAnywhere WSGI에서 사용할 `Service_System` 절대 경로 |
| `DJANGO_ALLOWED_HOSTS` | 배포 서버의 허용 호스트명 |
| `DJANGO_SECRET_KEY` | Django 비밀키. 미설정 시 서버의 `.django-secret-key` 파일을 읽음 |
| `DJANGO_DEBUG` | Django 디버그 설정. 배포 WSGI에서는 꺼짐 |
| `JAVA_HOME`, `ANDROID_HOME` | Android 빌드에 사용할 JDK와 SDK 경로 |

`Client_System/local.properties`의 `sdk.dir`, `cloudUrl`은 환경변수가 아닌 Android 로컬 설정이다. Firebase 앱 설정 파일 `google-services.json`과 발송 키도 각 환경에서 준비한다. 계정 비밀번호·토큰·키 파일, 로컬 DB, 가상환경, 빌드 결과물은 공개 Git 저장소와 제출 소스에서 제외한다.

## 5. 검증 명령과 제출 환경

각 시스템의 준비를 마친 뒤 저장소 최상위에서 실행한다.

```sh
.venv/bin/python -B -m unittest discover -s Edge_System -p test_playlist_categories.py
Service_System/.venv/bin/python Service_System/manage.py test blog
Client_System/gradlew -p Client_System :app:testDebugUnitTest
```

제출용 영상과 캡처에는 PythonAnywhere 서버·실제 촬영·Android 앱에 같은 `Home DJ 2613` 기록이 나타나는 실행을 사용한다. 계정 비밀번호, 토큰, 키 파일, 로컬 환경 설정과 DB는 각 실행 환경에서 관리한다.
