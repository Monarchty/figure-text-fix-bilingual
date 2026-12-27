#!/usr/bin/env python3
"""组装并校验 /app/output/result.json。

读取 case.json 的 output_contract，提取必填字段名；把执行中产生的
--values 里的真实值（键名与契约字段一一对应）合并进来，自动补 case_id，
校验必填字段齐全后写出 result.json。仅依赖 Python 3 标准库。
"""
import argparse
import json
import re
import sys
from pathlib import Path

# 复用 parse_case 的容错查找逻辑
try:
    from parse_case import deep_get, find_contract, contract_field_names, norm_key
except Exception:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from parse_case import deep_get, find_contract, contract_field_names, norm_key


def load_json(path, label):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception as e:
        print(json.dumps({"error": f"cannot read {label} ({path}): {e}"}, ensure_ascii=False), file=sys.stderr)
        sys.exit(2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--values", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--case-id", default=None, help="覆盖 case_id（若 case.json 未提供）")
    args = ap.parse_args()

    case = load_json(args.case, "case.json")
    values = load_json(args.values, "values")

    if not isinstance(values, dict):
        print(json.dumps({"error": "values must be a JSON object"}, ensure_ascii=False), file=sys.stderr)
        sys.exit(2)

    contract = find_contract(case)
    fields = contract_field_names(contract)

    # 若契约里没有任何字段名，至少保留常见的兜底字段
    if not fields:
        # 尝试从 values 键名本身推断（values 是执行者按契约填的）
        fields = list(values.keys())

    case_id = args.case_id or deep_get(case, "case_id", "caseid", "id", "challenge_id", "challengeid")
    if case_id is None:
        case_id = values.get("case_id")

    result = dict(values)
    if case_id is not None:
        result["case_id"] = case_id

    missing = []
    for f in fields:
        if f in ("case_id",):
            continue
        if f not in result or result[f] in (None, "", [], {}):
            missing.append(f)

    # 额外把契约里带 required:true 的键再核对一遍（防御不同结构）
    if isinstance(contract, dict):
        def required_names(node):
            out = []
            if isinstance(node, dict):
                for k, v in node.items():
                    if isinstance(v, dict) and v.get("required") is True:
                        out.append(k)
                    if isinstance(v, dict):
                        out.extend(required_names(v))
            elif isinstance(node, list):
                for it in node:
                    out.extend(required_names(it))
            return out
        for f in required_names(contract):
            if f not in fields:
                fields.append(f)
            if f not in result or result[f] in (None, "", [], {}):
                if f not in missing:
                    missing.append(f)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps({
        "status": "ok" if not missing else "incomplete",
        "out": str(out),
        "case_id": case_id,
        "required_fields": fields,
        "missing_fields": missing,
        "result": result,
    }, ensure_ascii=False, indent=2))
    if missing:
        sys.exit(3)


if __name__ == "__main__":
    main()
