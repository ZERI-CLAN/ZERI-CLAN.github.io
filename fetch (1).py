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

rows = [l.strip().split(",", 1) for l in open("members.txt", encoding="utf-8-sig") if l.strip()]
names = [r[0].strip() for r in rows]
alias = {r[0].strip(): r[1].strip() for r in rows if len(r) > 1}
season = next(s["id"] for s in get("/seasons")["data"] if s["attributes"].get("isCurrentSeason"))
players = []
for i in range(0, len(names), 10):
    q = urllib.parse.quote(",".join(names[i:i + 10]), safe=",")
    for p in get("/players?filter[playerNames]=" + q)["data"]:
        stats = get(f"/players/{p['id']}/seasons/{season}/ranked")["data"]["attributes"]["rankedGameModeStats"]
        s = stats.get("squad") or {}
        games = s.get("roundsPlayed", 0)
        name = p["attributes"]["name"]
        tier = s.get("currentTier") or {}
        avg = lambda k: s.get(k, 0) / games if games else 0
        players.append({"n": name, "a": alias.get(name, ""), "rp": s.get("currentRankPoint", 0),
                        "tier": tier.get("tier", "") if games else "", "sub": tier.get("subTier", ""),
                        "dmg": round(avg("damageDealt")), "kill": round(avg("kills"), 2),
                        "ast": round(avg("assists"), 2), "win": round(avg("wins") * 100, 1),
                        "top": round(s.get("top10Ratio", 0) * 100, 1), "games": games})

now = datetime.now(timezone(timedelta(hours=9))).strftime("%Y-%m-%d %H:%M")
with open("data.json", "w", encoding="utf-8") as f:
    json.dump({"updated": now, "players": players}, f, ensure_ascii=False)
print(f"{len(players)}/{len(names)}명 저장")
