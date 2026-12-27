import concurrent.futures
import re
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parent
UA = "okhttp/3.15"

SOURCES = [
    "https://raw.githubusercontent.com/suxuang/myIPTV/main/ipv4.m3u",
    "https://raw.githubusercontent.com/vbskycn/iptv/master/tv/iptv4.m3u",
]

LOW_RES_PAT = re.compile(r"(?:^|[^0-9])(240|360|480|540|576|720)[pP]?(?:[^0-9]|$)|标清|\bSD\b|\bLD\b", re.I)
HIGH_RES_HINT = re.compile(r"(?:1080|2160|4[kK]|UHD|FHD|超清|蓝光)", re.I)

# Order: 中央 -> 地方 -> 港澳台
CCTV_PAT = re.compile(r"(?:CCTV|CGTN|中央|央视)", re.I)
HKTW_PAT = re.compile(
    r"(?:翡翠|明珠|TVB|ViuTV|HOY|凤凰|鳳凰|澳视|澳亞|澳亚|澳门|澳門|香港|港澳|港台|RTHK|中天|东森|東森|民视|民視|TVBS|台视|台視|华视|華視|公视|公視|年代|三立|非凡|八大|纬来|緯來)",
    re.I,
)
LOCAL_SKIP_PAT = re.compile(r"(?:支持作者|更新时间|测试|轮播|斗鱼|虎牙|短剧|AI|游戏|电竞|解说|延禧|三国|水浒|包青天|狄仁杰|爱情公寓|亮剑|雪豹)", re.I)


def fetch_text(url: str, timeout: int = 8) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def classify(group: str, name: str) -> str | None:
    if LOCAL_SKIP_PAT.search(name) or LOCAL_SKIP_PAT.search(group):
        return None
    if HKTW_PAT.search(name) or any(k in group for k in ("港澳代理", "港澳台")):
        return "港澳台"
    if CCTV_PAT.search(name) or any(k in group for k in ("央视频道", "央视高清", "咪咕央视")):
        return "中央"
    if any(k in group for k in ("卫视频道", "4K频道", "地方频道")) or "卫视" in name:
        return "地方"
    return None


def parse_candidates() -> list[dict]:
    seen_urls = set()
    candidates = []
    for src in SOURCES:
        try:
            text = fetch_text(src, timeout=10)
        except Exception as exc:
            print(f"[FETCH ERR] {src}: {exc}")
            continue
        lines = text.splitlines()
        for i, line in enumerate(lines):
            if not line.startswith("#EXTINF:") or i + 1 >= len(lines):
                continue
            url = lines[i + 1].strip()
            if not url.startswith("http") or url in seen_urls:
                continue
            m_grp = re.search(r'group-title="([^"]*)"', line)
            group = m_grp.group(1) if m_grp else ""
            name = line.split(",")[-1].strip()
            target_cat = classify(group, name)
            if not target_cat:
                continue
            # Drop obvious low-res labels immediately
            if LOW_RES_PAT.search(name) or LOW_RES_PAT.search(url):
                continue
            seen_urls.add(url)
            # Build clean #EXTINF preserving logo/tvg-id if present
            new_inf = re.sub(r'group-title="[^"]*"', f'group-title="{target_cat}"', line)
            if 'group-title="' not in new_inf:
                parts = new_inf.split(",", 1)
                new_inf = f'{parts[0]} group-title="{target_cat}",{parts[1]}'
            candidates.append({
                "cat": target_cat,
                "name": name,
                "inf": new_inf,
                "url": url,
                "has_hint": bool(HIGH_RES_HINT.search(name) or HIGH_RES_HINT.search(url)),
            })
    return candidates


def verify_stream(item: dict) -> dict | None:
    url = item["url"]
    t0 = time.monotonic()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=3.5) as resp:
            if not (200 <= resp.status < 400):
                return None
            body = resp.read(32768).decode("utf-8", errors="replace")
    except Exception:
        return None

    if "#EXT-X-ENDLIST" in body:
        return None

    # If master playlist, enforce real resolution >= 1080p!
    max_height = 0
    if "#EXT-X-STREAM-INF" in body:
        res_matches = re.findall(r"RESOLUTION=(\d+)x(\d+)", body)
        if res_matches:
            max_height = max(int(h) for _, h in res_matches)
            max_width = max(int(w) for w, _ in res_matches)
            if max_height < 1080 and max_width < 1920:
                return None
        # Fetch first child playlist to ensure not ENDLIST loop
        child = next((ln.strip() for ln in body.splitlines() if ln.strip() and not ln.startswith("#")), None)
        if child:
            if not child.startswith("http"):
                from urllib.parse import urljoin
                child = urljoin(url, child)
            try:
                req2 = urllib.request.Request(child, headers={"User-Agent": UA})
                with urllib.request.urlopen(req2, timeout=3.5) as r2:
                    if not (200 <= r2.status < 400):
                        return None
                    b2 = r2.read(16384).decode("utf-8", errors="replace")
                    if "#EXT-X-ENDLIST" in b2:
                        return None
            except Exception:
                return None
    elif not item["has_hint"]:
        # Single-media playlist without master RESOLUTION info and no 1080p/4K hint:
        # strictly skip if not explicitly tagged high-res? Keep only if verified playlist has valid EXTINF segments
        if "#EXTM3U" not in body and "#EXTINF" not in body:
            return None
        # Require explicit high-res hint for non-master streams to enforce >= 1080p strictly
        if not ("4K" in item["name"].upper() or "1080" in item["name"] or "高清" in item["name"] or item["cat"] == "港澳台"):
            return None

    latency_ms = (time.monotonic() - t0) * 1000
    return {**item, "latency_ms": latency_ms, "height": max_height}


def main():
    cands = parse_candidates()
    print(f"Parsed {len(cands)} candidate streams across 中央/地方/港澳台.")

    # Prioritize faster bounded check per category
    per_cat_limit = {"中央": 80, "地方": 100, "港澳台": 80}
    selected = []
    counts = {"中央": 0, "地方": 0, "港澳台": 0}
    # Put hinted 1080p/4K streams first within each category
    cands.sort(key=lambda x: (not x["has_hint"], x["name"]))
    for c in cands:
        if counts[c["cat"]] < per_cat_limit[c["cat"]]:
            selected.append(c)
            counts[c["cat"]] += 1

    print(f"Probing {len(selected)} streams concurrently...")
    verified = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as ex:
        for res in ex.map(verify_stream, selected):
            if res:
                verified.append(res)

    # Deduplicate by (cat, name) keeping up to 2 fastest lines per channel
    order = ["中央", "地方", "港澳台"]
    out = ["#EXTM3U"]
    cat_counts = {}
    for cat in order:
        cat_items = [v for v in verified if v["cat"] == cat]
        cat_items.sort(key=lambda x: (-x["height"], x["latency_ms"]))
        per_name = {}
        kept = []
        for item in cat_items:
            key = re.sub(r"\s+", "", item["name"]).lower()
            if per_name.get(key, 0) >= 2:
                continue
            per_name[key] = per_name.get(key, 0) + 1
            kept.append(item)
            out.append(item["inf"])
            out.append(item["url"])
        cat_counts[cat] = len(kept)
        print(f"[{cat}] kept {len(kept)} verified streams")

    total = sum(cat_counts.values())
    out_path = ROOT / "mytv_live.m3u"
    if total >= 5:
        out_path.write_text("\n".join(out), encoding="utf-8")
        print(f"Wrote {out_path.name} with {total} total channels ({cat_counts}).")
    else:
        print(f"Skipped overwrite: only {total} channels passed.")


if __name__ == "__main__":
    main()
