# DitNotepad 分层测试计划与质量门禁

> **目标**：为 `DitNotepad` 的 P0–P5 全阶段开发建立**可自动化、可量化、可回归**的质量验证体系，确保每一项 Notepad++ 对标功能均有确定性断言，且 Direct2D 硬件加速与大文件性能达到明确数值门槛。

---

## 1. 测试架构与执行方式

沿用 `dit` 与 `DitIDE` 已验证的纯 `aardio` 自动化测试模式，所有测试脚本位于 `tests/`。**从 P0 起实行 Win x64 + Win x86 双架构硬门禁**，每个阶段封板前必须同时在 `dit-win-x64-jit.exe` 与 `dit-win-x86.exe` 上全绿通过：

```pwsh
# 单测快速运行示例（双架构）
D:\project\dit\runtime\build\dit-win-x64-jit.exe tests\test_p0_d2d_smoke.aardio
D:\project\dit\runtime\build\dit-win-x86.exe     tests\test_p0_d2d_smoke.aardio
# 全量双架构回归入口（任一架构退出码非 0 即阻断封板）
.\tests\run_all_dual_arch.cmd
```

### 四层测试金字塔

| 层级 | 范围 | 运行环境 | 触发频率 | 目标耗时 |
|---|---|---|---|---|
| **L0 单元测试** | PieceTree 缓冲、UTF-8/多代码页转码、EOL、排序/行操作、正则引擎、词法器、UDL 解析、XML 配置、Hash | Headless / 轻量 D2D 离屏 | 每次修改后 | < 15 秒 |
| **L1 渲染与 UI 交互测试** | D2D1 + DirectWrite 帧渲染、HitTest 精度、IME 注入、分屏同步、Tab 拖拽/Pin/颜色、Docking 停靠、22 套主题、DPI 缩放、离屏截图校验 | 真 Win32 窗口 + GPU/WARP D2D | 每个功能模块完成 | < 60 秒 |
| **L2 功能对标与 E2E 回归** | 按 Notepad++ 菜单命令矩阵逐项验证（文件、编辑、搜索、视图、编码、语言、宏、Run、快照恢复、监控、插件） | 完整 `DitNotepad` 实例（含打包后 EXE） | 每阶段里程碑验收 | < 3 分钟 |
| **L3 性能、压力与可靠性基准** | 50MB/200MB/1GB 大文件打开与编辑、10MB 单行渲染、多核 Find in Files、60 FPS 帧率与内存监控、强制杀进程崩溃恢复、网络断连超时 | 专用压测脚本 + 合成语料生成器 | 每阶段封板 & 发布前 | < 5 分钟 |

---

## 2. 核心专项测试矩阵

### 2.1 Direct2D 渲染与文本引擎（L0 + L1）
- **GPU 资源生命周期**：连续绘制 1,000 帧验证 Brush Pool 数量有界（无 GDI/COM 句柄泄漏）；人工触发 `D2DERR_RECREATE_TARGET` 验证自动重建 RenderTarget 与缓存后画面零黑屏。
- **DirectWrite 排版与命中精度**：ASCII、CJK（中文/日文/韩文）、Emoji（含 ZWJ 组合与变体选择符）、Tab 制表位、混排文本的 `hitTestTextPosition` ↔ `hitTestPoint` 双向往返误差 = 0 字符。
- **高 DPI 与多显示器**：模拟 96 / 120 / 144 / 192 DPI 切换（`WM_DPICHANGED`），校验字体缩放比例、行高、边距宽度与 Hitbox 坐标完全同步，无裁切重叠。
- **IME 输入法**：中文拼音连续输入、候选词修改、取消组合、光标处 `IMR_RECONVERTSTRING` 重转换位置精确无错位。
- **Document Map 缩略图**：10 万行文件下快速拖动视口滑块，单帧绘制耗时 < 4ms，主视图滚动位置与滑块位置双向精确对齐。

### 2.2 文本内核与编码可靠性（L0 + L2）
- **PieceTree 正确性模糊测试（Property-Based Fuzzing）**：随机生成 10,000 次混合操作序列（任意位置插入、删除、跨行替换、撤销、重做、双视图交替编辑），每 100 步与朴素参考字符串模型逐字节比对 100% 一致。
- **编码与字符集矩阵**：准备 15 组代表性测试语料（UTF-8 无 BOM、UTF-8-BOM、UTF-16 LE/BE、GBK/GB18030、Big5、Shift-JIS、EUC-KR、Windows-1252、ISO-8859-1、KOI8-R、含 NUL 字节二进制文本、跨 128KB 块边界截断的多字节中文文件）：
  - 验证自动识别准确率；
  - 验证「重新解释（不修改底层字节、不标脏）」与「转换（重写字节、标脏、清 Undo、保存后重开内容无损）」语义严格区分。
- **行尾格式**：混合 `CRLF`/`LF`/`CR` 文件加载保留原始 EOL，转换后全文件行尾 100% 统一。

