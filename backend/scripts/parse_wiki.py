#!/usr/bin/env python3
"""
解析 Obsidian Wiki 目录，提取 entities、relationships、overview，
输出为 Silverfish 前端可用的 JSON 数据集。
"""

import os
import re
import json
import yaml
from pathlib import Path
from datetime import datetime
from collections import Counter, defaultdict

WIKI_DIR = Path(__file__).parent.parent.parent / "wiki"
OUTPUT_DIR = Path(__file__).parent.parent.parent / "backend" / "data"

# 目录 -> 实体类型映射
DIR_TYPE_MAP = {
    "entities": "entity",
    "concepts": "concept",
    "sources": "source",
    "syntheses": "synthesis",
    "queries": "query",
}

# 目录 -> 显示名称
DIR_LABEL_MAP = {
    "entities": "实体",
    "concepts": "概念",
    "sources": "政策文件",
    "syntheses": "综合",
    "queries": "查询",
}

# 关系类型推断规则 (source_dir, target_dir) -> relation_type
RELATION_TYPE_MAP = {
    ("syntheses", "concepts"): "social",
    ("syntheses", "sources"): "work",
    ("syntheses", "entities"): "work",
    ("concepts", "concepts"): "social",
    ("concepts", "entities"): "work",
    ("concepts", "sources"): "work",
    ("entities", "concepts"): "work",
    ("entities", "sources"): "work",
    ("entities", "entities"): "social",
    ("sources", "concepts"): "work",
    ("sources", "entities"): "work",
    ("sources", "sources"): "social",
    ("queries", "concepts"): "social",
    ("queries", "sources"): "work",
}


def extract_frontmatter(content: str):
    """提取 YAML frontmatter"""
    if content.startswith("---"):
        parts = content.split("---", 2)
        if len(parts) >= 3:
            try:
                return yaml.safe_load(parts[1]), parts[2]
            except Exception:
                pass
    return {}, content


def extract_wiki_links(content: str):
    """提取 Obsidian [[filename|text]] 或 [[filename]] 链接"""
    # 匹配 [[filename|text]] 或 [[filename]]
    pattern = r'\[\[([^\]|]+)(?:\|([^\]]+))?\]\]'
    matches = re.findall(pattern, content)
    results = []
    for filename, display_text in matches:
        # 清理文件名：去掉首尾空格，忽略 # 锚点和 ^ 块引用
        clean_name = filename.split("#")[0].split("^")[0].strip()
        if clean_name:
            results.append({
                "target_id": clean_name,
                "display": display_text.strip() if display_text else clean_name,
            })
    return results


def get_first_paragraph(content: str):
    """获取正文第一段非空文本"""
    lines = [l.strip() for l in content.split("\n") if l.strip() and not l.strip().startswith("#") and not l.strip().startswith("-")]
    if lines:
        # 找到第一个不是表格、列表、链接的行
        for line in lines:
            if not line.startswith("|") and not line.startswith("[") and len(line) > 20:
                return line[:300]
    return ""


def slugify(text: str):
    """生成文件 slug（和 Obsidian 文件名一致）"""
    return text.strip()


def parse_all_files():
    """遍历 wiki 目录，解析所有 md 文件"""
    files = {}  # slug -> file_info
    for subdir in WIKI_DIR.iterdir():
        if not subdir.is_dir() or subdir.name.startswith("."):
            continue
        dir_name = subdir.name
        for md_file in subdir.glob("*.md"):
            slug = md_file.stem  # 文件名（不含扩展名）
            content = md_file.read_text(encoding="utf-8")
            frontmatter, body = extract_frontmatter(content)
            links = extract_wiki_links(body)
            first_para = get_first_paragraph(body)

            files[slug] = {
                "slug": slug,
                "dir": dir_name,
                "path": str(md_file.relative_to(WIKI_DIR)),
                "title": frontmatter.get("title", slug),
                "category": frontmatter.get("category", dir_name),
                "tags": frontmatter.get("tags", []),
                "sources": frontmatter.get("sources", []),
                "description": first_para,
                "body_preview": body[:500],
                "links": links,  # 指向的目标 slug 列表
            }
    return files


