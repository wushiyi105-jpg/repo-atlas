# Repo Atlas

把陌生 Python 仓库变成可定位的模块地图，帮助接手代码的人找到改动入口。

**当前为开发起点，尚未商用验收。** 已实现只读 Python 扫描、AST 定义定位、本地导入关系及 JSON/Markdown 输出。专属 Web 工作台、持久化地图和四项模型能力按 [构建说明](docs/PRODUCT_BRIEF.md) 接续开发，未实现部分不会冒充可用功能。

## 功能特性

- 输出文件摘要、定义起止行、本地静态依赖和未解析项。
- 默认跳过运行数据、隐藏目录、虚拟环境和符号链接，限制文件数与输入体积。
- 文件解析失败显示为部分结果，已有可读文件仍保留。

## 快速开始

```bash
python -m pip install -e .
repo-atlas scan ./examples/fulfillment --format markdown --output repository-map.md
repo-atlas scan /path/to/your/repository --format json
```

扫描不会导入或执行被扫描项目，也不会请求模型。开发检查由 GitHub Actions 执行。

## 为什么不用通用大模型直接问

先建立带文件哈希和行号的事实层，再让模型围绕选中的代码解释；模型的架构推测须与实际依赖、原文定位和未知项区分。目前交付的是事实层，模型集成仍在开发。

## 适用场景

接手陌生 Python 服务、准备改动入口说明、给代码评审补模块关系。静态导入图不能证明运行时调用路径；动态导入、外部依赖和非 Python 语言暂列未知。

## Roadmap

1. 项目空间、快照、源码定位与模块图工作台。
2. BYOK 判断、解释、上手指南生成和工具反馈规划。
3. 可恢复任务、编辑回访、个人主页、设置和完整响应式证据。

## FAQ

- 是否已经完成 AI 功能？尚未，当前 CLI 只输出真实静态事实。
- 是否需要模型 Key 才能扫描？不需要。以后接入模型由用户自己配置。
- 能替我修改仓库吗？当前入口只读，不自动改写目标源码。

## 命令参考

`repo-atlas scan <root> --format json|markdown [--output path]`；`repo-atlas status`。

## 工作原理

```mermaid
flowchart LR
  CLI[CLI composition] --> Reader[Bounded source reader]
  Reader --> Facts[AST symbols and imports]
  Facts --> Map[Local module graph]
  Map --> Export[JSON / Markdown with locations]
```

## 目录结构

`domain/` 定义事实与依赖；`ports/` 声明输入契约；`adapters/` 实现受限文件读取；`app/` 组织扫描；`iface/` 装配 CLI。待做页面与模型工具见 docs。

## 作者

罗之之 · GitHub [@wushiyi105-jpg](https://github.com/wushiyi105-jpg) · 15071889700

## 许可

MIT。参考项目只用于研究设计，未复制其源码或历史，见 [参考记录](docs/REFERENCES.md)。
