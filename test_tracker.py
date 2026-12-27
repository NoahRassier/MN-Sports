import unittest
from datetime import datetime, timezone

import tracker

WILD = {"name": "Wild", "sport": "hockey/nhl", "id": "30", "regulation_periods": 3}


def event(game_id="1", ours=3, theirs=1, status="STATUS_FINAL", period=3,
          stage=2, home=True, date="2026-12-27T01:00Z", time_valid=True):
    return {
        "id": game_id, "date": date, "timeValid": time_valid,
        "season": {"year": 2027, "displayName": "2026-27"},
        "seasonType": {"type": stage},
        "competitions": [{
            "status": {"period": period, "type": {"name": status}},
            "competitors": [
                {"homeAway": "home" if home else "away", "score": {"value": float(ours)},
                 "team": {"id": "30", "displayName": "Minnesota Wild"}},
                {"homeAway": "away" if home else "home", "score": {"value": float(theirs)},
                 "team": {"id": "27", "displayName": "Nashville Predators"}},
            ],
        }],
    }


class ParseGame(unittest.TestCase):
    def test_win_uses_central_date(self):
        game = tracker.parse_game(event(), WILD)
        self.assertEqual((game["result"], game["date"]), ("W", "2026-12-26"))
        self.assertEqual(game["extra_time"], "")

    def test_overtime_loss_and_tie(self):
        loss = tracker.parse_game(event(ours=2, theirs=3, period=4), WILD)
        self.assertEqual((loss["result"], loss["extra_time"]), ("L", "yes"))
        self.assertEqual(tracker.parse_game(event(ours=2, theirs=2), WILD)["result"], "T")

    def test_skips_unfinished_postponed_and_preseason(self):
        for kwargs in ({"status": "STATUS_IN_PROGRESS"}, {"status": "STATUS_POSTPONED"},
                       {"stage": 1}):
            self.assertIsNone(tracker.parse_game(event(**kwargs), WILD))


class NextGame(unittest.TestCase):
    now = datetime(2026, 12, 27, 15, tzinfo=timezone.utc)

    def test_picks_earliest_scheduled(self):
        events = [
            event("3", status="STATUS_SCHEDULED", date="2026-12-31T01:00Z"),
            event("2", status="STATUS_POSTPONED", date="2026-12-28T01:00Z"),
            event("4", status="STATUS_SCHEDULED", date="2026-12-30T01:30Z", home=False),
        ]
        self.assertEqual(tracker.describe_next_game(events, WILD, self.now),
                         "at Nashville Predators (Tue Dec 29, 7:30 PM CT)")

    def test_time_tbd_and_none(self):
        tbd = event(status="STATUS_SCHEDULED", date="2027-01-02T05:00Z", time_valid=False)
        self.assertEqual(tracker.describe_next_game([tbd], WILD, self.now),
                         "vs Nashville Predators (Sat Jan 2, time TBD)")
        self.assertEqual(tracker.describe_next_game([], WILD, self.now), "")


class Storage(unittest.TestCase):
    def test_merge_updates_without_duplicates(self):
        old = [tracker.parse_game(event("1"), WILD)]
        # Same game with a corrected score, plus the second game of a doubleheader
        new = [tracker.parse_game(event("1", ours=4), WILD), tracker.parse_game(event("2"), WILD)]
        rows = tracker.merge(old, new, ["team", "game_id"])
        self.assertEqual([r["team_score"] for r in rows], ["4", "3"])

    def test_streak_stops_at_season_change(self):
        games = [{"season": "2025-26", "result": "W"}, {"season": "2026-27", "result": "W"},
                 {"season": "2026-27", "result": "W"}]
        self.assertEqual(tracker.streak(games), "W2")
        self.assertEqual(tracker.streak([]), "-")


if __name__ == "__main__":
    unittest.main()
