from flask import Flask, jsonify, render_template, request
from pathlib import Path
from dotenv import load_dotenv
from datetime import datetime, timezone, timedelta
import os
import sqlite3
import requests
import time
import re

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
app = Flask(__name__)
DB = BASE_DIR / "football.db"
API_URL = "https://api.football-data.org/v4/competitions/CL/matches"
KST = timezone(timedelta(hours=9))
_cache = {"until": 0, "matches": []}


def connect():
    db = sqlite3.connect(DB, timeout=10)
    db.row_factory = sqlite3.Row
    return db


def init_db():
    with connect() as db:
        # 기존 익명 투표 기록은 유지합니다.
        db.execute("CREATE TABLE IF NOT EXISTS predictions (id INTEGER PRIMARY KEY AUTOINCREMENT, match_id INTEGER NOT NULL, choice INTEGER NOT NULL)")
        db.execute("""CREATE TABLE IF NOT EXISTS user_predictions (
            user_id TEXT NOT NULL, match_id INTEGER NOT NULL, choice INTEGER NOT NULL,
            home TEXT NOT NULL, away TEXT NOT NULL, match_date TEXT,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, match_id))""")


def valid_user_id(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f-]{36}", value) is not None



def get_real_matches():
    # 15분 캐시: 무료 API 호출 제한을 지키기 위한 최소한의 보호
    if time.monotonic() < _cache["until"]:
        return _cache["matches"]
    key = os.getenv("FOOTBALL_API_KEY", "").strip()
    if not key:
        raise RuntimeError(".env 파일에 FOOTBALL_API_KEY가 없습니다.")
    response = requests.get(API_URL, headers={"X-Auth-Token": key}, params={"status": "SCHEDULED"}, timeout=15)
    if not response.ok:
        raise RuntimeError(f"축구 API 오류 (HTTP {response.status_code}): {response.text[:250]}")
    result = []
    for item in response.json().get("matches", []):
        utc_date = item.get("utcDate")
        local_date = None
        if utc_date:
            local_date = datetime.fromisoformat(utc_date.replace("Z", "+00:00")).astimezone(KST).strftime("%Y-%m-%d %H:%M")
        home = item.get("homeTeam") or {}
        away = item.get("awayTeam") or {}
        result.append({
            "id": item["id"],
            "home": home.get("name") or "미정", "away": away.get("name") or "미정",
            "homeCode": home.get("tla") or "HOME", "awayCode": away.get("tla") or "AWAY",
            "homeCrest": home.get("crest"), "awayCrest": away.get("crest"),
            "homeTeamId": home.get("id"), "awayTeamId": away.get("id"),
            "date": local_date, "utcDate": utc_date,
            "stage": item.get("stage"), "status": item.get("status"),
            "matchday": item.get("matchday"),
            "homeForm": None, "awayForm": None, "odds": None
        })
    result.sort(key=lambda m: m["utcDate"] or "")
    _cache.update(matches=result, until=time.monotonic() + 900)
    return result


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/api/matches")
def matches():
    try:
        return jsonify(get_real_matches())
    except (requests.RequestException, RuntimeError, ValueError, KeyError) as e:
        return jsonify(error=str(e)), 502


@app.route("/api/ucl/matches")
def ucl_matches():
    try:
        matches = get_real_matches()
        return jsonify(competition="UEFA Champions League", timezone="Asia/Seoul", count=len(matches), matches=matches)
    except (requests.RequestException, RuntimeError, ValueError, KeyError) as e:
        return jsonify(error=str(e)), 502


# 팀별 최근 5경기 결과 (서버에서 1시간 캐시)
_form_cache = {}

