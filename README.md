# 星织 StarWeave

面向专业团队的智能体构建与协作基座。两条产品主线复用 StarWeave Core。研发 Super Agent Team 以本仓库为首个试点，QA 负责交付自测。Evaluation Agent Team 独立复跑并提出验收建议，最终由人签署。

**当前状态**　P0 立项准备与技术预研。尚无可供生产使用的 Core 或 SDK。

- [立项启动记录](docs/START.md) — 目标、人员投入、阶段计划及待决事项
- [两条主线的职责与隔离](docs/ADR-0003.md) — 角色权限、交接、校准与暂停条件
- [公开交接演练](spikes/evaluation/README.md) · [独立留出流程](eval/holdout.md)
- [P0 看板](docs/P0.md) — W1 / W2 工作与验收证据
- [P0 验证报告](docs/P0-report.md) — 合成基线、编排对照、审批与权限测试、复现步骤
- [自身研发试点](eval/development.md) — 5 条开发任务、独立验收与留出集边界
- [签到回归集](eval/check-in.md) — 保留早期合成案例，单独统计
- [技术选型与恢复实验](docs/ADR-0001.md) — 复用与自研边界、实测结果及限制
- [测试接入决策](docs/ADR-0002.md) — P0 使用 GitHub Actions + pytest，P2 接入 TestPlanIt

## 复现 P0 测试

需安装 uv 和可用的本地 Docker。首次运行会下载锁定的 Python 依赖和 PostgreSQL 16 Alpine 镜像。测试只使用临时数据库，模拟外部服务，无需模型密钥或业务凭据。

~~~sh
bash scripts/run-p0.sh
~~~

在仓库根目录运行，四组 JUnit XML 写入 `reports/p0/`。从 [GitHub Actions](https://github.com/vip-pan/StarWeave/actions/workflows/p0.yml) 按提交查运行记录，报告保留 14 天。

## 协作约定

- 通过小型技术实验验证选型，验证通过后再将稳定接口移入 Core。不要将试点业务规则写入通用运行时。
- 评审原件、授权记录、真实业务数据及留出集只放在受控位置。本地 docs/internal/ 和 eval/private/ 默认不进入 Git。提交前复核暂存内容。
- 决策与验收需留证据。未经批准不写业务系统、不合并代码、不发布版本。
