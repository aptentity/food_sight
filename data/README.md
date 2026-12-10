# data/ — 成分词典

## 目录结构

| 文件 | 内容 | 条目数 |
|---|---|---|
| ingredients/additives.json | 添加剂（GB 2760 覆盖的主要类别） | 49 |
| ingredients/sources.json | 原料：糖源、油脂、乳制品 | 30 |
| ingredients/ingredients-allergens.json | 过敏原 + 复合配料 | 19 |
| aliases.json | 补充别名映射（词典条目未覆盖的） | 200+ 别名 + 21 INS |
| ingredient-dictionary.schema.json | JSON Schema 定义 | - |

## 使用方式

```python
from scripts.normalize import IngredientNormalizer

normalizer = IngredientNormalizer()
results = normalizer.normalize_list("白砂糖、氢化植物油、柠檬黄")
for raw, canon_id, entry in results:
    print(f"{raw} → {canon_id}: {entry['evidenceLevel']}")
```

## 字段说明

每个词典条目：

```json
{
  "id": "aspartame",              // 唯一标识（小写+下划线）
  "name": "阿斯巴甜",              // 标准中文名称
  "aliases": ["甜味素", "APM"],    // 中文别名
  "ins": 951,                     // INS 号（带字母亚型用字符串）
  "cns": "19.004",                // CNS 号
  "functionCategory": ["甜味剂"],  // GB 2760 功能分类
  "evidenceLevel": "B",           // A/B/C
  "adi": "0-40 mg/kg bw/day",     // ADI 值 + 来源
  "kidNote": "...",               // 儿童相关事实性说明
  "isAllergen": false,
  "flags": ["phenylalanine"]       // 特征标签
}
```

### evidenceLevel

- **A**（明确证据驱动结论档）：钠、反式脂肪源等
- **B**（争议/标签级别，不降档）：人工色素、阿斯巴甜、卡拉胶等
- **C**（仅说明，不影响结论）：常规添加剂、天然香精等

### flags

常用值：
- `sodium_source` — 钠来源
- `trans_fat_source` — 反式脂肪来源
- `added_sugar` — 添加糖
- `hidden_sugar` — 隐性糖（浓缩果汁等）
- `high_gi` — 高血糖指数
- `artificial_color` — 人工色素
- `dairy_allergen` / `soy_allergen` / `legume_allergen` — 过敏原类型
- `gb7718_mandatory` — GB 7718 强制标示
- `phenylalanine` — 含苯丙氨酸（苯丙酮尿症禁忌）
- `infant_formula_restriction` — 婴幼儿配方食品限制

## 扩充规则

1. 新条目必须有唯一 id（小写+下划线）
2. 先检查 aliases.json 和现有词典是否已覆盖，避免别名冲突
3. ADI 值必须带来源（EFSA/JECFA/GB 2760）
4. kidNote 只写事实，不写结论（词典不判断"有害"）
5. 跑校验：`python3 scripts/validate_dictionary.py`

## 覆盖缺口（待补）

- **GB 2760 附录 B** 食品用香料清单（约 4000 种，当前仅 2 条）
- **GB 2760 附录 C** 加工助剂清单
- **复合配料展开**：配料表中「XXXX（含 A、B、C）」的自动展开
- **儿童食品高频钙铁锌强化剂**：GB 14880 允许清单内的具体条目
- **咖啡因/茶碱/可可碱阈值**：儿童食品中需明确的添加阈值
- **争议成分证据等级细化**：EFSA 对各人工色素的最新评估意见
- **GB 7718 新旧版过敏原清单差异**：2011 版 6 类 vs 2025 版 11 类