@app.route("/api/team/<int:team_id>/form")
def team_form(team_id):
    cached = _form_cache.get(team_id)
    if cached and time.monotonic() < cached["until"]:
        return jsonify(cached["data"])
    key = os.getenv("FOOTBALL_API_KEY", "").strip()
    if not key:
        return jsonify(error="API 키가 없습니다."), 500
    try:
        response = requests.get(
            f"https://api.football-data.org/v4/teams/{team_id}/matches",
            headers={"X-Auth-Token": key},
            params={"status": "FINISHED", "limit": 5},
            timeout=15,
        )
        if not response.ok:
            return jsonify(error=f"팀 전적 조회 실패 (HTTP {response.status_code})"), 502
        games = sorted(response.json().get("matches", []),
                       key=lambda m: m.get("utcDate") or "", reverse=True)
        form = []
        for game in games:
            home_id = (game.get("homeTeam") or {}).get("id")
            away_id = (game.get("awayTeam") or {}).get("id")
            score = (game.get("score") or {}).get("fullTime") or {}
            h, a = score.get("home"), score.get("away")
            if h is None or a is None:
                continue
            if home_id == team_id:
                own, other = h, a
            elif away_id == team_id:
                own, other = a, h
            else:
                continue
            form.append("W" if own > other else "L" if own < other else "D")
        result = {"teamId": team_id, "form": "".join(form), "count": len(form),
                  "wins": form.count("W"), "draws": form.count("D"), "losses": form.count("L")}
        _form_cache[team_id] = {"until": time.monotonic() + 3600, "data": result}
        return jsonify(result)
    except (requests.RequestException, ValueError, TypeError) as exc:
        return jsonify(error=str(exc)), 502


# 챔피언스리그 리그 페이즈 순위 (15분 캐시)
_standings_cache = {"until": 0, "data": None}

@app.route("/api/standings")
def standings():
    if time.monotonic() < _standings_cache["until"] and _standings_cache["data"] is not None:
        return jsonify(_standings_cache["data"])
    key = os.getenv("FOOTBALL_API_KEY", "").strip()
    if not key:
        return jsonify(error=".env에 FOOTBALL_API_KEY가 없습니다."), 500
    try:
        response = requests.get(
            "https://api.football-data.org/v4/competitions/CL/standings",
            headers={"X-Auth-Token": key}, timeout=15
        )
        if not response.ok:
            return jsonify(error=f"순위 API 조회 실패 (HTTP {response.status_code}). 요금제 또는 대회 지원 여부를 확인하세요."), 502
        payload = response.json()
        standings_list = payload.get("standings") or []
        # 리그 페이즈 통합 순위 우선
        selected = next((x for x in standings_list if x.get("type") == "TOTAL" and x.get("stage") == "LEAGUE_STAGE"), None)
        if selected is None:
            selected = next((x for x in standings_list if x.get("type") == "TOTAL"), None)
        if selected is None or not selected.get("table"):
            return jsonify(error="API에서 챔피언스리그 순위표를 제공하지 않습니다."), 404
        rows = []
        for item in selected["table"]:
            team = item.get("team") or {}
            rows.append({
                "position": item.get("position"), "name": team.get("name") or "미정",
                "crest": team.get("crest"), "played": item.get("playedGames", 0),
                "won": item.get("won", 0), "draw": item.get("draw", 0),
                "lost": item.get("lost", 0), "goalsFor": item.get("goalsFor", 0),
                "goalsAgainst": item.get("goalsAgainst", 0),
                "goalDifference": item.get("goalDifference", 0), "points": item.get("points", 0)
            })
        rows.sort(key=lambda x: x["position"] if isinstance(x["position"], int) else 999)
        result = {"competition": "UEFA Champions League", "stage": selected.get("stage"),
                  "season": (payload.get("season") or {}).get("startDate"), "table": rows}
        _standings_cache.update(data=result, until=time.monotonic() + 900)
        return jsonify(result)
    except (requests.RequestException, ValueError, TypeError, KeyError) as exc:
        return jsonify(error=f"순위 조회 중 오류: {exc}"), 502


@app.route("/api/my-predictions")
def my_predictions():
    uid = request.args.get("user_id", "")
    if not valid_user_id(uid):
        return jsonify(error="브라우저 사용자 ID가 올바르지 않습니다."), 400
    with connect() as db:
        rows = db.execute("""SELECT match_id, choice, home, away, match_date, updated_at
            FROM user_predictions WHERE user_id=? ORDER BY match_date, match_id""", (uid,)).fetchall()
    return jsonify([dict(row) for row in rows])


@app.route("/api/predict", methods=["POST"])
def predict():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="JSON 형식이 올바르지 않습니다."), 400
    mid, choice, uid = data.get("match_id"), data.get("choice"), data.get("user_id")
    if type(mid) is not int or type(choice) is not int or choice not in (0, 1, 2) or not valid_user_id(uid):
        return jsonify(error="경기 ID, 선택 또는 사용자 ID가 올바르지 않습니다."), 400
    try:
        match = next((m for m in get_real_matches() if m["id"] == mid), None)
    except (requests.RequestException, RuntimeError, ValueError, KeyError) as e:
        return jsonify(error=str(e)), 502
    if not match:
        return jsonify(error="현재 예측 가능한 경기가 아닙니다."), 400
    with connect() as db:
        db.execute("""INSERT INTO user_predictions
            (user_id, match_id, choice, home, away, match_date)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, match_id) DO UPDATE SET
              choice=excluded.choice, updated_at=CURRENT_TIMESTAMP""",
            (uid, mid, choice, match["home"], match["away"], match["date"]))
    return jsonify(message="예측이 저장되었습니다."), 200


