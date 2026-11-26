"""첫 선곡과 사진 점검이 공유하는 날씨 분류와 후보 목록을 검사한다."""

import json
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from io import BytesIO, StringIO
from itertools import product
from pathlib import Path
from unittest.mock import patch

from check_first_selection import eligible_playlists, select_playlist
from selection_context import SEOUL, SelectionContext


SEASONS = {"봄": 4, "여름": 8, "가을": 10, "겨울": 12}
PERIODS = {"오전": 8, "오후": 15, "저녁": 19}
WEATHER = {"화창": 0, "흐림": 3, "비": 63}


def context(season, period, weather):
    moment = datetime(2026, SEASONS[season], 12, PERIODS[period], tzinfo=SEOUL)
    return SelectionContext(moment, weather, WEATHER[weather])


class PlaylistCategoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).with_name("playlists.json")
        cls.items = json.loads(path.read_text(encoding="utf-8"))["playlists"]
        cls.catalog = {item["name"]: item for item in cls.items}

    def test_catalog_has_distinct_recordings_and_every_cell_has_choices(self):
        for field in ("name", "id", "url"):
            self.assertEqual(len({item[field] for item in self.items}), len(self.items), field)
        for season, period, weather in product(SEASONS, PERIODS, WEATHER):
            with self.subTest(season=season, period=period, weather=weather):
                cell = {"season": season, "period": period, "weather": weather}
                primary = {item["name"] for item in self.items if item.get("category") == cell}
                self.assertTrue(primary, "이 조합을 대표하는 플리가 필요합니다.")
                choices = eligible_playlists(context(season, period, weather), self.catalog)
                self.assertGreaterEqual(len(choices), 2)
                # Also include tracks explicitly listed for all three values in this cell.
                additional = {item["name"] for item in self.items if item.get("also_fits")
                              and all(value in item["also_fits"][key] for key, value in cell.items())}
                self.assertEqual(set(choices), primary | additional)

    def test_weather_mapping(self):
        groups = {"화창": (0, 1), "흐림": (2, 3, 45, 48, 71, 73, 75, 77, 85, 86),
                  "비": (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99),
                  None: (None, -1)}
        moment = datetime(2026, 12, 12, 19, tzinfo=SEOUL)
        for expected, codes in groups.items():
            for code in codes:
                with self.subTest(code=code):
                    self.assertEqual(SelectionContext(moment, "", code).weather_category, expected)

    def test_period_boundaries_cover_late_night_and_early_morning(self):
        times = {0: "저녁", 4: "저녁", 5: "오전", 11: "오전", 12: "오후",
                 17: "오후", 18: "저녁", 22: "저녁", 23: "저녁"}
        for hour, expected in times.items():
            moment = datetime(2026, 12, 12, hour, tzinfo=SEOUL)
            with self.subTest(hour=hour):
                self.assertEqual(SelectionContext(moment, "").period, expected)

    def test_existing_demo_tracks_fit_clear_evenings(self):
        for season, required in (("여름", {9}), ("겨울", {2, 3, 4, 5, 10})):
            with self.subTest(season=season):
                choices = eligible_playlists(context(season, "저녁", "화창"), self.catalog)
                self.assertTrue(required.issubset({item["id"] for item in choices.values()}))

    def test_photo_changes_choices_within_the_same_cell(self):
        winter = context("겨울", "저녁", "화창")
        for objects, expected in ((None, {"겨울 저녁 재즈"}), ([], {"겨울 저녁 재즈"}),
                                  (["person", "bus", "cell phone"], {"겨울 저녁 재즈"}),
                                  (["book", "cell phone"], {"집중 피아노", "집중 로파이"}),
                                  (["bowl", "spoon"], {"브런치 어쿠스틱"}),
                                  (["tv", "remote"], {"휴식 기타"})):
            with self.subTest(objects=objects), patch("check_first_selection.build_opener") as factory:
                chosen = sorted(expected)[0]
                reply = json.dumps({"name": chosen, "evidence_number": 1})
                opener = factory.return_value
                opener.open.return_value = BytesIO(json.dumps({"message": {"content": reply}}).encode())
                with redirect_stdout(StringIO()):
                    item, _ = select_playlist(winter, self.catalog, objects)
                payload = json.loads(opener.open.call_args.args[0].data)
                self.assertEqual(item["name"], chosen)
                self.assertEqual(set(payload["format"]["properties"]["name"]["enum"]), expected)
                if objects:
                    prompt = payload["messages"][0]["content"]
                    for label in objects:
                        self.assertIn(label, prompt)

    def test_unknown_weather_only_keeps_tracks_that_fit_every_sky(self):
        noon = context("가을", "오후", "화창")
        uncertain = SelectionContext(noon.moment, "날씨 정보 없음")
        choices = [set(eligible_playlists(context("가을", "오후", sky), self.catalog)) for sky in WEATHER]
        self.assertEqual(set(eligible_playlists(uncertain, self.catalog)), set.intersection(*choices))


if __name__ == "__main__":
    unittest.main()
