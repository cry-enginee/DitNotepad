# DitNotepad 架构设计与分级实施计划（DIT + Direct2D）

> **项目目标**：在 `d:\project\DitNotepad` 使用 **DIT 2.0（主线 `aardio-jit` + 可选同 VM 多语言扩展）** 完整实现 Notepad++ v8.9.9.1 的全部核心与高阶功能，并在渲染与大文本热点路径上采用 **Direct2D + DirectWrite（GPUI 风格三阶段管线）** 与现代文本数据结构进行硬件加速。

---

## 1. 总体技术架构与 DIT 能力映射

### 1.1 运行时与构建交付（Win x64 + Win x86 双架构）
- **开发语言**：主线 **`aardio`（x64 走 `aardio-jit` Tier B Loop JIT，x86 走 `aardio` 解释器）**；配置文件 `dit.toml`。
- **双架构同步门禁**：从 P0 起强制同步兼容 **`win-x64-jit`** 与 **`win-x86`** 双架构：
  - 所有 Win32 / COM / Direct2D / DirectWrite FFI 调用严格区分指针宽度与 ABI（如 `D2D1_POINT_2F` 在 Win64 下打包 `LONG64` 寄存器，在 Win32 x86 下展开为双 `float`）；
  - 外部原生依赖按 `assets/native/x64/` 与 `assets/native/x86/` 分架构存放，运行时自动按架构加载。
