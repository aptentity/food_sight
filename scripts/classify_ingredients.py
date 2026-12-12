#!/usr/bin/env python3
"""
配料表成分分类器（极简版）

职责边界：只回答「这个成分是哪一类」，不产出任何健康结论。
证据等级只做透传，由调用方决定如何用于结论。

用法:
    python3 classify_ingredients.py "白砂糖、氢化植物油、食用盐、柠檬黄"
    python3 classify_ingredients.py --json "配料表文本"
    python3 classify_ingredients.py --file 配料表.txt
"""

import argparse
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from normalize import IngredientNormalizer, INS_PREFIX_PATTERN, NUMBER_PREFIX_PATTERN


# 词典文件 → 一级分类归属
DICT_FILES = {
    'additives.json': '食品添加剂',
    'sources.json': '原料',
    'ingredients-allergens.json': '过敏原',
}

# 功能分类值 → 一级分类（用于交叉判定）
FUNCTION_TO_CATEGORY = {
    '原料': '原料',
    '糖源': '原料',
    '油脂': '原料',
    '乳制品': '原料',
    '香精香料': '食品添加剂',
    '复合配料': '复合配料',
    '过敏原': '过敏原',
}

# 非标准功能分类值（词典中实际使用但不在 schema 枚举内），
# 归入「食品添加剂」或「原料」——按 GB 2760 附录 D 的实质含义判定
NON_STANDARD_FUNCTION = {
    '胶凝剂': '食品添加剂',       # GB 2760 无此类别，功能并入 D.20 增稠剂
    '消泡剂': '食品添加剂',       # 附录 D.3
    '填充剂': '原料',             # 附录 D 无独立类别，属 D.23 其他
    '维生素强化剂': '食品添加剂',  # 附录 D.16 营养强化剂
    '营养强化剂（复合）': '食品添加剂',
    '乳制品替代': '原料',
    '乳制品衍生物': '原料',
    '保湿剂': '食品添加剂',       # 应为「水分保持剂」D.15
}


