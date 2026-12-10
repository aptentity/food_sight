#!/usr/bin/env python3
"""
配料表归一化模块
对应规格 §4.1

原始文本 → 全角转半角 → 去序号前缀 → 去括号说明片段 → 大小写统一 → 别名匹配
"""

import json
import os
import re
from pathlib import Path
from typing import List, Tuple, Optional, Dict


# 全角到半角转换表
def _build_fullwidth_map() -> Dict[int, int]:
    """构建全角字符到半角的转换映射"""
    mapping = {}
    # 全角 ASCII 范围：U+FF01 ~ U+FF5E
    for code_point in range(0xFF01, 0xFF5F):
        mapping[code_point] = code_point - 0xFEE0
    # 全角空格 U+3000
    mapping[0x3000] = 0x0020
    return mapping


FULLWIDTH_MAP = _build_fullwidth_map()

# 序号前缀模式：1. 2、 (1) ① 等
NUMBER_PREFIX_PATTERN = re.compile(
    r'^[\s]*'
    r'('
    r'\d+[\.、\)\]]'       # 1. 1、 1) 1]
    r'|\(\d+\)'             # (1)
    r'|[①②③④⑤⑥⑦⑧⑨⑩]+'  # 圆圈数字
    r'|[A-Za-z][\.、\)\]]' # A. B)
    r')'
    r'[\s]*'
)

# INS/E 前缀模式
INS_PREFIX_PATTERN = re.compile(r'^[Ee][\-\s]?(\d+)$')


