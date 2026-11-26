"""서울의 현재 조건으로 첫 곡을 고르거나, 시험 날짜로 같은 선곡을 재현한다."""

import argparse
import json
import webbrowser
from datetime import date
from pathlib import Path
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from selection_context import current_context, demo_context, season_for


def eligible_playlists(context, catalog):
    facts = {"seasons": season_for(context.moment), "time_periods": context.period,
             "weather": context.rain_category}
    eligible = {}
    for name, item in catalog.items():
        for field, actual in facts.items():
            allowed = item.get(field, ["전체"])
            if "전체" not in allowed and actual not in allowed:
                break
        else:
            eligible[name] = item
    return eligible


def select_first_playlist(context, catalog):
    matches = eligible_playlists(context, catalog)
    if not matches:
        raise ValueError("현재 조건에 맞는 첫 선곡 후보가 없습니다.")
    # At startup we have calendar and weather data, but no activity observations.
    contextual = {
        name: item for name, item in matches.items()
        if any("전체" not in item.get(field, ["전체"]) for field in ("seasons", "time_periods", "weather"))
    }
    eligible = contextual or matches
    print(f"등록 {len(catalog)}개 → 조건 일치 {len(matches)}개 → 첫 선곡 후보 {len(eligible)}개 | "
          f"{', '.join(eligible)}", flush=True)
    # The model chooses its supporting sentence from the selected track's own description.
    sentences = {name: item["description"].rstrip(".").split(". ") for name, item in eligible.items()}
    candidates = "\n".join(
        f"- {name} | 계절: {', '.join(item.get('seasons', ['전체']))} | "
        f"시간대: {', '.join(item.get('time_periods', ['전체']))} | "
        f"날씨: {', '.join(item.get('weather', ['전체']))} | "
        + " ".join(f"[{i}] {sentence}." for i, sentence in enumerate(sentences[name], 1))
        for name, item in eligible.items()
    )
    prompt = (
        "다음은 집에서 들을 음악 후보와 각 설명이다.\n"
        f"{candidates}\n\n지금 확인된 사실: {context}. 처음 켰으며 활동 관측과 취향 기록은 없다.\n"
        "이 사실에 가장 구체적으로 어울리는 후보 하나를 골라라. "
        "시각과 시간대는 확정된 값이다. 날씨를 보고 시간대를 다시 추측하지 마라. "
        "입력과 등록 조건이 구체적으로 일치하는 후보를 우선 고려해라. "
        "그런 후보가 없으면 현재 시간대의 일반 배경음악을 골라라. "
        "공부나 식사 같은 활동은 관측되지 않았다. 이를 선곡 근거로 쓰지 마라. "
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


def open_first_selection(context, catalog, default_id):
    try:
        item, reason = select_first_playlist(context, catalog)
    except (URLError, TimeoutError, KeyError, ValueError) as error:
        eligible = eligible_playlists(context, catalog)
        item = next((entry for entry in eligible.values() if entry["id"] == default_id), None)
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
