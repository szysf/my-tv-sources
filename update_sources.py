import json
import re
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parent
UA = "okhttp/3.15"

VOD_CANDIDATES = [
    {
        "key": "zuida",
        "name": "💎最大高清(免登录)",
        "api": "https://api.zuidapi.com/api.php/provide/vod/",
        "categories": ["国产剧","战争片","古装仙侠","港剧","台剧","4K电影","邵氏电影","年代穿越","剧情片","动作片","喜剧片","纪录片","大陆综艺","港台综艺","欧美剧","韩剧","日剧","泰剧","海外剧","日韩综艺","欧美综艺","国产动漫","港台动漫","日韩动漫","欧美动漫","动画片","科幻片","爱情片","恐怖片"],
    },
    {
        "key": "jinying",
        "name": "⚡金鹰高清(免登录)",
        "api": "https://jyzyapi.com/provide/vod/",
        "categories": ["内地剧","战争片","古装仙侠","香港剧","台湾剧","重生民国","剧情片","动作片","喜剧片","记录片","大陆综艺","港台综艺","欧美剧","韩剧","日剧","马泰剧","日韩综艺","欧美综艺","动画片","中国动漫","日本动漫","欧美动漫","科幻片","爱情片","恐怖片"],
    },
    {
        "key": "hongniu",
        "name": "📺红牛高清(免登录)",
        "api": "https://www.hongniuzy2.com/api.php/provide/vod/",
        "categories": ["国产剧","战争片","古装仙侠","港澳剧","台湾剧","重生民国","剧情片","动作片","喜剧片","纪录片","大陆综艺","港台综艺","欧美剧","韩剧","日剧","泰剧","日韩综艺","欧美综艺","动漫电影","中国动漫","日本动漫","欧美动漫","科幻片","爱情片","恐怖片"],
    },
    {
        "key": "modu",
        "name": "🎬魔都高清(免登录)",
        "api": "https://www.mdzyapi.com/api.php/provide/vod/",
        "categories": ["国产剧","战争片","古装片","香港剧","台湾剧","历史片","悬疑片","犯罪片","家庭片","剧情片","动作片","喜剧片","记录片","大陆综艺","港台综艺","欧美剧","韩国剧","日本剧","泰国剧","海外剧","日韩综艺","欧美综艺","国产动漫","日韩动漫","欧美动漫","港台动漫","动漫电影","科幻片","爱情片","惊悚片","恐怖片","灾难片"],
    },
    {
        "key": "huya",
        "name": "🐯虎牙高清(免登录)",
        "api": "https://www.huyaapi.com/api.php/provide/vod/",
        "categories": ["内地剧","战争片","香港剧","台湾剧","剧情片","动作片","喜剧片","记录片","大陆综艺","港台综艺","欧美剧","韩剧","日剧","泰剧","日韩综艺","欧美综艺","科幻片","爱情片","恐怖片"],
    },
    {
        "key": "guangsu",
        "name": "🚀光速高清(免登录)",
        "api": "https://api.guangsuapi.com/api.php/provide/vod/",
        "categories": ["国产剧","战争片","香港剧","台湾剧","剧情片","动作片","喜剧片","记录片","大陆综艺","港台综艺","欧美剧","韩剧","日剧","泰剧","日韩综艺","欧美综艺","科幻片","爱情片","恐怖片"],
    },
    {
        "key": "liangzi",
        "name": "💫量子高清(免登录)",
        "api": "https://cj.lziapi.com/api.php/provide/vod/",
        "categories": ["国产剧","战争片","香港剧","台湾剧","剧情片","动作片","喜剧片","记录片","大陆综艺","港台综艺","欧美剧","韩国剧","日本剧","海外剧","日韩综艺","欧美综艺","科幻片","爱情片","恐怖片"],
    },
    {
        "key": "feifan",
        "name": "🔥非凡高清(免登录)",
        "api": "https://cj.ffzyapi.com/api.php/provide/vod/",
        "categories": ["国产剧","战争片","香港剧","台湾剧","剧情片","动作片","喜剧片","记录片","大陆综艺","港台综艺","欧美剧","韩国剧","日本剧","海外剧","日韩综艺","欧美综艺","科幻片","爱情片","恐怖片"],
    },
]

LIVE_SOURCE_URL = "https://raw.githubusercontent.com/suxuang/myIPTV/main/ipv4.m3u"
LIVE_GROUPS = [
    ("4K频道", "4K超清", 16),
    ("港澳代理", "港台精选", 30),
    ("电视剧频道", "经典电视剧", 20),
]


def fetch_text(url: str, timeout: int = 6) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def check_url_ok(url: str, timeout: int = 4) -> float | None:
    t0 = time.monotonic()
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        if 200 <= resp.status < 400:
            body = resp.read(8192).decode("utf-8", errors="replace")
            if "#EXT-X-ENDLIST" in body:
                return None
            return (time.monotonic() - t0) * 1000
    return None


