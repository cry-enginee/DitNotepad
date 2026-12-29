# Notepad++ 源码全量功能与架构深度分析

> **审计对象**：`compare/notepad-plus-plus`（Notepad++ **v8.9.9.1**，commit `dc2b371`）
> **目标**：为基于 `dit`（`aardio-jit` + Direct2D/DirectWrite）完整复刻并超越 Notepad++ 的 `DitNotepad` 提供代码级功能基线与瓶颈诊断。

---

## 1. 整体架构与核心依赖清单

Notepad++ 是典型的 Win32 原生 C++ 单体架构：顶层由 `Notepad_plus_Window`（入口 `PowerEditor/src/winmain.cpp`）托管主控制器 `Notepad_plus`（`Notepad_plus.h/.cpp`、`NppCommands.cpp`、`NppBigSwitch.cpp`、`NppIO.cpp`、`NppNotification.cpp`），配合 Per-Monitor DPI V2 管理器（`dpiManagerV2.h/.cpp`）驱动整个界面。

| 组件/模块 | 版本与规模 | 源码路径 | 核心职责 |
|---|---|---|---|
| **PowerEditor 主工程** | 311 个 `.cpp/.h/.c/.rc` | `PowerEditor/src/` | 窗口、菜单、Docking、标签栏、搜索替换、设置、会话备份、多语言、插件管理 |
| **Scintilla** | **v5.7.0**（139 文件） | `scintilla/` | 文本缓冲（`CellBuffer`/`Document`）、行排版、折叠、指示器/书签、GDI/D2D/DX11 渲染 |
| **Lexilla** | **v5.6.0**（187 文件，**128** 个 `Lex*.cxx`） | `lexilla/lexers/` | 语法词法分析与折叠（`CreateLexer` / `ILexer5`） |
| **Boost.Regex** | **v1.92** | `boostregex/` | 替换 Scintilla 默认正则，提供零拷贝 `UTF8DocumentIterator`/`AnsiDocumentIterator` 与完整 Perl/PCRE 风格正则 |
| **uchardet** | Mozilla 编码探测器 | `PowerEditor/src/uchardet/` | 加载文件时统计检测字符编码（显式屏蔽 TIS-620 避免 UTF-8 误判） |
| **pugixml** | **v1.16** | `PowerEditor/src/pugixml/` | 全部配置、会话、UDL、主题、本地化、函数列表 XML 解析与序列化 |
| **nlohmann/json** | **v3.12.0** | `PowerEditor/src/json/` | Plugins Admin 插件目录 JSON 解析 |
| **密码/哈希库** | 源码内置 | `PowerEditor/src/MISC/{md5,sha1,sha2,sha512,hmac,crc16}/` | 工具菜单哈希生成与 `shortcuts.xml` 防篡改 HMAC 校验 |
| **DarkMode** | Win32 未公开 API + Hook | `PowerEditor/src/DarkMode/`、`NppDarkMode.h/.cpp` | 暗色标题栏/菜单栏（`IatHook` + `UAHMenuBar`）/滚动条/通用控件子类化 |
| **插件 ABI** | C 导出 + Win32 消息 | `MISC/PluginsManager/{PluginInterface.h,Notepad_plus_msgs.h}` | 6 个 DLL 导出函数、**118** 条 `NPPM_*` 消息、**33** 条 `NPPN_*` 通知 |

### 1.1 Scintilla 渲染后端现状
定义于 `PowerEditor/src/MISC/Common/NppConstants.h`（`enum writeTechnologyEngine`），在 `ScintillaEditView.cpp` 启用：
1. `SC_TECHNOLOGY_DEFAULT (0)`：GDI（`SurfaceGDI.cxx`）
2. `SC_TECHNOLOGY_DIRECTWRITE (1, 默认)`：DirectWrite + `ID2D1HwndRenderTarget`（`SurfaceD2D.cxx`）
3. `SC_TECHNOLOGY_DIRECTWRITERETAIN (2)`：DirectWrite 保留帧
4. `SC_TECHNOLOGY_DIRECTWRITEDC (3)`：DirectWrite 绘制到 GDI DC（`ID2D1DCRenderTarget`）
5. `SC_TECHNOLOGY_DIRECT_WRITE_1 (4)`：DirectWrite + DirectX 11（`ID3D11Device` + `IDXGISwapChain1` + `ID2D1DeviceContext`）

> 关键约束：Notepad++ 源码（`ScintillaEditView.cpp:4563-4572`）明确限制 RTL 模式无法在 DirectWrite 下使用；同时在 WINE 与 Windows Server Core 下强制回退 GDI。

---

## 2. 菜单与命令全量功能矩阵（531 个 `IDM_*` 命令）

基于 `PowerEditor/src/menuCmdID.h` 与 `PowerEditor/src/Notepad_plus.rc`（`IDR_M30_MENU`）统计：

