"""
本地批量转换：
1. 无后缀文件（老版书签，XML 格式）→ .md
2. .clip 文件（新版收藏，JSON 格式）→ .md
直接在本地处理，不需要重新从有道云下载
"""
import sys, os, logging
sys.path.append(os.path.dirname(os.path.realpath(__file__)))
from core.convert import YoudaoNoteConvert
import xml.etree.ElementTree as ET

logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')

VAULT_RAW = '/Users/cuip/develop/obsidian-note/50 Raw/youdao'

success_xml = 0
success_json = 0
skipped = 0
failed = []

def try_convert_xml(file_path):
    """尝试 XML 转换，失败再试 HTML"""
    try:
        result = YoudaoNoteConvert.covert_xml_to_markdown(file_path)
        return result
    except (ET.ParseError, IndexError):
        try:
            return YoudaoNoteConvert.covert_html_to_markdown(file_path)
        except Exception as e2:
            return None
    except Exception as e:
        return None

for root_dir, dirs, files in os.walk(VAULT_RAW):
    for fname in files:
        fpath = os.path.join(root_dir, fname)
        rel = fpath.replace(VAULT_RAW + '/', '')

        # 无后缀文件（老版书签）
        if '.' not in fname:
            with open(fpath, 'rb') as f:
                head = f.read(10)
            if head.startswith(b'<?xml') or head[:1] == b'<':
                # XML 格式，重命名为 .xml 再转换
                xml_path = fpath + '.xml'
                os.rename(fpath, xml_path)
                result = try_convert_xml(xml_path)
                if result and os.path.exists(result):
                    success_xml += 1
                    logging.info(f'XML→MD ✓ {rel}.md')
                else:
                    # 转换失败，改回原名
                    if os.path.exists(xml_path):
                        os.rename(xml_path, fpath)
                    failed.append(rel)
                    logging.warning(f'XML→MD ✗ {rel}')
            elif head.startswith(b'{"'):
                # JSON 格式的无后缀文件
                json_path = fpath + '.json'
                os.rename(fpath, json_path)
                result = YoudaoNoteConvert.covert_json_to_markdown(json_path, is_delete=True)
                if result and os.path.exists(result):
                    success_json += 1
                    logging.info(f'JSON→MD ✓ {rel}.md')
                else:
                    failed.append(rel)
                    logging.warning(f'JSON→MD ✗ {rel}')
            else:
                skipped += 1
                logging.warning(f'未知格式，跳过: {rel} (头: {head[:20]})')

        # .clip 文件（新版收藏，JSON 格式）
        elif fname.endswith('.clip'):
            try:
                result = YoudaoNoteConvert.covert_json_to_markdown(fpath, is_delete=True)
                if result and os.path.exists(result):
                    success_json += 1
                    logging.info(f'CLIP→MD ✓ {rel[:-5]}.md')
                else:
                    failed.append(rel)
                    logging.warning(f'CLIP→MD ✗ {rel}')
            except Exception as e:
                failed.append(rel)
                logging.warning(f'CLIP→MD ✗ {rel} ({e})')

print(f"\n{'='*50}")
print(f"完成！")
print(f"  XML→MD 成功:  {success_xml}")
print(f"  JSON→MD 成功: {success_json}  (含 .clip)")
print(f"  跳过:         {skipped}")
print(f"  失败:         {len(failed)}")
if failed:
    print(f"\n失败列表:")
    for f in failed:
        print(f"  {f}")
