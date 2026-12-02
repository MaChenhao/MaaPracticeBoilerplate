# AGENTS.md — MaaXXX

基于 MaaFramework 的游戏自动化项目（pipeline JSON + 轻量 Python agent）。

**改任何 pipeline 之前，先加载 `maa-pipeline` skill**（共享规则：
`~/.gemini/config/plugins/maa/skills/maa-pipeline/shared-rules.md`）。那里写的是所有
Maa 项目通用的规则：协议文档与 schema 位置、容易踩坑的语义（`timeout` /
`on_error`、`[JumpBack]`、`max_hit`）以及 anchor 返回模式。本文件只写本项目特有的内容；
两者冲突时以本文件为准。

## 环境初始化

克隆新项目到 `<maa>/MaaXXX` 后，在项目根目录运行一条命令即可配好本地环境（OCR 模型优先复用上级 `<maa>/ppocr_v6-small` 缓存，缺失时自动下载并复制进 `assets/resource/model/ocr/`，同时初始化 `config/maa_option.json`、链接 `assets/agent` 和共享 `deps/{bin,share}`）：

```bash
python3 configure.py          # Windows: python configure.py
```

如需改用其他本地 OCR 模型目录，可传 `--ocr-dir <path>` 或设置环境变量 `MAA_OCR_DIR`。

## 目录结构

| 路径 | 作用 |
|------|------|
| `assets/interface.json` | 控制器、资源路径、任务入口与 agent 配置。 |
| `assets/resource/pipeline/*.json` | 流水线节点（所有文件共用一个全局节点命名空间）。 |
| `assets/resource/pipeline/utils.json` | 共享基础节点：`back`、`StopTask`、`TaskFailed`、`TaskFailedNeverMatch`、`end`。 |
| `assets/resource/image/` | 模板图片（可按功能建子目录，引用目录名即可匹配其中所有 PNG）。 |
| `agent/` | Python 自定义动作与识别（`my_action.py` 已内置 `task` 动作与 `ClickBox`）。 |
| `tests/` | 纯标准库静态校验与单测（`check_pipeline.py`、`test_registration.py`、`test_configure.py`）。 |
| `check_resource.py` | 用真实 MaaFramework 加载资源包的校验脚本。 |

## 坐标系与设备

- `assets/interface.json` 的 Adb 控制器默认启用 `"display_raw": true`：所有 `roi` / `box` / `target` 均为**目标设备原始像素坐标**，不做 720p 缩放。
- 新项目落地后，请在此记录目标设备型号、分辨率与 adb 序列号。

## 结束与出错（不弹窗）

项目不使用弹窗提醒；跑完由用户自己的 agent hook 通知。不要新增弹窗节点或动作。

- **正常结束**：走到共享节点 `StopTask`（`"action": "StopTask"`，任务记为 succeeded）。不要在 `[JumpBack]` 链路中依赖空 `next` 结束任务。
- **出错**：`on_error` 留空，让任务直接失败（记为 failed）。
- **显式熔断失败**：需要在 `next` 中主动失败并丢弃挂起的 `[JumpBack]` 时，指向 `TaskFailed`（等待 `TaskFailedNeverMatch` 立即超时失败）。

## 自定义动作与防死循环

- 线性点击/识别流程用 JSON；需要循环计数、比较数值、记录已访问项时写 Python 自定义动作（在 `agent/my_action.py` 用 `@AgentServer.custom_action("名字")` 注册）。
- `agent/my_action.py` 已内置 `task` 动作：按顺序 `run_task` 执行 `tasks` 列表，支持透传 `pipeline_override`。
- 会回到自身的节点或循环链必须设置 `max_hit`（按**整次任务运行**累计，而非单次访问）。

## 提交前检查

```bash
python3 tests/check_pipeline.py              # 节点重名、引用、anchor、模板存在性
python3 -m unittest discover -s tests -t .   # 校验器、自定义注册与 configure 单测
python3 check_resource.py assets/resource    # 真实 MaaFramework 资源加载检查
```

全部通过后再提交。

## 工作流

- 游戏界面变化 / 新增流程：使用 `maa-record` skill 录制操作并生成节点草稿。
- 运行单节点 / 诊断失败原因：使用 `maa-run` skill。
