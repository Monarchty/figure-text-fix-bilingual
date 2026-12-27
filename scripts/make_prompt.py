#!/usr/bin/env python3
"""从 plan.json 生成精确的图改图编辑指令（含特殊符号逐字说明）。

读取 parse_case.py 产出的 plan.json，为每条目标标签生成「位置 + 原文 + 目标文字
+ 符号说明 + 语言版本 + 排版」，供生图模型使用，减少文字/符号幻觉。
仅依赖 Python 3 标准库。
"""
import argparse
import json
import sys
from pathlib import Path

# 生成模型容易画错的特殊字符 → 明确的文字说明
SYMBOL_HINTS = {
    # 希腊字母
    "µ": "Greek mu（微）", "μ": "Greek mu（微）", "α": "alpha", "β": "beta",
    "γ": "gamma", "δ": "delta", "ε": "epsilon", "ζ": "zeta", "η": "eta",
    "θ": "theta", "ι": "iota", "κ": "kappa", "λ": "lambda", "ν": "nu",
    "ξ": "xi", "π": "pi", "ρ": "rho", "σ": "sigma", "τ": "tau",
    "υ": "upsilon", "φ": "phi", "χ": "chi", "ψ": "psi", "ω": "omega",
    "Δ": "Delta（大写）", "Γ": "Gamma（大写）", "Θ": "Theta（大写）",
    "Λ": "Lambda（大写）", "Ξ": "Xi（大写）", "Π": "Pi（大写）",
    "Σ": "Sigma（大写）", "Φ": "Phi（大写）", "Ψ": "Psi（大写）",
    "Ω": "Omega（大写）",
    # 下标数字
    "₀": "下标0", "₁": "下标1", "₂": "下标2", "₃": "下标3", "₄": "下标4",
    "₅": "下标5", "₆": "下标6", "₇": "下标7", "₈": "下标8", "₉": "下标9",
    # 上标数字与符号
    "⁰": "上标0", "¹": "上标1", "²": "上标2", "³": "上标3", "⁴": "上标4",
    "⁵": "上标5", "⁶": "上标6", "⁷": "上标7", "⁸": "上标8", "⁹": "上标9",
    "⁺": "上标+", "⁻": "上标−", "ⁿ": "上标n",
    # 常见科学符号
    "°": "度符号（degree sign，紧贴数字）", "±": "正负号（plus-minus）",
    "×": "乘号（multiplication sign）", "·": "中点（middle dot）",
    "−": "负号（U+2212，不是连字符 -）", "–": "短破折号（en dash）",
    "→": "箭头（arrow）", "⇒": "双箭头（double arrow）",
    "∞": "无穷（infinity）", "≤": "小于等于", "≥": "大于等于",
    "≠": "不等于", "≈": "约等于", "′": "撇号（prime）", "″": "双撇号（double prime）",
    "Å": "埃（Ångström，大写 A 上带圈）", "Å": "埃（Ångström）",
}


def annotate(text):
    """返回 (带注释文本, 出现的符号说明列表)。"""
    if not isinstance(text, str):
        return text, []
    hints = []
    for ch in text:
        if ch in SYMBOL_HINTS and SYMBOL_HINTS[ch] not in hints:
            hints.append(f"{ch}={SYMBOL_HINTS[ch]}")
    return text, hints


def target_for_language(label, language_version):
    """按目标语言版本选取最终应呈现的文字。"""
    if language_version == "bilingual":
        zh = label.get("target_text_zh")
        en = label.get("target_text_en")
        if zh and en:
            return f"{zh} / {en}", "中英双语：中文一行，英文一行（或 中文(English)）"
        if zh:
            return zh, "双语（仅给出中文，英文用对照表中的对应项）"
        if en:
            return en, "双语（仅给出英文）"
        return label.get("target_text"), None
    if language_version == "en":
        return (label.get("target_text_en") or label.get("target_text")), None
    if language_version == "zh":
        return (label.get("target_text_zh") or label.get("target_text")), None
    return label.get("target_text"), None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--out", default=None, help="输出到文件；缺省打印到 stdout")
    ap.add_argument("--json", action="store_true", help="同时打印结构化 JSON")
    args = ap.parse_args()

    with open(args.plan, "r", encoding="utf-8-sig") as f:
        plan = json.load(f)

    lang = plan.get("language_version")
    labels = plan.get("labels") or []
    lines = []
    structured = []

    lines.append("# 图改图编辑指令（由 make_prompt.py 生成，请逐字使用，不要改写目标文字）")
    lines.append("")
    lines.append("只替换以下标签，其余像素保持不变；输出尺寸/分辨率与原图一致。")
    lines.append("")

    for i, lab in enumerate(labels, 1):
        target, layout = target_for_language(lab, lang)
        target, hints = annotate(target)
        orig = lab.get("original_text") or "（未给出原文）"
        obj = lab.get("object") or "（位置/对象未给出，按原图该标签位置）"
        font = lab.get("font")
        lines.append(f"## 标签 {i}")
        lines.append(f"- 位置/对象：{obj}")
        lines.append(f"- 原文：`{orig}`")
        lines.append(f"- 改为：`{target}`")
        if hints:
            lines.append(f"- 符号说明：{'；'.join(hints)}")
        if layout:
            lines.append(f"- 排版：{layout}")
        if font:
            lines.append(f"- 字体：{font}（与原标签保持一致；未明确时沿用原图字体）")
        lines.append("")
        structured.append({
            "index": i,
            "object": obj,
            "original_text": orig,
            "target_text": target,
            "symbol_hints": hints,
            "layout": layout,
            "font": font,
        })

    lines.append("目标语言版本：" + (lang or "（未指定，按原文语言）"))
    lines.append("")
    lines.append("请只返回修改后的图片，不要添加任何未列出的文字，不要改动未列出的图形/曲线/图例/颜色。")

    text = "\n".join(lines)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text, encoding="utf-8")
        print(json.dumps({"status": "ok", "out": str(args.out), "n_labels": len(structured)}, ensure_ascii=False, indent=2))
    else:
        print(text)
    if args.json:
        print(json.dumps({"prompt": text, "labels": structured, "language_version": lang},
                        ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
