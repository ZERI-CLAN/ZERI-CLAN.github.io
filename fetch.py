import json, os, time, urllib.request, urllib.parse, urllib.error
from datetime import datetime, timezone, timedelta

BASE = "https://api.pubg.com/shards/kakao"
HEAD = {"Authorization": "Bearer " + os.environ["PUBG_API_KEY"], "Accept": "application/vnd.api+json"}

def get(path):
    for _ in range(3):
        time.sleep(6.5)  # 분당 10회 제한
        try:
            with urllib.request.urlopen(urllib.request.Request(BASE + path, headers=HEAD), timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
            time.sleep(60)
    raise RuntimeError("요청 한도 초과")

names = [l.strip() for l in open("members.txt", encoding="utf-8-sig") if l.strip()]
season = next(s["id"] for s in get("/seasons")["data"] if s["attributes"].get("isCurrentSeason"))
players = []
for i in range(0, len(names), 10):
    q = urllib.parse.quote(",".join(names[i:i + 10]), safe=",")
    for p in get("/players?filter[playerNames]=" + q)["data"]:
        stats = get(f"/players/{p['id']}/seasons/{season}/ranked")["data"]["attributes"]["rankedGameModeStats"]
        s = stats.get("squad") or {}
        games = s.get("roundsPlayed", 0)
        players.append({"n": p["attributes"]["name"], "rp": s.get("currentRankPoint", 0),
                        "dmg": round(s.get("damageDealt", 0) / games) if games else 0})

now = datetime.now(timezone(timedelta(hours=9))).strftime("%Y-%m-%d %H:%M")
with open("data.json", "w", encoding="utf-8") as f:
    json.dump({"updated": now, "players": players}, f, ensure_ascii=False)
print(f"{len(players)}/{len(names)}명 저장")
