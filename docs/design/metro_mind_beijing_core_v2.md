# MetroMind 北京地铁核心版设计 V2

## 文档目的

这份设计重新收束 MetroMind 的首要目标。产品首先要成为一款可靠的北京地铁离线路线规划 App，用户可以在北京全线路范围内选择任意两个可上下车站点，查看最快路线和少换乘路线，并理解地图、线路、站点和换乘步骤。

本版本沿用仓库已经采纳的本地优先 Data-as-Code 架构。核心业务不依赖后端，所有离线路线结果来自可测试的确定性模块。外部数据包负责版本管理和回滚。实时到站和实时运营公告作为可选在线模块接入，不能阻塞离线路线规划，也不能在没有来源或新鲜度证明时伪造运营信息。

## 原始目标

| 目标 | 核心版要求 |
| --- | --- |
| 城市范围 | 北京地铁正式运营线路和可上下车站点 |
| 起终点 | 任意两个可达站点 |
| 核心结果 | 最快、少换乘、路线步骤、地图高亮 |
| 数据方式 | 本地离线数据包 |
| 时刻能力 | 具备日期组和末班边界的候选时刻比较 |
| 可信度 | 每个关键结果都显示来源状态和更新时间 |
| 发布方式 | SQLite 数据包、manifest、SHA-256、回滚 |
| 平台 | Android 优先，iOS 保留兼容性 |
| 在线补充 | 可选实时到站和运营公告，离线不可用时明确显示状态 |

## 核心版范围

### 必须完成

#### 线网和路线

- 北京全线路有向路网
- 站点与线路站点实例分离
- 环线、支线、贯通区间和短交路单独表达
- 最快路线
- 少换乘路线
- K 条候选路线
- 时间、换乘、步行的 Pareto 路线筛选
- 工作日、周五、周六、周日日期组
- 末班车无可接续状态
- 路线步骤回溯到区间和换乘边

#### 地图和交互

- 线网示意图
- 缩放和平移
- 点击站点查看详情
- 设置起点和终点
- 起终点交换
- 线路筛选和站序选站
- 地图与路线步骤同步高亮
- 弹拉式路线结果卡片
- 最快和少换乘结果切换

#### 站点服务

- 经过线路
- 方向和下一停靠站
- 首末班候选信息
- 已核验的出口、卫生间、电梯和无障碍信息
- 设施缺失时显示暂缺

#### 数据包

- 数据包版本展示
- manifest 校验
- 文件大小校验
- SHA-256 校验
- 外部 SQLite 目录导入
- 安装前校验
- 上一版本保留
- 失败回滚
- 活动数据包切换后重载静态路网和候选时刻

#### 本地用户功能

- 收藏站点
- 最近路线
- 本地偏好

#### 可选实时运营模块

- 实时到站和实时运营公告通过独立的 `MetroRealtimeRepository` 接口接入。
- 在线数据只补充站点页面和路线结果的运营提示，不替换静态路网、票价或离线规划结果。
- 每个实时快照携带抓取时间、来源标识和新鲜度状态。超过默认新鲜度窗口时显示为过期。
- 没有配置或无法访问数据源时显示“暂未连接数据源”，不显示虚构的到站时间或公告。
- 运营公告必须保留有效期、受影响线路或站点和来源链接。
- 当前官方适配器接入北京地铁动态状态接口、北京地铁官网运营信息索引和京港地铁延误告知页面，来源登记见 `data/sources/official_realtime_sources.md`。
- 到站倒计时只有在取得明确授权的逐站接口后才开放。公开接口没有返回逐站倒计时字段时，界面显示“官方源未提供到站数据”。
- 快照写入应用文档目录，在线请求失败时使用快照并标记过期，完全没有快照时回退到未连接状态。

### 核心版的准确性规则

1. 官方拓扑证据可以开放站点和换乘结构。
2. 步行秒数必须记录来源和时间状态。
3. 没有同月或实测证据时，显示估算或暂缺。
4. 没有物理车次身份时，结果必须显示候选研究数据。
5. 出库车、回库车和空车不能自动扩展成全程载客车。
6. 数据校验失败时不能替换当前可用版本。
7. UI 不实现寻路、票价或换乘时间推导。

## 暂不进入核心版

以下内容保持设计预留，不继续牵引当前开发范围。

- FastAPI 服务
- PostgreSQL 和管理后台
- 客流和拥挤度预测
- AI 自然语言助手
- 室内三维导航
- 全国多城市接入
- 账号同步
- 跨城市联程票务
- 车门位置推荐
- 全站完整室内节点图

这些能力需要在线服务、额外数据授权、现场测绘或更完整的运营数据。它们不影响核心版的离线路线规划交付。

## 模块接口

### `metro_domain`

