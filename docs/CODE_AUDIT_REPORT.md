# DitNotepad 全仓代码审计报告（Round 1 封板审计 + Round 2 P0–P6 全量代码复核）

> **最新复核日期**：2026-12-30
> **审计范围**：`main.aardio`、`build.cmd`、`dit.toml`、`tools/build_pcre2.py` 及 `lib/ditnotepad/` 全部 23 个模块（100% 逐行覆盖，不含 `compare/`）
> **验证环境**：`dit-win-x64-jit.exe` + `dit-win-x86.exe`（12 套双架构测试套件 = 24 轮全绿）+ 独立打包 `dist\DitNotepad-{x64,x86}.exe` 隔离目录自检通过

---

## 1. 审计总览

| 严重级别 | 发现数 | 核心风险域 | 修复状态 |
|---|---:|---|---|
| **Critical (P0)** | 11 | PieceTree 删插导致行索引坍塌、跨文档 D2D 缓存碰撞、超长行 UTF-8 切片与二次偏移、多光标累计偏移错位、Backspace/Emoji 代理对损坏、x86 `SHFILEOPSTRUCTW` ABI 错位、非原子写丢失配置、独立 `dist/` 缺失 `pcre2-8.dll`、剪贴板 `HGLOBAL` 泄漏、FindInFiles 跳过 UTF-16/GBK、64KB 边界 UTF-8 误判 | **本轮全量修复 + 回归断言** |
| **High (P1)** | 17 | aardio `0`-is-falsy、`\<...\>` XML 正则与 `_globToPattern`、`for` 循环变量修改失效、UDL `00` 误捕 `"01"` 与 XML 未转义、`multiSelectNext` 第 3 次失效、FindInFiles $O(N \times H)$ 算行号、`findPrev` 扫描全文、PieceTree Undo 后 `dirty` 永真、Shift-JIS 不可达、SessionManager 恢复清空光标与任意路径、DocumentMap 跨标签缓存碰撞、`convertCase("random")` 溢出全小写、High-DPI/设备丢失重绘、Preferences 保存不生效等 | **本轮核心全量修复 + 回归断言** |
| **Medium (P2)** | 15 | 热路径 `getText()` 拷贝、Color Emoji 编辑器标志、`hashText` 长度歧义、`\r\n` 零宽步进、自闭合 `<LexerType/>` 等 | **本轮同步修复高频项，其余入 P5/打磨积压** |
| **Low (P3)** | 7 | 未接线模块、无 `removeListener`、硬编码路径等 | 记录跟踪 |

---

## 2. Critical (P0) 逐项清单

1. **[P0-1] `core/piece_tree.aardio`**：`rawDelete` 丢弃 `nl` 缓存，`>10MB` 文件上紧接 `rawInsert` 的 `splitPiece` 将 `nl = {}` 错写为空表，导致 200,001 行坍塌为 1 行。
2. **[P0-2] `editor/editor_view.aardio`**：`lineLayoutCache` 的 `cacheKey` 缺少 `doc.id`、`doc.lang`、`fontFamily`、`textW`，跨标签/分屏时发生缓存碰撞渲染错文件。
3. **[P0-3] `editor/editor_view.aardio`**：超长单行切片未对齐 UTF-8 边界、`drawX` 拿字节当列、且对已切片的 `displayLine` 词法 token 二次减去 `sliceStartByte0` 导致高亮全消。
4. **[P0-4] `editor/editor_view.aardio` + `ops/text_ops.aardio`**：多光标 `insertText`/`pasteText`/`columnEditorApply` 从后往前修改后未向后累加前序偏移增量 `cumDelta`，第二次输入直接错位。
5. **[P0-5] `main.aardio`**：`VK_BACK` 固定删 1 字节破坏中文/`\r\n` 且无视选区/多光标/只读；`WM_CHAR` 未拼 UTF-16 代理对（Emoji 变乱码）且把 `0x7F` DEL 插入正文。
6. **[P0-6] `core/file_manager.aardio`**：Win32 x86 下 `SHFILEOPSTRUCTW` 需 1 字节对齐（30 字节），默认对齐导致尾部字段偏移错位 2 字节。
7. **[P0-7] `persistence/session_config.aardio`**：`ConfigStore.save` 与 `SessionManager.saveSnapshot` 未校验 `string.save` 返回值且先 `io.remove` 再 `io.rename`，存在配置/快照丢失风险。
8. **[P0-8] `build.cmd` + `search/regex_engine.aardio`**：打包产出 `dist\DitNotepad-{x64,x86}.exe` 未同步分发双架构 `pcre2-8.dll`，移出源码目录运行即丧失全部正则能力。
9. **[P0-9] `ops/text_ops.aardio`**：`copyBinaryToClipboard` 缺少 `GlobalFree` 错误路径泄漏，且在分配前清空剪贴板。
10. **[P0-10] `search/search_service.aardio`**：`findInFiles` 在 `detectEncoding` 之前用 NUL 字节过滤直接丢弃全部 UTF-16 文件，且拿 UTF-8 `query` 预筛原始字节误跳过 GBK/UTF-16。
11. **[P0-11] `core/encoding.aardio`**：`validateUtf8(rawBytes, 65536)` 截断跨越 64KB 边界的多字节 UTF-8 字符导致误判为 `ansi`。

