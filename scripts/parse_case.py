#!/usr/bin/env python3
"""容错解析 /input/case.json → 归一化「编辑计划」plan.json。

仅依赖 Python 3 标准库。对 case.json 的多种键名/结构做大小写不敏感、
允许下划线/连字符差异的查找，把原图、目标标签、语言版本、字体、输出契约
归一到统一形状，供 SKILL.md 的第 2 步与 build_result.py 复用。
"""
import argparse
import json
import re
import sys
from pathlib import Path


def norm_key(s: str) -> str:
    """归一化键名，便于容错比较。"""
    return re.sub(r"[^a-z0-9]", "", s.lower())


def deep_get(obj, *keys):
    """在对象中按归一化键名查找第一个匹配的值。"""
    if not isinstance(obj, dict):
        return None
    wanted = {norm_key(k) for k in keys}
    for k, v in obj.items():
        if norm_key(str(k)) in wanted:
            return v
    return None


def as_list(v):
    if v is None:
        return []
    if isinstance(v, list):
        return v
    return [v]


def find_images(obj):
    """在原对象及其常见子容器中查找图片路径。"""
    keys = ["image", "images", "input_image", "inputimage", "original_image",
            "originalimage", "figure", "figures", "image_path", "imagepath",
            "input_path", "inputpath", "path", "source_image", "sourceimage"]
    found = []
    seen = set()
    containers = [obj]
    for c in ("input", "inputs", "material", "materials", "data", "assets", "files"):
        v = deep_get(obj, c)
        if isinstance(v, dict):
            containers.append(v)
        elif isinstance(v, list):
            containers.extend(x for x in v if isinstance(x, dict))
    for c in containers:
        if not isinstance(c, dict):
            continue
        for k, v in c.items():
            if norm_key(str(k)) in {norm_key(x) for x in keys}:
                for item in as_list(v):
                    if isinstance(item, str) and item not in seen:
                        seen.add(item)
                        found.append(item)
                    elif isinstance(item, dict):
                        for pk in ("path", "url", "src", "file", "value"):
                            pv = deep_get(item, pk)
                            if isinstance(pv, str) and pv not in seen:
                                seen.add(pv)
                                found.append(pv)
    return found


# 标签容器键名（按优先级）：其值可为「标签列表」或「{原文: 正确文} 映射」
LABEL_CONTAINER_KEYS = ("labels", "target_labels", "targetlabels", "edits",
                        "corrections", "text_changes", "textchanges",
                        "replacements", "changes")

# 属于标签「结构字段」的键，不能当原文处理
LABEL_STRUCT_KEYS = {"id", "label", "label_id", "labelid", "name", "key", "index",
                     "no", "object", "location", "position", "description", "desc",
                     "where", "target_object", "targetobject", "font", "note", "notes",
                     "type", "lang", "language", "version", "comment", "remark", "reason"}

# 属于契约/元数据的键，不能当原文处理
META_KEYS = {"type", "required", "description", "title", "schema", "properties",
             "fields", "items", "default", "const", "enum", "format", "path", "url",
             "src", "file", "value", "id", "name", "key"}


def find_labels(obj):
    """查找目标标签列表（原文字 + 正确文字，可含中英对照）。"""
    labels = []
    seen = set()

    def add(lab):
        if lab is not None:
            key = json.dumps(lab, ensure_ascii=False, sort_keys=True)
            if key not in seen:
                seen.add(key)
                labels.append(lab)

    # 1) 已知标签容器键：值可为列表或 {原文: 正确文} 映射
    for c in LABEL_CONTAINER_KEYS:
        v = deep_get(obj, c)
        if v is None:
            continue
        if isinstance(v, list):
            for item in v:
                if isinstance(item, dict):
                    add(parse_label(item))
                elif isinstance(item, (list, tuple)) and len(item) == 2:
                    add({"original_text": str(item[0]), "target_text": str(item[1])})
        elif isinstance(v, dict):
            for lab in parse_label_map(v):
                add(lab)

    # 2) 递归：标签可能嵌套在 input/data/material/task 子对象里
    for sub_key in ("input", "inputs", "data", "material", "materials", "task", "tasks", "payload"):
        sub = deep_get(obj, sub_key)
        if isinstance(sub, dict) and sub is not obj:
            for lab in find_labels(sub):
                add(lab)

    # 3) 兜底：顶层值本身是「含标签字段的列表」
    for k, v in obj.items():
        if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
            sample = v[0]
            has_old = deep_get(sample, "original", "original_text", "old", "source",
                               "from", "before", "wrong", "text_original")
            has_new = deep_get(sample, "correct", "target", "target_text", "new", "to",
                               "after", "replacement", "replacement_text", "correct_text", "text")
            if has_old is not None or has_new is not None:
                for item in v:
                    add(parse_label(item))
    return labels