- **单文件发行**：通过 `dit build main.aardio --target win-x64-jit` 与 `--target win-x86` 同步产出双架构 `DITPK01` 零解压独立 EXE（`dist\DitNotepad-x64.exe` / `dist\DitNotepad-x86.exe`）。
- **参考资产**：直接借鉴 `d:\project\dit\studio\runtime\lib\ditide\`（已验证的双架构纯 aardio COM vtable 封装、`D2DRenderer`、`DirectWrite`、`GPUI` 布局/命中/Scene 管线）与 `d:\project\dit\lib\aardio\` 标准库（`win`、`fsys`、`textkit`、`string.encoding`、`JSON`、`thread`、内置纯 C `crypto`）。

### 1.2 核心原则：哪里用 Direct2D 加速，哪里用 Win32 原生能力？

| 层次 / 模块 | 技术路线 | 为什么这样选（对比 Notepad++） |
|---|---|---|
| **主窗口壳与系统集成** | Win32 原生顶层窗口（无子 HWND 控件树）+ 系统原生对话框/打印/托盘/剪贴板/IME/文件关联/UAC | 零子控件闪烁；系统文件选择框、打印、IME 候选窗、回收站保持 100% Windows 原生习惯 |
| **编辑画布、双分屏、行号/折叠/变更历史边距** | **Direct2D 1.1 + DirectWrite GPU 硬件加速**（GPUI `layout → prepaint → paint` 管线 + 脏标记驱动） | 亚像素 ClearType、原生中英/Emoji 混排、`HitTestPoint` 精准列命中、60–120 FPS 平滑滚动、静止 0% CPU |
| **工作台 UI（标签栏、工具栏、状态栏、停靠栏、暗色/亮色 22 套主题）** | **混合模式**：主工作台/编辑区/标签栏/停靠栏用 **D2D GPUI 自绘**；复杂表单对话框（查找替换、24 页首选项、列编辑器、样式配置器等）优先使用 **Win32 原生 `win.form`**（配套暗色标题栏/主题适配） | 兼顾主界面 60–120 FPS 高 DPI 统一视觉与复杂表单的交付效率 |
| **Document Map（文档结构图/缩略图）** | **Direct2D GPU 色条缩略图**（直接按词法 token 颜色绘制像素条 + 半透明视口滑块） | 彻底取代 Notepad++ 的“第二个完整 Scintilla 控件”，零二次排版，百万行文件无卡顿，支持无上限悬停预览 |
| **文本缓冲核心（超越 Scintilla）** | **分块 Piece Table（Piece Tree / Line-Indexed Rope）+ 内存映射大文件读取（`CreateFileMapping`）** | 消除 200 MiB+ 连续内存分配失败；插入/删除 $O(\log N)$；支持 `O(1)` 增量操作日志 Undo/Redo 与多视图零拷贝共享文档 |
| **超长单行 & 软换行加速** | **可见列切片（Horizontal Viewport Slicing）+ 增量行宽缓存** | 10MB 压缩单行 JSON 只向 DirectWrite 递交视口前后缓冲列，彻底杜绝 Notepad++ 软换行卡死 |
| **多核文件查找（Find in Files）** | **`dit` `thread` / `aio.workers` 线程池 + 原始字节 Boyer-Moore 预筛 + 流式结果推送** | 彻底解决 Notepad++ 主线程同步阻塞问题，多核并行扫描且随时可取消 |
| **高级正则表达式（Boost.Regex 对标）** | **暂先通过 FFI 引入双架构 `pcre2-8.dll`（UTF-8 + UCP + JIT + `ANYCRLF`）**，上层 `aardio` 实现 Notepad++ 替换模板（`\u\l\U\L\E`、`(?1a:b)`）；后续待 `dit` 单独建设内置 PCRE2 模块后平滑切换 | 即刻获得 100% 中文 UTF-8 兼容与超越 Boost.Regex 的 JIT 吞吐，接口抽象隔离便于后续无缝切回 `dit` 内置 PCRE2 |
| **语法高亮（94+ 语言 + UDL 2.1）** | **双轨制**：(1) 纯 `aardio-jit` 增量状态机词法器（覆盖 Top 30 主流语言）+ 完整 **UDL 2.1 XML 引擎**；(2) 可选 FFI 桥接 **`Lexilla.dll`**（128 词法器 100% 覆盖） | 直接解析 Notepad++ `langs.xml` / `stylers.xml` / `themes/*.xml` / `userDefineLang.xml` / `APIs/*.xml` / `functionList/*.xml`，生态零迁移成本 |
| **编码与字符集（46+ 代码页）** | Win32 `MultiByteToWideChar` / `WideCharToMultiByte` + 纯 `aardio-jit` BOM/UTF-8 校验/统计编码探测器 | 完整支持 ANSI、UTF-8、UTF-8-BOM、UTF-16 LE/BE 及 16 地区 46+ 代码页的「重新解释」与「转换」 |
| **Hash 工具 & 配置校验** | 直接调用 `dit` 内置纯 C `crypto` 内核（MD5 / SHA-1 / SHA-256 / SHA-512 / HMAC） | 纯 C 性能，零额外 DLL 依赖 |
| **插件系统** | **一等公民：DIT 多语言脚本插件（`aardio`/`lua`/`js`/`php`）**；**可选扩展：Notepad++ C++ DLL 插件 ABI 兼容桥** | 兼顾现代化热加载跨语言脚本扩展与存量经典插件迁移 |

---

## 2. 推荐项目目录结构（`d:\project\DitNotepad`）

```text
DitNotepad/
├── dit.toml                        # DIT 项目配置 (win-x64-jit, gui=true)
├── main.aardio                     # 应用入口、命令行参数、单实例/多实例路由
├── build.cmd / run.cmd             # 本地运行与 DITPK01 单文件打包脚本
├── assets/
│   ├── icons/                      # 应用图标 + Fluent/Filled/Standard 矢量或图集
│   ├── themes/                     # 兼容 Notepad++ 的 22 套 XML 主题
│   ├── langs/                      # langs.xml / stylers.xml / APIs/*.xml / functionList/*.xml
│   └── i18n/                       # 本地化语言包（兼容 nativeLang XML 结构）
├── docs/                           # 架构分析、实施计划、测试计划
├── lib/ditnotepad/
│   ├── d2d/                        # Direct2D 1.1 + DirectWrite + COM vtable + 资源池 + 设备重建
│   ├── ui/                         # GPUI 核心（Flexbox layout、Hitbox、Scene、DockingManager、TabBar、Menu、StatusBar、ToolBar、Dialogs）
│   ├── core/                       # PieceTree 缓冲、增量 Undo/Redo、ChangeHistory、编码转码/探测、EOL、大文件 mmap、FileManager
│   ├── editor/                     # 编辑视图（虚拟视口、多光标/列块选区、软换行切片、折叠、括号/标签匹配、智能高亮、URL 热区、IME、RTL）
│   ├── lang/                       # 词法器调度、Top30 纯 JIT 词法器、UDL 2.1 引擎、Lexilla FFI 桥、自动补全与 Calltip、函数列表解析
│   ├── search/                     # Normal/Extended/PCRE2 正则引擎、Find/Replace/Mark/Incremental、多核 Find in Files、书签、5 色 Token 样式
│   ├── ops/                        # 行操作(27)、排序(14)、大小写(8)、空白(8)、注释(5)、列编辑器、二进制剪贴板、脱敏、Hash 工具
│   ├── persistence/                # config/session/shortcuts XML 读写、周期快照恢复、保存备份、UAC 提权保存、tail -f 监控
│   ├── automation/                 # 宏录制/回放/多次运行、Run 外部命令(11变量)、快捷键映射器
│   └── plugins/                    # DIT 多语言插件宿主 + 可选 Notepad++ C ABI 兼容桥
└── tests/                          # 分层自动化测试套件（L0–L3）
```

---

## 3. Direct2D 加速专项设计要点

为确保在万行乃至数百 MB 文件下达到原生级甚至超越 Notepad++ 的流畅度，D2D 渲染层必须遵循以下 6 条硬约束：

1. **零逐帧分配（Resource Pooling）**：
   - `ID2D1SolidColorBrush` 按 ARGB 32 位整数键缓存；
   - `IDWriteTextFormat` 按 `font|size|weight|style` 缓存；
   - 仅在 `D2DERR_RECREATE_TARGET (0x8899000C)` 设备丢失时统一释放并重建 Target 与 Brush 池。
2. **行级 `IDWriteTextLayout` LRU 缓存 + 语法染色下沉**：
   - 对可见区域每一行，按 `(lineVersion, themeVersion, wrapWidth, sliceStartCol)` 缓存 `IDWriteTextLayout`（上限 512–1024 行 LRU），词法 token 颜色通过 `IDWriteTextLayout::SetDrawingEffect` 或分段 Brush 一次绘制，避免每帧重新构造 DirectWrite 布局。
3. **超长单行水平切片（Horizontal Slicing）**：
   - 当单行字符数超过阈值（如 4,096 列）且未换行或处于大文件模式时，按当前水平滚动偏移估算可见列范围 `[colStart - 128, colEnd + 128]` 仅对该切片创建 `TextLayout`，内存与渲染时间锁定 $O(\text{viewportWidth})$。
4. **合成层批处理（Scene Batching）**：
   - 帧内按层级顺序合批提交：背景填充 → 当前行/选区/多光标底色 → 智能高亮/Find Mark/5色 Token 半透明圆角框（`FillRoundedRectangle`）→ 缩进参考线/垂直边线 → 正文与行号文本 → 下划线/波浪线/URL 热区 → 光标与闪烁动画 → 滚动条与悬浮菜单/阴影。
5. **GPU 缩略图（Document Map）**：
   - 摒弃“双编辑器实例”，改为每行每 2px 采样非空白区段与主词法色，用 `FillRectangle` 批绘到独立裁剪区（或离屏 `ID2D1BitmapRenderTarget` 缓存，仅在文档版本号变化时脏重绘），实现百万行文件 0.5ms 帧时间。
6. **高 DPI 与帧调度**：
   - 启用 `Per-Monitor V2` DPI 感知，`WM_DPICHANGED` 动态调整 `ID2D1HwndRenderTarget::SetDpi` 与字体布局缓存；
   - 静止时不跑计时器（0% CPU），光标闪烁与平滑滚动动画使用独立轻量定时器按需触发 `InvalidateRect`。

---

## 4. 分级实施计划（P0 → P5）

每个阶段均设定**明确的 Notepad++ 对标范围、D2D 加速目标与可演示交付物**，严格遵循“先闭环可用、再补齐广度、最后攻坚兼容生态”的推进顺序。

### 阶段 P0：基础设施、D2D 渲染底座与 PieceTree 文本引擎（预计 2 周）
- **目标**：搭建可运行、可打包、可测试的工程骨架与高性能 GPU 文本渲染底座。
- **核心任务**：
  1. 初始化 `dit.toml`、`main.aardio`、`build.cmd`、`run.cmd` 及自动化测试入口。
  2. 移植并增强 `d2d/`（`com_vtable`、`d2d1`、`dwrite`、Per-Monitor DPI V2、设备丢失重建、ClearType + Color Emoji 渲染、GPU 帧耗统计叠加层）。
  3. 搭建 `ui/` 最小 GPUI 框架（`layout`/`prepaint`/`paint`、`HitboxTree`、`Scene`、`Theme`、主窗口消息泵、`WM_IME_COMPOSITION` / `IMR_RECONVERTSTRING` 中文输入法支持）。
  4. 实现 `core/piece_tree.aardio`（分块 Piece Table + 行号索引 + `O(1)` 增量 Undo/Redo + 多视图共享文档引用计数）。
  5. 实现基础编码层（UTF-8 / UTF-8-BOM / UTF-16 LE / UTF-16 BE / ANSI）与 EOL 识别转换（CRLF/LF/CR）。
- **里程碑交付**：能以 60+ FPS 打开、编辑、中文输入、撤销重做、保存 50MB UTF-8/GBK 文本文件的极简 D2D 编辑器，且通过 `dit build` 产成独立 EXE。

### 阶段 P1：核心单/多文档工作台与基础编辑完备（预计 3 周）
- **目标**：达到“日常主力文本编辑器”标准，覆盖 Notepad++ **File / Edit / View / Encoding** 的 80% 高频日常操作。
- **核心任务**：
  1. **多标签与双视图分屏**：D2D `TabBar`（拖拽重排、固定标签 Pin、5 色标签、多行/垂直布局、中键关闭、状态图标、悬停预览）、`SplitterContainer`（主/副视图垂直与水平旋转、移动到另一视图、**克隆共享编辑**、垂直/水平同步滚动、同步缩放）。
  2. **完整文件管理**：新建/打开/重载/保存/另存为/副本/全部保存/重命名/移至回收站、批量关闭（除当前/除固定/左/右/未修改）、恢复最近关闭、MRU 30 条、系统集成（资源管理器/cmd/PowerShell/默认程序打开）、6 段状态栏、可定制工具栏（Fluent 图标与主题联动）。
  3. **完整基础编辑**：行号边距（动态/定宽）、自动换行（含超长行切片）、缩进/反缩进、显示不可见符号（空格/Tab/EOL/缩进参考线/换行符/64 种控制字符与 NPC 徽章）、自动缩进（3 模式）、只读保护（应用级与系统文件属性）、单实例/多实例启动策略与命令行参数解析。
  4. **完整 46+ 代码页编码系统**：实现 16 地区 46+ 字符集菜单、统计编码自动探测（对标 `uchardet`），严格区分「以某编码重新解释」与「转换编码（标脏/清 Undo）」。
  5. **窗口形态与主题**：全屏（`F11`）、便利贴（`F12`）、免打扰模式、总在最前、内置暗色/亮色与 Notepad++ **22 套 XML 主题加载器**。
- **里程碑交付**：完整的双视图多标签工作台，支持 46+ 编码无缝切换、22 套主题瞬时切换与日常全部文件/基础编辑流程。

### 阶段 P2：全功能搜索替换、书签、多光标与全量文本手术刀（预计 3 周）
- **目标**：补齐 Notepad++ 最核心的生产力优势——**Search 全家桶 + Edit 高级文本处理 + 多光标/列块编辑**。
- **核心任务**：
  1. **多模式搜索引擎**：Normal / Extended（`\n\r\t\0\x..\u....`）/ PCRE2 高级正则（含 `.` 匹配换行、反向搜索、`\u\L\U\E` 与条件替换）。
  2. **5 合 1 查找替换对话框与结果面板**：Find / Replace / Find in Files / Find in Projects / Mark、增量搜索条（`Ctrl+Alt+I`）、在结果中继续查找（Find in Finder）、按字符范围查找（`FindCharsInRange`）、跳转到行/字节偏移、快速/瞬态查找。
  3. **多核并行 `Find in Files`**：后台工作池并行扫描目录 + glob 过滤 + 原始字节预筛 + 折叠式结果树（D2D 渲染、双击直达）。
  4. **书签与 5 色 Token 标记**：10 项书签操作（切换/导航/剪切/复制/粘贴替换/删除书签行与非书签行/反选）、5 组样式标记 + Find Mark（标记词/全部/清除/上下跳转/复制标记文本）。
  5. **多光标、列块选区与列编辑器**：`Alt+拖拽` 列选、虚拟空间、`Ctrl+Click` 多光标、10 项 Multi-Select 命令、列编辑器（文本插入与 Dec/Hex/Oct/Bin 递增序列）。
  6. **全量 Edit 文本处理工具集**：27 项行操作（含 14 种排序、去重、合并/拆分、反转/打乱）、8 种大小写转换、8 种空白处理、插入自定义日期时间、路径/文件名批量复制、选择性粘贴（HTML/RTF/二进制保留 NUL）、脱敏遮蔽（Redact Selection）、选区搜网/打开文件、12 项 Hash 工具（MD5/SHA-1/SHA-256/SHA-512，直连 DIT `crypto`）。
- **里程碑交付**：重度日志分析、代码批量重构、正则批处理与多核全目录搜索全部可用，速度优于 Notepad++ 原版。

### 阶段 P3：语法高亮、代码折叠、UDL 2.1、自动补全与智能辅助（预计 3 周）
- **目标**：完整复刻 Notepad++ 的语言理解与代码辅助体系，兼容原生 XML 生态资产。
- **核心任务**：
  1. **增量词法引擎与 `langs.xml` / `stylers.xml` 兼容**：
     - 异步分片后台词法着色（对标 `SC_IDLESTYLING_ALL`），零卡顿滚动；
     - 实现 Top 30 主流语言纯 `aardio-jit` 词法器（C/C++、C#、Java、Python、JS/TS、HTML/XML、CSS、JSON、YAML、TOML、SQL、Shell/Batch/PowerShell、Markdown、Lua、PHP、Go、Rust、aardio、Diff、INI 等）；
     - 提供可选 **`Lexilla.dll` FFI 桥接层**，按需无缝补齐剩余 90+ 冷门语言，达到 94+ 内置语言 100% 对齐。
  2. **UDL 2.1 用户自定义语言**：完整解析/编辑/保存 `userDefineLang.xml` 与 `userDefineLangs/*.xml`（折叠规则、8 组关键字+前缀模式、注释/数字、运算符与 8 组嵌套定界符），并配套可视化 UDL 停靠/悬浮配置面板。
  3. **代码折叠与隐藏行**：词法折叠 + 缩进折叠、1–8 级折叠/展开、折叠样式（4 种）、手动 `Hide Lines` 隐藏区间与恢复。
  4. **智能辅助**：括号匹配与选中内容、HTML/XML 成对标签高亮（`xmlMatchedTagsHighlighter`）、智能高亮（`SmartHighlighter` 跨视图联动）、自动闭合配对符号、可见区 URL 可点击热区、5 种注释/取消注释。
  5. **自动补全与参数提示**：解析 Notepad++ `APIs/*.xml`（34 语言）+ 当前文档词频扫描 + 文件路径补全 + 函数参数 Calltip（支持重载翻页）。
  6. **变更历史（Change History）**：边缘色条 + 行内指示器展示已保存修改与未保存修改，支持上/下变更跳转与清除。
- **里程碑交付**：代码阅读与编写体验完全对齐 Notepad++，可直接导入用户已有的 `stylers.xml` / 主题 / `userDefineLang.xml` / `APIs/*.xml`。

### 阶段 P4：Docking 停靠系统、11 大面板、会话恢复、大文件极限优化与设置中心（预计 3 周）
- **目标**：补齐完整 IDE/高级编辑器外围生态、可靠性保障与全量配置体系。
- **核心任务**：
  1. **D2D `DockingManager`**：左/右/上/下 4 停靠区 + 浮动窗口脱离与拖拽吸附预览 + 布局持久化到 `config.xml`。
  2. **补齐全部 11 个内置停靠面板**：
     - Document Map（GPU 缩略图 + 悬停预览窗）
     - Folder as Workspace（异步目录树 + 实时文件变更监听）
     - Function List（兼容 48 份 `functionList/*.xml` 正则规则）
     - Document List（支持分组、多列排序、过滤）
     - Project Panels 1–3（项目树序列化 `.proj` 与 Find in Projects 联动）
     - Clipboard History（基于 `AddClipboardFormatListener` 实时采集）
     - ASCII / Unicode Character Panel（点击插入）
     - Search Results（Finder 折叠结果面板）
     - UDL 面板（P3 已建，接入 Docking）
  3. **可靠性与系统级增强**：
     - **周期快照与崩溃恢复**：后台定时（默认 7s）原子保存脏缓冲（含未命名 `new #`）至 `backup/` 并更新 `session.xml`，重启自动检测外部修改冲突；
     - **保存备份**：简单 `.bak` 与时间戳 `nppBackup/`；
     - **实时监控（`tail -f`）**：`ReadDirectoryChangesW` + 250ms 轮询回退 + 自动滚底；
     - **UAC 提权保存**：只读保护文件自动提权安全写入；
     - **网络路径防卡死**：SMB 路径异步超时探测；
     - **大文件自适应策略（200 MiB / 2 GiB）**：mmap 分块加载、自动降级词法/换行开关（可单独在性能页覆写）；
     - **打印与导出**：GDI/Direct2D 打印分页、页眉页脚变量、行号与语法色彩打印预览。
  4. **完整设置与本地化体系**：
     - 24 页 Preferences 首选项（完整映射 Notepad++ 24 页配置项并持久化至 `config.xml`）；
     - Style Configurator 语言格式设置器；
     - Shortcut Mapper 5 页快捷键映射与冲突检测；
     - 上下文菜单自定义（`contextMenu.xml` / `tabContextMenu.xml`）；
     - 多语言界面（内置简体中文、英文，兼容导入 Notepad++ `nativeLang/*.xml`）。
- **里程碑交付**：功能完整度达到 Notepad++ 非插件部分的 **98%–100%**，具备生产级数据安全（快照恢复/备份/提权保存）与大文件稳定性。

### 阶段 P5：宏、Run 命令、双轨插件系统与发布打磨（预计 2–3 周）
- **目标**：补齐自动化扩展能力、插件生态与最终发布验收。
- **核心任务**：
  1. **宏系统（Macro）**：命令事件流录制、停止、回放、多次运行（N 次 / 至 EOF）、保存至 `shortcuts.xml` 与绑定快捷键。
  2. **外部运行（Run）**：支持全部 11 个内置变量展开、保存运行项与 HMAC 防篡改校验。
  3. **DIT 原生多语言插件平台**：定义 `DitNotepadPluginV1` API（菜单/工具栏图标/快捷键/Docking 面板/文档读写/事件订阅），支持 `aardio`、`lua`、`js`、`php` 编写插件，并附带插件管理器（类似 Plugins Admin 的安装/更新/禁用/卸载界面）。
  4. **Notepad++ C++ DLL 插件兼容桥（可选模块）**：通过 Win64/Win32 FFI 实现 6 个导出函数与高频 `NPPM_*` / `SCI_*` 消息转发层，验证典型非侵入式文本插件（如 JSON/XML 格式化、Compare 类扩展）运行，明确记录依赖 Scintilla 内部 HWND/指针细节的插件边界。
  5. **RTL/BiDi 增强与体验打磨**：利用 DirectWrite 原生 `DWRITE_READING_DIRECTION_RIGHT_TO_LEFT` 实现 **DirectWrite 下的 RTL 支持**（直接解决 Notepad++ 无法在 DirectWrite 下启用 RTL 的历史缺陷！），完成安装包/绿色便携版（`doLocalConf.xml` 模式）与 `DITPK01` 单文件发行。
- **里程碑交付**：`DitNotepad v1.0` 正式版，具备完整 Notepad++ 功能覆盖、D2D 全面加速、原生多语言插件生态与绿色单文件交付。

---

## 5. 已锁定的核心架构决策（2026-12-28 确认）

| 决策维度 | 已锁定方案 | 约束与演进说明 |
|---|---|---|
| **1. 高级正则引擎** | **先 FFI 引入 `pcre2-8`（x64 + x86）** | 封装统一 `search/regex_engine.aardio` 抽象层（开启 UTF-8/UCP/JIT/ANYCRLF，上层补齐 `\u\l\U\L\E` 与条件替换），后续 `dit` 独立建成内置 PCRE2 后仅替换底层实现即可零改动切换。 |
| **2. 语法高亮词法器** | **混合双轨（Top 30 纯 JIT + UDL 2.1 + 可选 `Lexilla.dll` FFI 桥）** | 高频 30 语言纯 `aardio` 零依赖；完整支持 UDL 2.1 XML；剩余 90+ 语言通过可选双架构 `Lexilla.dll` FFI 桥按需加载。 |
| **3. 插件体系边界** | **DIT 原生多语言脚本插件为主，N++ C++ DLL 兼容桥为 P5 可选扩展** | 一等公民支持 `aardio`/`lua`/`js`/`php` 热加载插件；P5 阶段再评估提供 `NPPM_*`/`SCI_*` FFI 桥。 |
| **4. UI 渲染路线** | **混合模式（主工作台 D2D GPUI + 复杂表单对话框原生 `win.form`）** | 编辑画布、双分屏、标签栏、工具栏、状态栏、停靠框架、缩略图全部 D2D 硬件加速；查找替换/24 页设置/列编辑器等表单使用原生 `win.form` + 暗色标题栏适配以缩短交付周期。 |
| **5. 目标架构与门禁** | **从 P0 起强制 Win x64 (`win-x64-jit`) + Win x86 (`win-x86`) 双架构同步兼容** | 所有代码、FFI 结构体、原生 DLL（`pcre2-8.dll`）、测试套件与 `build.cmd` 必须在 x64 与 x86 上全部通过才允许阶段封板。 |
