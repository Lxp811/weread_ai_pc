# .ai —— AI 接手速览

> 这个文件夹是给 AI（或新接手者）的工作入口：读完这里的文件即可继续开发/调试，不需要重新考古。
> 人类向的文档在仓库根：README.md（项目简介+设计动机简版）、使用说明.md（操作手册+FAQ）。

## 项目一页纸

- **是什么**：微信读书「每日一答」的 Windows 桌面答题助手。F8 截取框好的题目区域 → DeepSeek 识图转写 → 查纠正表 → 知识判断（先写依据）→ 没把握才搜网兜底 → 窗口显示「第 N 个」。
- **主程序**：`weread_helper.py`（唯一源码文件，2042 行，v1.4.2）。tkinter 界面 + Pillow 截图，其余全是标准库。
- **运行时数据**：`%APPDATA%\WereadHelper\`（config.json 含 DPAPI 加密的 Key、corrections.json、knowledge_cards.json、helper.log），不在仓库里；环境变量 `WEREAD_HELPER_HOME` 可重定向（便携模式）。

## 本文件夹内容

| 文件 | 内容 | 什么时候读 |
| --- | --- | --- |
| [function-map.md](function-map.md) | 主程序带行号的函数地图 + 主链路 + 调试提示 | 改任何代码前先看主链路和对应分区 |
| [design-history.md](design-history.md) | v1.1→v1.4.2 设计演进：每个决策的问题→方案→数据→代码位置 | 改判断/提示词/纠正表/卡片相关代码前必读 |

## 常用命令

```bat
:: 离线自测（不联网、不花钱、约 1 分钟，60 项）——改完代码必跑
python tests\mock_e2e.py

:: 界面截图（重新生成 assets\preview_*.png）
python tests\ui_shot.py

:: 打包 exe（自动装缺的 Pillow；产物守卫防缺依赖；产物进 dist\）
powershell -ExecutionPolicy Bypass -File .\scripts\打包exe.ps1

:: 源码运行（调试启动带控制台看报错）
scripts\调试启动.bat
```

注意：`tests\selfcheck_experiment.py`、`tests\knowledge_experiment.py` 会**真实调用 DeepSeek 花钱**，不要在调试中随手跑。

## 仓库结构

```
weread_helper.py     主程序（唯一源码文件）
requirements.txt     依赖：pillow>=10.0（唯一第三方库）
assets\              app.ico（打包用）+ preview_*.png（界面截图，ui_shot.py 生成）
scripts\             启动答题助手.bat / 调试启动.bat（GBK 编码，改它必须保字节）/ 打包exe.ps1
tests\               mock_e2e.py（离线自测）+ ui_shot.py + 回归集/实验脚本
docs\superpowers\    功能设计文档与实施计划（specs/plans）
dist\ .build\        打包产物与中间产物（git 忽略）
.ai\                 本文件夹
```

## 工作约定

- 提交信息用中文；bat 文件是 GBK 编码，只能字节级替换，禁止整文件重写（.gitattributes 已固定 bat 检出为 CRLF）。
- 提示词有逐字一致性约束：知识卡片未命中时，判断提示词必须与无卡片时**逐字一致**（mock_e2e 有断言）。
- 卡片/纠正表文件写入必须容错：坏了备份 `.bad-<时间戳>`，不影响主链路。