def parse_label_map(m):
    """把 {原文: 正确文, ...} 映射展开为多条标签；跳过结构/元数据键。"""
    out = []
    if not isinstance(m, dict):
        return out
    for k, v in m.items():
        if not isinstance(v, (str, int, float)) or v == "":
            continue
        nk = norm_key(str(k))
        if nk in {norm_key(x) for x in LABEL_STRUCT_KEYS} or nk in {norm_key(x) for x in META_KEYS}:
            continue
        out.append({
            "original_text": k,
            "target_text": (v if isinstance(v, str) else str(v)),
        })
    return out


def parse_label(item):
    """解析单条标签（dict）。"""
    if not isinstance(item, dict):
        return None
    original = deep_get(item, "original", "original_text", "originaltext", "old",
                        "source", "from", "before", "wrong", "text_original", "textoriginal")
    target = deep_get(item, "correct", "target", "target_text", "targettext",
                      "new", "to", "after", "replacement", "replacement_text",
                      "correct_text", "correcttext", "text")
    zh = deep_get(item, "zh", "cn", "chinese", "target_zh", "target_text_zh",
                  "targettextzh", "text_zh", "zh_cn", "zhcn")
    en = deep_get(item, "en", "english", "target_en", "target_text_en",
                  "targettexten", "text_en", "eng")
    # target 若本身是 dict（{zh:..., en:...}），展开
    if isinstance(target, dict):
        zh = zh or deep_get(target, "zh", "cn", "chinese")
        en = en or deep_get(target, "en", "english")
        target = None
    fid = deep_get(item, "id", "label_id", "labelid", "name", "key", "index", "no", "label")
    obj_desc = deep_get(item, "object", "location", "position", "description", "desc", "where", "target_object")
    font = deep_get(item, "font", "font_family", "fontfamily", "font_requirement", "fontreq")

    # 保守兜底：单层 {原文: 正确文} 映射（无结构字段时）
    if original is None and target is None:
        pairs = [(k, v) for k, v in item.items()
                 if isinstance(v, (str, int, float)) and v != ""
                 and norm_key(str(k)) not in {norm_key(x) for x in LABEL_STRUCT_KEYS}
                 and norm_key(str(k)) not in {norm_key(x) for x in META_KEYS}]
        if pairs:
            original, target = pairs[0][0], pairs[0][1]
            target = target if isinstance(target, str) else str(target)

    if original is None and target is None:
        return None
    return {
        "id": (fid if isinstance(fid, (str, int)) else None),
        "object": (obj_desc if isinstance(obj_desc, str) else None),
        "original_text": (original if isinstance(original, str) else None),
        "target_text": (target if isinstance(target, str) else None),
        "target_text_zh": (zh if isinstance(zh, str) else None),
        "target_text_en": (en if isinstance(en, str) else None),
        "font": (font if isinstance(font, str) else None),
    }


def find_language(obj):
    for c in (obj,):
        v = deep_get(obj, "language_version", "languageversion", "language", "lang",
                     "target_language", "targetlanguage", "output_language", "outputlanguage",
                     "bilingual", "language_requirement")
        if v is None:
            v = deep_get(obj, "output", "outputs")
            if isinstance(v, dict):
                v = deep_get(v, "language", "language_version", "lang")
        if isinstance(v, str):
            s = v.strip().lower()
            if s in ("zh", "cn", "chinese", "zh-cn", "zh_cn", "中文", "chinese simplified"):
                return "zh"
            if s in ("en", "english", "us", "en-us", "英文", "english us"):
                return "en"
            if s in ("bilingual", "both", "zh-en", "zh_en", "en-zh", "cn-en", "双语", "中英", "中英双语"):
                return "bilingual"
            if "biling" in s or ("zh" in s and "en" in s) or ("中" in s and "英" in s):
                return "bilingual"
            if "中" in s:
                return "zh"
            if s.startswith("en"):
                return "en"
            return s  # 原样保留，供上层判断
    return None


