"""Track Minnesota teams: finished games, daily records and next games.

Reads ESPN's public (undocumented) team schedule feeds, then updates:
  data/games.csv          one row per finished game
  data/daily_records.csv  one row per team per day
  README.md               scoreboard built from those two files

Standard library only. If one team's feed fails, the others are still saved
and the script exits with an error so the problem is visible.
"""
import csv
import json
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
GAMES_CSV = ROOT / "data" / "games.csv"
DAILY_CSV = ROOT / "data" / "daily_records.csv"
README = ROOT / "README.md"
API = "https://site.api.espn.com/apis/site/v2/sports"
CENTRAL = ZoneInfo("America/Chicago")

SEASON_TYPES = {2: "Regular", 3: "Postseason", 5: "Play-in"}  # preseason is skipped
GAME_COLUMNS = ["date", "team", "season", "stage", "home_away", "opponent",
                "team_score", "opp_score", "result", "extra_time", "game_id"]
DAILY_COLUMNS = ["date", "team", "season", "record", "standing", "next_game"]


# ---------- ESPN ----------

def get_json(url):
    request = urllib.request.Request(url, headers={"User-Agent": "mn-sports-tracker"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.load(response)
        except OSError:
            if attempt == 2:
                raise
            time.sleep(5 * (attempt + 1))


def fetch_team(team):
    """Return (feed, events), with events from every stage of the season."""
    base = f"{API}/{team['sport']}/teams/{team['id']}/schedule"
    feed = get_json(base)
    events = {e["id"]: e for e in feed.get("events", [])}
    for season_type in SEASON_TYPES:
        query = urllib.parse.urlencode(
            {"season": feed["season"]["year"], "seasontype": season_type})
        for event in get_json(f"{base}?{query}").get("events", []):
            events[event["id"]] = event
    return feed, list(events.values())


# ---------- Parsing ----------

def start_time(event):
    return datetime.fromisoformat(event["date"].replace("Z", "+00:00"))


def split_sides(event, team):
    sides = event["competitions"][0]["competitors"]
    us = next(s for s in sides if str(s["team"]["id"]) == team["id"])
    them = next(s for s in sides if s is not us)
    return us, them


def score_of(side):
    score = side["score"]
    return int(float(score["value"] if isinstance(score, dict) else score))


def parse_game(event, team):
    """Return a games.csv row, or None if the game is not a finished one we track."""
    stage = SEASON_TYPES.get(int(event.get("seasonType", {}).get("type", 0)))
    status = event["competitions"][0]["status"]
    if not stage or not status["type"]["name"].startswith("STATUS_FINAL"):
        return None
    us, them = split_sides(event, team)
    ours, theirs = score_of(us), score_of(them)
    season = event.get("season", {})
    return {
        "date": start_time(event).astimezone(CENTRAL).date().isoformat(),
        "team": team["name"],
        "season": season.get("displayName") or str(season.get("year", "")),
        "stage": stage,
        "home_away": us["homeAway"],
        "opponent": them["team"]["displayName"],
        "team_score": str(ours),
        "opp_score": str(theirs),
        "result": "W" if ours > theirs else "L" if ours < theirs else "T",
        "extra_time": "yes" if status.get("period", 0) > team["regulation_periods"] else "",
        "game_id": str(event["id"]),
    }


def describe_next_game(events, team, now):
    upcoming = [
        e for e in events
        if e["competitions"][0]["status"]["type"]["name"] == "STATUS_SCHEDULED"
        and start_time(e) > now
    ]
    if not upcoming:
        return ""
    event = min(upcoming, key=start_time)
    us, them = split_sides(event, team)
    where = "vs" if us["homeAway"] == "home" else "at"
    if event.get("timeValid", True):
        local = start_time(event).astimezone(CENTRAL)
        when = f"{local:%a %b} {local.day}, {local.hour % 12 or 12}:{local:%M %p} CT"
    else:
        # The placeholder time is midnight Eastern, so read the date there
        local = start_time(event).astimezone(ZoneInfo("America/New_York"))
        when = f"{local:%a %b} {local.day}, time TBD"
    return f"{where} {them['team']['displayName']} ({when})"


# ---------- Storage ----------

def load(path):
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def save(path, columns, rows):
    path.parent.mkdir(exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def merge(old, new, key_columns):
    """Combine rows, letting new ones replace old ones with the same key."""
    rows = {tuple(r[c] for c in key_columns): r for r in [*old, *new]}
    return sorted(rows.values(), key=lambda r: (r["date"], r["team"], r.get("game_id", "")))


# ---------- README ----------

def streak(games):
    """Current streak within the latest season, such as W3."""
    if not games:
        return "-"
    last = games[-1]
    count = 0
    for game in reversed(games):
        if game["result"] != last["result"] or game["season"] != last["season"]:
            break
        count += 1
    return f"{last['result']}{count}"


def short_date(iso):
    day = datetime.fromisoformat(iso)
    return f"{day:%b} {day.day}"


def describe_result(game):
    where = "vs" if game["home_away"] == "home" else "at"
    extra = " (OT)" if game["extra_time"] else ""
    if game["team"] == "Twins" and extra:
        extra = " (extras)"
    return (f"{game['result']} {game['team_score']}-{game['opp_score']}{extra} "
            f"{where} {game['opponent']}")


def build_readme(teams, games, daily):
    updated = max(r["date"] for r in daily)
    lines = [
        "# Minnesota Sports Tracker",
        "",
        "Scores, records and upcoming games for Minnesota teams, updated every morning",
        "by a Python script running on GitHub Actions.",
        "",
        "**[See the win percentage charts](https://noahrassier.github.io/MN-Sports/)**",
        "",
        f"**Last updated:** {short_date(updated)}, {updated[:4]}",
        "",
        "## Scoreboard",
        "",
        "| Team | Season | Record | Standing | Last result | Streak | Next game |",
        "|---|---|---|---|---|---|---|",
    ]
    for team in teams:
        name = team["name"]
        rows = [r for r in daily if r["team"] == name]
        if not rows:
            continue
        now = rows[-1]
        played = [g for g in games if g["team"] == name]
        last = f"{describe_result(played[-1])}, {short_date(played[-1]['date'])}" if played else "-"
        lines.append(f"| **{name}** | {now['season']} | {now['record'] or '-'} | "
                     f"{now['standing'] or '-'} | {last} | {streak(played)} | "
                     f"{now['next_game'] or 'None scheduled'} |")
    lines += ["", "## Latest results", "", "| Date | Team | Result |", "|---|---|---|"]
    for game in reversed(games[-12:]):
        lines.append(f"| {short_date(game['date'])} | {game['team']} | {describe_result(game)} |")
    lines += [
        "",
        "## Data",
        "",
        f"- [`data/games.csv`](data/games.csv): every finished game ({len(games)} so far)",
        "- [`data/daily_records.csv`](data/daily_records.csv): each team's record, day by day",
        "",
        "Preseason games are left out. Dates and times are Central.",
        "",
        "## How it works",
        "",
        "`tracker.py` reads each team's schedule from ESPN's public feeds, adds newly finished",
        "games, and rebuilds this page. It uses only the Python standard library. To track",
        "another team, add it to `teams.json`. Run the tests with `python3 -m unittest`.",
        "",
        "Not affiliated with ESPN or any team.",
        "",
    ]
    return "\n".join(lines)


def main():
    teams = json.loads((ROOT / "teams.json").read_text(encoding="utf-8"))
    now = datetime.now(timezone.utc)
    today = now.astimezone(CENTRAL).date().isoformat()
    new_games, new_daily, failed = [], [], []

    for team in teams:
        try:
            feed, events = fetch_team(team)
            finished = [g for g in (parse_game(e, team) for e in events) if g]
            info = feed["team"]
            row = {
                "date": today,
                "team": team["name"],
                "season": feed["season"]["displayName"],
                "record": info.get("recordSummary", ""),
                "standing": info.get("standingSummary", ""),
                "next_game": describe_next_game(events, team, now),
            }
        except Exception as error:  # keep going so one bad feed can't block the rest
            failed.append(team["name"])
            print(f"::error::{team['name']}: {error!r}")
            continue
        new_games += finished
        new_daily.append(row)
        wins = sum(g["result"] == "W" for g in finished)
        print(f"{info.get('displayName')}: {len(finished)} finished games, {wins} wins, "
              f"record {row['record']}")

    if new_daily:
        games = merge(load(GAMES_CSV), new_games, ["team", "game_id"])
        daily = merge(load(DAILY_CSV), new_daily, ["date", "team"])
        save(GAMES_CSV, GAME_COLUMNS, games)
        save(DAILY_CSV, DAILY_COLUMNS, daily)
        README.write_text(build_readme(teams, games, daily), encoding="utf-8")
    if failed:
        sys.exit(f"Could not update: {', '.join(failed)}")


if __name__ == "__main__":
    main()
