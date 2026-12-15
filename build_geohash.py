#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# /// script
# requires-python = ">=3.10"
# dependencies = ["shapely", "numpy"]
# ///
"""build_geohash.py — 构建 geohash6 → 区县 adcode 映射（JSON + SQLite）

输入：data/districts_raw.json（tools/download_districts.py 产物，GCJ-02 县级边界）
算法（numpy 向量化）：
  ① 按县 bbox 切片，shapely.contains_xy 批量判定格心 → 唯一归属（先到无错：格心只属一个县）
  ② 未归属格 5 点投票（格心+四角，contains_xy×5）→ ≥3 票归县且 boundary=1，否则无主跳过
输出：
  data/geohash6_district.json   {"admin_names": {...}, "geohash_cells": [[gh6, adcode, boundary], ...]}
  data/geohash6_district.sqlite geohash_cells(gh6 PK, adcode, boundary) + admin_names(adcode PK, province, city, district)
"""
import json
import os
import sys
import time

try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass

import numpy as np
import shapely
from shapely.geometry import shape
from shapely.prepared import prep

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, 'data')
CACHE = os.path.join(DATA, 'adcode_geojson')
BASE32 = '0123456789bcdefghjkmnpqrstuvwxyz'
LAT_STEP = 180.0 / (1 << 15)   # geohash6 纬向步长 0.005493°
LNG_STEP = 360.0 / (1 << 15)   # 经向步长 0.010986°
LAT_MIN, LAT_MAX = 3.0, 54.0
LNG_MIN, LNG_MAX = 73.0, 136.0
I0, I1 = int((LAT_MIN + 90) / LAT_STEP), int((LAT_MAX + 90) / LAT_STEP) + 1
J0, J1 = int((LNG_MIN + 180) / LNG_STEP), int((LNG_MAX + 180) / LNG_STEP) + 1
NJ = J1 - J0


def geohash6(i_lat, i_lng):
    """网格索引 → geohash6（对格心点做标准编码）"""
    lat = (i_lat + 0.5) * LAT_STEP - 90.0
    lng = (i_lng + 0.5) * LNG_STEP - 180.0
    lat_lo, lat_hi, lng_lo, lng_hi = -90.0, 90.0, -180.0, 180.0
    out = []
    even = False  # 首位编码经度
    v = 0
    for _ in range(6):
        for _ in range(5):
            if even:
                mid = (lng_lo + lng_hi) / 2
                if lng >= mid:
                    v = (v << 1) | 1
                    lng_lo = mid
                else:
                    v <<= 1
                    lng_hi = mid
            else:
                mid = (lat_lo + lat_hi) / 2
                if lat >= mid:
                    v = (v << 1) | 1
                    lat_lo = mid
                else:
                    v <<= 1
                    lat_hi = mid
            even = not even
        out.append(BASE32[v])
        v = 0
    return ''.join(out)


