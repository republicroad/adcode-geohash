#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# /// script
# requires-python = ">=3.10"
# ///
"""verify_sample.py — 多供应商对拍 geohash6 → adcode。

供应商（--provider），与 adcode-h3geo/tools/verify_sample.py 对齐：
  selfcheck   免 Key 免外部：纯 Python 射线法对拍 data/districts_raw.json 源多边形
               （与构建侧 shapely 完全独立的实现，验证「独立算法同结论」；默认）
  amap        高德 regeo（需 AMAP_KEY；GCJ-02 同系）

Key 来源：--key 参数 > AMAP_KEY 环境变量。Key 不写入仓库。
默认样本取 data/sample_cells.json；不存在时从 SQLite 随机抽样（--limit/--seed）。
"""
import argparse
import json
import os
import random
import sqlite3
import sys
import time
import urllib.parse
import urllib.request

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

BASE32 = "0123456789bcdefghjkmnpqrstuvwxyz"
REGEO_URL = "https://restapi.amap.com/v3/geocode/regeo"
UA = "adcode-geohash-verify/1.0 (learning project)"

TOOLS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TOOLS)
DATA = os.path.join(ROOT, "data")


def gh6_decode_center(gh):
    """geohash6 → 格心坐标（与 build_geohash.py 网格一致）。"""
    even = False
    lat_lo, lat_hi, lng_lo, lng_hi = -90.0, 90.0, -180.0, 180.0
    for ch in gh:
        v = BASE32.index(ch)
        for shift in (4, 3, 2, 1, 0):
            bit = (v >> shift) & 1
            if even:
                mid = (lng_lo + lng_hi) / 2
                if bit:
                    lng_lo = mid
                else:
                    lng_hi = mid
            else:
                mid = (lat_lo + lat_hi) / 2
                if bit:
                    lat_lo = mid
                else:
                    lat_hi = mid
            even = not even
    return ((lat_lo + lat_hi) / 2, (lng_lo + lng_hi) / 2)


# ---------------------------------------------------------------------------
# 纯 Python 射线法 PIP（selfcheck：与构建侧 shapely 完全独立的实现）
# ---------------------------------------------------------------------------
def pip_ring(lng, lat, ring):
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if (yi > lat) != (yj > lat):
            if lng < (xj - xi) * (lat - yi) / (yj - yi) + xi:
                inside = not inside
        j = i
    return inside


def pip_polygon(lng, lat, rings):
    if not pip_ring(lng, lat, rings[0]):
        return False
    return not any(pip_ring(lng, lat, hole) for hole in rings[1:])


def pip_geom(lng, lat, geom):
    coords = geom["coordinates"]
    if geom["type"] == "Polygon":
        return pip_polygon(lng, lat, coords)
    if geom["type"] == "MultiPolygon":
        return any(pip_polygon(lng, lat, p) for p in coords)
    raise ValueError(f"unknown geometry type {geom['type']}")


class SelfCheck:
    """加载开源 districts_raw.json，bbox 预筛 + 纯 Python 射线法判定。"""

    def __init__(self, path=None):
        path = path or os.path.join(DATA, "districts_raw.json")
        with open(path, encoding="utf-8") as f:
            districts = json.load(f)
        self.units = []
        for d in districts:
            g = d["geometry"]
            polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
            xs = [c[0] for p in polys for r in p for c in r]
            ys = [c[1] for p in polys for r in p for c in r]
            self.units.append(
                (str(d["adcode"]), min(xs), max(xs), min(ys), max(ys), g)
            )

    def geocode(self, lat, lng):  # noqa: ARG002 —— 与其他 provider 同签名
        for adcode, xmin, xmax, ymin, ymax, g in self.units:
            if xmin <= lng <= xmax and ymin <= lat <= ymax:
                if pip_geom(lng, lat, g):
                    return {"adcode": adcode, "formatted": f"selfcheck:{adcode}"}
        return {"adcode": "", "formatted": "(selfcheck 无命中)"}


# ---------------------------------------------------------------------------
# 在线供应商
# ---------------------------------------------------------------------------
def _http_json(url, headers=None, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def regeo_amap(lat, lng, key):
    params = {
        "key": key,
        "location": f"{lng:.6f},{lat:.6f}",   # 高德：经度在前
        "extensions": "base",
        "output": "JSON",
    }
    data = _http_json(REGEO_URL + "?" + urllib.parse.urlencode(params))
    if data.get("status") != "1":
        raise RuntimeError(f"status={data.get('status')} info={data.get('info')}")
    comp = data["regeocode"]["addressComponent"]
    return {
        "adcode": comp.get("adcode", ""),
        "formatted": data["regeocode"].get("formatted_address", "")[:40],
    }


PROVIDERS = {
    "selfcheck": (None, 0.0, "免 Key 免外部，独立算法对拍源多边形"),
    "amap": ("AMAP_KEY", 0.11, "高德 regeo（GCJ-02 同系）"),
}


def load_cells(args):
    """优先读固定样本；缺失时从 SQLite 随机抽样（boundary=0）。"""
    if os.path.exists(args.sample):
        return json.load(open(args.sample, encoding="utf-8"))
    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    cnt = conn.execute(
        "select count(*) from geohash_cells where boundary=0"
    ).fetchone()[0]
    rng = random.Random(args.seed)
    return [
        conn.execute(
            "select gh6,adcode,boundary from geohash_cells "
            "where boundary=0 limit 1 offset ?",
            (off,),
        ).fetchone()
        for off in rng.sample(range(cnt), min(args.limit, cnt))
    ]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", choices=list(PROVIDERS), default="selfcheck")
    ap.add_argument("--key", default=os.environ.get("AMAP_KEY"), help="高德 Key；缺省读 AMAP_KEY")
    ap.add_argument("--sample", default=os.path.join(DATA, "sample_cells.json"))
    ap.add_argument("--db", default=os.path.join(DATA, "geohash6_district.sqlite"))
    ap.add_argument("--limit", type=int, default=10, help="样本缺失时从 SQLite 抽取数量")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    env_key, sleep_s, desc = PROVIDERS[args.provider]
    key = args.key or (os.environ.get(env_key, "") if env_key else "")
    if env_key and not key:
        sys.exit(f"缺少 {args.provider} Key：设置环境变量 {env_key} 或传 --key")

    provider = (
        SelfCheck().geocode
        if args.provider == "selfcheck"
        else (lambda la, lo: regeo_amap(la, lo, key))
    )

    cells = load_cells(args)
    stat = {"OK": 0, "DIFF": 0, "MISS": 0}
    for gh, adcode, boundary in cells:
        lat, lng = gh6_decode_center(gh)
        try:
            r = provider(lat, lng)
        except Exception as e:
            print(f"[MISS] {gh}: {e}")
            stat["MISS"] += 1
            time.sleep(sleep_s)
            continue
        got = r["adcode"]
        if not got:
            tag = "MISS"
            stat["MISS"] += 1
        else:
            ok = got == adcode
            tag = "OK " if ok else "DIFF"
            stat["OK" if ok else "DIFF"] += 1
        print(f"[{tag}] {gh} b={boundary} 库={adcode} {args.provider}={got or '(空)'} {r['formatted']}")
        time.sleep(sleep_s)

    print(f"\n对拍结果 ({args.provider}): OK {stat['OK']} / DIFF {stat['DIFF']} / 无命中或失败 {stat['MISS']}")
    print(f"Endpoint: {desc}")


if __name__ == "__main__":
    main()