def build_dataset(files: dict):
    """构建 Silverfish 格式的数据集"""

    # 1. 构建实体列表
    entities = []
    slug_to_entity_idx = {}
    for idx, (slug, info) in enumerate(files.items()):
        dir_name = info["dir"]
        entity_type = DIR_TYPE_MAP.get(dir_name, "neutral")

        # 根据 tags 丰富描述
        tags_str = ", ".join(info["tags"]) if info["tags"] else ""
        desc = info["description"]
        if tags_str and desc:
            desc = f"【{DIR_LABEL_MAP.get(dir_name, dir_name)}】{desc}"
        elif not desc:
            desc = f"【{DIR_LABEL_MAP.get(dir_name, dir_name)}】{' · '.join(info['tags']) if info['tags'] else slug}"

        entity = {
            "id": slug,
            "label": info["title"],
            "type": entity_type,
            "aliases": info["tags"],
            "description": desc,
            "degree": 0,  # 稍后计算
            "meta": {
                "dir": dir_name,
                "path": info["path"],
                "category": info["category"],
                "tags": info["tags"],
                "sources": info["sources"],
            }
        }
        entities.append(entity)
        slug_to_entity_idx[slug] = idx

    # 2. 构建关系列表
    relationships = []
    seen_rels = set()
    for slug, info in files.items():
        src_dir = info["dir"]
        for link in info["links"]:
            tgt_slug = link["target_id"]
            if tgt_slug not in files:
                continue  # 忽略指向不存在的文件的链接

            tgt_dir = files[tgt_slug]["dir"]

            # 去重：同一对 (source, target) 在同一个方向只保留一条
            rel_key = tuple(sorted([slug, tgt_slug]))
            if rel_key in seen_rels:
                continue
            seen_rels.add(rel_key)

            # 推断关系类型
            rel_type = RELATION_TYPE_MAP.get((src_dir, tgt_dir), "social")

            # 关系描述
            rel_label = link["display"]
            if rel_label == tgt_slug:
                rel_label = "关联"

            # 证据：从源文件正文中提取包含该链接的句子片段
            evidence = f"{info['title']} 中引用了 {files[tgt_slug]['title']}"

            rel = {
                "source": slug,
                "target": tgt_slug,
                "relation": rel_label,
                "type": rel_type,
                "weight": 3,  # 默认权重
                "evidence": evidence,
            }
            relationships.append(rel)

    # 3. 计算 degree
    node_degrees = defaultdict(int)
    for r in relationships:
        node_degrees[r["source"]] += 1
        node_degrees[r["target"]] += 1
    for e in entities:
        e["degree"] = node_degrees.get(e["id"], 0)

    # 4. 计算 type counts
    relation_type_counts = Counter(r["type"] for r in relationships)

    # 5. 生成 overview
    # 找出连接度最高的节点作为"主角"
    sorted_entities = sorted(entities, key=lambda x: x["degree"], reverse=True)
    top_entity_ids = [e["id"] for e in sorted_entities[:5]]

    # 生成 storyline_lines（从关系中提取高权重/高度数的）
    storyline_lines = []
    for r in sorted(relationships, key=lambda x: x["weight"], reverse=True)[:8]:
        src_label = files[r["source"]]["title"]
        tgt_label = files[r["target"]]["title"]
        storyline_lines.append(
            f"{src_label} 与 {tgt_label} 形成{r['relation']}关系"
        )

    # reader_questions
    reader_questions = [
        f"核心概念/实体有哪些？它们之间如何关联？",
        f"{sorted_entities[0]['label'] if sorted_entities else '核心节点'} 在整个知识网络中处于什么位置？",
        f"哪些政策文件与 '{sorted_entities[1]['label'] if len(sorted_entities) > 1 else '关键概念'}' 密切相关？",
        "知识库中涉及哪些主题领域？",
        "哪些实体是连接多个主题的关键枢纽？",
    ]

    # reader_takeaways
    reader_takeaways = [
        f"知识库共包含 {len(entities)} 个页面，{len(relationships)} 条关联",
        f"主要主题：{', '.join(set(DIR_LABEL_MAP.get(e['meta']['dir'], e['meta']['dir']) for e in sorted_entities[:5]))}",
        f"核心枢纽：{sorted_entities[0]['label'] if sorted_entities else '无'}（关联度 {sorted_entities[0]['degree'] if sorted_entities else 0}）",
    ]

    # clusters：按目录简单分组
    clusters = []
    for dir_name, label in DIR_LABEL_MAP.items():
        members = [e["id"] for e in entities if e["meta"]["dir"] == dir_name]
        if len(members) >= 2:
            clusters.append({
                "dominant_type": "social",
                "dominant_label": label,
                "members": members[:10],
                "size": len(members),
            })

    overview = {
        "overview_text": f"知识库共包含 {len(entities)} 个页面，{len(relationships)} 条关联关系。核心主题为 {', '.join(DIR_LABEL_MAP.values())}。",
        "entity_count": len(entities),
        "relationship_count": len(relationships),
        "relation_type_counts": dict(relation_type_counts),
        "top_entities": [
            {
                "id": e["id"],
                "type": e["type"],
                "description": e["description"][:100],
                "degree": e["degree"],
            }
            for e in sorted_entities[:10]
        ],
        "key_relationships": [
            {
                "source": r["source"],
                "target": r["target"],
                "relation": r["relation"],
                "type": r["type"],
                "weight": r["weight"],
                "evidence": r["evidence"],
            }
            for r in relationships[:20]
        ],
        "protagonists": [sorted_entities[0]["id"]] if sorted_entities else [],
        "antagonists": [],
        "storyline_lines": storyline_lines,
        "conflict_focus": [],
        "alliance_focus": [
            {
                "source": r["source"],
                "target": r["target"],
                "relation": r["relation"],
                "type": r["type"],
                "weight": r["weight"],
                "evidence": r["evidence"],
            }
            for r in relationships[:5]
        ],
        "protagonist_connections": [
            {
                "target": r["target"],
                "relation": r["relation"],
                "type": r["type"],
                "weight": r["weight"],
                "evidence": r["evidence"],
            }
            for r in relationships if r["source"] == (sorted_entities[0]["id"] if sorted_entities else "")
        ],
        "clusters": clusters,
        "reader_questions": reader_questions,
        "reader_takeaways": reader_takeaways,
    }

    return {
        "entities": entities,
        "relationships": relationships,
        "overview": overview,
    }


def main():
    print(f"[{datetime.now().isoformat()}] 开始解析 Wiki 目录: {WIKI_DIR}")
    files = parse_all_files()
    print(f"[{datetime.now().isoformat()}] 共解析 {len(files)} 个 Markdown 文件")

    dataset = build_dataset(files)
    print(f"[{datetime.now().isoformat()}] 构建完成: {len(dataset['entities'])} 实体, {len(dataset['relationships'])} 关系")

    # 确保输出目录存在
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    output_path = OUTPUT_DIR / "wiki_dataset.json"

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(dataset, f, ensure_ascii=False, indent=2)

    print(f"[{datetime.now().isoformat()}] 数据集已保存: {output_path}")

    # 打印统计摘要
    print("\n=== 统计摘要 ===")
    print(f"实体总数: {len(dataset['entities'])}")
    print(f"关系总数: {len(dataset['relationships'])}")
    print(f"关系类型分布: {dataset['overview']['relation_type_counts']}")
    print(f"\n连接度最高的 5 个实体:")
    for e in sorted(dataset['entities'], key=lambda x: x['degree'], reverse=True)[:5]:
        print(f"  - {e['label']} ({e['type']}): degree={e['degree']}, tags={e['aliases']}")


if __name__ == "__main__":
    main()