class IngredientNormalizer:
    """配料表归一化器"""

    def __init__(self, dictionary_dir: Optional[str] = None):
        if dictionary_dir is None:
            dictionary_dir = str(
                Path(__file__).parent.parent / 'data' / 'ingredients'
            )
        self.dictionary_dir = Path(dictionary_dir)
        self._load_dictionary()

    def _load_dictionary(self) -> None:
        """加载词典和别名"""
        self.entries: Dict[str, dict] = {}
        self.alias_map: Dict[str, str] = {}  # alias -> canonical_id

        # 加载词典文件
        json_files = [
            self.dictionary_dir / 'additives.json',
            self.dictionary_dir / 'sources.json',
            self.dictionary_dir / 'ingredients-allergens.json',
        ]
        for jf in json_files:
            if jf.exists():
                with open(jf, 'r', encoding='utf-8') as f:
                    entries = json.load(f)
                for entry in entries:
                    self.entries[entry['id']] = entry
                    # 标准名也作为别名映射到自身
                    norm_name = self._normalize_basic(entry['name'])
                    self.alias_map[norm_name] = entry['id']
                    # 注册别名
                    for alias in entry.get('aliases', []):
                        norm_alias = self._normalize_basic(alias)
                        self.alias_map[norm_alias] = entry['id']

        # 加载外部别名文件
        aliases_path = self.dictionary_dir.parent / 'aliases.json'
        if aliases_path.exists():
            with open(aliases_path, 'r', encoding='utf-8') as f:
                external = json.load(f)
            for alias, canonical in external.get('aliases', {}).items():
                norm_a = self._normalize_basic(alias)
                # canonical 是别名列表
                if isinstance(canonical, list):
                    canon_names = canonical
                else:
                    canon_names = [canonical]
                for canon_name in canon_names:
                    canon_id = None
                    for eid, entry in self.entries.items():
                        if entry['name'] == canon_name or eid == canon_name:
                            canon_id = eid
                            break
                    if canon_id is None and canon_name in self.entries:
                        canon_id = canon_name
                    if canon_id:
                        self.alias_map[norm_a] = canon_id

            # INS 映射: ins_mapping 的键可能是纯数字（字符串）或带字母（如 160b）
            for ins_key, canon in external.get('ins_mapping', {}).items():
                # 在 entries 里找 ins 号匹配的
                for eid, entry in self.entries.items():
                    e_ins = entry.get('ins')
                    if e_ins is None or e_ins == -1:
                        continue
                    # 比较字符串（统一转字符串以处理带字母的 INS）
                    if str(e_ins) == ins_key:
                        self.alias_map[f'ins:{ins_key}'] = eid
                        break

    def _normalize_basic(self, text: str) -> str:
        """基础归一化：全角转半角、去空格"""
        if not text:
            return text
        # 全角转半角
        result = text.translate(FULLWIDTH_MAP)
        # 去除首尾空白
        result = result.strip()
        # 折叠内部多余空格
        result = re.sub(r'\s+', ' ', result)
        # 小写化（只影响英文）
        return result

    def _strip_parentheses(self, text: str) -> List[str]:
        """
        处理括号内容：
        - 保留含关键信息的括号（如 阿斯巴甜（含苯丙氨酸））
        - 分离纯说明性括号（如 白砂糖（蔗糖）→ [白砂糖, 蔗糖]）
        - 嵌套括号递归处理
        """
        # 先找所有括号内容
        paren_pattern = re.compile(
            r'[（(]([^（(]*?)[）)]'  # 非贪婪匹配最内层
        )
        results = [text]

        while True:
            match = paren_pattern.search(results[-1])
            if not match:
                break
            # 提取括号内内容
            inner = match.group(1).strip()
            outer_before = results[-1][:match.start()]
            outer_after = results[-1][match.end():]

            # 判断括号内容是否是有效成分名（在词典里）
            norm_inner = self._normalize_basic(inner)
            inner_is_valid = (
                norm_inner in self.alias_map
                or any(
                    e['name'] == inner or inner in e.get('aliases', [])
                    for e in self.entries.values()
                )
            )

            # 如果括号内是有效成分，把它作为独立候选加入
            if inner_is_valid:
                # 保留不含括号的主体 + 括号内容作为独立项
                results[-1] = outer_before.strip() + outer_after.strip()
                results.append(inner)
            else:
                # 检查括号里是否有多个成分（逗号分隔）
                parts = re.split(r'[,，、]', inner)
                valid_parts = []
                for part in parts:
                    part = part.strip()
                    if not part:
                        continue
                    norm_p = self._normalize_basic(part)
                    if (
                        norm_p in self.alias_map
                        or any(
                            e['name'] == part or part in e.get('aliases', [])
                            for e in self.entries.values()
                        )
                    ):
                        valid_parts.append(part)

                if valid_parts:
                    results[-1] = outer_before.strip() + outer_after.strip()
                    results.extend(valid_parts)
                else:
                    # 纯说明性，去掉括号
                    results[-1] = outer_before.strip() + ' ' + outer_after.strip()

            results[-1] = results[-1].strip()

        # 过滤空字符串
        return [r for r in results if r]

    def _strip_number_prefix(self, text: str) -> str:
        """去除序号前缀"""
        return NUMBER_PREFIX_PATTERN.sub('', text)

    def _match_dictionary(self, text: str) -> Tuple[Optional[str], Optional[dict]]:
        """
        在词典中匹配成分名
        返回 (canonical_id, entry) 或 (None, None)
        """
        norm = self._normalize_basic(text)
        if not norm:
            return None, None

        # 精确匹配
        if norm in self.alias_map:
            canon_id = self.alias_map[norm]
            return canon_id, self.entries.get(canon_id)

        # INS 号匹配
        ins_match = INS_PREFIX_PATTERN.match(text)
        if ins_match:
            ins_num = ins_match.group(1)
            key = f'ins:{ins_num}'
            if key in self.alias_map:
                canon_id = self.alias_map[key]
                return canon_id, self.entries.get(canon_id)

        # contains 匹配（长成分名包含短成分名）
        for alias, canon_id in self.alias_map.items():
            if alias and len(alias) >= 3 and alias in norm:
                return canon_id, self.entries.get(canon_id)

        # 反向：词典名是否包含在输入里
        for canon_id, entry in self.entries.items():
            entry_name_norm = self._normalize_basic(entry['name'])
            if entry_name_norm and len(entry_name_norm) >= 2 and entry_name_norm in norm:
                return canon_id, entry
            for alias in entry.get('aliases', []):
                norm_alias = self._normalize_basic(alias)
                if norm_alias and len(norm_alias) >= 2 and norm_alias in norm:
                    return canon_id, entry

        return None, None

    def normalize_single(self, raw: str) -> Tuple[str, Optional[str], Optional[dict]]:
        """
        归一化单个成分字符串
        返回 (原始值, canonical_id, entry)
        """
        if not raw:
            return raw, None, None

        # 步骤 1: 基础归一化
        text = self._normalize_basic(raw)
        if not text:
            return raw, None, None

        # 步骤 2: 去序号前缀
        text = self._strip_number_prefix(text)
        if not text:
            return raw, None, None

        # 步骤 3: 括号处理
        candidates = self._strip_parentheses(text)
        if not candidates:
            return raw, None, None

        # 步骤 4: 词典匹配（尝试每个候选）
        for cand in candidates:
            canon_id, entry = self._match_dictionary(cand)
            if canon_id is not None:
                return raw, canon_id, entry

        return raw, None, None

    def split_ingredient_list(self, raw_text: str) -> List[str]:
        """
        拆分配料表文本为单独成分
        支持逗号、顿号、分号、空格分隔
        """
        if not raw_text:
            return []

        # 先按逗号/顿号/分号拆分（但保留括号内的逗号）
        parts = []
        buf = []
        depth = 0
        for ch in raw_text:
            if ch in '（(':
                depth += 1
                buf.append(ch)
            elif ch in '）)':
                depth -= 1
                buf.append(ch)
            elif depth == 0 and ch in '、，,;；':
                parts.append(''.join(buf))
                buf = []
            else:
                buf.append(ch)
        if buf:
            parts.append(''.join(buf))

        # 再用空格拆分复合配料名
        result = []
        for part in parts:
            part = self._normalize_basic(part)
            if not part:
                continue
            # 检测是否为单一成分（空格数少且整体在词典里）
            result.append(part)

        return result

    def normalize_list(
        self, raw_text: str
    ) -> List[Tuple[str, Optional[str], Optional[dict]]]:
        """
        归一化整个配料表
        返回 [(原始值, canonical_id, entry_or_None), ...]
        """
        items = self.split_ingredient_list(raw_text)
        results = []
        for item in items:
            raw, canon_id, entry = self.normalize_single(item)
            results.append((raw, canon_id, entry))
        return results


def main():
    """命令行入口：测试归一化"""
    import sys

    if len(sys.argv) < 2:
        print("用法: python normalize.py <配料表文本>")
        print("  例: python normalize.py \"白砂糖、氢化植物油、食用香精、柠檬黄\"")
        sys.exit(1)

    text = sys.argv[1]
    normalizer = IngredientNormalizer()
    results = normalizer.normalize_list(text)

    print(f"\n归一化结果（{len(results)} 个成分）:")
    print("-" * 60)
    for raw, canon_id, entry in results:
        status = "✓" if canon_id else "?"
        canon_name = entry['name'] if entry else canon_id or "未匹配"
        flags = ', '.join(entry.get('flags', [])) if entry else ''
        evidence = entry.get('evidenceLevel', '-') if entry else '-'
        print(f"  {status} {raw:30s} → {canon_name:20s}  [{evidence}] {flags}")


if __name__ == '__main__':
    main()
