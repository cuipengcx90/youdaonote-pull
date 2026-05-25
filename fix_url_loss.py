#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
修复有道云笔记 URL 丢失问题

扫描 vault 中疑似 URL 丢失的文件（< 500B 且无 http 链接），
通过有道云 API 验证并重新转换。
"""

import argparse
import json
import logging
import os
import re
import sys
import tempfile
import time

sys.path.append(os.path.dirname(os.path.realpath(__file__)))
from dotenv import load_dotenv
load_dotenv()

from core.youDaoNoteApi import YoudaoNoteApi
from core.convert import YoudaoNoteConvert

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    datefmt='%H:%M:%S'
)
logger = logging.getLogger(__name__)

MAX_DEPTH = 8


def optimize_name(name: str) -> str:
    """与 pull_notes.py 中 _optimize_file_name 逻辑一致"""
    regex_symbol = re.compile(r'[<]')
    del_regex_symbol = re.compile(r'[\\/":\|\*\?#>]')
    name = name.replace('\n', '')
    name = name.strip()
    name = regex_symbol.sub('_', name)
    name = del_regex_symbol.sub('', name)
    return name


def scan_suspect_files(vault_dir: str):
    """扫描 vault 找出疑似 URL 丢失的文件"""
    suspects = []
    for root, dirs, files in os.walk(vault_dir):
        # 跳过隐藏目录
        dirs[:] = [d for d in dirs if not d.startswith('.')]
        for fname in files:
            if not fname.endswith('.md'):
                continue
            fpath = os.path.join(root, fname)
            try:
                size = os.path.getsize(fpath)
                if size < 10 or size >= 500:
                    continue
                with open(fpath, 'r', encoding='utf-8', errors='replace') as f:
                    content = f.read()
                if 'http' in content.lower() or 'attachments' in content.lower():
                    continue
                # 计算相对路径（相对于 vault_dir）
                rel_path = os.path.relpath(fpath, vault_dir)
                suspects.append({
                    'path': fpath,
                    'rel_path': rel_path,
                    'size': size,
                    'content': content,
                })
            except Exception as e:
                logger.warning(f"读取文件失败: {fpath} - {e}")
    return suspects


def build_yd_tree(api: YoudaoNoteApi, root_id: str):
    """
    递归遍历有道云目录树，建立路径映射。
    返回：dict { "目录名/子目录名/文件名(无后缀)": file_id }
    """
    tree = {}  # path_key -> file_id（文件）
    dir_map = {}  # path_key -> dir_id（目录）

    def traverse(dir_id: str, path_prefix: str, depth: int):
        if depth > MAX_DEPTH:
            return
        try:
            dir_info = api.get_dir_info_by_id(dir_id)
            entries = dir_info.get('entries', [])
        except Exception as e:
            logger.warning(f"获取目录失败 {dir_id}: {e}")
            return

        for entry in entries:
            fe = entry.get('fileEntry', {})
            name = optimize_name(fe.get('name', ''))
            eid = fe.get('id', '')
            is_dir = fe.get('dir', False)

            if not name or not eid:
                continue

            full_path = f"{path_prefix}/{name}" if path_prefix else name

            if is_dir:
                dir_map[full_path] = eid
                traverse(eid, full_path, depth + 1)
            else:
                # 文件：记录带后缀和不带后缀的映射（处理 .note 文件）
                tree[full_path] = eid
                # 同时记录去掉后缀的版本（对应本地 .md 文件名）
                name_no_ext = os.path.splitext(name)[0]
                path_no_ext = f"{path_prefix}/{name_no_ext}" if path_prefix else name_no_ext
                if path_no_ext != full_path:
                    tree[path_no_ext] = eid

    traverse(root_id, '', 0)
    logger.info(f"有道云目录树遍历完成，共 {len(tree)} 个文件节点")
    return tree


def check_has_url_in_json(raw_content: bytes) -> bool:
    """检查 JSON 内容是否包含 hf（URL）键"""
    try:
        text = raw_content.decode('utf-8')
        data = json.loads(text)
    except Exception:
        return False

    def find_hf(obj):
        if isinstance(obj, dict):
            if 'hf' in obj:
                return True
            return any(find_hf(v) for v in obj.values())
        elif isinstance(obj, list):
            return any(find_hf(v) for v in obj)
        return False

    return find_hf(data)


def convert_json_content_to_md(raw_content: bytes) -> str:
    """将 JSON 字节内容转换为 Markdown 字符串（不写文件）"""
    with tempfile.NamedTemporaryFile(mode='wb', suffix='.json', delete=False) as tf:
        tf.write(raw_content)
        tmp_path = tf.name
    try:
        md_content = YoudaoNoteConvert.covert_json_to_markdown_content(tmp_path)
        return md_content
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        # covert_json_to_markdown_content 不会生成 .md 文件（它只返回字符串）


def main():
    parser = argparse.ArgumentParser(description='修复有道云笔记 URL 丢失问题')
    parser.add_argument(
        '--dir',
        default=os.getenv('LOCAL_DIR'),
        metavar='PATH',
        help='笔记目录路径（默认读取 .env 中的 LOCAL_DIR）',
    )
    args = parser.parse_args()
    vault_dir = args.dir

    if not vault_dir:
        logger.error('错误：请通过 --dir 参数或 .env 中的 LOCAL_DIR 指定笔记目录')
        sys.exit(1)
    if not os.path.isdir(vault_dir):
        logger.error(f'错误：目录不存在: {vault_dir}')
        sys.exit(1)

    logger.info("=== 有道云笔记 URL 丢失修复工具 ===")
    logger.info(f"处理目录: {vault_dir}")

    # 1. 登录
    api = YoudaoNoteApi()
    err = api.login_by_cookies()
    if err:
        logger.error(f"登录失败: {err}")
        sys.exit(1)
    logger.info("登录成功")

    # 2. 获取根目录
    root_info = api.get_root_dir_info_id()
    fe = root_info.get('fileEntry')
    if not fe:
        logger.error("无法获取根目录，Cookie 可能已失效")
        sys.exit(1)
    root_id = fe['id']
    logger.info(f"根目录 ID: {root_id}")

    # 3. 遍历有道云目录树
    logger.info("开始遍历有道云目录树（最大深度 8），请稍候...")
    t0 = time.time()
    yd_tree = build_yd_tree(api, root_id)
    logger.info(f"目录树遍历完成，耗时 {time.time()-t0:.1f}s")

    # 4. 扫描 vault 疑似文件
    logger.info("扫描 vault 疑似 URL 丢失文件...")
    suspects = scan_suspect_files(vault_dir)
    logger.info(f"找到 {len(suspects)} 个疑似文件")

    # 5. 逐一验证并修复
    fixed = []
    no_match = []
    no_url = []
    errors = []

    for i, suspect in enumerate(suspects, 1):
        rel = suspect['rel_path']
        fpath = suspect['path']
        orig_size = suspect['size']

        # 将本地相对路径转为有道云路径键（去掉 .md 后缀）
        # rel_path 是 "目录/子目录/文件名.md" 格式
        rel_no_ext = os.path.splitext(rel)[0]
        # 统一使用 / 分隔符
        yd_key = rel_no_ext.replace(os.sep, '/')

        # 在树中查找
        file_id = yd_tree.get(yd_key)

        # 如果直接查不到，尝试在树中模糊匹配（文件名部分匹配）
        if not file_id:
            # 取文件名（最后一段）做精确匹配
            fname_key = yd_key.split('/')[-1]
            candidates = [(k, v) for k, v in yd_tree.items() if k.endswith('/' + fname_key) or k == fname_key]
            if len(candidates) == 1:
                file_id = candidates[0][1]
                logger.debug(f"模糊匹配: {rel} -> {candidates[0][0]}")
            elif len(candidates) > 1:
                # 尝试路径末尾两段匹配
                last_two = '/'.join(yd_key.split('/')[-2:])
                candidates2 = [(k, v) for k, v in yd_tree.items() if k.endswith('/' + last_two) or k == last_two]
                if len(candidates2) == 1:
                    file_id = candidates2[0][1]
                    logger.debug(f"二段路径匹配: {rel} -> {candidates2[0][0]}")
                elif len(candidates2) > 1:
                    logger.debug(f"多重匹配，跳过: {rel} ({len(candidates2)} 个候选)")

        if not file_id:
            no_match.append(rel)
            if i % 50 == 0:
                logger.info(f"进度: {i}/{len(suspects)}")
            continue

        # 下载原始 JSON
        try:
            resp = api.get_file_by_id(file_id)
            raw = resp.content
        except Exception as e:
            errors.append((rel, str(e)))
            continue

        # 检查是否包含 URL
        if not raw.startswith(b'{"'):
            # 不是 JSON 格式（可能是 XML 或其他），跳过
            no_url.append(rel + " [非JSON]")
            continue

        if not check_has_url_in_json(raw):
            no_url.append(rel)
            continue

        # 有 URL！重新转换
        try:
            new_md = convert_json_content_to_md(raw)
            if not new_md or not new_md.strip():
                errors.append((rel, "转换后内容为空"))
                continue

            with open(fpath, 'w', encoding='utf-8') as f:
                f.write(new_md)

            new_size = len(new_md.encode('utf-8'))
            fixed.append({
                'rel': rel,
                'orig_size': orig_size,
                'new_size': new_size,
            })
            logger.info(f"[{i}/{len(suspects)}] 已修复: {rel} ({orig_size}B -> {new_size}B)")
        except Exception as e:
            errors.append((rel, str(e)))
            logger.error(f"修复失败: {rel} - {e}")

        # 避免请求过于频繁
        time.sleep(0.1)

        if i % 50 == 0:
            logger.info(f"进度: {i}/{len(suspects)}，已修复 {len(fixed)} 个")

    # 6. 输出报告
    print("\n" + "=" * 60)
    print(f"修复完成！统计：")
    print(f"  疑似文件总数:  {len(suspects)}")
    print(f"  成功修复:      {len(fixed)}")
    print(f"  有道云无对应:  {len(no_match)}")
    print(f"  原本无URL:     {len(no_url)}")
    print(f"  出错跳过:      {len(errors)}")
    print("=" * 60)

    if fixed:
        print(f"\n已修复的文件（共 {len(fixed)} 个）：")
        for item in fixed:
            print(f"  {item['orig_size']:>5}B -> {item['new_size']:>6}B  {item['rel']}")

    if errors:
        print(f"\n出错的文件（共 {len(errors)} 个）：")
        for rel, msg in errors[:20]:
            print(f"  {rel}: {msg}")
        if len(errors) > 20:
            print(f"  ... 还有 {len(errors)-20} 个")

    return len(fixed)


if __name__ == '__main__':
    count = main()
    sys.exit(0 if count >= 0 else 1)