def main():
    t0 = time.time()
    raw = json.load(open(os.path.join(DATA, 'districts_raw.json'), encoding='utf-8'))
    print(f'县级 feature {len(raw)} 个', flush=True)

    # 名称映射（adcode→name 聚合自 data/adcode_geojson 缓存全部层级）
    names = {}
    cache = CACHE
    for fn in os.listdir(cache):
        if not fn.endswith('_full.json'):
            continue
        try:
            d = json.load(open(os.path.join(cache, fn), encoding='utf-8'))
        except Exception:
            continue
        for f in d['features']:
            p = f['properties']
            names[p['adcode']] = p['name']

    rows = []
    for f in raw:
        ad, parent, d_name = f['adcode'], f['parent'], f['name']
        p_ad = ad[:2] + '0000'
        p_name = names.get(p_ad, '')
        c_name = names.get(parent, '')
        if c_name.endswith('市辖区') or c_name in ('县', '省直辖县级行政区划'):
            c_name = p_name
        rows.append({'adcode': ad, 'p': p_name, 'c': c_name or p_name, 'd': d_name})
    adcode_idx = {r['adcode']: i for i, r in enumerate(rows)}
    print(f'名称映射 {len(rows)} 条', flush=True)

    geoms = []
    geoms_raw = []
    for f in raw:
        g = shape(f['geometry'])
        shapely.prepare(g)          # 显式 prepared，后续 GEOS 判定走缓存结构
        geoms_raw.append(g)
        geoms.append(g)

    n_grid = (I1 - I0) * NJ
    assign = np.full(n_grid, -1, dtype=np.int32)
    bflag = np.zeros(n_grid, dtype=np.uint8)
    print(f'网格 {I1 - I0}x{NJ}={n_grid} 格（内存 assign+flag ~266MB）', flush=True)

    def bbox_slice(g):
        lo, la, hi_, hib = g.bounds
        return (max(I0, int((la + 90) / LAT_STEP)), min(I1 - 1, int((hib + 90) / LAT_STEP)),
                max(J0, int((lo + 180) / LNG_STEP)), min(J1 - 1, int((hi_ + 180) / LNG_STEP)))

    # 阶段 1：格心判定
    t1 = time.time()
    for ci, (pr, g) in enumerate(zip(geoms, geoms_raw)):
        i_f, i_t, j_f, j_t = bbox_slice(g)
        if i_f > i_t or j_f > j_t:
            continue
        sub = assign[(i_f - I0) * NJ:(i_t - I0 + 1) * NJ].reshape(i_t - i_f + 1, NJ)[:, j_f - J0:j_t - J0 + 1]
        free = sub == -1
        if not free.any():
            continue
        xs = (np.arange(j_f, j_t + 1) + 0.5) * LNG_STEP - 180.0
        ys = (np.arange(i_f, i_t + 1) + 0.5) * LAT_STEP - 90.0
        X, Y = np.meshgrid(xs, ys)
        hit = free & shapely.contains_xy(pr, X, Y)
        sub[hit] = adcode_idx[raw[ci]['adcode']]
        if (ci + 1) % 300 == 0:
            print(f'  [{ci+1}/{len(geoms)}] 已归属 {(assign != -1).sum()}（{time.time()-t1:.0f}s）', flush=True)
    print(f'阶段1 完成：归属 {(assign != -1).sum()} 格（{time.time()-t1:.0f}s）', flush=True)

    # 阶段 2：未归属格 5 点投票（仅边界带）
    t2 = time.time()
    for ci, (pr, g) in enumerate(zip(geoms, geoms_raw)):
        i_f, i_t, j_f, j_t = bbox_slice(g)
        if i_f > i_t or j_f > j_t:
            continue
        sub = assign[(i_f - I0) * NJ:(i_t - I0 + 1) * NJ].reshape(i_t - i_f + 1, NJ)[:, j_f - J0:j_t - J0 + 1]
        bsub = bflag[(i_f - I0) * NJ:(i_t - I0 + 1) * NJ].reshape(i_t - i_f + 1, NJ)[:, j_f - J0:j_t - J0 + 1]
        pending = sub == -1
        if not pending.any():
            continue
        xs = (np.arange(j_f, j_t + 1) + 0.5) * LNG_STEP - 180.0
        ys = (np.arange(i_f, i_t + 1) + 0.5) * LAT_STEP - 90.0
        X, Y = np.meshgrid(xs, ys)
        votes = shapely.contains_xy(pr, X, Y).astype(np.uint8)
        votes += shapely.contains_xy(pr, X - LNG_STEP / 2, Y - LAT_STEP / 2)
        votes += shapely.contains_xy(pr, X + LNG_STEP / 2, Y - LAT_STEP / 2)
        votes += shapely.contains_xy(pr, X - LNG_STEP / 2, Y + LAT_STEP / 2)
        votes += shapely.contains_xy(pr, X + LNG_STEP / 2, Y + LAT_STEP / 2)
        hit = pending & (votes >= 3)
        sub[hit] = adcode_idx[raw[ci]['adcode']]
        bsub[hit] = 1
        if (ci + 1) % 400 == 0:
            print(f'  [{ci+1}/{len(geoms)}] 边界格 {(bflag == 1).sum()}（{time.time()-t2:.0f}s）', flush=True)
    print(f'阶段2 完成：边界格 {(bflag == 1).sum()}（{time.time()-t2:.0f}s）', flush=True)

    # 编码 + 输出
    t3 = time.time()
    names_full = {r['adcode']: {'p': r['p'], 'c': r['c'], 'd': r['d']} for r in rows}
    filled = np.nonzero(assign != -1)[0]
    n_total = len(filled)
    print(f'总格子 {n_total}，开始编码+写文件', flush=True)

    import sqlite3
    db = os.path.join(DATA, 'geohash6_district.sqlite')
    if os.path.exists(db):
        os.remove(db)
    conn = sqlite3.connect(db)
    conn.executescript('''
CREATE TABLE admin_names (adcode TEXT PRIMARY KEY, province TEXT, city TEXT, district TEXT);
CREATE TABLE geohash_cells (gh6 TEXT PRIMARY KEY, adcode TEXT, boundary INTEGER);
''')
    conn.executemany('INSERT INTO admin_names VALUES (?,?,?,?)',
                     [(ad, v['p'], v['c'], v['d']) for ad, v in names_full.items()])

    with open(os.path.join(DATA, 'geohash6_district.json'), 'w', encoding='utf-8') as fj:
        fj.write('{"admin_names":')
        json.dump(names_full, fj, ensure_ascii=False, separators=(',', ':'))
        fj.write(',"geohash_cells":[')
        buf_sql = []
        buf_json = []
        for k, idx in enumerate(filled):
            i, j = divmod(idx, NJ)
            gh = geohash6(i + I0, j + J0)
            ad = rows[assign[idx]]['adcode']
            b = int(bflag[idx])
            buf_json.append(f'["{gh}","{ad}",{b}]')
            buf_sql.append((gh, ad, b))
            if len(buf_sql) >= 500000:
                conn.executemany('INSERT INTO geohash_cells VALUES (?,?,?)', buf_sql)
                fj.write(','.join(buf_json))
                buf_sql, buf_json = [], []
        if buf_sql:
            conn.executemany('INSERT INTO geohash_cells VALUES (?,?,?)', buf_sql)
            fj.write(','.join(buf_json))
        fj.write(']}')
    conn.commit()
    conn.close()
    print(f'JSON+SQLite 写完（总耗时 {time.time()-t3:.0f}s 编码写库 / {time.time()-t0:.0f}s 全程）', flush=True)


if __name__ == '__main__':
    main()
