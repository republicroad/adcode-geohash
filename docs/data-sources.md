# 地理边界数据源对比与选型

> 相对当前数据集（DataV areas_v3，缺台湾）的替代/更全数据源盘点：按「补台湾缺口」「官方权威」「更细粒度」三个方向，
> 六家对比与选型建议。2026-12-08 整理；配额/价格类数字以各家官方页面为准：[高德开放平台基础服务计费说明](https://lbs.amap.com/pages/base_service_price)（已实测查证），[Google Maps Platform 定价](https://developers.google.com/maps/billing-and-pricing/pricing)（官方定价页转述）。
> 外部链接于 2026-12-08 查证；页面内容与配额会变动，引用数字前以链接页为准。

## 一、六家数据源对比

| 数据源 | 行政区划覆盖 | 台湾 | 粒度上限 | 边界几何 | 坐标系 | 授权/门槛 |
|---|---|---|---|---|---|---|
| **[DataV areas_v3](https://geo.datav.aliyun.com/areas_v3/bound/100000_full.json)**（当前） | 大陆 31 省+港澳 | ❌ 县级 404 | 区县 | ✓（简化，段长 0.3~3km） | **GCJ-02（同系直用）** | 免费免 key |
| **高德 district API** | 34 省级（含台湾省条目） | ✓ 省级下有县市列表（区划目录完整；边界 polyline 覆盖度待实测） | **乡镇级**（subdistrict 递归） | 区县级有 polyline（extensions=all） | **GCJ-02 同系** | 需 key——司内已有（`third-server.amap.key`，与 DataV 同源体系） |
| **[全国地理信息资源目录服务系统](https://www.webmap.cn)**（测绘局官方） | 全域含台湾 | ✓ | 1:100 万/1:25 万基础地理数据（行政边界+水系+道路） | ✓（shp，权威测绘精度） | CGCS2000（需纠偏 GCJ） | 免费注册申请下载，官方权威性最高 |
| **[天地图](https://www.tianditu.gov.cn)** | 全域含台湾 | ✓ | 行政区划到村级 | ✓ | CGCS2000（需纠偏） | 免费注册 key，日配额制 |
| **OSM** | 全域含台湾 | ✓（admin_level=6 县市） | **admin_level=10 村级（全球最细的开放数据）** | ✓（未简化，段长百米级） | WGS-84（需纠偏） | 开放协议（ODbL 署名义务） |
| **GADM 4.1** | 中国（台湾单独 TWN） | ✓ | 县级（level 2/3） | ✓ | WGS-84（需纠偏） | 学术免费，禁商用再分发 |
| **[民政部行政区划代码](https://dmfw.mca.gov.cn/XzqhVersionPublish.html)** | 全域含台湾 | ✓ | 只有 adcode 目录，**无边界** | ❌ | — | 权威 adcode 校验源（原 mca.gov.cn 栏目自 2026 年起停更） |

## 二、关键结论

1. **补台湾最顺的路径 = 高德 district API**：
   - 司内已有 key 与配额互补通道（map-service）；
   - 坐标系同为 GCJ-02（零纠偏）；
   - 与 map-service 的供应商同源（判定结果与看板口径天然对齐）；
   - 待实测项：台湾省（710000）subdistrict 的县市列表完整性，以及区县级 `extensions=all` 的边界 polyline 是否返回。
2. **权威性最高 = [webmap.cn](https://www.webmap.cn)**（自然资源部官方 1:25 万数据，含台湾）——但 CGCS2000/WGS-84 需纠偏到 GCJ-02 才能与司内埋点同系，且格式为 shp（多一步转换）。
3. **粒度上限 = OSM admin_level=10**（村级）——将来做 7 位 geohash 映射（门牌级）的唯一开放数据选择；ODbL 协议要求衍生数据署名。
4. **除台湾外，DataV 覆盖已是同粒度下的够用形态**：免 key、GCJ-02 直用、格式即用。换源动机只有「补台湾」和「更细粒度」两种，当前均不存在。

## 三、坐标系纠偏说明（换源必读）

**结论：WGS-84 是全球通用的 GPS 原始坐标系；GCJ-02 是在 WGS-84 上叠加非线性加密偏移的国内坐标系。两者不能直接混用，同一地点会差 100~700m。本数据集与司内埋点都在 GCJ-02 上。**

### 3.1 两者区别

| 维度 | WGS-84 | GCJ-02 |
|---|---|---|
| 全称 | World Geodetic System 1984 | 国测局 2002 年加密坐标系，俗称「火星坐标」 |
| 覆盖范围 | 全球 | 中国境内 |
| 典型来源 | GPS / 北斗原始定位、OSM、GADM、Google 原始数据 | 高德、腾讯、DataV、司内埋点 `coordinate.type=1`；百度 BD-09 在 GCJ-02 上再偏移 |
| 与对方的关系 | 基准 | 在 WGS-84 坐标上叠加人为非线性偏移 |
| 混用后果 | — | 偏差 100~700m，足以改变 geohash6 格子归属 |

### 3.2 联系与转换边界

GCJ-02 不是独立大地基准，而是 WGS-84 坐标上的加密偏移，目的为测绘保密。偏移算法未公开，公开的是近似转换：WGS→GCJ 可做到较高精度，GCJ→WGS 是近似逆解，存在残差。纠偏与 Web Mercator / EPSG:3857（投影）是不同层次，不要混为一谈。

| 源坐标系 | 到 GCJ-02 | 说明 |
|---|---|---|
| GCJ-02（高德/DataV/司内埋点） | 直用 | 同系，本数据集直接查表 |
| WGS-84（OSM/GADM/谷歌原始） | WGS→GCJ 纠偏 | 偏移量非线性，需按格网 / 公式转换；逆解残差需实测 |
| CGCS2000（[webmap.cn](https://www.webmap.cn)/[天地图](https://www.tianditu.gov.cn)） | 先当 WGS-84，再 → GCJ | 与 WGS-84 差异厘米级 |

### 3.3 本项目的落点

DataV 边界、高德 API、司内埋点同为 GCJ-02，坐标 → gh6 → 查表无需转换。换 OSM/GADM 做 7 位乡镇级映射，必须先 WGS→GCJ 纠偏，否则格子归属整体偏移，详见 [build-principle.md](build-principle.md) 第五节。若建全球统一表，反过来要把国内 GCJ-02 埋点逆纠偏到 WGS-84，残差对格子归属的影响需实测。

排障判据：点位在底图上整体偏移几百米、或相邻区县误判，先怀疑坐标系混用，再查经纬度顺序与编码精度。100~700m 偏差恰好落在假坐标判据的敏感区间。

依据：WGS-84 为公开国际标准；GCJ-02 的偏移特性与量级为本文记载 / 社区经验，非国测局公开算法；项目内同系直用为本地实测。

## 四、与本项目的关系

- 当前数据集（`data/geohash6_district.sqlite/json`）构建自 DataV，覆盖大陆+港澳 2,874 县级单元；
- 台湾缺口处理：临时需求用高德 district API 按 710000 拉取（一次性 adhoc）；常态化补齐 = 把 district API 纳入 `tools/download_districts.py` 作为 710000 的替代源（待台湾边界 polyline 实测后立项）；
- 7 位（门牌级）升级立项时：OSM 乡镇级边界 + 纠偏是唯一开放数据路径（见 [README.md §四](../README.md) 数据源规划）。

## 五、外部链接清单

| 资源 | 官方链接 | 用途 |
|---|---|---|
| DataV areas_v3 边界接口 | [geo.datav.aliyun.com/areas_v3/bound/100000_full.json](https://geo.datav.aliyun.com/areas_v3/bound/100000_full.json) | 当前数据集下载源；按 `{adcode}_full.json` 替换 adcode |
| 高德开放平台基础服务计费说明 | [lbs.amap.com/pages/base_service_price](https://lbs.amap.com/pages/base_service_price) | 配额与价格出处（本文开头引用） |
| Google Maps Platform 定价 | [developers.google.com/maps/billing-and-pricing/pricing](https://developers.google.com/maps/billing-and-pricing/pricing) | 谷歌定价出处（本文开头引用） |
| 全国地理信息资源目录服务系统 | [www.webmap.cn](https://www.webmap.cn) | 1:100 万 / 1:25 万基础地理数据下载 |
| 国家地理信息公共服务平台（天地图） | [www.tianditu.gov.cn](https://www.tianditu.gov.cn) | 行政区划与地名地址服务 |
| 民政部行政区划代码（国家地名信息库） | [dmfw.mca.gov.cn/XzqhVersionPublish.html](https://dmfw.mca.gov.cn/XzqhVersionPublish.html) | adcode 权威校验源；原 mca.gov.cn 栏目自 2026 年起停更，迁至此库 |

链接于 2026-12-08 查证。OSM、GADM 两家为协议/学术数据源，无统一官方中文页，此处不列链接。

关联：[coverage.md](coverage.md)（覆盖核查与特殊形态全清单）｜ [README.md](../README.md)（数据集总览）｜ [build-principle.md](build-principle.md)（构建原理与计算步骤）｜ [adcode.md](adcode.md)（adcode 命名规律与层级映射）