class IngredientClassifier:
    """配料表成分分类器"""

    def __init__(self, dictionary_dir=None):
        if dictionary_dir is None:
            dictionary_dir = str(
                Path(__file__).parent.parent / 'data' / 'ingredients'
            )
        self.dictionary_dir = Path(dictionary_dir)
        self.entries = {}
        self.alias_map = {}       # 归一化别名 → canonical_id
        self.tight_map = {}       # 去空白别名 → canonical_id（紧匹配）
        self.entry_category = {}  # canonical_id → 一级分类
        self._load_dictionary()

    def _load_dictionary(self):
        for filename, category in DICT_FILES.items():
            path = self.dictionary_dir / filename
            if not path.exists():
                continue
            with open(path, 'r', encoding='utf-8') as f:
                entries = json.load(f)
            for entry in entries:
                eid = entry['id']
                self.entries[eid] = entry
                self.entry_category[eid] = category
                # 标准名与别名都进映射
                self.alias_map[self._norm(entry['name'])] = eid
                for alias in entry.get('aliases', []):
                    self.alias_map.setdefault(self._norm(alias), eid)

        # 外部别名表
        aliases_path = self.dictionary_dir.parent / 'aliases.json'
        if aliases_path.exists():
            with open(aliases_path, 'r', encoding='utf-8') as f:
                external = json.load(f)
            for alias, canonical in external.get('aliases', {}).items():
                canon_names = canonical if isinstance(canonical, list) else [canonical]
                for canon_name in canon_names:
                    canon_id = self._resolve_id(canon_name)
                    if canon_id:
                        self.alias_map.setdefault(self._norm(alias), canon_id)
            # INS 号映射
            for ins_key, canon in external.get('ins_mapping', {}).items():
                canon_id = self._resolve_id(canon)
                if canon_id:
                    self.alias_map.setdefault(f'ins:{ins_key}'.lower(), canon_id)
            # 词典条目自带的 ins 也建映射
            for eid, entry in self.entries.items():
                ins = entry.get('ins')
                if ins is not None and ins != -1:
                    self.alias_map.setdefault(f'ins:{str(ins)}'.lower(), eid)

    def _resolve_id(self, token):
        """把名称或 id 解析为 canonical_id"""
        if token in self.entries:
            return token
        for eid, entry in self.entries.items():
            if entry['name'] == token:
                return eid
        return None

    @staticmethod
    def _norm(text):
        if not text:
            return ''
        result = text.translate(
            {c: c - 0xFEE0 for c in range(0xFF01, 0xFF5F)}
        ).replace('　', ' ')
        result = result.strip()
        result = re.sub(r'\s+', ' ', result)
        return result.lower()

    @staticmethod
    def _norm_tight(text):
        """
        紧匹配键：去掉全部空白字符。
        「维生素 C」与「维生素C」、「维生素c」必须归一到同一键，
        否则空格差异会导致漏配。
        """
        if not text:
            return ''
        result = text.translate(
            {c: c - 0xFEE0 for c in range(0xFF01, 0xFF5F)}
        )
        result = re.sub(r'\s+', '', result)
        return result.lower()

    def split_ingredient_list(self, raw_text):
        """拆分配料表为独立成分（括号内逗号不拆）"""
        if not raw_text:
            return []
        parts, buf, depth = [], [], 0
        for ch in raw_text:
            if ch in '（(':
                depth += 1
                buf.append(ch)
            elif ch in '）)':
                depth -= 1
                buf.append(ch)
            elif depth == 0 and ch in '、，,;；\n':
                parts.append(''.join(buf))
                buf = []
            else:
                buf.append(ch)
        if buf:
            parts.append(''.join(buf))
        return [p.strip() for p in parts if p.strip()]

    def _strip_number_prefix(self, text):
        return NUMBER_PREFIX_PATTERN.sub('', text)

    def _extract_parenthetical(self, text):
        """提取括号内容，返回 (主体, 括号内列表)"""
        m = re.search(r'[（(]([^（()]*)[）)]', text)
        if not m:
            return text.strip(), []
        subject = (text[:m.start()] + ' ' + text[m.end():]).strip()
        inner = m.group(1).strip()
        parts = [p.strip() for p in re.split(r'[,，、]', inner) if p.strip()]
        return subject, parts

    def _match(self, text):
        """
        匹配单个成分，返回 (canonical_id, match_type)
        """
        norm = self._norm(text)
        if not norm:
            return None, 'none'

        # 1) 别名/标准名精确匹配
        if norm in self.alias_map:
            return self.alias_map[norm], 'alias'

        # 2) INS 号匹配（E951 等）
        ins_match = INS_PREFIX_PATTERN.match(text.strip())
        if ins_match:
            key = f'ins:{ins_match.group(1)}'.lower()
            if key in self.alias_map:
                return self.alias_map[key], 'ins'

        # 3) 主体名精确匹配（剥掉括号说明后）
        subject, inner_parts = self._extract_parenthetical(text)
        subject_norm = self._norm(self._strip_number_prefix(subject))
        if subject_norm and subject_norm in self.alias_map:
            return self.alias_map[subject_norm], 'canonical'

        # 4) 包含匹配：词典条目名/别名是输入的子串
        #    仅接受长度≥3 的匹配，避免短词误命中
        best = None
        for alias, canon_id in self.alias_map.items():
            if alias.startswith('ins:'):
                continue
            if len(alias) >= 3 and alias in norm:
                if best is None or len(alias) > len(best[0]):
                    best = (alias, canon_id)
        if best:
            return best[1], 'contains'

        # 5) 反向：输入是词典名的子串（如「玉米油」vs「玉米油」）
        for eid, entry in self.entries.items():
            name = self._norm(entry['name'])
            if len(name) >= 2 and name in norm:
                return eid, 'contains'

        return None, 'none'

    def _resolve_category(self, entry, canonical_id):
        """一级分类判定"""
        # 显式 isAllergen 优先
        if entry.get('isAllergen'):
            return '过敏原'

        # 文件归属优先（词典文件已标注品类）
        base = self.entry_category.get(canonical_id)
        if base == '复合配料':
            return '复合配料'

        # 依据功能分类交叉判定
        functions = entry.get('functionCategory', [])
        if '复合配料' in functions:
            return '复合配料'
        if '过敏原' in functions:
            return '过敏原'

        if base:
            return base
        return '原料'

    def classify_single(self, raw_name, index):
        """分类单个成分"""
        canonical_id, match_type = self._match(raw_name)
        item = {
            'index': index,
            'rawName': raw_name,
            'matched': canonical_id is not None,
            'canonicalId': canonical_id,
            'canonicalName': None,
            'category': '未识别',
            'functionCategories': [],
            'flags': [],
            'isAllergen': False,
            'evidenceLevel': None,
            'matchType': match_type,
            'note': None,
        }

        if canonical_id is None:
            item['note'] = '未收录于成分词典，无法分类'
            return item

        entry = self.entries.get(canonical_id, {})
        item['canonicalName'] = entry.get('name')
        item['functionCategories'] = list(entry.get('functionCategory', []))
        item['flags'] = list(entry.get('flags', []))
        item['isAllergen'] = bool(entry.get('isAllergen', False))
        item['evidenceLevel'] = entry.get('evidenceLevel')
        item['category'] = self._resolve_category(entry, canonical_id)

        # 复合配料需展开（GB 7718-2025 4.3.3）
        if item['category'] == '复合配料' or 'requires_expansion' in item['flags']:
            item['note'] = '复合配料，实际含多种成分，需按 GB 7718-2025 4.3.3 展开后评估'

        return item

    def classify(self, raw_text):
        """分类整个配料表"""
        parts = self.split_ingredient_list(raw_text)
        items = [self.classify_single(p, i) for i, p in enumerate(parts, 1)]

        by_category = Counter(i['category'] for i in items)
        by_function = Counter()
        for i in items:
            for fc in i['functionCategories']:
                by_function[fc] += 1

        allergens = []
        seen_flags = []
        for i in items:
            if i['isAllergen'] and i['canonicalName'] and i['canonicalName'] not in allergens:
                allergens.append(i['canonicalName'])
            for fl in i['flags']:
                if fl not in seen_flags:
                    seen_flags.append(fl)

        return {
            'rawText': raw_text,
            'items': items,
            'summary': {
                'total': len(items),
                'matched': sum(1 for i in items if i['matched']),
                'unmatched': sum(1 for i in items if not i['matched']),
                'byCategory': dict(by_category),
                'byFunctionCategory': dict(by_function),
                'allergens': allergens,
                'flags': seen_flags,
            },
        }


