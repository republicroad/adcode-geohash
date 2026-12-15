# geohash6 → 行政区划 映射数据集

> 全国「6 位 geohash 格子 → 区县 adcode」离线映射。坐标转 geohash 后纯查表判定省/市/区，
> **零 API 调用、零外部依赖、可回刷全历史**；边界与坐标采用 GCJ-02，输出中国国标 adcode（GB/T 2260，6 位）——地理编码规模化的业界正解（相对于逐点调逆地理 API）。

仓库定位：个人学习用途，代码与文档公开分享；数据来自公开数据源，仅供学习与验证。许可协议见 [§七](#七许可协议)。

## 一、文件清单

| 文件 | 大小 | 内容 |
|---|---|---|
| `data/geohash6_district.sqlite` | 651 MB | 主形态。表 `geohash_cells`（gh6 主键 / adcode / boundary）+ 表 `admin_names`（adcode → 省/市/区名）。点查 <1ms |
| `data/geohash6_district.json` | 334 MB | 同内容 JSON 版（names 字典 + cells 紧凑数组 `[[gh6, adcode, boundary], ...]`），供非 Python 环境读取 |
| `data/districts_raw.json` | 25 MB | 输入源：全国县级边界 GeoJSON（DataV areas_v3，GCJ-02） |
| `data/adcode_geojson/` | 30 MB | DataV `_full.json` 下载缓存（511 个文件） |
| `build_geohash.py` | — | 主构建脚本（PEP 723 内联 numpy+shapely 依赖） |
| `tools/download_districts.py` | — | 边界下载脚本（增量缓存，重跑秒级） |
| `tools/verify_geohash.py` | — | 产物校验脚本（计数 / JSON-SQLite 一致 / 开源数据几何抽样），与 h3geo 同构 |
| `tools/verify_sample.py` | — | 抽样对拍脚本（默认 `selfcheck` 零 Key 射线法对拍开源多边形；可选高德 regeo） |

`data/` 整体被 `.gitignore` 忽略。换机器必须先下载或复制源数据再重建。

生成时间：2026-12-08。数据版本：DataV areas_v3 当日快照（行政区划变更后半年~一年重跑一次即可）。

## 二、用法

### SQLite 点查（Python 内置，零依赖）

```python
import sqlite3
conn = sqlite3.connect('data/geohash6_district.sqlite')

# 坐标 → geohash6（可用任一 geohash 库，或复制 build_geohash.py 里的 geohash6() 纯函数）
import geohash
gh = geohash.encode(30.2741, 120.1551, precision=6)   # 注意高德 GCJ-02 坐标直接可用

row = conn.execute('SELECT n.province, n.city, n.district, c.boundary '
                   'FROM geohash_cells c JOIN admin_names n ON c.adcode = n.adcode WHERE c.gh6 = ?', (gh,)).fetchone()
print(row)   # ('浙江省', '杭州市', '西湖区', 0)
```

> 完整查询范式（六种模式+真实输出/miss 排查/批量与严格模式）见 **[docs/usage.md](docs/usage.md)**。

### MC 规模化形态（未来若入仓）

```sql
-- 坐标 → 区县：纯计算 + join，零 API、可回刷全历史
select t.pin, g.province, g.city, g.district
from (select pin, geohash(user_lat, user_lng, 6) as gh6 from dwd_...) t
left join dim_geohash_district g on t.gh6 = g.geohash6;  -- MC 维表名保持 dim_ 前缀
```

geohash 计算是纯位运算（可自写 UDF，无网络，与 `phone_hash` UDF 同性质）。

## 三、geohash 前缀精度对照

geohash 每位 base32（32 字符），前缀长度与格子物理尺寸：

| 前缀 | 格子尺寸 | 约等于 | 可稳定判定 |
|---|---|---|---|
| 4 位 | ~39km × 19.5km | 市级跨度 | 省 |
| **5 位** | ~4.9km × 4.9km | 城市区密度 | 省 + 市 |
| **6 位** | ~1.2km × 0.61km | 街道级 | 省 + 市 + 区县（本数据集） |
| 7 位 | ~153m × 153m | 门牌级 | 需乡镇级边界数据（当前不含） |

边界带处理：格心+四角 5 点投票归属县（boundary=1 标志），查询方对 `boundary=1` 的格子可自行降级处理（如只信省市级）。

## 四、数据源现状与未来规划

### 当前数据源

**阿里 DataV 行政区划 GeoJSON**（接口模板 `https://geo.datav.aliyun.com/areas_v3/bound/{adcode}_full.json`，[可点击实例：100000_full](https://geo.datav.aliyun.com/areas_v3/bound/100000_full.json)）：
- 覆盖：全国 2,874 个县级单元（省辖市区、不设区地级市全市、省直辖县级市均已收齐）
- 坐标系与编码：边界和坐标均为 GCJ-02；adcode 为中国国标行政区划代码（GB/T 2260，6 位），仅覆盖中国大陆 + 港澳，不含海外与街道层级
- 边界精度：顶点折线段长 0.3~3km → 支撑 6 位 geohash 格心判定（边界带 1,011 格已打标志）
- 已知缺口：**台湾省无县级数据**（DataV 710000_full 404）——台湾坐标查询返回 miss
- 特殊形态（直筒子市/直辖市辖区/省直辖县/兵团市/港澳区）**全部收齐，逐类实证见 [docs/coverage.md](docs/coverage.md)**

### 未来更细粒度数据源规划（按粒度递进）

| 数据源 | 粒度 | 体积量级 | 适用场景 | 备注 |
|---|---|---|---|---|
| DataV areas_v3（当前） | 区县（~2,874） | 县级包 ~20MB | 城市/区县定位 | 本数据集 |
| **OSM** `admin_level=8/10` | 乡镇/街道（~4 万） | 中国区域数百 MB（未简化） | 乡镇级判定、7 位 geohash 映射 | 开放协议免授权；GCJ 偏移需转换（OSM 是 WGS-84，需 WGS→GCJ 纠偏） |
| 高德行政区划 API（district） | 区县+乡镇级边界 polyline | 按需拉取 | 与高德地图同源对齐 | 受高德配额约束，拉取频率低 |
| 民政部行政区划代码与边界 | 区县官方权威 | 同 DataV 量级 | adcode 权威性校验源 | 更新随官方区划调整公告 |
| 运营区围栏（fence） | 运营点位级 | 业务数据 | 「坐标是否在运营区」判定 | 运营围栏，非行政区划——运营区判定的正解 |

升级路径：若需 7 位（门牌级）映射，OSM 乡镇级边界 + WGS→GCJ 纠偏是主选；操作面判定（是否在运营区域）应直接使用电子围栏而非行政区划。
六家数据源完整对比（含台湾补齐路径/坐标系纠偏说明）见 [docs/data-sources.md](docs/data-sources.md)。

## 五、构建与验证

```bash
uv run --with requests python tools/download_districts.py   # 边界下载（增量缓存，秒级重跑）
uv run build_geohash.py                                     # 构建映射（读取 PEP 723 内联依赖）
uv run tools/verify_geohash.py                              # 产物校验：计数/一致性/几何抽样（零 Key）
uv run tools/verify_sample.py                              # 抽样对拍：默认 selfcheck，零 Key 零外部
AMAP_KEY=<你的高德Web服务Key> uv run tools/verify_sample.py --provider amap  # 可选：高德对拍
```

验证逻辑与 `adcode-h3geo` 同步：`verify_geohash.py` 校验 quick_check、计数、JSON/SQLite 行级一致、孤儿/缺失 adcode，并对开源数据 `districts_raw.json` 做格心 in/out 几何抽样；`verify_sample.py` 的 `selfcheck` 用纯 Python 射线法（与构建侧 shapely 完全独立的实现）对拍源多边形，无需任何 Key 或外部服务。

**质量锚点（2026-12-08 构建，已实测）**：
- 全国县级单元 2,874 个 → 归属格子 **15,934,765** 个（含边界格 1,011）
- 构建耗时：判定（numpy 向量化）4s+37s，编码写文件 ~15 分钟（磁盘写瓶颈）
- **产物校验（2026-12-15 实测）**：quick_check=ok；`cells=15,934,765 names=2,874 distinct=2,874 boundary=1,011 orphan=0 missing=0`；JSON/SQLite 行级与 boundary 数一致；几何抽样 boundary=0 500/500、boundary=1 200/200 全部通过
- **selfcheck 对拍（2026-12-15 实测）**：固定样本 10 格，纯 Python 射线法与库内 adcode 一致率 10/10，零 Key 零外部
- **高德对拍历史结果：随机抽 10 格（含莱阳/德格/喜德等偏远县），adcode 与高德官方逆地理一致率 10/10**（2026-12-08 实测）；`tools/verify_sample.py --provider amap` 待用 AMAP_KEY 重跑
- 四点人工抽查：杭州西湖 / 新疆和田策勒县（(39.0,82.0) 假坐标点）/ 北京东城 / 上海黄浦 全对
- 坐标系说明：DataV 边界与高德同为 GCJ-02；若接入 OSM（WGS-84）需加纠偏

## 六、docs 文档索引

| 文档 | 内容 |
|---|---|
| [docs/usage.md](docs/usage.md) | 查询范式与示例（六种模式/严格模式/miss 排查/MC 形态） |
| [docs/coverage.md](docs/coverage.md) | 县级单元覆盖核查（特殊形态全清单实证） |
| [docs/data-sources.md](docs/data-sources.md) | 六家数据源对比与选型（台湾补齐/坐标系纠偏） |
| [docs/build-principle.md](docs/build-principle.md) | 构建原理与计算步骤（以格定县/网格对齐/格心判定/5 点投票） |
| [docs/adcode.md](docs/adcode.md) | adcode 命名规律与省市区映射（分段规则/特殊形态/层级聚合） |

## 七、许可协议

代码与文档采用 **MIT**，见 [LICENSE](LICENSE)。数据来自公开数据源，仅供个人学习与验证，不作为本仓库分发内容。
