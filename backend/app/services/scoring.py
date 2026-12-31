"""Scores are derived from final verdicts inside the competition transaction."""
from collections import defaultdict

OPEN = {"Pending", "Queued", "Running", "Compiling", "Processing"}
ERROR = "Internal Judging Error"


def rank(teams, problems, submissions, config):
    by_team = defaultdict(list)
    for item in sorted(submissions, key=lambda s: (s["submitted"], s["id"])):
        if item["team_id"] and item["verdict"] not in OPEN | {ERROR, "Cancelled", "Canceled"}:
            by_team[item["team_id"]].append(item)
    values = {p["id"]: p["points"] for p in problems if p["published"] and not p["practice"] and not p.get("prize_only")}
    rows = []
    for team in teams:
        if not team["approved"] or team["size"] < config.minimum:
            continue
        parts = {}
        reached = attempts = 0
        for s in by_team[team["id"]]:
            pid = s["problem_id"]
            if pid not in values:
                continue
            part = parts.setdefault(pid, {"points": 0, "solved": False, "attempts": 0, "wrong": 0})
            if part["solved"]:
                continue
            attempts += 1
            part["attempts"] += 1
            part["solved"] = s["verdict"] == "Accepted"
            earned = values[pid] if part["solved"] else (
                values[pid] * s["passed"] // s["total"] if config.partial else 0)
            if earned > part["points"]:
                part["points"] = earned
                reached = s["submitted"]
            if not part["solved"]:
                part["wrong"] += 1
        score = sum(p["points"] - config.penalty*p["wrong"] for p in parts.values())
        rows.append({**{k: team[k] for k in ("id", "name", "school", "division_id")},
                     "score": max(0, score), "solved": sum(p["solved"] for p in parts.values()),
                     "reached": reached, "attempts": attempts, "parts": parts})

    def key(row):
        tie = {"earliest": 0, "solved": -row["solved"], "fewest attempts": row["attempts"]}
        return (-row["score"], tie[config.tiebreak], row["reached"], row["name"], row["id"])

    counts = defaultdict(int)
    rows.sort(key=key)
    for place, row in enumerate(rows, 1):
        counts[row["division_id"]] += 1
        row["rank"] = place
        row["division_rank"] = counts[row["division_id"]]
    return rows
