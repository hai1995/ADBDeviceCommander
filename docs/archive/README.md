# 历史归档索引（docs/archive）

本目录存放 `FIX_NOTES.md` 与 `AUDIT_CHECKLIST.md` 的历史切片，作用是**给仓库瘦身，同时保留可查的开发沉淀**。

## 为什么要有它

第 75 轮结束时：

| 文件 | 归档前 | 归档后 | 归档件 |
|------|--------|--------|--------|
| 第 76 轮 · `FIX_NOTES.md` | 812 KB / 12,643 行 | 84 KB / 1,265 行 | `FIX_NOTES-rounds-02-55.md`（752 KB） |
| 第 76 轮 · `AUDIT_CHECKLIST.md` | 90 KB | 32 KB | `AUDIT_CHECKLIST-rounds-01-56.md`（64 KB） |
| 第 103 轮后 · `FIX_NOTES.md` | 150 KB / 2,176 行 | 81 KB / 1,036 行 | `FIX_NOTES-rounds-56-76.md`（70 KB） |
| 第 103 轮后 · `AUDIT_CHECKLIST.md` | 71 KB / 340 行 | 62 KB / 302 行 | `AUDIT_CHECKLIST-rounds-74-93.md`（29 KB） |

主文件继续每轮追加，所以会周期性再长起来；到滚动窗口上限即再搬一次。

## 归档策略（第 76 轮定）

| 文件 | 主文件保留 | 触发归档 |
|------|-----------|----------|
| `FIX_NOTES.md` | 头部「最近轮次摘要」+ **最近 20 轮**全文 | 超过 20 轮时，把最旧的整轮搬进 `FIX_NOTES-rounds-MM-NN.md` |
| `AUDIT_CHECKLIST.md` | 现状（进度总览 / 模块矩阵 / 待办）+ 最近轮次台账与更新日志 | 台账 / 更新日志超过约 10 轮时，把旧行搬进 `AUDIT_CHECKLIST-rounds-MM-NN.md` |

约定：

1. **只搬运、不改写**：归档是逐字剪切，历史正文（含当时的判断、口径）原样保留，方便回看出「当时为什么这么改」。
2. **主文件留索引**：主文件里必须留一行指向归档文件的链接，归档文件头写明覆盖范围与归档日期。
3. **编号连续**：归档文件名用轮次区间（如 `rounds-56-79`），同一文件不重复归档重叠轮次。
4. **不进源码分发**：`docs/archive` 已被 `build.py` / `tools/package.py` 的目录排除表挡住，只在本仓库内可查。

## 当前归档件

| 文件 | 覆盖范围 | 内容 |
|------|----------|------|
| [`FIX_NOTES-rounds-02-55.md`](FIX_NOTES-rounds-02-55.md) | 第 2–55 轮 + v35–v38 同源录制阶段 | 早期摘要条目 + 各轮全文（含轮次索引，152 条） |
| [`AUDIT_CHECKLIST-rounds-01-56.md`](AUDIT_CHECKLIST-rounds-01-56.md) | 第 1–56 轮 | 已修复缺陷台账全文 / 第 1–55 轮更新日志 / 第 43–56 轮逐轮复审发现 |
| [`FIX_NOTES-rounds-56-76.md`](FIX_NOTES-rounds-56-76.md) | 第 56–76 轮 | 各轮全文（含第 67 轮回退说明、第 74–76 轮；2026-12-23 归档） |
| [`AUDIT_CHECKLIST-rounds-74-93.md`](AUDIT_CHECKLIST-rounds-74-93.md) | 台账第 74–82 轮 + 更新日志第 56、73、75–93 轮 | 逐字搬运的旧台账明细与旧更新日志（2026-12-23 归档） |

## 怎么查

```bash
# 按轮次找：如第 42 轮当时的根因分析
grep -n "第 42 轮" docs/archive/*.md

# 按缺陷编号找：如 AUD-048-01
grep -rn "AUD-048-01" docs/archive/ AUDIT_CHECKLIST.md
```

归档件是纯文本 Markdown，在编辑器里直接全局搜索（`Ctrl+Shift+F`）也能命中。
