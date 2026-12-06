# M1 实测记录（EDA 打通）

日期：2026-12-06 · 客户端：`lceda-pro` 4.1.126 · 模式：ONLINE

## 已打通（实测通过）

- **会话**：`session list` / `open --headless` / `session close --destroy`
- **工程**：`createProject`、`openProject`、`getCurrentProjectInfo`、`getProjectInfo`
- **结构**：新建的在线工程自带 `Board1 → Schematic1 → 页 P1`
- **文档**：`openDocument → tabId`、`waitForDocumentReady`、`closeDocument`
- **导出**：`getBomFile(csv)` 232B、`getNetlistFile(Protel2)` 20B；File→base64→本地落盘
- **编码**：CLI 输出 GBK/UTF-8 混用，`client._decode` 统一「先 UTF-8 再 GBK」
- **测试**：单元测试 17 项通过；`scripts/m1_smoke.py` 对真实工程导出成功

## 关键约束（务必记住）

1. **headless 会话无账号**：`getUserInfo()` 返回 `{}`，`createProject` 报 `reading 'username'`。
   建/改云端工程必须用**已登录的会话**（通常是用户正开着的窗口）。
2. **导出前需打开文档**：BOM/网表等画布类接口要先 `openDocument(pageUuid)` + `waitForDocumentReady`，否则拿到空文件。
3. **`saveFile` 会弹系统对话框**：CLI 不可用；改用 File→base64 回传本地写盘。

## 未解决 / 待办

- `createSchematic()` 在 4.1.126 实测报内部错误（`reading 'Symbol'`）。新建在线工程自带默认图页，M1 先用默认页；`createSchematicPage` 待进一步验证。
- `deleteProject(projectUuid)` 返回 `false` 且受本机权限策略限制，未能自动清理；遗留测试工程 `WishEDA_M1_test ...` 需在客户端手动删除。
- 工程创建走云端（ONLINE 不可切换），会在账号里产生工程；后续需设计生命周期（固定测试工程，或改用本地 `.eprj3`）。