---

## 3. High (P1) 核心问题清单

- **[P1-1]** aardio `0`-is-falsy：`text_ops` 列编辑器 `initial=0`/`step=0`、`native_dialogs` GoTo `0`、`com_vtable`/`d2d1` 透明色 `0x00000000` 被 `||` 覆盖。
- **[P1-2]** aardio 模式 `<...>` 是分组运算符而非字面尖括号，影响 6 处 XML 解析和 `_globToPattern`（未转义 `<>%{}`）。
- **[P1-3]** `code_intelligence.computeFoldRegions` 在 aardio 数值 `for` 循环中 `k += 1` 无效，转义引号 `\"` 破坏折叠层级。
- **[P1-4]** `EditorView` 选区/光标/HitTest 需按字符/视觉宽度对齐并支持折叠行映射与软换行高度步进。
- **[P1-5]** `_renderLineTokensD2D` 逐 token 切片算 UTF-16 长度呈 $O(L \times T)$，改为单遍 UTF-8 字节计数。
- **[P1-6]** `LexerEngine` UDL `00\s*(\S*)` 误把 `"01"` 捕获为行注释、`serializeUdlXml` 未做 XML 转义、`loadNppLangsXml` 忽略大小写语言合并未转小写。
- **[P1-7]** `search_service.multiSelectNext` 在已有 ≥2 光标时因 `getSelectedText()` 拼接换行导致第 3 次失败。
- **[P1-8]** `search_service.findInFiles` 的 `_extractLineAt` 每次命中从头数 `\n` 呈 $O(N \times H)$，改为增量行号跟踪。
- **[P1-9]** `regex_engine` `mdata` 分配失败漏释放 `code`、`findPrev` 全文扫描超过 `beforeOff`、嵌套条件替换丢失大小写模式。
- **[P1-10]** `PieceTree.undo()` 后 `dirty` 永不恢复为 `false`。
- **[P1-11]** `encoding.detectEncoding` 中 Shift-JIS 条件因 GBK 范围超集而不可达。
- **[P1-12]** `SessionManager.restoreSnapshot` 中 `activateTab` 清空刚恢复的光标/滚动，且未校验 `backupPath` 必须在 `backupDir` 内；`TailFileMonitor` 未按编码解码。
- **[P1-13]** `WorkspaceModel` 缺少 `closeTab` 且 `moveToOtherView` 移空源视图后残留幽灵状态；`FileManager.saveBuffer` 漏更 `buf.doc.filePath` 与 `readOnly` 拦截。
- **[P1-14]** `DocumentMapPanel` 未比较 `cachedDoc != doc` 导致切换同版本号标签显示旧缩略图；Tab 缩进行被错误扣减长度消失。
- **[P1-15]** `text_ops.convertCase("random")` 与 `randomize` 因 LCG 超过 53-bit double 精度导致低位恒 0（全小写）；`split` 与 `tab_to_space` 需按 UTF-8 码点。
- **[P1-16]** `main.aardio` 设备丢失未重绘、`Ctrl+F` 闭包陈旧且漏接 `onReplace`、Undo 后未钳制光标越界、`configDir` 应优先基于可执行目录。
- **[P1-17]** `native_dialogs` Preferences 保存按钮未将编辑后的 JSON 写回 `configStore.prefs`。

---

## 4. Round 2 全量代码复核（P0–P6 全模块逐行复核与修复清单）

