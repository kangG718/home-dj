"""첫 선곡과 사진 점검이 공유하는 날씨 분류와 후보 목록을 검사한다."""

import json
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from io import BytesIO, StringIO
from itertools import product
from pathlib import Path
from unittest.mock import Mock, patch

from check_first_selection import eligible_playlists, select_playlist, watch_scene
from selection_context import SEOUL, SelectionContext


SEASONS = {"봄": 4, "여름": 8, "가을": 10, "겨울": 12}
PERIODS = {"오전": 8, "오후": 15, "저녁": 19}
WEATHER = {"화창": 0, "흐림": 3, "비": 63}


def context(season, period, weather):
    moment = datetime(2026, SEASONS[season], 12, PERIODS[period], tzinfo=SEOUL)
    return SelectionContext(moment, weather, WEATHER[weather])


def select_with_mock(context, catalog, objects=None, *, index=0, name=None, evidence=1, current_playlist=None):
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
        item, reason = select_playlist(context, catalog, objects, current_playlist=current_playlist)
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

    def test_periodic_check_retains_current_music_for_weak_or_equivalent_cues(self):
        winter = context("겨울", "저녁", "화창")
        for title, objects in (
            ("겨울 저녁 재즈", ("person", "dining table")),
            ("집중 로파이", ("person", "book", "cell phone")),
        ):
            with self.subTest(title=title), patch("check_first_selection.build_opener") as opener:
                current = self.catalog[title]
                item, _ = select_playlist(winter, self.catalog, objects, current_playlist=current)
                self.assertIs(item, current)
                opener.assert_not_called()

    def test_periodic_check_does_not_offer_unrelated_current_music_in_clear_study_scene(self):
        winter = context("겨울", "저녁", "화창")
        current = self.catalog["하루 끝 피아노와 바이올린"]
        _, _, offered, _ = select_with_mock(
            winter, self.catalog, ("book", "cell phone", "person"), current_playlist=current,
        )
        self.assertEqual(set(offered), {"집중 피아노", "집중 로파이"})

    def test_periodic_check_waits_for_response_and_restarts_full_interval(self):
        current = self.catalog["겨울 저녁 재즈"]
        suggested = self.catalog["집중 로파이"]
        winter = context("겨울", "저녁", "화창")
        output = StringIO()
        with (
            redirect_stdout(output),
            patch("check_first_selection.time.sleep", side_effect=[None, None, KeyboardInterrupt]) as sleep,
            patch("check_first_selection.time.monotonic", side_effect=[0, 0, 32, 32, 120, 120]),
            patch("check_first_selection.current_context", return_value=winter),
            patch("check_first_selection.select_playlist", side_effect=[(current, "유지 근거"), (suggested, "공부")]) as select,
            patch("photo_objects.capture_photo") as capture,
            patch("photo_objects.detect_photo_objects", side_effect=[("person",), ("book", "cell phone")]),
            patch("check_first_selection.webbrowser.open") as open_link,
            patch("builtins.input") as respond,
        ):
            def confirm(prompt):
                self.assertIn("자동 촬영 일시정지", prompt)
                self.assertEqual(capture.call_count, 2)
                self.assertEqual(sleep.call_count, 2)
                return ""

            respond.side_effect = confirm
            with self.assertRaises(KeyboardInterrupt):
                watch_scene(self.catalog, current, Path("yolov5s.pt"), 30)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [30, 28, 30])
        self.assertEqual(capture.call_count, 2)
        respond.assert_called_once()
        self.assertTrue(all(call.kwargs["current_playlist"] is current for call in select.call_args_list))
        self.assertIn("유지 | 겨울 저녁 재즈", output.getvalue())
        self.assertIn("변경 제안 | 현재 겨울 저녁 재즈 → 3번 집중 로파이", output.getvalue())
        self.assertIn("응답 확인 | 다음 촬영까지 30초", output.getvalue())
        open_link.assert_not_called()

    def test_server_response_finishes_before_timer_restarts(self):
        winter = context("겨울", "저녁", "화창")
        initial = self.catalog["겨울 저녁 재즈"]
        local_suggestion = self.catalog["집중 로파이"]
        stored_suggestion = self.catalog["집중 피아노"]
        for decision, can_open, expected in (
            ("approved", True, stored_suggestion),
            ("approved", False, initial),
            ("rejected", True, initial),
        ):
            with self.subTest(decision=decision, can_open=can_open):
                publisher = Mock()
                publisher.pending.return_value = None
                publisher.publish.return_value = ({
                    "id": 21, "post": 11, "suggested_playlist_id": stored_suggestion["id"],
                }, False)
                player = Mock()
                player.play.return_value = can_open
                output = StringIO()
                with (
                    redirect_stdout(output),
                    patch("check_first_selection.time.sleep", side_effect=[None, None, KeyboardInterrupt]) as sleep,
                    patch("check_first_selection.time.monotonic", side_effect=[0, 0, 120, 120, 151, 151]),
                    patch("check_first_selection.current_context", return_value=winter),
                    patch("check_first_selection.select_playlist", side_effect=[
                        (local_suggestion, "공부"), (expected, "유지"),
                    ]) as select,
                    patch("photo_objects.capture_photo") as capture,
                    patch("photo_objects.detect_photo_objects", return_value=("book",)),
                    patch("check_first_selection.webbrowser.open", return_value=can_open) as open_link,
                    patch("builtins.input") as terminal_response,
                ):
                    def respond(_):
                        self.assertEqual(sleep.call_count, 1)
                        self.assertEqual(capture.call_count, 1)
                        return decision

                    publisher.wait_for_decision.side_effect = respond
                    with self.assertRaises(KeyboardInterrupt):
                        watch_scene(self.catalog, initial, Path("yolov5s.pt"), 30, publisher=publisher, player=player)
                publisher.wait_for_decision.assert_called_once_with(21)
                terminal_response.assert_not_called()
                self.assertIs(select.call_args_list[1].kwargs["current_playlist"], expected)
                self.assertEqual([call.args[0] for call in sleep.call_args_list][:2], [30, 30])
                self.assertIn("응답 확인 | 다음 촬영까지 30초", output.getvalue())
                open_link.assert_not_called()
                if decision == "approved":
                    player.play.assert_called_once_with(stored_suggestion)
                else:
                    player.play.assert_not_called()


if __name__ == "__main__":
    unittest.main()
