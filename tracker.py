"""Track Minnesota teams: finished games, daily records and next games.

Reads ESPN's public (undocumented) team schedule feeds, then updates:
  data/games.csv          one row per finished game
  data/daily_records.csv  one row per team per day
  data/stats.json         season stats and player leaders for each team
  README.md               scoreboard built from the two CSV files

Standard library only. If one team's feed fails, the others are still saved
and the script exits with an error so the problem is visible.
"""
import csv
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
GAMES_CSV = ROOT / "data" / "games.csv"
DAILY_CSV = ROOT / "data" / "daily_records.csv"
STATS_JSON = ROOT / "data" / "stats.json"
README = ROOT / "README.md"
API = "https://site.api.espn.com/apis/site/v2/sports"
CORE_API = "https://sports.core.api.espn.com/v2/sports"
SITE = "https://noahrassier.github.io/MN-Sports/"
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
        except OSError as error:
            missing = isinstance(error, urllib.error.HTTPError) and error.code == 404
            if missing or attempt == 2:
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


# ---------- Season stats ----------

# What each sport's breakdown shows: group -> [(label, where to find it, format)].
# Paths are section.category.stat in ESPN's feed. Formats: "" shows the number as
# is, "%" adds a percent sign, "+" shows a sign,
# "." drops the leading zero as baseball does, "/g" divides by games played.
STAT_GROUPS = {
    "football": {
        "Offense": [
            ("Points per game", "stats.scoring.totalPointsPerGame", ""),
            ("Passing yards per game", "stats.passing.netPassingYardsPerGame", ""),
            ("Rushing yards per game", "stats.rushing.rushingYardsPerGame", ""),
            ("Third-down conversions", "stats.miscellaneous.thirdDownConvPct", "%"),
        ],
        "Defense": [
            ("Points allowed per game", "opponent.scoring.totalPointsPerGame", ""),
            ("Passing yards allowed per game", "opponent.passing.netPassingYardsPerGame", ""),
            ("Rushing yards allowed per game", "opponent.rushing.rushingYardsPerGame", ""),
            ("Sacks", "stats.defensive.sacks", ""),
            ("Interceptions", "stats.defensiveInterceptions.interceptions", ""),
        ],
        "Turnovers": [
            ("Takeaways", "stats.miscellaneous.totalTakeaways", ""),
            ("Giveaways", "stats.miscellaneous.totalGiveaways", ""),
            ("Turnover margin", "stats.miscellaneous.turnOverDifferential", "+"),
        ],
    },
    "baseball": {
        "Hitting": [
            ("Batting average", "stats.batting.avg", ""),
            ("On-base percentage", "stats.batting.onBasePct", ""),
            ("OPS", "stats.batting.OPS", ""),
            ("Home runs", "stats.batting.homeRuns", ""),
            ("Runs per game", "stats.batting.runs", "/g"),
            ("Stolen bases", "stats.batting.stolenBases", ""),
        ],
        "Pitching": [
            ("ERA", "stats.pitching.ERA", ""),
            ("WHIP", "stats.pitching.WHIP", ""),
            ("Strikeouts", "stats.pitching.strikeouts", ""),
            ("Walks", "stats.pitching.walks", ""),
            ("Saves", "stats.pitching.saves", ""),
        ],
        "Fielding": [
            ("Fielding percentage", "stats.fielding.fieldingPct", "."),
            ("Errors", "stats.fielding.errors", ""),
            ("Double plays", "stats.fielding.doublePlays", ""),
        ],
    },
    "hockey": {
        "Offense": [
            ("Goals per game", "stats.offensive.goals", "/g"),
            ("Shots per game", "stats.offensive.shotsTotal", "/g"),
            ("Shooting percentage", "stats.offensive.shootingPct", "%"),
            ("Power-play goals", "stats.offensive.powerPlayGoals", ""),
        ],
        "Defense and goaltending": [
            ("Goals against per game", "stats.defensive.goalsAgainst", "/g"),
            ("Shots against per game", "stats.defensive.shotsAgainst", "/g"),
            ("Save percentage", "stats.defensive.savePct", ""),
        ],
    },
    "basketball": {
        "Scoring and shooting": [
            ("Points per game", "stats.offensive.avgPoints", ""),
            ("Field goals", "stats.offensive.fieldGoalPct", "%"),
            ("3-pointers", "stats.offensive.threePointFieldGoalPct", "%"),
            ("Free throws", "stats.offensive.freeThrowPct", "%"),
        ],
        "Rebounds and ball control": [
            ("Rebounds per game", "stats.general.avgRebounds", ""),
            ("Assists per game", "stats.offensive.avgAssists", ""),
            ("Turnovers per game", "stats.offensive.avgTurnovers", ""),
            ("Assist-to-turnover ratio", "stats.general.assistTurnoverRatio", ""),
        ],
        "Defense": [
            ("Points allowed per game", "games.points_allowed", ""),
            ("Steals per game", "stats.defensive.avgSteals", ""),
            ("Blocks per game", "stats.defensive.avgBlocks", ""),
        ],
    },
}
LEADERS = {
    "football": [("Passing", "passingLeader"), ("Rushing", "rushingLeader"),
                 ("Receiving", "receivingLeader"), ("Tackles", "totalTackles"),
                 ("Sacks", "sacks"), ("Interceptions", "interceptions")],
    "baseball": [("Batting average", "avg"), ("Home runs", "homeRuns"), ("RBI", "RBIs"),
                 ("ERA", "ERA"), ("Strikeouts", "strikeouts"), ("Saves", "saves")],
    "hockey": [("Goals", "goals"), ("Assists", "assists"), ("Points", "points"),
               ("Plus/minus", "plusMinus"), ("Save percentage", "savePct")],
    "basketball": [("Points per game", "pointsPerGame"), ("Rebounds per game", "reboundsPerGame"),
                   ("Assists per game", "assistsPerGame"), ("Steals per game", "stealsPerGame"),
                   ("Blocks per game", "blocksPerGame")],
}


