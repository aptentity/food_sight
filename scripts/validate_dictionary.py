#!/usr/bin/env python3
"""
成分词典一致性校验脚本
- id 唯一性
- 别名冲突检测
- 条目引用完整性
- 字段完整性
- JSON Schema 校验（若可用 jsonschema）
"""

import json
import sys
from pathlib import Path
from collections import defaultdict
from typing import List, Tuple, Dict, Optional


DICTIONARY_DIR = Path(__file__).parent.parent / 'data' / 'ingredients'
SCHEMA_PATH = Path(__file__).parent.parent / 'data' / 'ingredient-dictionary.schema.json'
ALIASES_PATH = Path(__file__).parent.parent / 'data' / 'aliases.json'


def load_all_entries() -> Tuple[List[dict], List[str]]:
    """加载所有词典条目"""
    json_files = [
        DICTIONARY_DIR / 'additives.json',
        DICTIONARY_DIR / 'sources.json',
        DICTIONARY_DIR / 'ingredients-allergens.json',
    ]
    entries = []
    sources = []
    for jf in json_files:
        if jf.exists():
            with open(jf, 'r', encoding='utf-8') as f:
                raw = json.load(f)
            for entry in raw:
                entries.append(entry)
                sources.append(jf.name)
    return entries, sources


def check_id_uniqueness(entries: List[dict]) -> List[str]:
    """检查 id 唯一性"""
    errors = []
    seen = {}
    for i, entry in enumerate(entries):
        eid = entry.get('id')
        if eid is None:
            errors.append(f"条目 {i} 缺少 id: {entry.get('name', '(未命名)')}")
            continue
        if eid in seen:
            errors.append(
                f"id 重复: {eid} —— '{seen[eid]}' 与 '{entry.get('name')}'"
            )
        else:
            seen[eid] = entry.get('name')
    return errors


def check_alias_conflicts(entries: List[dict]) -> List[str]:
    """
    检查别名冲突：同一别名映射到不同 canonical_id
    注意：不同 canon 共享别名是合法的（引擎优先匹配最具体的），
    真正的冲突是同一别名被注册到了多个不同 canonical_id
    """
    errors = []
    alias_to_canon_ids: Dict[str, set] = defaultdict(set)

    for entry in entries:
        eid = entry.get('id', '')
        ename = entry.get('name', '')
        if ename:
            alias_to_canon_ids[ename].add(eid)
        for alias in entry.get('aliases', []):
            alias_to_canon_ids[alias].add(eid)

    for alias, canon_ids in alias_to_canon_ids.items():
        if len(canon_ids) > 1:
            ids_str = ', '.join(sorted(canon_ids))
            errors.append(
                f"别名 '{alias}' 映射到多个 canonical_id: {ids_str}"
            )

    return errors


def check_missing_fields(entries: List[dict]) -> List[str]:
    """检查必填字段"""
    errors = []
    required = ['id', 'name', 'functionCategory', 'evidenceLevel']

    for entry in entries:
        for field in required:
            if field not in entry or entry[field] in (None, '', []):
                eid = entry.get('id', '(无 id)')
                errors.append(f"条目 {eid} 缺少必填字段 '{field}'")

        # isAllergen 和 flags 应有默认值，但不能是 null
        if 'isAllergen' in entry and entry['isAllergen'] is None:
            eid = entry.get('id', '(无 id)')
            errors.append(f"条目 {eid} 的 isAllergen 不能为 null，应为 true 或 false")

        # evidenceLevel 合法性
        ev = entry.get('evidenceLevel')
        if ev is not None and ev not in ('A', 'B', 'C'):
            eid = entry.get('id', '(无 id)')
            errors.append(f"条目 {eid} 的 evidenceLevel 必须是 A/B/C，实际为 '{ev}'")

    return errors