领域接口提供城市、线路、站点、区间、换乘、路线请求和路线结果。领域对象使用稳定 ID，展示名称只承担显示职责。

### `metro_routing`

模块接口保持小而稳定。

```dart
CandidateRoute? findRouteBetweenGroups(
  CandidateStationGroup from,
  CandidateStationGroup to,
)

List<CandidateRoute> findKRoutesBetweenGroups(
  CandidateStationGroup from,
  CandidateStationGroup to,
  {int k = 3},
)

List<TimetableOption> compare(
  CandidateStationGroup from,
  CandidateStationGroup to,
  int weekday,
  int minute,
  {int maxRoutes = 3, bool paretoOnly = false},
)

TimeDependentRoute? findEarliestArrival(
  String fromNodeId,
  String toNodeId,
  DateTime departureAt,
  String dateGroup,
  {bool accessibleOnly = false, int? maxCrowdLevel},
)
```

时间依赖引擎只有在 ride connection 具备物理 `tripId`、精确到发时间和 `routingEligible=true` 时才能进入生产路线。当前候选站点时刻包继续保持研究状态。

### `metro_data`

数据模块负责 SQLite 读取、manifest 校验、安装和回滚。发布包可以包含以下内容。

```text
manifest.json
beijing.sqlite
timetable_package
```

`timetable_package` 保存候选时刻或已核验时刻的版本化载荷。活动 SQLite 包成功校验后，客户端重建静态路网并尝试加载时刻包。时刻包缺失时可以回退到内置候选时刻，界面必须显示回退状态。

### Flutter 客户端

Flutter 只依赖 `_NetworkAssets`、`metro_routing`、`metro_data` 和可选的实时仓储公开接口。页面不直接查询 SQLite，也不在 Widget 中计算路线。实时模块不可用时，页面必须继续提供离线路线能力并显示明确状态。

## 数据模型重点

### 时刻语义

后续核验数据需要明确区分。

```text
serviceDate
dateGroup
lineId
direction
operatorTripId
stationId
arrivalTime
departureTime
boardingAllowed
timePrecision
sourceId
sourceImageSha256
verificationStatus
```

`service_minute` 只能继续作为研究层字段，不能同时解释到达、发车、可登乘和规划累计时间。

### 设施和出口

每条记录至少包含。

```text
lineName
stationName
kind
type
detail
sourceUrl
sourceUpdatedAt
verificationStatus
```

设施和出口导入结果默认不具备路线资格。无障碍路线只有在整条路径的必要边都具备可验证属性时才可标记为可达。

## 测试门槛

### 数据测试

- 线路和站点覆盖
- 有向区间连续性
- 环线首尾接续
- 短交路站点计数
- 相同分钟记录复核状态
- 换乘方向和站内/站外属性
- 四日期组末班可达矩阵
- manifest 和 SHA-256 校验
- SQLite 安装和回滚

### 算法测试

- 单线路直达
- 一次换乘
- 多次换乘
- 环线顺逆方向
- K 路线去重
- Yen root/spur 候选
- Pareto 非支配路线
- 同一物理车次连续乘坐
- 无障碍约束
- 拥挤度约束
- 末班车不可达
- 数据缺失时的明确失败状态

### App 测试

- 地图点击站点
- 起终点设置
- 路线卡片展开
- 线路高亮
- 收藏和历史
- 数据包版本页面
- 内置包校验
- 外部包导入
- 回滚上一版本
- 实时到站和运营公告的未连接、过期和已连接状态

## 阶段计划

### 阶段一，核心路线稳定

- 完成时间依赖 K 路线的完整根路径和偏离路径处理
- 完善 Pareto 标签保留规则
- 接入物理车次数据模型
- 保持未核验数据不进入生产资格

### 阶段二，数据包和站点服务

- 完成外部 SQLite 时刻包发布脚本
- 完成活动包切换后的路线引擎重载
- 扩展官方设施、出口和无障碍采集
- 生成逐站来源和更新报告

### 阶段三，Android 内测验收

- Android Studio AVD 验证
- ARM64 Release 验证
- 多尺寸屏幕验证
- 离线模式验证
- 数据包损坏和回滚验证

### 阶段四，正式发布前审查

- 数据许可
- 隐私政策
- Android 签名
- iOS 构建
- 商店资料
- 生产数据复核

## 核心版完成标准

北京地铁用户可以在无后端、无网络条件下，选择任意两个可上下车站点，查看一条可解释的最快路线和少换乘路线。地图、站点、换乘和路线步骤保持一致，数据包能够校验和回滚，所有未核验内容都明确显示状态。

实时运营模块的接口、状态展示和无数据回退属于 V2 范围。在线供应商接入、授权、实时覆盖率和生产 SLA 不属于当前完成条件。AI、全国城市、室内导航和后台服务也不属于核心版完成条件。