### 2.1 文件（File — 27 命令 + 最近文件）
- **文件生命周期**：新建、打开、从磁盘重新加载、保存、另存为、保存副本、全部保存、重命名、移动到回收站（`SHFileOperation` + `FOF_ALLOWUNDO`）、退出。
- **批量关闭**：关闭当前、全部关闭、关闭除当前外所有、关闭除固定标签外所有（`IDM_FILE_CLOSEALL_BUT_PINNED`）、关闭左侧/右侧所有、关闭所有未修改标签、恢复最近关闭文件。
- **系统集成**：在资源管理器 / cmd / PowerShell / 工作区文件夹中打开所在目录、用默认程序打开、打开文件夹作为工作区。
- **会话与打印**：加载会话、保存会话、打印（带对话框）、立即打印。
- **最近文件（MRU）**：最多 30 条（`NB_MAX_LRF_FILE`），支持子菜单或内联显示、可配置显示路径长度、打开全部最近文件、清空记录。

### 2.2 编辑（Edit — 106+ 命令 + 6 自动补全命令）
- **基础与选区**：撤销/重做、剪切/复制/粘贴/删除/全选、开始/结束选择（普通模式 & 列模式）。
- **插入**：短日期时间、长日期时间、自定义格式日期时间（默认 `yyyy-MM-dd HH:mm:ss`）。
- **路径复制**：当前完整路径、文件名、目录路径、复制所有标签文件名/路径、复制链接。
- **缩进**：增加缩进 / 减少缩进。
- **大小写转换（8 种）**：`UPPERCASE`、`lowercase`、`Proper Case`（强制/混合）、`Sentence case`（强制/混合）、`iNVERT cASE`、`ranDOm CasE`。
- **行操作（27 种）**：复制当前行、上下交换行、移除重复行（全局 / 连续）、分割行、合并行、上移/下移当前行、移除空行（严格 / 含空白字符）、在上方/下方插入空行、反转行顺序、随机打乱行顺序，以及 **14 种排序**（升序/降序 × 字典序 / 忽略大小写字典序 / 区域设置序 / 整数 / 小数逗号 / 小数点 / 行长度）。
- **注释/取消注释（5 种）**：切换单行注释、添加单行注释、移除单行注释、区块注释、移除区块注释。
- **自动补全（6 种）**：函数补全、单词补全、函数参数提示（显示/上一个/下一个）、路径补全。
- **行尾格式转换（3 种）**：Windows (`CRLF`)、Unix (`LF`)、Macintosh (`CR`)。
- **空白字符操作（8 种）**：移除行尾空白、移除行首空白、移除首尾空白、EOL 转空格、移除首尾空白并将 EOL 转空格、TAB 转空格、空格转 TAB（全部 / 仅行首）。
- **选择性粘贴（5 种）**：粘贴 HTML、粘贴 RTF、复制/剪切/粘贴二进制内容（保留 `\0` 空字节）。
- **选中文本操作（5 种）**：打开文件、在资源管理器打开所在文件夹、**脱敏/遮蔽选中内容**（`IDM_EDIT_REDACT_SELECTION`，替换为 `█`/`●`）、互联网搜索、更改搜索引擎。
- **多选区/多光标（10 种）**：多选全部匹配（4 种大小写 × 全词组合）、多选下一个匹配（4 种组合）、撤销最近添加选区、跳过当前并选下一个。
- **列编辑与面板**：列块编辑器（插入文本或递增数字，支持十进制/十六进制/八进制/二进制、补零/补空格/不补、重复次数）、ASCII 字符面板、剪贴板历史面板、Notepad++ 只读（当前/全部设为/全部清除）、Windows 文件系统只读属性切换。

### 2.3 搜索（Search — 69 命令）
- **对话框与面板**：查找、替换、文件查找（Find in Files）、项目查找（Find in Projects）、标记（Mark，5 标签合一 `FindReplaceDlg`）、增量搜索条（`FindIncrementDlg`）、在结果中继续查找（`FindInFinderDlg`）、按字符范围查找（`FindCharsInRangeDlg`：ASCII/非 ASCII/自定义范围）。
- **搜索模式**：普通、扩展（`\n`, `\r`, `\t`, `\0`, `\x..`, `\u....`）、正则表达式（Boost.Regex，支持 `.` 匹配换行与反向正则）。
- **快速导航**：查找下一个/上一个、选中并查找下一个/上一个、瞬态查找（不污染历史）、跳转到行/字节偏移（`GoToLineDlg`）、跳转到匹配括号、选中匹配括号间全部内容、定位搜索结果窗口与上/下一条结果。
- **样式标记（5 组 Token + Find Mark）**：标记全部出现（1–5）、标记单个词元（1–5）、清除标记（1–5/全部）、按样式上跳/下跳、复制已标记文本到剪贴板。
- **书签（10 种）**：切换、下一个、上一个、全部清除、剪切/复制/粘贴替换/删除书签行、删除未标记书签行、反选书签。
- **变更历史导航（3 种）**：下一个/上一个修改处、清除变更历史。