def check_schema_validity(entries: List[dict]) -> List[str]:
    """尝试用 JSON Schema 校验"""
    errors = []
    try:
        import jsonschema
    except ImportError:
        return errors  # jsonschema 未安装，跳过

    if not SCHEMA_PATH.exists():
        return errors

    with open(SCHEMA_PATH, 'r', encoding='utf-8') as f:
        schema = json.load(f)

    for entry in entries:
        try:
            jsonschema.validate(entry, schema)
        except jsonschema.ValidationError as e:
            eid = entry.get('id', '(无 id)')
            errors.append(f"[{eid}] Schema 校验失败: {e.message}")

    return errors


def check_aliases_file() -> List[str]:
    """检查 aliases.json 中的引用完整性"""
    errors = []
    if not ALIASES_PATH.exists():
        return errors

    with open(ALIASES_PATH, 'r', encoding='utf-8') as f:
        aliases_data = json.load(f)

    entries, _ = load_all_entries()
    known_ids = {e['id'] for e in entries}
    known_names = {e['name'] for e in entries}

    # 检查 aliases 映射: { "别名": "canonical_id" }
    for alias, canon_id in aliases_data.get('aliases', {}).items():
        if not isinstance(canon_id, str):
            errors.append(
                f"aliases.json 中别名 '{alias}' 的值应为字符串 canonical_id，实际为 {type(canon_id).__name__}"
            )
        elif canon_id not in known_ids and canon_id not in known_names:
            # 警告但不致命——aliases 可以引用待扩展条目
            pass

    # 检查 ins_mapping: INS 号 → canonical_id
    ins_ids_known = {}
    for e in entries:
        ins_val = e.get('ins')
        if ins_val is not None and ins_val != -1:
            ins_ids_known[str(ins_val)] = e['id']

    unknown_ins_refs = 0
    for ins, canon in aliases_data.get('ins_mapping', {}).items():
        if not isinstance(canon, str):
            errors.append(
                f"aliases.json 中 INS {ins} 的值应为字符串 canonical_id"
            )
        elif canon not in known_ids and canon not in known_names:
            # 引用了待扩展条目，记为警告但非阻断
            unknown_ins_refs += 1

    if unknown_ins_refs > 0:
        errors.append(
            f"ins_mapping 中有 {unknown_ins_refs} 个条目引用了词典中不存在的 canonical_id（可待扩展）"
        )

    return errors


def check_flags_consistency(entries: List[dict]) -> List[str]:
    """检查 flags 与 evidenceLevel 的一致性"""
    errors = []
    for entry in entries:
        eid = entry.get('id', '')
        ev = entry.get('evidenceLevel')
        flags = entry.get('flags', [])

        # A 级应该有关键驱动 flags
        if ev == 'A':
            key_flags = {'sodium_source', 'trans_fat_source'}
            if not (set(flags) & key_flags):
                errors.append(
                    f"[{eid}] evidenceLevel=A 但缺少驱动结论的关键 flags (应有 sodium_source 或 trans_fat_source)"
                )

    return errors


def run_all_checks() -> bool:
    """运行所有校验，返回是否全部通过"""
    entries, sources = load_all_entries()
    print(f"=== 加载词典: {len(entries)} 条目, 来自 {len(set(sources))} 个文件 ===\n")

    all_errors = []

    checks = [
        ("id 唯一性", check_id_uniqueness(entries)),
        ("别名冲突", check_alias_conflicts(entries)),
        ("必填字段", check_missing_fields(entries)),
        ("Schema 校验", check_schema_validity(entries)),
        ("aliases.json 引用", check_aliases_file()),
        ("flags 一致性", check_flags_consistency(entries)),
    ]

    all_passed = True
    for check_name, errors in checks:
        if errors:
            all_passed = False
            print(f"✗ {check_name}: {len(errors)} 个问题")
            for err in errors[:10]:  # 最多显示前 10 条
                print(f"  - {err}")
            if len(errors) > 10:
                print(f"  ...还有 {len(errors) - 10} 条")
        else:
            print(f"✓ {check_name}")

    print()
    if all_passed:
        print("全部通过 ✓")
        return True
    else:
        print(f"共 {sum(len(e) for _, e in checks)} 个问题")
        return False


if __name__ == '__main__':
    success = run_all_checks()
    sys.exit(0 if success else 1)