### 2.3 编辑与搜索对标矩阵（L2）
- **Edit 文本工具全量黄金测试（Golden Tests）**：
  - 27 项行操作（14 种排序：含负数整数、小数点/小数逗号、Locale、长度排序、去重保留首项、空行含 Tab/空格清理）；
  - 8 种大小写转换（验证 `Proper Case` force vs blend、`Sentence case` force vs blend）；
  - 8 种空白转换（Tab↔Space 对齐列宽准确）；
  - 列块选区 + 列编辑器（Dec/Hex/Oct/Bin 递增、前导零/空格填充、重复次数）；
  - 多光标输入、退格、粘贴（多行逐光标分配 vs 广播）、10 项 Multi-Select 组合；
  - 脱敏遮蔽（中英文宽度与字符数一致）；
  - 二进制剪贴板复制粘贴（`\x00` 字节完整保留）。
- **Search & PCRE2 正则兼容套件**：
  - 复现 Notepad++ 典型正则用例：前瞻/后瞻 `(?<=...)`、`(?<!...)`、命名捕获 `(?<name>...)`、`.` 匹配换行、空匹配防死循环（如查找 `^` 或 `a*` 全部替换）、反向查找、条件替换 `(?1yes:no)`、大小写修饰 `\u\l\U\L\E`；
  - 书签 10 项操作、5 组 Token 样式高亮与按样式复制/跳转；
  - `Find in Files`：验证排除目录、通配符过滤（`*.aardio;*.cpp;!*.min.js`）、隐藏文件/子目录开关、多核并发结果顺序稳定性与中途取消无内存泄漏。
- **Hash 工具**：与标准向量比对 MD5、SHA-1、SHA-256、SHA-512（空串、多行文本、中文 UTF-8、大文件流式哈希），100% 逐位一致。

### 2.4 语法高亮、UDL 与兼容资产测试（L2）
- **Notepad++ 官方资产直读测试**：直接从 `compare/notepad-plus-plus/PowerEditor/installer/` 加载真实的：
  - 22 套 `themes/*.xml`
  - `langs.model.xml` & `stylers.model.xml`
  - 34 份 `APIs/*.xml`
  - 48 份 `functionList/*.xml`
  - 示例 `userDefineLang.xml`
  断言全部 0 异常解析，颜色/字体/关键字/函数列表节点提取准确。
- **折叠与智能辅助**：嵌套大括号与 Python 缩进折叠、1–8 级批量折叠/展开、折叠状态下编辑/查找自动展开目标行、HTML 自闭合与嵌套标签高亮、括号跨 10,000 行匹配不卡顿。

### 2.5 持久化、崩溃恢复与系统边界测试（L2 + L3）
- **崩溃无损恢复测试**：打开 3 个命名脏文件 + 2 个未命名 `new 1`/`new 2` 缓冲区 → 等待快照周期触发 → `Stop-Process -Force` 强杀进程 → 重启 `DitNotepad` → 断言 5 个标签、文本内容、光标位置、选区、书签、折叠状态、固定状态 100% 恢复。
- **外部修改冲突**：磁盘文件被外部程序修改或删除时，触发重新加载提示或保留缓冲区状态；`tail -f` 监控模式每秒追加 100 行持续 10 秒，UI 稳定自动滚底且无内容丢失。
- **备份与提权**：验证 `.bak` 简单备份、`nppBackup` 时间戳备份；在受限目录（如只读/ACL 保护目录）测试保存失败清晰报错与 UAC 提权保存流程。
- **安全与健壮性**：畸形 XML/截断 `session.xml`/损坏 `config.xml` 优雅回退默认配置不崩溃；`shortcuts.xml` HMAC 校验拦截外部篡改；断网 UNC 路径不卡死主线程（超时优雅返回）。

---

## 3. 量化性能与资源验收门槛（L3 基准）

与同机安装的 `Notepad++ v8.9.9.1`（或自编译对照版本）在同一语料上实测对比，设定硬性准出门槛：

