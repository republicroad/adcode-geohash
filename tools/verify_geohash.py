#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# /// script
# requires-python = ">=3.10"
# dependencies = ["shapely"]
# ///
"""校验 geohash6→adcode 产物：计数、JSON/SQLite 一致、几何抽样。

与 adcode-h3geo/tools/verify_h3.py 同构，改用本仓库的开源数据：
  - SQLite quick_check + 计数（cells/names/distinct/boundary/orphan/missing）
  - JSON 紧凑数组流式计数与 boundary 统计，比对 SQLite
  - 几何抽样：对 data/districts_raw.json（开源 DataV 县级边界）用 shapely
    判定格心 in/out，验证 boundary=0 格心在归属县内、boundary=1 格心在归属县外。

数据文件不入库，运行前需自行准备 data/ 下的 sqlite/json/source。
"""
import argparse
import json
import random
import re
import sqlite3
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from shapely.geometry import Point, shape
from shapely.validation import make_valid

PAT = re.compile(rb'\["([0-9a-z]{6})","(\d{6})",([01])\]')
BASE32 = "0123456789bcdefghjkmnpqrstuvwxyz"
LAT_STEP = 180.0 / (1 << 15)
LNG_STEP = 360.0 / (1 << 15)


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


def load_geoms(source_path):
    """从开源 districts_raw.json 加载 adcode → shapely geometry。"""
    geoms = {}
    with open(source_path, encoding="utf-8") as f:
        data = json.load(f)
    for d in data:
        g = shape(d["geometry"])
        if not g.is_valid:
            g = make_valid(g)
        geoms[str(d["adcode"])] = g
    return geoms


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sqlite", default="data/geohash6_district.sqlite")
    ap.add_argument("--json", default="data/geohash6_district.json")
    ap.add_argument("--source", default="data/districts_raw.json")
    args = ap.parse_args()

    conn = sqlite3.connect(f"file:{args.sqlite}?mode=ro", uri=True)
    q = lambda s: conn.execute(s).fetchone()[0]
    print("quick_check:", conn.execute("pragma quick_check").fetchone()[0])
    cells = q("select count(*) from geohash_cells")
    names = q("select count(*) from admin_names")
    distinct = q("select count(distinct adcode) from geohash_cells")
    boundary = q("select count(*) from geohash_cells where boundary=1")
    orphan = q(
        "select count(*) from geohash_cells c left join admin_names n "
        "on c.adcode=n.adcode where n.adcode is null"
    )
    missing = q(
        "select count(*) from admin_names n left join geohash_cells g "
        "on n.adcode=g.adcode where g.adcode is null"
    )
    print(
        f"sqlite: cells={cells} names={names} distinct_adcodes={distinct} "
        f"boundary={boundary} orphan={orphan} missing={missing}"
    )
    if missing:
        examples = conn.execute(
            "select n.adcode from admin_names n left join geohash_cells g "
            "on n.adcode=g.adcode where g.adcode is null limit 10"
        ).fetchall()
        print("missing adcodes:", [r[0] for r in examples])

    # JSON 紧凑数组流式计数（不整文件载入内存）
    n_json = n_json_b = 0
    tail = b""
    with open(args.json, "rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            buf = tail + chunk
            ms = list(PAT.finditer(buf))
            tail = buf[ms[-1].end():] if ms else buf[-30:]
            for m in ms:
                n_json += 1
                n_json_b += int(m.group(3))
    print(f"json: cells={n_json} boundary={n_json_b}")
    print("json/sqlite match:", n_json == cells and n_json_b == boundary)

    # 几何抽样（开源数据，与构建侧 shapely 独立校验 in/out 语义）
    geoms = load_geoms(args.source)
    random.seed(42)
    for flag, want in ((0, 500), (1, 200)):
        cnt = conn.execute(
            "select count(*) from geohash_cells where boundary=?", (flag,)
        ).fetchone()[0]
        if cnt == 0:
            continue
        n = min(want, cnt)
        off = random.randrange(cnt - n + 1)
        rows = conn.execute(
            "select gh6,adcode from geohash_cells where boundary=? limit ? offset ?",
            (flag, n, off),
        ).fetchall()
        ok = out = no_geom = 0
        for gh, ad in rows:
            g = geoms.get(ad)
            if g is None:
                no_geom += 1
                continue
            lat, lng = gh6_decode_center(gh)
            inside = g.contains(Point(lng, lat))
            if inside == (flag == 0):
                ok += 1
            else:
                out += 1
        print(
            f"boundary={flag}: sampled={len(rows)} ok={ok} out={out} no_geom={no_geom}"
        )


if __name__ == "__main__":
    main()
