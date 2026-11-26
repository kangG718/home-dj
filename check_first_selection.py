"""저녁의 첫 선곡을 비교하거나 시험 날짜 한 건의 등록 영상을 브라우저에서 연다."""

import argparse
import json
import webbrowser
from datetime import date
from pathlib import Path
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import ProxyHandler, Request, build_opener


def season_for(day):
    if 3 <= day.month <= 5:
        return "봄"
    if 6 <= day.month <= 8:
        return "여름"
    if 9 <= day.month <= 11:
        return "가을"
    return "겨울"


def select_for_evening(day, catalog):
    candidates = "\n".join(f"- {name} | {item['description']}" for name, item in catalog.items())
    weekday = "월화수목금토일"[day.weekday()]
    context = (
        f"서울, {day:%Y-%m-%d} {weekday}요일, {season_for(day)}, 저녁 19:00, 맑음. "
        "처음 켰으며 활동 관측과 취향 기록은 없다."
    )
    prompt = (
        "다음은 집에서 들을 음악 후보와 각 설명이다.\n"
        f"{candidates}\n\n지금 확인된 사실: {context}\n"
        "이 사실에 가장 구체적으로 어울리는 후보 하나를 골라라. "
        "관측하지 않은 공부, 식사 등의 활동을 가정하지 마라. "
        "name에 후보의 정확한 이름을 쓰고, reason에는 선택에 사용한 사실과 그 음악이 "
        "어울리는 이유를 한국어 한 문장으로 써라."
    )
    payload = {
        "model": "qwen2.5:3b", "stream": False,
        "messages": [{"role": "user", "content": prompt}],
        "format": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "enum": list(catalog)},
                "reason": {"type": "string"},
            },
            "required": ["name", "reason"],
        },
        "options": {"temperature": 0, "seed": 2613, "num_predict": 180},
    }
    request = Request(
        "http://127.0.0.1:11434/api/chat", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with build_opener(ProxyHandler({})).open(request, timeout=180) as response:
        choice = json.loads(json.load(response)["message"]["content"])
    item = catalog[choice["name"]]
    reason = choice["reason"].strip()
    if not reason or any(name in reason for name in catalog if name != item["name"]):
        raise ValueError("선곡 근거가 비었거나 다른 후보를 언급함: " + reason)
    return item, reason


def open_evening_selection(day, catalog, default_id):
    print(f"Home DJ 2613 | 시험 날짜 {day} · 서울 19:00 · 맑음 | 첫 선곡 중…", flush=True)
    try:
        item, reason = select_for_evening(day, catalog)
    except (URLError, TimeoutError, KeyError, ValueError) as error:
        item = next((entry for entry in catalog.values() if entry["id"] == default_id), None)
        if item is None:
            raise ValueError("목록에서 기본 후보를 찾을 수 없습니다.") from error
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
    parser.add_argument("--play", type=date.fromisoformat, metavar="YYYY-MM-DD",
                        help="지정한 시험 날짜의 저녁 선곡 1건을 기본 브라우저에서 열기")
    args = parser.parse_args()
    source = Path(__file__).with_name("playlists.json")
    settings = json.loads(source.read_text(encoding="utf-8"))
    entries = settings["playlists"]
    catalog = {item["name"]: item for item in entries}
    if len(catalog) != len(entries):
        raise ValueError("후보 이름이 중복되어 번호를 결정할 수 없습니다.")
    if args.play is not None:
        return open_evening_selection(args.play, catalog, settings["default_playlist_id"])
    cases = [(date(2026, 8, 8), 9), (date(2026, 12, 12), 10)]
    passed = 0
    print(f"Home DJ 2613 | 서울 · 토요일 19:00 · 맑음 · 취향 기록 없음 | 후보 {len(catalog)}개", flush=True)
    for day, expected_id in cases:
        try:
            item, reason = select_for_evening(day, catalog)
        except (URLError, TimeoutError, KeyError, ValueError) as error:
            print(f"{day} → 시험 실패 | {error}", flush=True)
            continue
        print(f"{day} → {item['id']}번 {item['name']} | {reason}", flush=True)
        passed += item["id"] == expected_id
    print(f"기대 번호 일치 {passed}/{len(cases)}")
    return 0 if passed == len(cases) else 1


if __name__ == "__main__":
    raise SystemExit(main())
