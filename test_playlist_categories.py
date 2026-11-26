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


def select_with_mock(context, catalog, objects=None, *, index=0, name=None, evidence=1):
    """Capture the real model request and respond with one named (or indexed) choice."""
    def reply(request, timeout):
        payload = json.loads(request.data)
        names = payload["format"]["properties"]["name"]["enum"]
        selected = names[index] if name is None else name
        content = json.dumps({"name": selected, "evidence_number": evidence})
        return BytesIO(json.dumps({"message": {"content": content}}).encode())

    with patch("check_first_selection.build_opener") as factory, redirect_stdout(StringIO()):
        opener = factory.return_value
        opener.open.side_effect = reply
        item, reason = select_playlist(context, catalog, objects)
        payload = json.loads(opener.open.call_args.args[0].data)
    names = payload["format"]["properties"]["name"]["enum"]
    prompt = "\n".join(message["content"] for message in payload["messages"])
    return item, reason, names, prompt


class PlaylistCategoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).with_name("playlists.json")
        cls.items = json.loads(path.read_text(encoding="utf-8"))["playlists"]
        cls.catalog = {item["name"]: item for item in cls.items}

    def test_catalog_has_distinct_recordings_and_every_cell_has_choices(self):
        self.assertGreaterEqual(len(self.items), 36)
        for field in ("name", "id", "url"):
            self.assertEqual(len({item[field] for item in self.items}), len(self.items), field)
        cells = {"/".join(cell) for cell in product(SEASONS, PERIODS, WEATHER)}
        for item in self.items:
            with self.subTest(playlist=item["name"]):
                self.assertTrue(item["categories"])
                self.assertLessEqual(set(item["categories"]), cells)
        for season, period, weather in product(SEASONS, PERIODS, WEATHER):
            with self.subTest(season=season, period=period, weather=weather):
                key = f"{season}/{period}/{weather}"
                now = context(season, period, weather)
                choices = eligible_playlists(now, self.catalog)
                self.assertEqual(set(choices), {i["name"] for i in self.items if key in i["categories"]})
                for objects in (None, (), ("person", "cup"), ("book", "cell phone"),
                                ("bowl", "spoon"), ("remote", "tv")):
                    _, _, offered, prompt = select_with_mock(now, self.catalog, objects)
                    self.assertGreaterEqual(len(set(offered)), 2)
                    self.assertLessEqual(set(offered), set(choices))
                    for title in offered:
                        self.assertIn(self.catalog[title]["description"].split(". ")[0], prompt)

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

    def test_model_can_choose_two_different_tracks_in_the_same_cell(self):
        winter = context("겨울", "저녁", "화창")
        for objects in (None, ("person", "cell phone"), ("book", "cell phone")):
            with self.subTest(objects=objects):
                first, _, names, prompt = select_with_mock(winter, self.catalog, objects)
                self.assertGreaterEqual(len(set(names)), 2)
                second, reason, _, _ = select_with_mock(winter, self.catalog, objects, name=names[1])
                self.assertEqual(first["name"], names[0])
                self.assertEqual(second["name"], names[1])
                self.assertTrue(any(s in reason for s in second["description"].rstrip(".").split(". ")))
                for label in objects or ():
                    self.assertIn(label, prompt)

    def test_description_changes_the_options_for_the_same_photo(self):
        winter = context("겨울", "저녁", "화창")
        scene = ("bowl", "spoon")
        alternative = {name: dict(item) for name, item in self.catalog.items()}
        snack, rest = "브런치 어쿠스틱", "휴식 기타"
        alternative[snack]["description"], alternative[rest]["description"] = (
            self.catalog[rest]["description"], self.catalog[snack]["description"])
        _, _, before, _ = select_with_mock(winter, self.catalog, scene)
        _, _, after, _ = select_with_mock(winter, alternative, scene)
        self.assertIn(snack, before)
        self.assertNotIn(rest, before)
        self.assertIn(rest, after)
        self.assertNotIn(snack, after)
        self.assertGreaterEqual(min(len(before), len(after)), 2)

    def test_rejects_out_of_cell_model_choice_and_invalid_evidence(self):
        winter = context("겨울", "저녁", "화창")
        outside = next(name for name, item in self.catalog.items()
                       if "겨울/저녁/화창" not in item["categories"])
        with self.assertRaises((KeyError, ValueError)):
            select_with_mock(winter, self.catalog, name=outside)
        for invalid in (0, 1000):
            with self.subTest(evidence=invalid), self.assertRaises(ValueError):
                select_with_mock(winter, self.catalog, evidence=invalid)

    def test_unknown_weather_only_keeps_tracks_that_fit_every_sky(self):
        noon = context("가을", "오후", "화창")
        uncertain = SelectionContext(noon.moment, "날씨 정보 없음")
        choices = [set(eligible_playlists(context("가을", "오후", sky), self.catalog)) for sky in WEATHER]
        self.assertEqual(set(eligible_playlists(uncertain, self.catalog)), set.intersection(*choices))


if __name__ == "__main__":
    unittest.main()
