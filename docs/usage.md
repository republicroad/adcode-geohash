# 使用文档——查询范式与示例

> `data/geohash6_district.sqlite` 的常用查询范式。所有示例均为库上真实执行结果。
> 表结构：`geohash_cells`（gh6 主键 / adcode / boundary）+ `admin_names`（adcode → 省/市/区名）。

## 零、前置：坐标 → gh6（应用侧完成）

SQLite 无 geohash 内置函数，坐标编码在应用侧做（纯位运算，微秒级）。两个来源任选：

```python
# 来源 A：pip 库（geohash/pygeohash）
import geohash
gh6 = geohash.encode(30.2741, 120.1551, precision=6)   # 'v6ejcb'

# 来源 B：复制 build_geohash.py 里的 geohash6() 纯函数（零依赖，与本库网格严格对齐，推荐）
```

坐标系：高德/DataV/司内埋点均为 GCJ-02，直接互查；WGS-84 坐标需先纠偏（见 [data-sources.md](data-sources.md) §三）。

## 一、范式 1：坐标点查（核心范式）

**场景**：已知一个坐标，判定它属于哪个省/市/区县。

```sql
select n.province, n.city, n.district, n.adcode, c.boundary
from geohash_cells c join admin_names n on c.adcode = n.adcode
where c.gh6 = 'v6ejcb';    -- gh6 = encode(30.2741, 120.1551)
```

真实输出：`('浙江省', '杭州市', '西湖区', '330106', 0)`

## 二、范式 2：严格模式（排除边界格）

**场景**：判据消费（假坐标/运营区域判定）要求确凿归属——边界带格子（与邻县交界）宁缺勿误。

```sql
select n.province, n.city, n.district
from geohash_cells c join admin_names n on c.adcode = n.adcode
where c.gh6 = 'v6ejcb' and c.boundary = 0;
```

`boundary` 语义：
- `0` = 内部格（格心与四角同县，判定确凿，约 99.99% 格子）
- `1` = 边界格（5 点投票多数归属，可能跨县，全国仅 1,011 格）

## 三、范式 3：区县 → 全部格子（栅格化）

**场景**：把某个区县「展开」为它的全部 geohash 格子集合。

```sql
select gh6 from geohash_cells where adcode = '330106';   -- 杭州西湖区: 484 格
```

衍生用法——**pin 历史坐标是否跨区**（跨区=异常信号）：

```sql
select count(distinct c.adcode) as n_districts
from geohash_cells c
where c.gh6 in (:pin 的历史坐标 gh6 列表);
-- n_districts > 1 = 活动范围跨区县
```

## 四、范式 4：市级 / 省级聚合（adcode 前缀）

adcode 结构：前 2 位=省、前 4 位=市、6 位=区县——前缀即层级。编码规律与特殊形态见 [adcode.md](adcode.md)。

```sql
-- 市级：杭州全市格子与区县数
select count(1) as cells, count(distinct adcode) as districts
from geohash_cells where adcode like '3301%';
-- → 26,120 格 / 13 区县

-- 省级：各省格子数排行（辖区面积量级一目了然）
select n.province, count(distinct c.adcode) as districts, count(1) as cells
from geohash_cells c join admin_names n on c.adcode = n.adcode
group by n.province order by cells desc limit 5;
-- → 新疆 2,901,142 格 / 106 区县；内蒙古 2,136,166；西藏 1,892,715；青海 1,149,849；黑龙江 905,492
```

## 五、范式 5：区县名模糊搜索 → adcode

**场景**：只知区县名（如工单/日志里的文字），要先定位 adcode 再反查格子。

```sql
select adcode, province, city, district
from admin_names where district like '%西湖%';
```
→ 杭州西湖 `330106` / 南昌西湖 `360103` / 武汉东西湖 `420112`

⚠ **重名区县必须用三级全名区分**——全国「西湖区」有 2 个、「城关区」有 3 个，只按 district 名匹配会错绑。

## 六、范式 6：批量点查（一批坐标一次连接）

**场景**：异常候选清单（几十~几百个坐标）批量判定。

```sql
select t.gh6, n.province, n.city, n.district, c.boundary
from (values ('v6ejcb'), ('txr3nz')) as t(gh6)          -- 应用侧先编码好的 gh6 列表
join geohash_cells c on c.gh6 = t.gh6
join admin_names n on n.adcode = c.adcode;
```

或 Python 侧循环单查（本库 gh6 主键 B-tree 点查 <1ms，千次循环也秒级）。

## 七、查询 miss 的三种可能

查不到（返回 NULL）时的排查顺序：

| miss 原因 | 判别 |
|---|---|
| 坐标在海域/境外 | 坐标不在中国域 bbox（lat 3~54 / lng 73~136） |
| **台湾省**（数据源无县级数据） | 坐标在台澎金马——见 [coverage.md](coverage.md) §三 |
| gh6 编码错误（经纬度顺序颠倒/坐标系混用） | 用本库同款 encode 函数复核；高德 GCJ-02 坐标可直接查，WGS-84 需纠偏 |

## 八、官方对拍联动

对映射判定结果存疑时，用高德官方逆地理交叉验证：

```bash
# 高德公开 regeo：location=经度,纬度；Key 不写进命令历史可用 AMAP_KEY
curl 'https://restapi.amap.com/v3/geocode/regeo?key=AMAP_KEY&location=120.1551,30.2741&extensions=base&output=JSON'
```

现成骨架：`tools/verify_sample.py`——随机抽格 + 高德公开 regeo 对拍 + 一致率统计，Key 走 `AMAP_KEY`（2026-12-08 构建时以 map-service 通道对拍 10/10 一致）。

## 九、MC 规模化形态（未来若入仓）

坐标列直存的 DWD 表与维表 join，零 API 回刷全历史：

```sql
select t.pin, g.province, g.city, g.district
from (select pin, geohash(user_lat, user_lng, 6) as gh6 from dwd_...) t
left join dim_geohash_district g on t.gh6 = g.geohash6;
```

geohash UDF 是纯位运算无网络（与 `phone_hash` UDF 同性质）；维表装载用 CSV 从本库导出。

## 十、关联文档

- [README.md](../README.md)——数据集总览/文件清单/数据源规划
- [coverage.md](coverage.md)——县级单元覆盖核查（特殊形态全清单）
- [data-sources.md](data-sources.md)——六家数据源对比与坐标系纠偏
- [build-principle.md](build-principle.md)——构建原理与计算步骤（以格定县/5 点投票）
- [adcode.md](adcode.md)——adcode 命名规律与省市区映射
