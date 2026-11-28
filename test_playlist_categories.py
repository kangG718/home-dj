"""첫 선곡과 사진 점검이 공유하는 날씨 분류와 후보 목록을 검사한다."""

import json
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from io import BytesIO, StringIO
from itertools import product
from pathlib import Path
from unittest.mock import Mock, patch

from check_first_selection import (
    eligible_playlists, select_first_playlist, select_playlist, select_scene_playlist, watch_scene,
)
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
        for season, required in (("여름", {9}), ("겨울", {2, 3, 5, 10, 12})):
            with self.subTest(season=season):
                choices = eligible_playlists(context(season, "저녁", "화창"), self.catalog)
                self.assertTrue(required.issubset({item["id"] for item in choices.values()}))

    def test_spoon_scene_offers_time_appropriate_snack_music(self):
        current = self.catalog["집중 로파이"]
        for season, weather in product(SEASONS, WEATHER):
            with self.subTest(season=season, weather=weather):
                evening = context(season, "저녁", weather)
                _, _, offered, _ = select_with_mock(
                    evening, self.catalog, ("spoon",), current_playlist=current,
                )
                self.assertNotIn("브런치 어쿠스틱", offered)
                self.assertIn("하루 끝 피아노와 바이올린", offered)
                if season == "겨울":
                    self.assertIn("겨울 저녁 재즈", offered)
        afternoon = context("겨울", "오후", "화창")
        _, _, offered, _ = select_with_mock(afternoon, self.catalog, ("spoon",), current_playlist=current)
        self.assertIn("브런치 어쿠스틱", offered)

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
        snack, rest = "하루 끝 피아노와 바이올린", "휴식 기타"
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

    def test_first_selection_only_considers_feedback_applicable_without_a_photo(self):
        winter = context("겨울", "저녁", "화창")
        preferred = self.catalog["하루 끝 피아노와 바이올린"]
        basic = self.catalog["겨울 저녁 재즈"]
        publisher = Mock()
        publisher.request.return_value = {"results": [{
            "id": 24, "scene": None, "current_playlist_name": "이전 음악",
            "feedback": "겨울밤에는 재즈보다 조용한 클래식이 좋아요.",
        }]}
        with redirect_stdout(StringIO()), patch("check_first_selection.ask_ollama", side_effect=[
            {"name": basic["name"], "evidence_number": 1}, {"match": "24"},
            {"name": preferred["name"], "evidence_number": 1},
        ]) as model:
            item, reason = select_first_playlist(winter, self.catalog, publisher)
        self.assertEqual(item, preferred)
        self.assertIn("추천 24번", reason)
        self.assertIn('"objects": []', model.call_args_list[1].args[0])
        self.assertNotIn(basic["name"], model.call_args.args[1]["name"]["enum"])

    def test_detected_end_preparation_excludes_the_current_track_from_model_choices(self):
        winter = context("겨울", "저녁", "화창")
        current = self.catalog["겨울 저녁 재즈"]
        next_song = self.catalog["하루 끝 피아노와 바이올린"]
        with redirect_stdout(StringIO()), patch("check_first_selection.ask_ollama", return_value={
            "name": next_song["name"], "evidence_number": 1,
        }) as model:
            item, _ = select_scene_playlist(winter, self.catalog, ("spoon",), current, replace=True)
        self.assertEqual(item, next_song)
        self.assertNotIn(current["name"], model.call_args.args[1]["name"]["enum"])

    def test_next_check_applies_new_feedback_to_the_same_scene(self):
        winter = context("겨울", "저녁", "화창")
        scene = ("book", "cell phone")
        current = self.catalog["겨울 저녁 재즈"]
        piano = self.catalog["집중 피아노"]
        lofi = self.catalog["집중 로파이"]
        publisher = Mock()
        publisher.pending.return_value = None
        publisher.request.side_effect = [
            {"results": []},
            {"results": [{
                "id": 21, "scene": {"objects": list(scene)},
                "current_playlist_id": current["id"], "current_playlist_name": current["youtube_title"],
                "feedback": "공부할 때는 로파이 비트가 있어야 집중돼요.",
            }]},
        ]
        publisher.publish.side_effect = [
            ({"id": 21, "post": 11, "suggested_playlist_id": piano["id"]}, True),
            ({"id": 22, "post": 12, "suggested_playlist_id": lofi["id"]}, True),
        ]
        publisher.wait_for_decision.side_effect = ["rejected", "approved"]
        player = Mock()
        output = StringIO()
        with (
            redirect_stdout(output),
            patch("check_first_selection.time.sleep", side_effect=[None, None, KeyboardInterrupt]) as sleep,
            patch("check_first_selection.time.monotonic", side_effect=[0, 0, 31, 31, 62, 62]),
            patch("check_first_selection.current_context") as live_context,
            patch("photo_objects.capture_photo"),
            patch("photo_objects.detect_photo_objects", return_value=scene) as detect,
            patch("check_first_selection.ask_ollama", side_effect=[
                {"name": piano["name"], "evidence_number": 1},
                {"name": piano["name"], "evidence_number": 1},
                {"match": "21"},
                {"name": lofi["name"], "evidence_number": 1},
            ]) as ollama,
        ):
            with self.assertRaises(KeyboardInterrupt):
                watch_scene(
                    self.catalog, current, Path("yolov5s.pt"), 30,
                    publisher=publisher, player=player, fixed_context=winter,
                )
        live_context.assert_not_called()
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [30, 30, 30])
        self.assertEqual([call.kwargs["params"] for call in publisher.request.call_args_list],
                         [{"playlist_id": piano["id"]}] * 2)
        first, second = [call.args for call in publisher.publish.call_args_list]
        for publication, detection in zip((first, second), detect.call_args_list):
            self.assertEqual(publication[0], detection.kwargs["annotated_path"])
            self.assertNotEqual(publication[0], detection.args[0])
        self.assertEqual(first[1:4], second[1:4])
        self.assertIs(first[2], winter)
        self.assertIn("직전 book, cell phone → 현재 book, cell phone | 새 등장 없음", output.getvalue())
        for call in publisher.publish.call_args_list:
            self.assertEqual(call.kwargs["captured_at"].tzinfo, SEOUL)
        self.assertEqual((first[4], second[4]), (piano, lofi))
        self.assertIn("추천 21번", second[5])
        self.assertIn("공부할 때는 로파이 비트가 있어야 집중돼요.", ollama.call_args_list[2].args[0])
        self.assertIn(f'"previous_music": "{current["name"]}"', ollama.call_args_list[2].args[0])
        self.assertEqual(ollama.call_args.args[1]["name"]["enum"], [lofi["name"]])
        player.play.assert_called_once_with(lofi)
        publisher.report_playback.assert_called_once_with(22, "playing")

    def test_periodic_class_comparison_counts_reappearance_and_preserves_last_success(self):
        current = self.catalog["겨울 저녁 재즈"]
        winter = context("겨울", "저녁", "화창")
        observations = [("book", "book"), ("book",), OSError("검출 실패"), ("book",), (), ("book",)]
        output = StringIO()
        tick = 0

        def advance(seconds):
            nonlocal tick
            self.assertEqual(seconds, 30)
            if tick == len(observations) * 30:
                raise KeyboardInterrupt
            tick += seconds

        with (
            redirect_stdout(output),
            patch("check_first_selection.time.sleep", side_effect=advance),
            patch("check_first_selection.time.monotonic", side_effect=lambda: tick),
            patch("photo_objects.capture_photo"),
            patch("photo_objects.detect_photo_objects", side_effect=observations),
            patch("check_first_selection.select_scene_playlist", return_value=(current, "유지")) as select,
        ):
            with self.assertRaises(KeyboardInterrupt):
                watch_scene(self.catalog, current, Path("yolov5s.pt"), 30, fixed_context=winter)

        comparisons = [line.split(" | Change Detection | ", 1)[1] for line in output.getvalue().splitlines()
                       if " | Change Detection | " in line]
        self.assertEqual(comparisons, [
            "직전 없음 → 현재 book | 새 등장 book",
            "직전 book → 현재 book | 새 등장 없음",
            "직전 book → 현재 book | 새 등장 없음",
            "직전 book → 현재 없음 | 새 등장 없음",
            "직전 없음 → 현재 book | 새 등장 book",
        ])
        self.assertEqual(select.call_count, 5)

    def test_rejection_skips_alternative_for_unrelated_or_unknown_record(self):
        winter = context("겨울", "저녁", "화창")
        current = self.catalog["겨울 저녁 재즈"]
        piano = self.catalog["집중 피아노"]
        publisher = Mock()
        publisher.request.return_value = {"results": [{
            "id": 21, "scene": None, "current_playlist_name": current["name"],
            "feedback": "지금 듣던 곡을 마저 듣고 싶어요.",
        }]}
        for match in ("none", "999"):
            with (
                self.subTest(match=match),
                redirect_stdout(StringIO()),
                patch("check_first_selection.ask_ollama", side_effect=[
                    {"name": piano["name"], "evidence_number": 1}, {"match": match},
                ]) as ollama,
            ):
                result, _ = select_scene_playlist(winter, self.catalog, ("book", "cell phone"), current, publisher)
                self.assertIs(result, piano)
                self.assertEqual(ollama.call_count, 2)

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
        for decision, playback, expected in (
            ("approved", True, stored_suggestion),
            ("approved", False, initial),
            ("approved", RuntimeError("재생 확인 시간 초과"), initial),
            ("rejected", True, initial),
        ):
            with self.subTest(decision=decision, playback=playback):
                publisher = Mock()
                publisher.pending.return_value = None
                publisher.request.return_value = {"results": []}
                publisher.publish.return_value = ({
                    "id": 21, "post": 11, "suggested_playlist_id": stored_suggestion["id"],
                }, False)
                player = Mock()
                if isinstance(playback, RuntimeError):
                    player.play.side_effect = playback
                else:
                    player.play.return_value = playback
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
                    patch("check_first_selection.webbrowser.open") as open_link,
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
                    if playback is True:
                        publisher.report_playback.assert_called_once_with(21, "playing")
                    else:
                        publisher.report_playback.assert_called_once()
                        self.assertEqual(publisher.report_playback.call_args.args, (21, "failed"))
                        self.assertIn("승인곡 재생 실패", output.getvalue())
                        if isinstance(playback, RuntimeError):
                            self.assertEqual(publisher.report_playback.call_args.kwargs["error"], str(playback))
                else:
                    player.play.assert_not_called()
                    publisher.report_playback.assert_not_called()


if __name__ == "__main__":
    unittest.main()