### 2.4 视图（View）
- **窗口形态**：总在最前、全屏（`F11`）、便利贴（Post-It，`F12`）、免打扰模式（居中编辑区 + 隐藏所有边栏与分屏）。
- **浏览器预览**：在 Firefox / Chrome / Edge / IE 打开当前文件。
- **显示符号（7 种）**：空格与制表符、行尾符、非打印字符（NPC：原样/缩写/U+码点）、控制字符与 Unicode 行尾（64 项映射表）、显示所有字符、缩进参考线、自动换行符。
- **缩放与视图**：放大、缩小、恢复默认缩放、双视图同步缩放；移动/克隆到另一视图、移动/打开到新实例、切换视图焦点、垂直/水平同步滚动。
- **标签控制**：切换标签 1–9、首/尾/上/下标签、移动标签位置、5 种标签颜色 + 移除颜色、固定标签（Pin Tab）。
- **排版与折叠**：自动换行（按 Buffer 独立状态）、隐藏行（`Hide Lines`）、折叠/展开全部、折叠/展开当前层级、按 1–8 级折叠/展开。
- **摘要与停靠面板**：文档摘要（路径、时间戳、字符/词/行/字节统计）、项目面板 1–3、文件夹作为工作区、文档结构图（Document Map）、文档列表（Document List）、函数列表（Function List）、文本方向（LTR/RTL）、**实时监控（`tail -f`）**。

### 2.5 编码（Encoding）
- **核心编码（各支持「重新解释」与「转换」两组）**：ANSI、UTF-8（无 BOM）、UTF-8-BOM、UTF-16 BE BOM、UTF-16 LE BOM。
- **字符集代码页（`EncodingMapper.cpp`）**：共 **46 个有效代码页**，按 **16 个语言地区**分组（阿拉伯、波罗的海、凯尔特、中欧、中文 Big5/GB2312、西里尔、东欧、希腊、希伯来、日语 Shift-JIS、韩语 Win-949/EUC-KR、北欧、泰语 TIS-620、土耳其、西欧、越南）。

### 2.6 语言（Language）
- **内置语言**：`ScintillaEditView::_langNameInfoArray` 共 98 项（含 `L_TEXT`/`L_USER`/`L_SEARCHRESULT`/`L_EXTERNAL`，94 种实际内置菜单语言）；`langs.model.xml` 96 项；`stylers.model.xml` 93 项；菜单支持 A–Z 折叠与排除列表。
- **自定义语言（UDL 2.1）**：支持最多 30 个（导入上限 50）用户定义词法器，通过 `UserDefineDialog` 配置折叠与默认样式、8 组关键字（含前缀模式）、注释与数字规则、运算符与 8 组嵌套定界符，持久化于 `userDefineLang.xml` 与 `userDefineLangs/*.xml`。
- **外部插件词法器**：最多 30 个插件注册的 Lexilla 词法器。

### 2.7 设置、工具、宏、运行、插件与窗口
- **首选项（24 页 `PreferenceDlg`）**：常用、工具栏、标签栏、编辑 1、编辑 2、暗色模式、边界/边框/边缘、新建、默认目录、最近文件历史、文件关联、语言、缩进、高亮、打印、搜索、备份、自动补全、多实例与日期、定界符、性能（大文件限制）、云与链接、搜索引擎、其他（含 DirectWrite 引擎选择）。
- **语言格式设置（`WordStyleDlg`）**：**22 套内置主题** + 默认 `stylers.xml`，**53 个全局样式项** + 全局覆盖（前景/背景/字体/字号/粗斜下划线）+ 按语言按词元精细配置。
- **快捷键管理（`ShortcutMapper`）**：5 页（主菜单、宏、运行命令、插件命令、Scintilla 命令），支持过滤与冲突高亮。
- **工具（12 命令）**：MD5 / SHA-1 / SHA-256 / SHA-512（从文本生成、从文件生成、选中文本生成并复制到剪贴板）。
- **宏（Macro）**：录制、停止、回放、保存到 `shortcuts.xml`、多次运行（指定次数或运行至文件尾）。
- **运行（Run）**：执行外部程序并支持 **11 个环境变量展开**（`FULL_CURRENT_PATH`、`CURRENT_DIRECTORY`、`FILE_NAME`、`NAME_PART`、`EXT_PART`、`CURRENT_WORD`、`NPP_DIRECTORY`、`NPP_FULL_FILE_PATH`、`CURRENT_LINE`、`CURRENT_COLUMN`、`CURRENT_LINESTR`）。
- **插件管理（Plugins Admin）**：可用 / 可更新 / 已安装 / 不兼容 4 标签，解析 JSON 清单下载校验并安装插件。
- **窗口菜单**：10 种标签排序（名称/路径/类型/内容长度/修改时间 × 升/降序）、多选窗口管理对话框（`WindowsDlg`）、MRU 列表（40 项）、系统托盘菜单。

