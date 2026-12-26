import json, os, re, time, gzip, urllib.request, urllib.parse, urllib.error
from html.parser import HTMLParser
from datetime import datetime, timezone, timedelta

BASE = "https://api.pubg.com/shards/kakao"
HEAD = {"Authorization": "Bearer " + os.environ["PUBG_API_KEY"], "Accept": "application/vnd.api+json"}

def load(url, head):
    for _ in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=head), timeout=60) as r:
                b = r.read()
            return json.loads(gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b)
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
            time.sleep(60)
    raise RuntimeError("요청 한도 초과")

def get(path, limited=True):
    if limited:
        time.sleep(6.5)  # 분당 10회 제한 (경기 조회는 제한 없음)
    return load(BASE + path, HEAD)

def parse(mid, members):
    d = get("/matches/" + mid, False)
    a, inc = d["data"]["attributes"], d["included"]
    parts = {x["id"]: x["attributes"]["stats"] for x in inc if x["type"] == "participant"}
    mine = {s["playerId"]: s for s in parts.values() if s["playerId"] in members}
    date = a["createdAt"]
    if (a["mapName"], a["gameMode"], a.get("matchType")) != ("Savage_Main", "squad", "official") or a.get("isCustomMatch"):
        return date, list(mine), {}
    teams = [[parts[p["id"]] for p in x["relationships"]["participants"]["data"]] for x in inc if x["type"] == "roster"]
    rec = {}
    for i, s in mine.items():
        team = next(t for t in teams if any(p["playerId"] == i for p in t))
        alive = 1 + sum(max(p["timeSurvived"] for p in t) > s["timeSurvived"] for t in teams if t is not team)
        rank = s["winPlace"]
        pts = 50 if rank == 1 else 30 if rank <= 3 else 20 if rank <= 5 else 12 if rank <= 10 else 0
        early = 0
        if s["deathType"] != "alive":
            pts -= 25 if alive >= 21 else 15 if alive >= 16 else 8 if alive >= 13 else 3 if alive >= 11 else 0
            early = int(s["timeSurvived"] < 180)
        rec[i] = {"d": date, "dmg": 0, "kill": 0, "knock": 0, "ast": 0, "rev": s["revives"], "pts": pts,
                  "early": early, "win": int(rank == 1), "top": int(rank <= 10),
                  "mate": int(sum(p["playerId"] in members for p in team) > 1)}
    if rec:  # 상세 기록으로 봇 상대 킬·딜 제외
        url = next(x["attributes"]["URL"] for x in inc if x["type"] == "asset")
        for e in load(url, {"Accept-Encoding": "gzip"}):
            t = e.get("_T")
            if t not in ("LogPlayerTakeDamage", "LogPlayerMakeGroggy", "LogPlayerKillV2"):
                continue
            v = e.get("victim") or {}
            if v.get("accountId", "ai.").startswith("ai."):
                continue
            by = e.get("killer" if t == "LogPlayerKillV2" else "attacker") or {}
            r = rec.get(by.get("accountId"))
            if r and by.get("teamId") != v.get("teamId"):
                if t == "LogPlayerTakeDamage":
                    r["dmg"] += e.get("damage", 0)
                else:
                    r["kill" if t == "LogPlayerKillV2" else "knock"] += 1
            if t == "LogPlayerKillV2":
                for i in e.get("assists_AccountId") or []:
                    if i in rec:
                        rec[i]["ast"] += 1
    return date, list(mine), rec

def when(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))

TIERS = [(3400, "Master", -50), (2600, "Diamond", -44), (2200, "Platinum", -36),
         (1800, "Gold", -30), (1400, "Silver", -24), (0, "Bronze", -20)]