| 压测指标 | 测试语料 / 场景 | 硬性准出门槛 | 对标目标（vs Notepad++） |
|---|---|---|---|
| **冷启动至首帧可输入** | 默认空会话 / 10 标签会话 | ≤ 250 ms / ≤ 450 ms | 持平或更优 |
| **静止 CPU / GPU 占用** | 打开 10 个文件静止 30 秒 | CPU ≤ 0.2%，GPU 0% | 严格事件驱动零空转 |
| **大文件打开时间** | 50 MB / 200 MB / 500 MB 日志文件 | ≤ 0.4s / ≤ 1.5s / ≤ 3.5s | 优于或持平（且 500MB 不崩） |
| **大文件内存峰值** | 打开 200 MB 文件 | ≤ 2.2× 文件体积（mmap 模式下更低） | 低于 Scintilla 默认带样式内存 |
| **10 万行滚动帧率** | 100,000 行代码持续滚轮/拖拽滚动（含语法高亮+行号+缩略图） | P95 帧时间 ≤ 16.6 ms（≥ 60 FPS） | 显著更平滑，无掉帧尖刺 |
| **超长单行（Minified JSON）** | 单行 10 MB 压缩 JSON 打开、左右滚动、中间插入字符 | 首帧 ≤ 500 ms，输入延迟 ≤ 20 ms | 彻底解决 Notepad++ 卡死 |
| **全量替换（Replace All）** | 50 MB 文件正则替换 100,000 处 | ≤ 2.5 s，UI 进度可取消，单次 Undo 可完整回退 | 优于或持平 |
| **多核 Find in Files** | 5,000 文件 / 300 MB 源码树正则检索（如 `compare/notepad-plus-plus`） | ≤ 1.5 s（冷缓存 ≤ 4 s），检索期间 UI 保持 60 FPS | **快于 Notepad++ ≥ 2× 且零阻塞** |
| **句柄与内存泄漏** | 循环打开/关闭 500 个标签 + 10 次窗口缩放/主题切换 | 内存回落至基线 +15 MB 内，GDI/USER/COM 句柄净增 = 0 | 零泄漏 |

---

## 4. 分阶段测试脚本规划与准出标准（Gate）

| 阶段 | 必跑自动化测试套件 | 阶段准出条件（Exit Criteria） |
|---|---|---|
| **P0** | `test_p0_d2d_smoke.aardio`、`test_p0_piece_tree_fuzz.aardio`、`test_p0_encoding_eol.aardio`、`test_p0_pcre2_abi.aardio`、`test_p0_build_exe.aardio` | **x64 & x86 双架构均通过**：D2D 1000 帧零泄漏 + 设备重建；PieceTree 10,000 步模糊测试 0 差异；PCRE2 双架构 UTF-8/JIT 冒烟通过；50MB 文件打开/编辑/保存通过；`DitNotepad-x64.exe` 与 `DitNotepad-x86.exe` 打包启动成功 |
| **P1** | `test_p1_tabs_split_sync.aardio`、`test_p1_file_lifecycle.aardio`、`test_p1_codepages_46.aardio`、`test_p1_themes_22.aardio`、`test_p1_dpi_ime.aardio` | 双视图克隆编辑双向同步无偏差；46 代码页读写往返全绿；22 套 Notepad++ 主题加载 0 报错；全屏/便利贴/免打扰与 DPI 切换通过 |
| **P2** | `test_p2_regex_pcre_compat.aardio`、`test_p2_find_in_files_mt.aardio`、`test_p2_line_sort_ops.aardio`、`test_p2_multicolumn_cursor.aardio`、`test_p2_bookmarks_tokens_hash.aardio` | 正则兼容套件 ≥ 98% 通过；多核 Find in Files 在 `compare/notepad-plus-plus` 上结果条目与 Notepad++ 100% 一致；27 行操作/14 排序/列编辑器/Hash 全绿 |
| **P3** | `test_p3_lexers_top30.aardio`、`test_p3_udl21_compat.aardio`、`test_p3_folding_tags_hotspots.aardio`、`test_p3_autocomplete_calltip.aardio`、`test_p3_change_history.aardio` | Top 30 词法器与可选 Lexilla 桥输出一致；UDL 2.1 XML 往返保真；34 套 API XML 与变更历史跳转全绿 |
| **P4** | `test_p4_docking_11_panels.aardio`、`test_p4_crash_recovery.aardio`、`test_p4_monitoring_tail.aardio`、`test_p4_prefs_24_and_i18n.aardio`、`test_p4_large_file_perf.aardio` | 11 停靠面板状态持久化通过；强杀崩溃恢复 100% 保真；48 份 FunctionList XML 解析通过；全部 L3 性能基准达标 |
| **P5** | `test_p5_macro_run.aardio`、`test_p5_dit_plugins.aardio`、`test_p5_npp_abi_bridge.aardio`、`test_p5_rtl_dwrite.aardio`、`test_p5_release_e2e.aardio` | 宏录制回放与 Run 11 变量通过；多语言插件热加载/卸载无泄漏；DirectWrite RTL 排版通过；全量回归（L0–L3）100% 通过且便携包/单文件 EXE 验收通过 |

---

## 5. 测试数据与基线管理规范

1. **语料自动生成**：所有大文件（50MB/200MB/500MB）、10MB 单行 JSON、多编码样本均由 `tests/gen_corpus.aardio` 动态生成至 `tests/_tmp/`（`.gitignore` 忽略），避免污染 Git 仓库。
2. **真值对照**：直接把 `compare/notepad-plus-plus` 作为真实大型源码语料库用于多核 `Find in Files`、函数列表解析、语法高亮与官方 XML 资产直读测试。
3. **缺陷回归棘轮**：每修复一个 P0–P5 缺陷，必须在对应阶段测试脚本中补充最小复现断言，禁止只靠人工点击关闭缺陷。
