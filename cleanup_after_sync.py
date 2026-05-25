#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
同步后清理脚本：删除有道云里本就为空、无法恢复的文件

每次 pull_notes.py 跑完后执行一次：
    uv run cleanup_after_sync.py

清理规则：
  1. 删除所有 .note 文件（有道云老格式，API 返回空，无法转换）
  2. 删除所有 0 字节 .md 文件，但跳过用户指定的占位文档

占位文档：用户有意留空、将来自己填内容的笔记，不删。
"""
import argparse
import os
import sys

sys.path.append(os.path.dirname(os.path.realpath(__file__)))
from dotenv import load_dotenv
load_dotenv()

# ── 用户指定的占位文档（0B 但不删） ──────────────────────────────────────────
# 路径相对于 LOCAL_DIR
KEEP_PLACEHOLDERS = {
    "工作学习/面试总结/2021/2021-ES/系列/2、ElasticSearch之倒排索引.md",
    "工作学习/面试总结/2021/2021-ES/系列/4、ElasticSearch之Mapping.md",
    "工作学习/面试总结/2021/2021-JAVA基础/2.强引用，弱引用，虚引用，软引用.md",
    "工作学习/面试总结/2021/2021-juc/2021-JUC.md",
    "工作学习/面试总结/2021/2021-jvm/3.JVM性能排查，真实案例.md",
    "工作学习/面试总结/2021/2021-jvm/4.JVM垃圾回收流程.md",
    "工作学习/面试总结/2021/2021-spring/发布订阅/SpringBoot 中发布ApplicationEventPublisher，监听ApplicationEvent 异步操作.md",
    "工作学习/面试总结/2021/2021-分布式/1.分布式锁.md",
    "工作学习/面试总结/2021/2021-分布式/10.JWT.md",
    "工作学习/面试总结/2021/2021-分布式/11.分库分表.md",
    "工作学习/面试总结/2021/2021-分布式/12.搜索.md",
    "工作学习/面试总结/2021/2021-分布式/3.分布式定时任务.md",
    "工作学习/面试总结/2021/2021-分布式/4.分布式session.md",
    "工作学习/面试总结/2021/2021-分布式/5.分布式限流.md",
    "工作学习/面试总结/2021/2021-分布式/6.重试.md",
    "工作学习/面试总结/2021/2021-分布式/7.分布式缓存.md",
    "工作学习/面试总结/2021/2021-分布式/8.分布式幂等设计.md",
    "工作学习/面试总结/2021/2021-分布式/9.单点登入.md",
    "工作学习/面试总结/2021/2021-多线程/2.手写阻塞队列.md",
    "工作学习/面试总结/2021/2021-多线程/3.生产者消费者模型.md",
    "工作学习/面试总结/2021/2021-服务端推送/常见服务端推送技术介绍.md",
    "工作学习/面试总结/2021/2021-集合框架/1.hashmap.md",
    "工作学习/面试总结/2021/2024-云原生/docker/可视化工具/Portainer/无标题笔记(1).md",
    "工作学习/面试总结/2021/2024-框架/SpringBoot3/Redssion/spring cache/分布式缓存封装案例(函数式).md",
    "工作学习/面试总结/2021/2024-框架/SpringBoot3/Redssion/spring cache/分布式缓存封装案例(注解式).md",
    "工作学习/面试总结/2021/2024-面试/面试记录/2024/18.得物/【面试复盘】得物 2024年11月6日.md",
    "工作学习/职业生涯/破局计划/2025/2025-副业/【重要】测试区/哥飞/AI 员工/员工名册/AI漫剧&短剧/Toonflow漫剧流水线.md",
    "工作学习/职业生涯/破局计划/2025/2025-副业/【重要】测试区/哥飞/AI 员工/员工名册/Claude/案例/开源项目.md",
    "工作学习/职业生涯/破局计划/2025/2025-副业/【重要】测试区/哥飞/AI 员工/员工名册/OpenClaw/实现原理/OpenClaw实现原理.md",
    "工作学习/职业生涯/破局计划/2025/2025-副业/【重要】测试区/哥飞/英文SEO年终分享学习笔记②：90%的技能会归零，但这10%会放大千倍.md",
    "工作学习/职业生涯/破局计划/2025/2025-副业/六、任务类/无人货柜审核员.md",
    "工作学习/职业生涯/破局计划/AI应用开发/RPA/AI+RPA/实战/我的 RPA 工具/小红书/小红书关键词评论区截流.md",
}
# ─────────────────────────────────────────────────────────────────────────────


def parse_args():
    parser = argparse.ArgumentParser(description="同步后清理：删除 .note 空文件和 0B 非占位 .md")
    parser.add_argument(
        "--dir",
        default=os.getenv("LOCAL_DIR"),
        metavar="PATH",
        help="笔记目录路径（默认读取 .env 中的 LOCAL_DIR）",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只列出要删除的文件，不实际删除",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    vault_dir = args.dir
    dry_run = args.dry_run

    if not vault_dir:
        sys.exit("错误：请通过 --dir 参数或 .env 中的 LOCAL_DIR 指定笔记目录")
    if not os.path.isdir(vault_dir):
        sys.exit(f"错误：目录不存在: {vault_dir}")

    mode = "[DRY-RUN] " if dry_run else ""
    print(f"{mode}清理目录: {vault_dir}\n")

    deleted_note = []
    deleted_empty = []
    kept_placeholder = []

    for root, dirs, files in os.walk(vault_dir):
        dirs[:] = [d for d in dirs if not d.startswith('.')]
        for fname in files:
            fpath = os.path.join(root, fname)
            rel = os.path.relpath(fpath, vault_dir)

            # 规则 1：删除所有 .note 文件
            if fname.endswith('.note'):
                if not dry_run:
                    os.remove(fpath)
                deleted_note.append(rel)

            # 规则 2：删除 0B .md 文件（占位文档除外）
            elif fname.endswith('.md') and os.path.getsize(fpath) == 0:
                # 路径统一用 / 分隔符做匹配
                rel_unix = rel.replace(os.sep, '/')
                if rel_unix in KEEP_PLACEHOLDERS:
                    kept_placeholder.append(rel)
                else:
                    if not dry_run:
                        os.remove(fpath)
                    deleted_empty.append(rel)

    # 输出报告
    total = len(deleted_note) + len(deleted_empty)
    action = "将删除" if dry_run else "已删除"

    print(f"{'='*55}")
    print(f"{mode}清理完成")
    print(f"  {action} .note 文件:     {len(deleted_note):>4} 个")
    print(f"  {action} 0B .md 文件:    {len(deleted_empty):>4} 个")
    print(f"  保留占位文档:          {len(kept_placeholder):>4} 个")
    print(f"  合计{action}:           {total:>4} 个")
    print(f"{'='*55}")

    if deleted_note:
        print(f"\n.note 文件（{len(deleted_note)} 个）：")
        for f in sorted(deleted_note):
            print(f"  {f}")

    if deleted_empty:
        print(f"\n0B .md 文件（{len(deleted_empty)} 个）：")
        for f in sorted(deleted_empty):
            print(f"  {f}")

    if kept_placeholder:
        print(f"\n保留的占位文档（{len(kept_placeholder)} 个）：")
        for f in sorted(kept_placeholder):
            print(f"  ✓ {f}")


if __name__ == "__main__":
    main()