def score(g, last, now):
    n = len(g)
    idle = max(0, (now - when(last)).days - 14) if last else 0
    bonus = min(140, 3 * sum(x["mate"] for x in g if (now - when(x["d"])).days < 14))
    avg = {k: sum(x[k] for x in g) / n if n else 0 for k in ("dmg", "kill", "knock", "ast", "rev", "pts", "early", "win", "top")}
    def calc(penalty):
        d = avg["dmg"]
        perf = (min(d, 400) * 7 + max(0, d - 400) * 3.5 + avg["kill"] * 250 + (avg["knock"] + avg["ast"]) * 110
                + avg["rev"] * 170 + 504 + (avg["pts"] + avg["early"] * penalty) * 14)
        rp = 2000 + (perf - 2500) * n / (n + 30) + bonus
        if rp > 3000:
            rp = 3000 + (rp - 3000) * 0.45
        return max(1000, round(rp - idle * 22))
    def tier(rp):
        return next((name, pen) for low, name, pen in TIERS if rp >= low)
    rp = calc(tier(calc(-30))[1])
    name = tier(rp)[0]
    low, width = {"Bronze": (1000, 100), "Silver": (1400, 100), "Gold": (1800, 100),
                  "Platinum": (2200, 100), "Diamond": (2600, 200), "Master": (0, 1)}[name]
    sub = "" if name == "Master" else ["IV", "III", "II", "I"][max(0, min(3, (rp - low) // width))]
    return {"rp": rp if n else 0, "tier": name if n >= 10 else "", "sub": sub, "games": n,
            "dmg": round(avg["dmg"]), "kill": round(avg["kill"], 2), "ast": round(avg["ast"], 2),
            "win": round(avg["win"] * 100, 1), "top": round(avg["top"] * 100, 1)}

class Board(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows, self.cells, self.url, self.title, self.in_a = [], None, "", "", False
    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.cells, self.url, self.title = [], "", ""
        elif tag == "td" and self.cells is not None:
            self.cells.append("")
        elif tag == "a" and self.cells is not None:
            href = dict(attrs).get("href") or ""
            if "articleId=" in href:
                self.url, self.in_a = urllib.parse.urljoin("https://bbs-pubg.kakaogames.com/gaia/do/pubg/", href), True
    def handle_data(self, data):
        if self.cells:
            self.cells[-1] += data
        if self.in_a:
            self.title += data
    def handle_endtag(self, tag):
        if tag == "a":
            self.in_a = False
        elif tag == "tr":
            if self.url and self.title.strip() and self.cells:
                self.rows.append((" ".join(self.cells[0].split()), " ".join(self.title.split()), self.url, self.cells[-1].strip()))
            self.cells = None

def collect_news(old):
    found = {x["u"]: x for x in old}
    today = datetime.now(timezone(timedelta(hours=9)))
    for board, bbs in (("notice", "PN001"), ("gm", "PN002")):
        try:
            url = f"https://bbs-pubg.kakaogames.com/gaia/do/pubg/{board}/list?bbsId={bbs}"
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=30) as r:
                p = Board()
                p.feed(r.read().decode("utf-8", "replace"))
            print(board, "글", len(p.rows), "개")
            for cat, title, link, date in p.rows:
                if re.fullmatch(r"\d\d\.\d\d\.\d\d", date):
                    date = "20" + date.replace(".", "-")
                elif re.fullmatch(r"\d\d:\d\d", date):
                    date = today.strftime("%Y-%m-%d")
                else:
                    continue
                cat = cat if cat in ("이벤트", "업데이트", "GM소식") else "공지" if board == "notice" else "GM소식"
                found[link] = {"c": cat, "t": title, "u": link, "d": date}
        except Exception as e:
            print(board, "공지 수집 실패:", type(e).__name__)
    return sorted(found.values(), key=lambda x: x["d"], reverse=True)[:80]

def main():
    rows = [l.strip().split(",", 2) for l in open("members.txt", encoding="utf-8-sig") if l.strip()]
    names = [r[0].strip() for r in rows]
    alias = {r[0].strip(): r[1].strip() for r in rows if len(r) > 1}
    joined = {r[0].strip(): r[2].strip() for r in rows if len(r) > 2}
    season = next(s["id"] for s in get("/seasons")["data"] if s["attributes"].get("isCurrentSeason"))
    try:
        old = json.load(open("data.json", encoding="utf-8"))
    except (OSError, ValueError):
        old = {}
    news = collect_news(old.get("news", []))
    if old.get("season") != season:
        old = {}
    seen, records, last = old.get("seen", {}), old.get("records", {}), old.get("last", {})
    members, todo = {}, []
    for i in range(0, len(names), 10):
        q = urllib.parse.quote(",".join(names[i:i + 10]), safe=",")
        for p in get("/players?filter[playerNames]=" + q)["data"]:
            members[p["id"]] = p["attributes"]["name"]
            todo += [m["id"] for m in p["relationships"]["matches"]["data"]]
    for mid in dict.fromkeys(todo):
        if mid in seen:
            continue
        try:
            date, who, rec = parse(mid, members)
        except Exception as e:
            print("경기 건너뜀:", type(e).__name__)
            continue
        seen[mid] = date
        for i in who:
            last[i] = max(last.get(i, ""), date)
        for i, r in rec.items():
            records.setdefault(i, {})[mid] = r
    now = datetime.now(timezone.utc)
    ids = {n: i for i, n in members.items()}
    kst = timezone(timedelta(hours=9))
    players = [{"n": n, "a": alias.get(n, ""), "join": joined.get(n, ""),
                "last": when(last[ids[n]]).astimezone(kst).strftime("%Y-%m-%d") if ids.get(n) in last else "",
                **score(list(records.get(ids.get(n), {}).values()), last.get(ids.get(n)), now)}
               for n in names]
    out = {"updated": now.astimezone(timezone(timedelta(hours=9))).strftime("%Y-%m-%d %H:%M"), "season": season,
           "players": players, "news": news, "records": records, "last": last,
           "seen": {k: v for k, v in seen.items() if (now - when(v)).days < 20}}
    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print(f"{len(members)}/{len(names)}명 조회")

main()