# 终端渲染

CATEGORY_ICON = {
    '原料': '·',
    '食品添加剂': '+',
    '过敏原': '!',
    '复合配料': '{}',
    '未识别': '?',
}


def render_text(result):
    lines = []
    for i in result['items']:
        icon = CATEGORY_ICON.get(i['category'], '?')
        name = i['canonicalName'] or '—'
        lines.append(f"  {icon} {i['index']:>2}. {i['rawName']}")
        if i['matched']:
            detail = [f"归类={i['category']}"]
            if i['functionCategories']:
                detail.append('功能=' + '/'.join(i['functionCategories']))
            if i['flags']:
                detail.append('标签=' + ','.join(i['flags']))
            if i['isAllergen']:
                detail.append('致敏物质')
            lines.append(f"        → {name}  ({'; '.join(detail)})")
        else:
            lines.append(f"        → {name}  ({i['note']})")
        if i['note'] and i['matched']:
            lines.append(f"        ※ {i['note']}")

    s = result['summary']
    lines.append('')
    lines.append('-' * 56)
    lines.append(
        f"共 {s['total']} 项：命中 {s['matched']}，未识别 {s['unmatched']}"
    )
    if s['byCategory']:
        parts = [f"{k} {v}" for k, v in sorted(s['byCategory'].items())]
        lines.append('一级分类：' + '、'.join(parts))
    if s['byFunctionCategory']:
        parts = [f"{k} {v}" for k, v in
                 sorted(s['byFunctionCategory'].items(), key=lambda x: -x[1])]
        lines.append('功能分类：' + '、'.join(parts))
    if s['allergens']:
        lines.append('致敏物质：' + '、'.join(s['allergens']))
    if s['flags']:
        lines.append('特征标签：' + '、'.join(s['flags']))
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description='配料表成分分类器')
    parser.add_argument('text', nargs='?', help='配料表文本')
    parser.add_argument('--file', help='从文件读取配料表文本')
    parser.add_argument('--json', action='store_true', help='输出 JSON')
    parser.add_argument('--schema', action='store_true',
                        help='输出结果是否符合 Schema 的校验信息')
    args = parser.parse_args()

    if args.file:
        with open(args.file, 'r', encoding='utf-8') as f:
            text = f.read()
    elif args.text:
        text = args.text
    else:
        parser.error('需要提供配料表文本或 --file')

    classifier = IngredientClassifier()
    result = classifier.classify(text)

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"\n配料表：{text}\n")
        print(render_text(result))

    if args.schema:
        schema_path = (Path(__file__).parent.parent / 'data' /
                       'ingredient-classification.schema.json')
        with open(schema_path, 'r', encoding='utf-8') as f:
            schema = json.load(f)
        try:
            import jsonschema
            jsonschema.validate(result, schema)
            print('\n✓ Schema 校验通过')
        except ImportError:
            print('\n⚠ 未安装 jsonschema，跳过校验')
        except Exception as ex:
            print(f'\n✗ Schema 校验失败：{ex}')


if __name__ == '__main__':
    main()