def flatten_stats(results):
    """Turn ESPN's nested stats into {"stats.passing.sacks": "41", ...}."""
    flat = {}
    for section in ("stats", "opponent"):
        categories = results.get(section) or []
        if isinstance(categories, dict):
            categories = categories.get("categories", [])
        for category in categories:
            for stat in category.get("stats", []):
                path = f"{section}.{category['name']}.{stat['name']}"
                flat[path] = str(stat.get("displayValue", ""))
    return flat


def format_stat(text, style, games_played):
    if not style:
        return text
    if style == ".":
        return text.removeprefix("0")
    number = float(text.replace(",", ""))
    if style == "%":
        return f"{number:.1f}%"
    if style == "+":
        return f"{number:+.0f}" if number else "0"
    return f"{number / games_played:.2f}"


def build_groups(sport, flat, season_games):
    """Pick the stats to show. A stat ESPN leaves out is skipped, not guessed."""
    played = len(season_games)
    if played:
        allowed = sum(int(g["opp_score"]) for g in season_games) / played
        flat = {**flat, "games.points_allowed": f"{allowed:.1f}"}
    groups = []
    for title, wanted in STAT_GROUPS[sport].items():
        stats = [{"label": label, "value": format_stat(flat[path], style, played)}
                 for label, path, style in wanted
                 if flat.get(path) and (style != "/g" or played)]
        if stats:
            groups.append({"title": title, "stats": stats})
    return groups


def build_leaders(sport, categories, get_name):
    """ESPN lists players with enough games to qualify first, so take the top entry."""
    by_name = {c["name"]: c.get("leaders", []) for c in categories}
    rows = []
    for label, key in LEADERS[sport]:
        entries = by_name.get(key)
        if not entries:
            continue
        top = entries[0]
        value = top["displayValue"]
        if key == "plusMinus" and top["value"] > 0:
            value = f"+{value.lstrip('+')}"
        for long, short in ((" YDS", " yds"), (" CAR", " car"), (" REC", " rec")):
            value = value.replace(long, short)
        rows.append({"label": label, "player": get_name(top), "value": value})
        # A star back from injury can lead the team without enough games to qualify
        best = max(entries, key=lambda e: e["value"])
        if key == "pointsPerGame" and best["value"] > top["value"]:
            rows.append({"label": "Points per game, too few games to qualify",
                         "player": get_name(best), "value": best["displayValue"]})
    return rows


def athlete_name(entry):
    url = entry["athlete"]["$ref"].replace("http://", "https://", 1)
    return get_json(url)["displayName"]


def fetch_stats(team, year, games):
    """Season stats and leaders, using last season until the new one has some."""
    sport, league = team["sport"].split("/")
    # College feeds cover the whole season; pro feeds need the regular season named
    stage = "" if "college" in league else "&seasontype=2"
    for season in (year, year - 1):
        try:
            feed = get_json(f"{API}/{team['sport']}/teams/{team['id']}/statistics"
                            f"?season={season}{stage}")
            leaders = get_json(f"{CORE_API}/{sport}/leagues/{league}/seasons/{season}"
                               f"/types/2/teams/{team['id']}/leaders")
        except urllib.error.HTTPError as error:
            if error.code == 404:
                continue
            raise
        label = feed["requestedSeason"]["displayName"]
        # Match the games the feed counts: pro stats leave out the postseason
        counted = [g for g in games if g["season"] == label
                   and (g["stage"] == "Regular" or not stage)]
        groups = build_groups(sport, flatten_stats(feed["results"]), counted)
        if groups:
            return {"season": label, "groups": groups,
                    "leaders": build_leaders(sport, leaders["categories"], athlete_name)}
    raise ValueError("no season stats found")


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


def slug(name):
    """Name used in links to a team's page, such as gophers-mens-basketball."""
    return name.lower().replace("'", "").replace(" ", "-")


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
        "Scores, records and upcoming games for Minnesota teams, updated every day",
        "by a Python script running on GitHub Actions.",
        "",
        f"**[See charts, team stats and player leaders]({SITE})**",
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
        lines.append(f"| **[{name}]({SITE}#{slug(name)})** | {now['season']} | {now['record'] or '-'} | "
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
        "- [`data/stats.json`](data/stats.json): season stats and player leaders",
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
    stats = json.loads(STATS_JSON.read_text(encoding="utf-8")) if STATS_JSON.exists() else {}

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
        try:  # scores matter most, so a stats problem keeps the last good stats
            stats[team["name"]] = fetch_stats(team, feed["season"]["year"], finished)
        except Exception as error:
            failed.append(f"{team['name']} stats")
            print(f"::error::{team['name']} stats: {error!r}")

    if new_daily:
        games = merge(load(GAMES_CSV), new_games, ["team", "game_id"])
        daily = merge(load(DAILY_CSV), new_daily, ["date", "team"])
        save(GAMES_CSV, GAME_COLUMNS, games)
        save(DAILY_CSV, DAILY_COLUMNS, daily)
        STATS_JSON.write_text(json.dumps(stats, indent=2, ensure_ascii=False) + "\n",
                              encoding="utf-8")
        README.write_text(build_readme(teams, games, daily), encoding="utf-8")
    if failed:
        sys.exit(f"Could not update: {', '.join(failed)}")


if __name__ == "__main__":
    main()