---

## 3. 编辑器内核、持久化与 UI 停靠体系

### 3.1 缓冲与文档管理（`Buffer.h/.cpp`）
- `MainFileManager` 托管所有 `Buffer` 与 Scintilla `Document`（引用计数共享，实现主/副视图与 Document Map 克隆同步编辑，各自保留独立滚动位置与折叠状态）。
- **流式加载**：`128 KiB + 4` 块读取，跨块多字节安全转码，自动嗅探 BOM / `uchardet` / EOL / 首行语言（shebang、`<?xml`、`<?php`、`<!DOCTYPE html`）。
- **大文件保护（默认 ≥ 200 MiB）**：切换 `SC_DOCUMENTOPTION_STYLES_NONE | SC_DOCUMENTOPTION_TEXT_LARGE`（省约一半内存、禁用语法高亮/自动换行/自动补全/括号匹配/智能高亮/URL 热区/周期快照备份）；32 位禁开 ≥ 2 GiB，64 位弹窗告警。
- **4 个固定边距**：行号（动态/固定宽度）、符号（书签/隐藏行）、变更历史（Scintilla 5 Change History）、折叠（4 种样式）。
- **语言资产复用**：`installer/APIs/*.xml`（**34** 语言自动补全与参数提示）、`installer/functionList/*.xml`（**48** 语言正则函数列表）、`installer/nativeLang/*.xml`（**96** 种界面翻译）。

### 3.2 会话快照、备份与提权保存
- **周期快照备份**：后台线程默认每 **7000ms** 触发 `NPPM_INTERNAL_SAVEBACKUP`，将所有未保存的命名/未命名缓冲区原子写入 `%USERPATH%\backup\` 并在 `session.xml` 记录原始 `FILETIME`，支持零提示退出与崩溃无损恢复。
- **保存时备份**：简单模式（`.bak`）与详细模式（`nppBackup\<name>.YYYY-MM-DD_HHMMSS.bak`）。
- **UAC 提权保存**：遇 `ERROR_ACCESS_DENIED` 时通过带只读 DACL 的命名内存映射段拉起提权自身完成写入。

### 3.3 停靠与 UI 组件（11 个可停靠面板）
- `DockingManager` 支持左/右/上/下 4 停靠区 + 最多 50 个浮动容器（`DockingCont`）、拖拽停靠吸附（`Gripper`）。
- 11 个内置停靠面板：文档列表、文件夹作为工作区、函数列表、项目面板 1–3、文档结构图、字符面板、剪贴板历史、搜索结果（Finder）、自定义语言面板（UDL）。
- 6 段状态栏（语言、大小/行数、行列/偏移/选区、EOL、编码、INS/OVR）。

---

## 4. Notepad++ 核心性能瓶颈（DitNotepad + D2D 的重点突破口）

代码审计直接暴露了 Notepad++ 的 7 处架构瓶颈，也是 `DitNotepad` 使用 `dit` + Direct2D 可以显著优化的地方：

1. **连续 Gap Buffer 大文件痛点**：Scintilla 依赖连续内存 `SCI_ALLOCATE`，大文件超过 200 MiB 必须阉割所有高亮、换行与辅助功能。
2. **超长单行与 Word Wrap 卡顿**：压缩 JSON / minified JS 等百万字符单行极易导致 Scintilla 软换行计算卡死。
3. **Document Map（缩略图）双实例开销**：Notepad++ 启动第二个完整 Scintilla 控件并同步折叠和重排版，缩放/切换标签开销极大，悬停预览甚至硬限制在 512 KB。
4. **Find in Files 同步阻塞 UI 线程**：`Notepad_plus::findInFilelist()` 在主线程串行读文件进 `_invisibleEditView` 做正则搜索，无多核线程池、无原始字节预筛。
5. **脆弱的 Win32 暗色模式**：依赖未公开 `uxtheme` 序号、`IatHook` 与 `UAHMenuBar` 子类化，Windows 大版本更新易出现控件割裂或闪烁。
6. **热区与多指示器频繁往返编码**：`addHotSpot()` 每次刷新可见区域都要 UTF-8↔UTF-16 来回转换扫描 URL；Replace All 时必须专门关闭 `SCN_MODIFIED` 通知防止插件事件风暴。
7. **网络磁盘/SMB 同步 I/O 阻塞**：不得不为 `GetFileAttributesEx` 等 API 外包超时线程。
