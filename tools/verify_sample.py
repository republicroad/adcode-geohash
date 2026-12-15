#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# /// script
# requires-python = ">=3.10"
# ///
"""verify_sample.py — 用高德公开 regeo 对拍 geohash6 → adcode。

Key 来源：--key 参数 > AMAP_KEY 环境变量。Key 不写入仓库。
"""
import argparse
import json
import os
import sqlite3
import sys
import urllib.parse
import urllib.request

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

BASE32 = "0123456789bcdefghjkmnpqrstuvwxyz"
REGEO_URL = "https://restapi.amap.com/v3/geocode/regeo"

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


def regeo(lat, lng, key, timeout=10):
    """调用高德公开逆地理 API，返回完整响应。"""
    params = {
        "key": key,
        "location": f"{lng:.6f},{lat:.6f}",   # 经度在前，官方文档要求
        "extensions": "base",
        "output": "JSON",
    }
    url = REGEO_URL + "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=timeout) as response:
        data = json.load(response)
    if data.get("status") != "1":
        raise RuntimeError(f"status={data.get('status')} info={data.get('info')} infocode={data.get('infocode')}")
    return data


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--key", default=os.environ.get("AMAP_KEY"), help="高德 Web 服务 Key；缺省读 AMAP_KEY")
    ap.add_argument("--sample", default=os.path.join(DATA, "sample_cells.json"))
    ap.add_argument("--db", default=os.path.join(DATA, "geohash6_district.sqlite"))
    args = ap.parse_args()

    if not args.key:
        sys.exit("缺少高德 Key：设置环境变量 AMAP_KEY，或传 --key <key>")

    cells = json.load(open(args.sample, encoding="utf-8"))
    conn = sqlite3.connect(args.db)

    n_ok = n_diff = n_miss = 0
    for gh, adcode, boundary in cells:
        lat, lng = gh6_decode_center(gh)
        try:
            d = regeo(lat, lng, args.key)
            got = d["regeocode"]["addressComponent"].get("adcode", "")
            formatted = d["regeocode"].get("formatted_address", "")
        except Exception as e:
            print(f"[MISS] {gh}: {e}")
            n_miss += 1
            continue
        ok = got == adcode
        n_ok += ok
        n_diff += not ok
        print(f"[{'OK ' if ok else 'DIFF'}] {gh} 库={adcode} 高德={got or '(空)'} {formatted[:30]}")

    print(f"\n对拍结果: 一致 {n_ok} / 不一致 {n_diff} / 失败 {n_miss}")
    print("Endpoint: 高德公开 regeo（GCJ-02，同系对拍）")


if __name__ == "__main__":
    main()
