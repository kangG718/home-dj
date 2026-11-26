"""서울의 현재 조건으로 첫 곡을 고르거나, 시험 날짜로 같은 선곡을 재현한다."""

import argparse
import json
import webbrowser
from datetime import date
from pathlib import Path
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from selection_context import WEATHER_CATEGORIES, current_context, demo_context, season_for


# Korean words used in the catalogue descriptions for common COCO labels.
DESCRIPTION_WORDS = {
    "book": ("책을", "책이", "책과", "독서"), "cell phone": ("휴대폰", "스마트폰"),
    "laptop": ("노트북",), "keyboard": ("키보드",), "bowl": ("그릇",),
    "spoon": ("숟가락", "스푼"), "fork": ("포크로",), "dining table": ("식탁",),
    "cup": ("찻잔", "머그", "컵"),
    "tv": ("TV", "텔레비전"), "remote": ("리모컨",), "couch": ("소파",),
}


def eligible_playlists(context, catalog):
    # Missing weather permits only tracks registered for every possible sky.
    skies = (context.weather_category,) if context.weather_category else WEATHER_CATEGORIES
    categories = [{"period": context.period, "season": season_for(context.moment), "weather": sky}
                  for sky in skies]

    def fits(item, category):
        extra = item.get("also_fits", {})
        return item["category"] == category or all(value in extra.get(key, ()) for key, value in category.items())

    return {name: item for name, item in catalog.items() if all(fits(item, c) for c in categories)}


def representative(context, matches):
    category = {"period": context.period, "season": season_for(context.moment),
                "weather": context.weather_category}
    return next((item for item in matches.values() if item["category"] == category), None)