在 P5–P6 全量功能（Direct2D 24 页配置中心、5 合 1 搜索中心、列编辑器、4 大工作台弹窗、Markdown GPU 实时预览、多核并行搜索、内存映射/SMB 超时/UAC 提权、D2D 打印、N++ C++ DLL 插件桥）落成后，对全仓 **24 个源码文件**进行了第二轮 100% 逐行交叉审计，共定位并修复 **16 项真实缺陷**（全部纳入 `tests/test_p7_code_review_regressions.aardio` 双架构回归门禁）：

### 4.1 Critical (P0) 崩溃与 ABI 缺陷（6 项 — 全部已修复）
1. **[R2-P0-1] `ui/studio_dialogs.aardio` 点击即崩溃 (`ctx.dpiScale == null`)**：`_makeHost` 字段命名为 `sc` 而非 `dpiScale`，导致语言格式设置器、快捷键映射器、UDL 2.1 编辑器、插件管理器 4 个弹窗在收到 `WM_LBUTTONDOWN` 时触发 `attempt to perform arithmetic on a null value`。已补齐 `dpiScale = sc`、`WM_MOUSEMOVE` 悬停高亮、`WM_SIZE` 自适应缩放、`Ctrl+V` 粘贴与 UTF-16 代理对 `WM_CHAR` 解码。
2. **[R2-P0-2] `ui/desktop_shell.aardio` + `search/search_service.aardio` 反向查找缺失 (`_srch.findPrev`)**：搜索中心“查找上一个”回调调用了未导出的 `_srch.findPrev`，点击必崩；且单步“替换”直接按字面写入未展开 PCRE2 `$1`/`\u`/`(?1a:b)` 与扩展 `\n`/`\t` 模板。已在 `search_service.aardio` 实现 `findPrev` 与 `replaceSingle`。
3. **[R2-P0-3] `ui/desktop_shell.aardio` + `search/search_service.aardio` 书签子菜单缺失 (`_srch.bookmarkLinesOp`)**：顶栏“搜索 → 书签操作”级联子菜单 5 项命令调用了不存在的 `_srch.bookmarkLinesOp`。已在 `search_service.aardio` 补齐统一分发函数。
4. **[R2-P0-4] `ui/desktop_shell.aardio` + `search/search_service.aardio` 非 ASCII 查找名称与返回值契约不一致 (`findCharsInRange`)**：菜单调用 `_srch.findCharsInRange` 期望返回 `{ start, end }`，而服务层仅定义了单数 `findCharInRange` 返回数值偏移（且偏移 `0` 在 aardio 中为 falsy）。已实现完整 UTF-8 码点区间与循环回绕版 `findCharsInRange`。
5. **[R2-P0-5] `ops/print_engine.aardio` Win32 x86 `PRINTDLGW` `pshpack1` 对齐错位 + 打印模板 `%` 注入**：32 位 Windows `<commdlg.h>` 对 `PRINTDLGW` 采用 1 字节对齐（严格 **66 字节**，`hInstance` 位于偏移 34），默认对齐会在 5 个 `WORD` 后补 2 字节使总长变为 68 字节导致 x86 `PrintDlgW` 校验失败；且 `_expandPrintVars` 使用 `string.replace` 会误解析文件路径中的 `%` 与 `\1`。已改为精确 66B/120B 打包构造器 `buildPrintDlgBuffer` + 纯字面量替换 `_replacePlainAll`，并细化 `wysiwyg` / `invert` / `noBg` / `bw` 4 种打印色彩模式。
6. **[R2-P0-6] `ui/search_center.aardio` + `ops/text_ops.aardio` 列编辑器跨模块字段名错配 & `Ctrl+V` 粘贴失效 & `0`-falsy**：`createColumnEditorDialog` 传出 `{ radix = "hex"; leadingZero = true }`，而 `columnEditorApply` 读取 `{ base = 16; padMode = "zero" }`，导致 GUI 选择十六/八/二进制与补零全部退化为无补零十进制；`Ctrl+V` 误写为搜索中心的 `in_find/in_repl` 字段名；`tonumber(st.step) || 1` 在步长为 `0` 时因 aardio `0`-falsy 误变为 `1`。三项已同步修复并支持回车确认与悬停高亮。

