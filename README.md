# Minnesota Sports Tracker

Scores, records and upcoming games for Minnesota teams, updated every morning
by a Python script running on GitHub Actions.

**Last updated:** Dec 27, 2026

## Scoreboard

| Team | Season | Record | Standing | Last result | Streak | Next game |
|---|---|---|---|---|---|---|
| **Vikings** | 2026 | 10-5 | 3rd in NFC North | L 10-17 vs Washington Commanders, Dec 26 | L2 | at New York Jets (Sun Jan 3, 12:00 PM CT) |
| **Twins** | 2026 | 77-85 | 3rd in AL Cent | W 6-4 vs Texas Rangers, Sep 27 | W1 | at Kansas City Royals (Thu Mar 25, 3:10 PM CT) |
| **Wild** | 2026-27 | 24-9-7 | 1st in Central Division | L 2-3 vs Winnipeg Jets, Dec 26 | L3 | vs Vegas Golden Knights (Mon Dec 28, 1:00 PM CT) |
| **Timberwolves** | 2026-27 | 21-11 | 1st in Northwest Division | L 107-114 vs Oklahoma City Thunder, Dec 25 | L1 | at Golden State Warriors (Sun Dec 27, 7:30 PM CT) |
| **Gophers Football** | 2026 | 6-7 | 9th in Big Ten | L 3-24 at UCF Knights, Dec 26 | L2 | None scheduled |
| **Gophers Men's Basketball** | 2026-27 | 9-4 | 14th in Big Ten | W 113-59 vs Alcorn State Braves, Dec 20 | W2 | vs UTSA Roadrunners (Tue Dec 29, 7:00 PM CT) |

## Latest results

| Date | Team | Result |
|---|---|---|
| Dec 26 | Wild | L 2-3 vs Winnipeg Jets |
| Dec 26 | Vikings | L 10-17 vs Washington Commanders |
| Dec 26 | Gophers Football | L 3-24 at UCF Knights |
| Dec 25 | Timberwolves | L 107-114 vs Oklahoma City Thunder |
| Dec 23 | Timberwolves | W 104-96 at Milwaukee Bucks |
| Dec 22 | Wild | L 3-9 vs Los Angeles Kings |
| Dec 21 | Timberwolves | L 113-119 vs Phoenix Suns |
| Dec 20 | Vikings | L 24-27 vs Detroit Lions |
| Dec 20 | Gophers Men's Basketball | W 113-59 vs Alcorn State Braves |
| Dec 19 | Wild | L 3-4 (OT) vs Montreal Canadiens |
| Dec 18 | Wild | W 3-2 vs Anaheim Ducks |
| Dec 18 | Timberwolves | L 116-131 vs Los Angeles Lakers |

## Data

- [`data/games.csv`](data/games.csv): every finished game (275 so far)
- [`data/daily_records.csv`](data/daily_records.csv): each team's record, day by day

Preseason games are left out. Dates and times are Central.

## How it works

`tracker.py` reads each team's schedule from ESPN's public feeds, adds newly finished
games, and rebuilds this page. It uses only the Python standard library. To track
another team, add it to `teams.json`. Run the tests with `python3 -m unittest`.

Not affiliated with ESPN or any team.