def select_playlist(context, catalog, objects=None):
    eligible = eligible_playlists(context, catalog)
    if not eligible:
        raise ValueError("현재 시간대·계절·날씨 조합에 등록된 후보가 없습니다.")
    primary = representative(context, eligible)
    print(f"{context.period} × {season_for(context.moment)} × {context.weather_category or '날씨 미확인'} | "
          f"등록 {len(catalog)}개 → 조합 후보 {len(eligible)}개 | {', '.join(eligible)}", flush=True)
    observed = sorted(set(objects or ()))
    if objects is None:
        scene = "첫 재생이다. 사진이 없으므로 활동을 가정하지 않는다."
    else:
        scene = f"사진에서 YOLO가 검출한 객체: {', '.join(observed) or '없음'}."
    # A person, cup or phone alone provides little evidence of an activity.
    scores = {}
    for name, item in eligible.items():
        mentioned = {obj for obj in observed if any(
            word in item["description"] for word in DESCRIPTION_WORDS.get(obj, (obj,))
        )}
        scores[name] = len(mentioned) if mentioned - {"person", "cup", "cell phone"} else 0
    highest = max(scores.values())
    if highest:
        eligible = {name: item for name, item in eligible.items() if scores[name] == highest}
    elif primary:
        eligible = {primary["name"]: primary}
    # The model chooses its supporting sentence from the selected track's own description.
    sentences = {name: item["description"].rstrip(".").split(". ") for name, item in eligible.items()}
    candidates = "\n".join(
        f"- {name} | "
        + " ".join(f"[{i}] {sentence}." for i, sentence in enumerate(sentences[name], 1))
        for name in eligible
    )
    prompt = (
        "다음은 집에서 들을 음악 후보와 각 설명이다.\n"
        f"{candidates}\n\n지금 확인된 사실: {context}. {scene}\n"
        "위 후보들은 모두 현재 조합에 등록되어 있다. 사진 속 사물과 설명 속 활동이 가장 잘 맞는 곡을 골라라. "
        "객체는 활동의 단서다. 사진에 없는 행동이나 정보는 상상하지 마라. "
        "동률이면 설명에 적힌 분위기와 악기 구성을 보고 결정해라. "
        "name에는 선택한 후보의 정확한 이름을 써라. 그 후보의 설명에서 현재 조건에 "
        "가장 어울리는 문장 하나를 골라 evidence_number에 대괄호 속 번호를 써라."
    )
    payload = {
        "model": "qwen2.5:3b", "stream": False,
        "messages": [{"role": "user", "content": prompt}],
        "format": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "enum": list(eligible)},
                "evidence_number": {"type": "integer", "minimum": 1,
                                    "maximum": max(len(parts) for parts in sentences.values())},
            },
            "required": ["name", "evidence_number"],
        },
        "options": {"temperature": 0, "seed": 2613, "num_predict": 180},
    }
    request = Request(
        "http://127.0.0.1:11434/api/chat", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with build_opener(ProxyHandler({})).open(request, timeout=180) as response:
        choice = json.loads(json.load(response)["message"]["content"])
    name = choice["name"]
    item = eligible[name]
    number = choice["evidence_number"]
    if type(number) is not int or not 1 <= number <= len(sentences[name]):
        raise ValueError("선택한 플리에 해당 근거 문장이 없습니다.")
    return item, f"선곡 근거(등록 설명): {sentences[name][number - 1]}."


def select_first_playlist(context, catalog):
    return select_playlist(context, catalog)


def open_first_selection(context, catalog, default_id):
    try:
        item, reason = select_first_playlist(context, catalog)
    except (URLError, TimeoutError, KeyError, ValueError) as error:
        eligible = eligible_playlists(context, catalog)
        item = representative(context, eligible) or next(
            (entry for entry in eligible.values() if entry["id"] == default_id), None)
        if item is None:
            print(f"현재 조건에 맞는 기본 후보가 없어 재생을 건너뜁니다. ({error})", flush=True)
            return 1
        reason = f"선곡 실패로 기본 후보 사용 ({error})"
    print(f"{item['id']}번 {item['name']} | {reason}", flush=True)
    url = item["url"]
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc != "www.youtube.com" or parts.path != "/watch" or not parse_qs(parts.query).get("v"):
        raise ValueError("선택된 후보에 올바른 유튜브 영상 링크가 없습니다.")
    if not webbrowser.open(url, new=2):
        print("브라우저가 열기 요청을 받지 못했습니다.", flush=True)
        return 1
    print("등록된 유튜브 링크 열기를 요청했습니다. 스피커 출력을 확인해 주세요.", flush=True)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--context", action="store_true", help="현재 서울 시각·날씨만 확인")
    mode.add_argument("--now", action="store_true", help="현재 서울 시각·날씨로 첫 곡 재생")
    mode.add_argument("--play", type=date.fromisoformat, metavar="YYYY-MM-DD",
                      help="지정한 시험 날짜의 저녁 선곡 1건을 기본 브라우저에서 열기")
    mode.add_argument("--photo", type=Path, metavar="사진", help="사진 속 객체와 현재 조건으로 추천만 확인")
    parser.add_argument("--weights", type=Path, default=Path(__file__).parent / "Edge_System" / "yolov5s.pt",
                        help="사진 검사에 사용할 로컬 YOLOv5 가중치 경로")
    args = parser.parse_args()
    if args.context:
        print(f"Home DJ 2613 | 현재 입력 | {current_context()}", flush=True)
        return 0
    source = Path(__file__).with_name("playlists.json")
    settings = json.loads(source.read_text(encoding="utf-8"))
    entries = settings["playlists"]
    catalog = {item["name"]: item for item in entries}
    if len(catalog) != len(entries):
        raise ValueError("후보 이름이 중복되어 번호를 결정할 수 없습니다.")
    if args.photo is not None:
        from photo_objects import detect_photo_objects
        context = current_context()
        try:
            objects = detect_photo_objects(args.photo, args.weights)
            print(f"Home DJ 2613 | {context} | 사진 객체: {', '.join(objects) or '없음'}", flush=True)
            item, reason = select_playlist(context, catalog, objects)
        except (OSError, RuntimeError, ValueError, KeyError) as error:
            print(f"사진 추천을 확인할 수 없습니다. {error}", flush=True)
            return 1
        print(f"추천 {item['id']}번 {item['name']} | {reason}", flush=True)
        return 0
    if args.now or args.play is not None:
        context = current_context() if args.now else demo_context(args.play)
        label = "현재 입력" if args.now else "시험 입력"
        print(f"Home DJ 2613 | {label} | {context} | 첫 선곡 중…", flush=True)
        return open_first_selection(context, catalog, settings["default_playlist_id"])
    cases = [(date(2026, 8, 8), 9), (date(2026, 12, 12), 10)]
    passed = 0
    print(f"Home DJ 2613 | 서울 · 토요일 19:00 · 맑음 · 취향 기록 없음 | 후보 {len(catalog)}개", flush=True)
    for day, expected_id in cases:
        try:
            item, reason = select_first_playlist(demo_context(day), catalog)
        except (URLError, TimeoutError, KeyError, ValueError) as error:
            print(f"{day} → 시험 실패 | {error}", flush=True)
            continue
        print(f"{day} → {item['id']}번 {item['name']} | {reason}", flush=True)
        passed += item["id"] == expected_id
    print(f"기대 번호 일치 {passed}/{len(cases)}")
    return 0 if passed == len(cases) else 1


if __name__ == "__main__":
    raise SystemExit(main())
