# figure-text-fix-bilingual · 使用说明

本 Skill 指导 AI 调用生图模型，修正科研图稿中的文字标签（拼写、科学符号、单位写法），并按给定正确文字或中英对照表完成中文 / 英文 / 中英双语排版，同时保留非目标图形与关系不变。

## 目录结构

```text
.
├── SKILL.md                # 入口（含 name/description YAML frontmatter）
├── README.md               # 本说明
├── SUBMISSION.md           # 提交说明（好任务 / 好作品 / 好效果）
├── LICENSE                 # MIT 许可（公开仓库复用）
├── GITHUB_URL.txt          # 作品公开链接（若已填写）
└── scripts/
    ├── parse_case.py       # 容错解析 case.json → 归一化编辑计划
    ├── make_prompt.py      # 由编辑计划生成带符号逐字说明的图改图指令
    └── build_result.py     # 校验并写出 result.json（含 case_id + 契约字段）
```

## 输入（运行时由平台提供）

- `/input/case.json`：`case_id`、原图路径、目标标签及其位置/对象、**已给定的正确文字或中英对照表**、目标语言版本、字体要求，以及 `output_contract`。
- `/input/task.md`（若存在）：案例补充说明。

## 输出（由执行 Agent 生成）

- `/app/output/*.png`（及可用的 SVG/PDF 源）：实际修改后的图稿。
- `/app/output/label_check.json`：标签核对结果。
- `/app/output/result.json`：含 `case_id` 与 `output_contract` 要求的全部字段。

## 调用方式

执行 Agent 读取 `SKILL.md` 后，按五步执行。先确定 Skill 根目录（`/skills/weekly-skill`，不存在则回退 `/app/submission`，见 SKILL.md「路径约定」），设 `SKILL_DIR` 后：

1. `python3 "$SKILL_DIR/scripts/parse_case.py" --case /input/case.json --out /app/work/plan.json`
2. 依据 `plan.json` 写出编辑计划 `/app/work/plan.md`。
3. `python3 "$SKILL_DIR/scripts/make_prompt.py" --plan /app/work/plan.json --out /app/work/edit_prompt.md`，生成带符号逐字说明的编辑指令。
4. 调用生图模型做最小化图改图（分批、逐标签），逐字使用 `edit_prompt.md` 的目标文字与符号说明。
5. 读图逐条核对，写 `/app/work/check.jsonl`；失败则重试或走确定性兜底。
6. 保存成品图与 `label_check.json`，把契约字段名 → 真实值写入 `/app/work/result_values.json`，然后：
   `python3 "$SKILL_DIR/scripts/build_result.py" --case /input/case.json --values /app/work/result_values.json --out /app/output/result.json`

## 关键设计判断

- **正确文字只来自输入，不自译、不改写、不删限定语**：这是题目能力边界（第 5 节）的硬约束。
- **分批最小化编辑 + 每批读图核对**：降低生成模型对非目标区域的重绘漂移与文字幻觉。
- **result.json 动态按 `output_contract` 填充**：契约字段名随案例变化，Skill 不写死字段，避免 `output_coverage` 失分。
- **可编辑源优先、确定性文字重绘兜底**：在生图模型反复画错上下标/CJK 时，给出 100% 准确的降级路径。

## 限制

- 不负责科学术语翻译；输入未给正确文字时该标签不做编辑并如实报告。
- 生成式编辑不能保证一次成功，依赖读图核对与重试；极端长标签/密集标签下仍可能局部欠佳。
- 确定性兜底依赖运行环境有 PIL/ImageMagick 且能提供与标签匹配的字体，否则退回生成式编辑并如实标注不确定性。
- 本 Skill 只交付「文字修正与排版」，不主动改动图形结构、数据、颜色或指示关系。

## 验证方式（本地自检，非正式案例）

用 `scripts/` 对合成 case.json 验证了解析与结果校验路径：

```bash
python3 scripts/parse_case.py --case /tmp/case_sample.json --out /tmp/plan.json
python3 scripts/build_result.py --case /tmp/case_sample.json --values /tmp/values.json --out /tmp/result.json
```

两个脚本仅用 Python 3 标准库，无第三方依赖；在缺少字体/图像库时不影响第 1、2、5 步的运行。