def find_contract(obj):
    """输出契约：output_contract / expected_outputs / output_schema 等，保留原始结构。"""
    v = deep_get(obj, "output_contract", "outputcontract", "expected_outputs",
                 "expectedoutputs", "output_schema", "outputschema",
                 "result_schema", "resultschema", "output_fields", "outputfields")
    if isinstance(v, dict) and v:
        return v
    # 有的结构是 {"output": {"contract": {...}}}
    out = deep_get(obj, "output", "outputs", "result")
    if isinstance(out, dict):
        v2 = deep_get(out, "contract", "output_contract", "schema", "fields", "required")
        if v2 is not None:
            return v2
        if out:
            return out
    return v if v else None


def contract_field_names(contract):
    """从各种契约结构中提取必填字段名。"""
    if not contract:
        return []

    names = []
    SKIP = {"type", "required", "description", "title", "schema", "name", "fields",
            "items", "default", "const", "enum", "format", "properties", "additionalproperties",
            "additional_properties", "minitems", "maxitems", "examples", "example",
            "$schema", "definitions", "ref", "value"}

    def add(nm):
        if isinstance(nm, str) and nm not in names:
            names.append(nm)

    def collect(node, in_schema=False):
        if isinstance(node, list):
            for it in node:
                if isinstance(it, str):
                    add(it)
                elif isinstance(it, dict):
                    add(it.get("name") or it.get("field") or it.get("key") or it.get("id"))
                    collect(it)
        elif isinstance(node, dict):
            # JSON-schema 风格：properties + required 列表
            props = node.get("properties")
            if isinstance(props, dict):
                for k in props:
                    add(k)
                for pv in props.values():
                    if isinstance(pv, dict):
                        collect(pv, in_schema=True)
            req = node.get("required")
            if isinstance(req, list):
                for r in req:
                    if isinstance(r, str):
                        add(r)
            flds = node.get("fields")
            if isinstance(flds, list):
                for it in flds:
                    if isinstance(it, str):
                        add(it)
                    elif isinstance(it, dict):
                        add(it.get("name") or it.get("field") or it.get("key") or it.get("id"))
            # 字段名 → 描述字典 的常见形态：键本身是字段名
            for k, v in node.items():
                if norm_key(k) in {norm_key(s) for s in SKIP}:
                    continue
                # 若 v 是「描述字典」且当前节点不是 schema 根（没有 properties/required 列表），
                # 则 k 是字段名。若有 properties/required，则 k 可能是嵌套子对象，仍作为字段名加入更安全。
                if isinstance(v, dict) or isinstance(v, (str, bool, int, float, list)) or v is None:
                    add(k)
                if isinstance(v, dict):
                    collect(v)

    collect(contract)
    # 去重保序
    seen = set()
    out = []
    for n in names:
        if n not in seen:
            seen.add(n)
            out.append(n)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    raw = {}
    try:
        with open(args.case, "r", encoding="utf-8-sig") as f:
            raw = json.load(f)
    except Exception as e:
        print(json.dumps({"error": f"cannot read case.json: {e}"}, ensure_ascii=False), file=sys.stderr)
        sys.exit(2)

    contract = find_contract(raw)
    plan = {
        "case_id": deep_get(raw, "case_id", "caseid", "id", "challenge_id", "challengeid"),
        "language_version": find_language(raw),
        "images": find_images(raw),
        "labels": find_labels(raw),
        "font": deep_get(raw, "font", "fonts", "font_family", "fontfamily", "font_requirement"),
        "output_contract": contract,
        "output_fields": contract_field_names(contract),
        "raw": {k: v for k, v in raw.items()
                if not isinstance(v, (bytes, bytearray)) and k not in ("content",)},
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "status": "ok",
        "out": str(out),
        "case_id": plan["case_id"],
        "language_version": plan["language_version"],
        "n_images": len(plan["images"]),
        "n_labels": len(plan["labels"]),
        "output_fields": plan["output_fields"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
