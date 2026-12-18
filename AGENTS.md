# MetroMind 项目协作规则

## 当前实现基线

本仓库采用设计文档中的 V1.1 首期方案，即“纯本地离线引擎 + Data-as-Code 静态发布流”。首期不创建 FastAPI、PostgreSQL 或管理后台，后续接入实时运营和 AI 服务时再扩展在线能力。

## 技术栈与目录职责

- `data/` 保存按城市隔离的结构化数据、来源台账和发布产物。`data/beijing/network.json` 当前只含开发样例，不能作为真实运营数据。
- `contracts/` 保存跨 Python、Dart 和数据流水线共用的 JSON Schema 与黄金路线用例。
- `tools/data_pipeline/` 负责数据校验、SQLite 编译、manifest 和 SHA-256 生成。
- `packages/metro_domain/` 保存不依赖 Flutter 的领域实体、错误码和接口。
- `packages/metro_routing/` 保存纯 Dart 图模型和路径规划算法，不依赖 Flutter。
- `packages/metro_data/` 保存 SQLite 读取、数据包校验和回滚实现。
- `apps/mobile/` 只负责 Flutter UI、状态管理和地图渲染，不实现寻路或直接拼接 SQL。

## 数据与算法约束

- 物理站点、线路站点实例、区间和换乘边必须分开建模，主键使用稳定 ID。
- 环线、支线和贯通运营通过有向区间与 `transferType` 表达，不能用无向图推断真实运营方向。
- 贯通运营不计换乘次数，普通站内换乘和出站换乘计入换乘次数。
- 所有关键数据必须携带来源、许可状态、可信度和更新时间。开发样例统一标记 `sourceId: dev_sample`。
- 路线结果必须可回溯到边，候车、乘车、换乘步行和票价计算不能由 UI 自行推导。
- AI 只能解析意图、检索知识和解释确定性路线结果，不能自行计算或编造路线。

## 开发与验证

- 新增行为先写会失败的测试，再写最小实现。
- Python 代码使用标准库，除非需求明确要求，不引入运行时依赖。
- 变更数据结构时同步更新 Schema、样例数据和黄金用例。
- 在声明完成前运行相关测试和流水线命令，并记录未能运行的工具链检查。
- 不提交未经核验的真实线路、票价、时刻或设施数据。

## 并行边界

- 数据流水线只修改 `tools/data_pipeline/` 与对应 Python 测试。
- 领域和寻路包只修改各自 `packages/` 子目录及 Dart 测试。
- Flutter 只修改 `apps/mobile/`。
- 契约和文档变更需要在对应代码变更中同步说明，避免跨语言口径漂移。