@app.route("/api/my-predictions/<int:mid>", methods=["DELETE"])
def delete_prediction(mid):
    uid = request.args.get("user_id", "")
    if not valid_user_id(uid):
        return jsonify(error="사용자 ID가 올바르지 않습니다."), 400
    with connect() as db:
        cursor = db.execute("DELETE FROM user_predictions WHERE user_id=? AND match_id=?", (uid, mid))
    if cursor.rowcount == 0:
        return jsonify(error="취소할 예측이 없습니다."), 404
    return jsonify(message="예측을 취소했습니다.")


@app.route("/api/results/<int:mid>")
def results(mid):
    with connect() as db:
        old_rows = db.execute("SELECT choice, COUNT(*) AS n FROM predictions WHERE match_id=? GROUP BY choice", (mid,)).fetchall()
        new_rows = db.execute("SELECT choice, COUNT(*) AS n FROM user_predictions WHERE match_id=? GROUP BY choice", (mid,)).fetchall()
    counts = [0, 0, 0]
    for row in list(old_rows) + list(new_rows):
        if row["choice"] in (0, 1, 2):
            counts[row["choice"]] += row["n"]
    total = sum(counts)
    return jsonify(total=total, counts=counts, percentages=[round(n * 100 / total, 1) if total else 0 for n in counts])



# 선수 기록: football-data.org가 제공하는 득점/도움 기록
_records_cache = {}


def cached_api_json(cache_key, url, params=None):
    cached = _records_cache.get(cache_key)
    if cached and time.monotonic() < cached["until"]:
        return cached["data"]
    key = os.getenv("FOOTBALL_API_KEY", "").strip()
    if not key:
        raise RuntimeError(".env에 FOOTBALL_API_KEY가 없습니다.")
    response = requests.get(url, headers={"X-Auth-Token": key}, params=params, timeout=15)
    if not response.ok:
        raise RuntimeError(f"기록 API 조회 실패 (HTTP {response.status_code}). API 요금제 및 제공 범위를 확인하세요.")
    data = response.json()
    _records_cache[cache_key] = {"until": time.monotonic() + 900, "data": data}
    return data


@app.route("/api/records/scorers")
def records_scorers():
    try:
        data = cached_api_json(
            "scorers", "https://api.football-data.org/v4/competitions/CL/scorers",
            {"limit": 100}
        )
        rows = []
        for item in data.get("scorers", []):
            player = item.get("player") or {}
            team = item.get("team") or {}
            rows.append({
                "name": player.get("name") or "미정",
                "team": team.get("name") or "미정",
                "crest": team.get("crest"),
                "goals": item.get("goals"),
                "assists": item.get("assists"),
                "playedMatches": item.get("playedMatches"),
                "penalties": item.get("penalties")
            })
        return jsonify(rows=rows, source="football-data.org", season=(data.get("season") or {}).get("startDate"))
    except (requests.RequestException, RuntimeError, ValueError, TypeError) as e:
        return jsonify(error=str(e)), 502


@app.route("/api/records/team-clean-sheets")
def records_clean_sheets():
    # 골키퍼 개인 기록이 아닌 '팀 무실점 경기' 집계
    try:
        data = cached_api_json(
            "finished-cl", "https://api.football-data.org/v4/competitions/CL/matches",
            {"status": "FINISHED"}
        )
        teams = {}
        for match in data.get("matches", []):
            home = match.get("homeTeam") or {}
            away = match.get("awayTeam") or {}
            score = (match.get("score") or {}).get("fullTime") or {}
            hs, aw = score.get("home"), score.get("away")
            if not isinstance(hs, int) or not isinstance(aw, int):
                continue
            for team, conceded in ((home, aw), (away, hs)):
                tid = team.get("id")
                if tid is None:
                    continue
                row = teams.setdefault(tid, {"name": team.get("name") or "미정", "crest": team.get("crest"), "cleanSheets": 0, "played": 0})
                row["played"] += 1
                if conceded == 0:
                    row["cleanSheets"] += 1
        rows = sorted(teams.values(), key=lambda x: (-x["cleanSheets"], -x["played"], x["name"]))
        return jsonify(rows=rows, source="football-data.org", note="팀 기준 무실점 경기 수이며 골키퍼 개인 클린시트가 아닙니다.")
    except (requests.RequestException, RuntimeError, ValueError, TypeError) as e:
        return jsonify(error=str(e)), 502


