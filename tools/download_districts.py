#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""download_districts.py — 从 DataV areas_v3 逐市下载全国县级边界（增量缓存）"""
import json
import os
import sys
import time

try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass
import requests

BASE = 'https://geo.datav.aliyun.com/areas_v3/bound'
TOOLS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TOOLS)
DATA = os.path.join(ROOT, 'data')
CACHE = os.path.join(DATA, 'adcode_geojson')
os.makedirs(CACHE, exist_ok=True)


def fetch(adcode_full, cache_name):
    path = os.path.join(CACHE, cache_name)
    if os.path.exists(path + '.404'):
        raise RuntimeError(f'404 {adcode_full} (cached)')
    if os.path.exists(path) and os.path.getsize(path) > 100:
        return json.load(open(path, encoding='utf-8'))
    for attempt in range(3):
        try:
            r = requests.get(f'{BASE}/{adcode_full}.json', timeout=30)
            if r.status_code == 404:
                raise RuntimeError(f'404 {adcode_full}')
            if r.status_code == 200 and r.text.startswith('{'):
                d = r.json()
                with open(path, 'w', encoding='utf-8') as f:
                    json.dump(d, f, ensure_ascii=False)
                return d
        except Exception as e:
            if '404' in str(e):
                with open(path + '.404', 'w') as f:
                    f.write('404')
                raise
            print(f'  retry {attempt+1} {adcode_full}: {e}', flush=True)
        time.sleep(3 * (attempt + 1))
    raise RuntimeError(f'下载失败 {adcode_full}')


def main():
    provinces = fetch('100000_full', '100000_full.json')['features']
    p_codes = [(str(f['properties']['adcode']), f['properties']['name'])
               for f in provinces if f['properties'].get('level') == 'province']
    print(f'省级 {len(p_codes)} 个', flush=True)

    city_codes = []
    skip = []
    districts = []
    for ad, name in p_codes:
        try:
            d = fetch(f'{ad}_full', f'{ad}_full.json')
        except Exception as e:
            # 710000(台湾) 等无县级 children 的省级——跳过并记录
            skip.append((ad, name, str(e)[:60]))
            continue
        for f in d['features']:
            p = f['properties']
            if p.get('level') == 'city':
                if (p.get('childrenNum') or 0) == 0 and f.get('geometry'):
                    # 不设区的地级市（东莞/中山/济源/海南县市/兵团市）——全市即县级单元
                    districts.append({'adcode': str(p['adcode']), 'name': p['name'],
                                      'parent': str((p.get('parent') or {}).get('adcode') or '100000'),
                                      'geometry': f['geometry']})
                else:
                    city_codes.append((p['adcode'], p['name']))
            elif p.get('level') == 'district' and f.get('geometry'):
                # 直辖市辖区/省直辖县级市（济源/东莞/海南县市等）——边界就在省级 full 里
                districts.append({'adcode': str(p['adcode']), 'name': p['name'],
                                  'parent': str((p.get('parent') or {}).get('adcode') or '100000'),
                                  'geometry': f['geometry']})
            elif p.get('level') == 'district':
                city_codes.append((p['adcode'], p['name']))
    print(f'地级 {len(city_codes)} 个（含省直辖县级）；跳过省级 {skip}', flush=True)

    n_ok, n_fail = 0, []
    for i, (ad, name) in enumerate(city_codes):
        try:
            d = fetch(f'{ad}_full', f'{ad}_full.json')
            n = 0
            for f in d['features']:
                p = f['properties']
                if p.get('level') == 'district' and f.get('geometry'):
                    districts.append({'adcode': str(p['adcode']), 'name': p['name'],
                                      'parent': str(ad), 'geometry': f['geometry']})
                    n += 1
            n_ok += 1
            if (i + 1) % 20 == 0:
                print(f'  [{i+1}/{len(city_codes)}] 已收县级 {len(districts)} 个（当前 {name} {n}）', flush=True)
        except Exception as e:
            n_fail.append((ad, name, str(e)[:80]))
        time.sleep(0.3)

    with open(os.path.join(DATA, 'districts_raw.json'), 'w', encoding='utf-8') as f:
        json.dump(districts, f, ensure_ascii=False)
    print(f'完成：市 {n_ok}/{len(city_codes)}，县级 feature {len(districts)} 个', flush=True)
    if n_fail:
        print('失败：', n_fail, flush=True)
        sys.exit(1)


if __name__ == '__main__':
    main()