def test_vod_candidates():
    """Verify curated domestic-tested sites in fixed priority order.
    Never silently re-sort by overseas GitHub Actions latency, and never drop
    a curated site unless its API endpoint itself is unreachable/broken.
    """
    primary_keys = ("zuida", "jinying", "hongniu", "modu")
    working_primary = []
    backups = []
    for c in VOD_CANDIDATES:
        is_primary = c["key"] in primary_keys
        try:
            data = json.loads(fetch_text(c["api"] + "?ac=videolist&pg=1", timeout=8))
            items = data.get("list") or []
            if is_primary:
                if len(items) > 0:
                    working_primary.append(c)
                    print(f"[VOD PRIMARY OK] {c['name']}: API alive ({len(items)} items)")
                else:
                    print(f"[VOD PRIMARY EMPTY] {c['name']}: keeping caution")
                continue

            # For backup sites (only used if a primary API dies), test real m3u8 reachability
            ok_count = 0
            tested = 0
            best_ms = 99999.0
            for item in items[:4]:
                play = item.get("vod_play_url") or ""
                matches = re.findall(r"(https?://[^#\$\s]+\.m3u8)", play)
                if not matches:
                    continue
                tested += 1
                try:
                    ms = check_url_ok(matches[-1], timeout=4)
                    if ms is not None:
                        ok_count += 1
                        best_ms = min(best_ms, ms)
                except Exception:
                    pass
            if tested > 0 and ok_count >= 1:
                backups.append((ok_count, -best_ms, c))
                print(f"[VOD BACKUP OK] {c['name']}: {ok_count}/{tested}, best={best_ms:.0f}ms")
            else:
                print(f"[VOD BACKUP DROP] {c['name']}: {ok_count}/{tested}")
        except Exception as exc:
            print(f"[VOD ERR] {c['name']}: {exc}")

    # Preserve exact curated priority order for primary sites
    order_map = {k: i for i, k in enumerate(primary_keys)}
    working_primary.sort(key=lambda c: order_map[c["key"]])
    result = list(working_primary)
    if len(result) < 4:
        backups.sort(key=lambda x: (x[0], x[1]), reverse=True)
        for _, _, b in backups:
            if len(result) >= 4:
                break
            result.append(b)
    return result


def build_clean_m3u() -> list[str]:
    text = fetch_text(LIVE_SOURCE_URL, timeout=10)
    lines = text.splitlines()
    out = ["#EXTM3U"]
    kept_total = 0
    for src_group, dst_group, limit in LIVE_GROUPS:
        entries = []
        pattern = re.compile(rf'^#EXTINF:.*group-title="{re.escape(src_group)}"')
        for i, line in enumerate(lines):
            if pattern.match(line) and i + 1 < len(lines) and lines[i + 1].startswith("http"):
                entries.append((line, lines[i + 1].strip()))
        ok_group = 0
        for inf, url in entries[:limit]:
            try:
                ms = check_url_ok(url, timeout=3)
                if ms is not None:
                    new_inf = re.sub(r'group-title="[^"]+"', f'group-title="{dst_group}"', inf)
                    out.append(new_inf)
                    out.append(url)
                    ok_group += 1
                    kept_total += 1
            except Exception:
                pass
        print(f"[LIVE] {dst_group}: kept {ok_group}/{min(limit, len(entries))}")
    return out if kept_total >= 5 else []


def main():
    existing_cfg_path = ROOT / "fty_clean.json"
    existing_m3u_path = ROOT / "lives_clean.m3u"

    # Load existing lives entries so we preserve the exact repo URL
    existing_lives = []
    if existing_cfg_path.exists():
        try:
            existing_lives = json.loads(existing_cfg_path.read_text(encoding="utf-8")).get("lives") or []
        except Exception:
            pass

    top_vod = test_vod_candidates()
    if len(top_vod) >= 2:
        sites = [
            {
                "key": s["key"],
                "name": s["name"],
                "type": 1,
                "api": s["api"],
                "searchable": 1,
                "quickSearch": 1,
                "filterable": 1,
                "changeable": 1,
                "categories": s["categories"],
            }
            for s in top_vod
        ]
        cfg = {"wallpaper": "", "sites": sites, "lives": existing_lives}
        existing_cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Updated fty_clean.json with {len(sites)} verified VOD sites.")
    else:
        print(f"Kept existing fty_clean.json (only {len(top_vod)} VOD sites passed from CI runner).")

    m3u_lines = build_clean_m3u()
    if m3u_lines:
        existing_m3u_path.write_text("\n".join(m3u_lines), encoding="utf-8")
        print(f"Updated lives_clean.m3u ({len(m3u_lines) // 2} channels).")
    else:
        print("Kept existing lives_clean.m3u (too few live streams passed from CI runner).")


if __name__ == "__main__":
    main()
