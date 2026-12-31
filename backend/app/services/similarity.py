"""Bounded, post-contest comparison. No source execution or external service."""
import re
from itertools import combinations

from app.db import limit, require
from app.services.integrity import available, record

# Keep quoted literals together before recognizing comments.
STRINGS = r'''"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*' '''
TOKENS = r'\w+|==|!=|<=|>=|&&|\|\||\S'
LEXERS = {
    python: re.compile(STRINGS.rstrip() + "|" + comments + "|" + TOKENS)
    for python, comments in [(True, r"#[^\n]*"), (False, r"//[^\n]*|/\*[\s\S]*?(?:\*/|\Z)")]
}
WIDTH = 8


def grams(source, language):
    python = language == "python"
    tokens = []
    for match in LEXERS[python].finditer(source):
        token = match[0]
        if token.startswith("#" if python else ("//", "/*")):
            continue
        tokens.append(token)
        if len(tokens) == 4000:
            break
    return {tuple(tokens[i:i+WIDTH]): i for i in range(len(tokens)-WIDTH+1)}, tokens


def matches(solutions, threshold, starter=""):
    prepared = []
    ignored = {}
    for s in solutions:
        language = s["language"]
        if language not in ignored:
            ignored[language] = grams(starter, language)[0].keys()
        index, tokens = grams(s["source"], language)
        useful = index.keys() - ignored[language]
        if len(useful) >= 35:
            prepared.append((s, useful, tokens, index))
    for (a, left, ta, ia), (b, right, tb, ib) in combinations(prepared, 2):
        if a["team_id"] == b["team_id"] or a["language"] != b["language"]:
            continue
        shared = left & right
        score = 200 * len(shared) / (len(left) + len(right))
        if score < threshold:
            continue
        key = min(shared, key=ia.get)
        i, j = ia[key], ib[key]
        length = WIDTH
        while length < 80 and i+length < len(ta) and j+length < len(tb) and ta[i+length] == tb[j+length]:
            length += 1
        excerpt = " ".join(ta[i:i+length])[:1500]
        yield a, b, f"{score:.1f}% overlap across {len(shared)} shared eight-token sequences.", (
            f"Submission {a['id']} · token {i+1}\nSubmission {b['id']} · token {j+1}\n"
            f"Matching normalized section ({length} tokens)\n{excerpt}")


def scan(e, pid, starter):
    available(e)
    require(e.cfg.integrity.similarity)
    require(e.state in ("finished", "published", "archived"), "Wait until the event ends", 409)
    limit(e.db, "scan:" + e.user["id"], 4)
    require(e.db.get("select 1 from problems where id=? and competition_id=?", pid, e.id))
    rows = e.db.rows("""select id,user_id,team_id,problem_id,language,source from (
        select id,user_id,team_id,problem_id,language,source,row_number() over
        (partition by team_id,language order by submitted desc,id) as n
        from submissions where competition_id=? and problem_id=? and team_id is not null
        and submitted>=?) latest where n=1 order by language,team_id limit 33""", e.id, pid, e.row["started"])
    found = list(matches(rows[:32], e.cfg.integrity.match_percent, starter))
    for a, b, reason, excerpt in found[:50]:
        record(e, "similarity", a["id"] + ":" + b["id"], submission=a, other=b,
               reason=reason, evidence=excerpt)
    e.audit("integrity_scan", pid)
    return {"compared": min(len(rows), 32), "matches": len(found), "limited": len(rows) > 32 or len(found) > 50}