# 예측 통계: 기존 익명 투표와 브라우저별 투표를 중복 없이 집계
@app.route("/api/statistics")
def statistics():
    uid = request.args.get("user_id", "")
    if not valid_user_id(uid):
        return jsonify(error="브라우저 사용자 ID가 올바르지 않습니다."), 400
    with connect() as db:
        old = db.execute("SELECT match_id, choice, COUNT(*) AS n FROM predictions GROUP BY match_id, choice").fetchall()
        new = db.execute("SELECT match_id, choice, COUNT(*) AS n FROM user_predictions GROUP BY match_id, choice").fetchall()
        mine = db.execute("SELECT match_id, choice, home, away, match_date FROM user_predictions WHERE user_id=?", (uid,)).fetchall()
        known = db.execute("SELECT match_id, home, away FROM user_predictions GROUP BY match_id").fetchall()
    match_names = {r["match_id"]: f'{r["home"]} vs {r["away"]}' for r in known}
    by_match = {}
    for r in list(old) + list(new):
        if r["choice"] not in (0, 1, 2):
            continue
        counts = by_match.setdefault(r["match_id"], [0, 0, 0])
        counts[r["choice"]] += r["n"]
    totals = [sum(v[i] for v in by_match.values()) for i in range(3)]
    my_counts = [sum(1 for r in mine if r["choice"] == i) for i in range(3)]
    popular = sorted(by_match.items(), key=lambda x: (-sum(x[1]), x[0]))[:5]
    # 경기 일정 캐시를 활용해 팀 엠블럼과 투표 가능 여부를 제공합니다.
    # 예전 투표 기록은 현재 예정 경기 목록에 없을 수 있으므로 투표를 비활성화합니다.
    try:
        upcoming = {m["id"]: m for m in get_real_matches()}
    except (requests.RequestException, RuntimeError, ValueError, KeyError):
        upcoming = {m["id"]: m for m in _cache["matches"]} if time.monotonic() < _cache["until"] else {}
    def popular_item(mid, counts):
        m = upcoming.get(mid, {})
        stored = next((r for r in known if r["match_id"] == mid), None)
        return {"matchId": mid, "name": match_names.get(mid, f"경기 #{mid}"),
                "home": m.get("home") or (stored["home"] if stored else None),
                "away": m.get("away") or (stored["away"] if stored else None),
                "homeCrest": m.get("homeCrest"), "awayCrest": m.get("awayCrest"),
                "date": m.get("date"), "canVote": bool(m), "votes": sum(counts)}
    result = {
        "totalVotes": sum(totals), "matchCount": len(by_match), "counts": totals,
        "myCount": len(mine), "myCounts": my_counts,
        "popular": [popular_item(mid, counts) for mid, counts in popular],
        "accuracy": {"correct": 0, "evaluated": 0, "rate": None, "status": "unavailable"}
    }
    # 종료 경기 API가 제공되는 경우에만 적중률을 계산합니다.
    try:
        finished = cached_api_json("finished-cl", "https://api.football-data.org/v4/competitions/CL/matches", {"status": "FINISHED"})
        winners = {}
        for m in finished.get("matches", []):
            score = (m.get("score") or {}).get("fullTime") or {}
            h, a = score.get("home"), score.get("away")
            if isinstance(h, int) and isinstance(a, int):
                winners[m["id"]] = 0 if h > a else 2 if a > h else 1
        evaluated = [r for r in mine if r["match_id"] in winners]
        correct = sum(r["choice"] == winners[r["match_id"]] for r in evaluated)
        result["accuracy"] = {"correct": correct, "evaluated": len(evaluated),
            "rate": round(correct * 100 / len(evaluated), 1) if evaluated else None,
            "status": "available"}
    except (requests.RequestException, RuntimeError, ValueError, KeyError, TypeError):
        pass
    return jsonify(result)

init_db()
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