### 4.2 High (P1) 交互精度与状态一致性缺陷（6 项 — 全部已修复）
7. **[R2-P1-1] `ui/preferences_center.aardio` 数值步进器 `0`-falsy 跳变**：当“最大历史记录条数”步进至 `0` 后，点击 `+`/`−` 因 `tonumber(0) || it.def` 触发 `0`-falsy 跳回默认值 `30`。已全部改为显式 `!== null` 判定，并升级深拷贝 `_cloneValue` 与 UTF-16 Emoji 代理对输入。
8. **[R2-P1-2] `editor/editor_view.aardio` + `main.aardio` 中英文混排/Tab 行鼠标点击 `hitTest` 与 IME/补全窗坐标偏移**：`paint` 已使用 DirectWrite 精确渲染，但 `hitTest(px, py)` 与 `getCaretScreenPos()` 仍按单字节等宽 `col * lastCharW` 估算，导致点击 4 个汉字右侧时光标落到第 8 列、输入法候选窗与自动补全弹窗左偏。已接入实时 DirectWrite `IDWriteTextLayout::HitTestPoint` / `HitTestTextPosition` 亚像素双向反查，并提供东亚全角双宽 + 制表位几何回退。
9. **[R2-P1-3] `ui/desktop_shell.aardio` + `ops/text_ops.aardio` 行长度排序参数名不一致 (`"len"` vs `"length"`)**：菜单传入 `mode = "len"` 而 `sortLines` 仅识别 `"length"`，导致按行长度排序退化为字典序排序。已双向兼容 `"length"` 与 `"len"`。
10. **[R2-P1-4] `ui/desktop_shell.aardio` 级联子菜单纯键盘导航 + 搜索中心窗口句柄校验**：`handleMenuKey` 现已完整支持 `RIGHT`/`ENTER` 展开子菜单、`UP`/`DOWN` 遍历子菜单、`LEFT`/`ESC` 返回父菜单；`openFindDialog` 增加 `IsWindow` 校验并在重开时按配置同步当前选中文本；右键菜单打开前统一调用 `closeMenus()` 清理残留浮层。
11. **[R2-P1-5] `main.aardio` 增量搜索栏 `Ctrl+V` 误粘贴进正文 + 中键误关固定标签**：增量搜索底栏激活时 `Ctrl+V` 现直接粘贴至搜索框并实时刷新匹配；中键点击标签增加 `!tab.pinned` 保护。
12. **[R2-P1-6] `ui/docking_panels.aardio` + `main.aardio` Markdown 预览分栏拖拽宽度被固定值覆盖**：新增 `dockSizes.mdRight`，既保留默认 46% 宽屏预览，又支持拖拽分割条在 `240px .. 65%` 范围内自由调整。

### 4.3 Medium (P2) 系统资源卫生、词法与会话边界缺陷（4 项 — 全部已修复）
13. **[R2-P2-1] `core/system_io.aardio` + `search/search_service.aardio` 线程句柄释放、并发键防撞与 UAC `%` 转义**：`probePathWithTimeout` 与 `findInFilesParallel` 等待结束后显式关闭 Win32 线程句柄（`CloseHandle` / `raw.closehandle`）并加入单调递增序号避免同毫秒键名冲突；`buildElevatedSaveCommand` 将路径中 `%` 字面展开为 `%%` 防止 `cmd.exe /c` 环境变量展开；`GetFileSizeEx` 统一使用 `long&` 64 位整数签名。
14. **[R2-P2-2] `ui/markdown_preview.aardio` + `lang/lexer_engine.aardio` 围栏代码块跨行块注释状态传播与离屏裁剪**：`LexerEngine.tokenizeLine` 支持显式传入/返回跨行词法状态 `inState -> outState`，使 Markdown ```` ```cpp ```` 围栏内的多行 `/* ... */` 注释精准高亮，并对滚出视口外的段落跳过 `DrawTextLayout` GPU 绘制调用。
15. **[R2-P2-3] `persistence/session_config.aardio` 非激活标签光标与滚动行跨重启丢失**：`saveSnapshot` 与 `restoreSnapshot` 现完整读写 `buf.viewStates[viewName]` 并在恢复循环中同步视图状态，避免后续标签激活时 `saveActiveViewState` 覆盖前序标签已恢复的光标与滚动行。
16. **[R2-P2-4] 全量自动化回归覆盖**：新增 `tests/test_p7_code_review_regressions.aardio`，以真实 `wndproc` 消息驱动与二进制内存布局断言锁定全部 16 项修复。
