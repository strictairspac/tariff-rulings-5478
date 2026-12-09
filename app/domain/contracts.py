PROFILE = {
    "title": "泊符归类·双语裁定检索",
    "summary": "泊符贸易档案组按辖区、申报日和术语检索归类裁定。英文品名和中文登记语汇映射到同组概念，旧版、废止和归类号变动都有出处。演示使用虚构辖区和内部归类号。",
    "direction": "跨语言检索与生效区间过滤",
    "object": "双语货物描述、辖区裁定及其有效期",
    "outcome": "截至申报日仍可引用的辖区裁定卡，附双语命中和条款出处",
    "workflow": [
        "08:30 录入北岸与南岸档案处发布的模拟裁定号。",
        "08:50 报关助理用 cable reel 查找线缆绕线盘裁定。",
        "09:00 将塑料轴体与空卷盘分组匹配，避免把带电线的产品混入。",
        "09:15 在审日期切到新版本生效前，核对旧裁定引用。",
        "09:30 术语员核对双语词组，阻断同时指向多组的草案。",
        "09:45 撤回一项已归档裁定，保留历史查找和当日失效线索。",
    ],
}

RECORDS = [
    {"id": "NR-041A", "kind": "ruling", "family": "NR-041", "region": "north", "revision": 1,
     "issued": "2026-02-01", "effective": "2026-03-01", "expires": "2026-09-01", "state": "published",
     "labels": {"zh": "空线缆绕线盘", "en": "Empty cable reel"}, "concepts": ["spool", "empty"],
     "catalog_number": "ZX-041", "paragraph": "north-archive:7"},
    {"id": "NR-041B", "kind": "ruling", "family": "NR-041", "region": "north", "revision": 2,
     "issued": "2026-08-22", "effective": "2026-09-01", "expires": None, "state": "published",
     "labels": {"zh": "可回收空线缆绕线盘", "en": "Returnable empty cable reel"},
     "concepts": ["spool", "empty", "returnable"], "catalog_number": "ZX-044", "paragraph": "north-archive:11"},
    {"id": "NR-573", "kind": "ruling", "family": "NR-573", "region": "north", "revision": 1,
     "issued": "2026-04-02", "effective": "2026-04-05", "expires": None, "state": "published",
     "labels": {"zh": "带线绕线卷", "en": "Wound cable spool"}, "concepts": ["spool", "loaded"],
     "catalog_number": "ZX-520", "paragraph": "north-archive:29"},
    {"id": "SR-228", "kind": "ruling", "family": "SR-228", "region": "south", "revision": 1,
     "issued": "2026-02-02", "effective": "2026-02-10", "expires": None, "state": "published",
     "labels": {"zh": "塑料空绕线盘", "en": "Plastic empty cable spool"},
     "concepts": ["spool", "empty", "plastic"], "catalog_number": "SQ-830", "paragraph": "south-archive:34"},
    {"id": "NR-558", "kind": "ruling", "family": "NR-558", "region": "north", "revision": 1,
     "issued": "2026-02-09", "effective": "2026-03-01", "expires": None, "state": "published",
     "labels": {"zh": "塑料框架箱", "en": "Plastic crate"}, "concepts": ["plastic", "crate"],
     "catalog_number": "ZX-830", "paragraph": "north-archive:5"},
]

POLICY = {
    "glossary_version": "terms-12", "regions": ["north", "south"],
    "glossary": {"spool": ["cable reel", "cable spool", "绕线盘", "绕线卷"], "empty": ["empty", "空卷盘", "空置"],
                 "returnable": ["returnable", "可回收"], "loaded": ["wound", "带线"],
                 "plastic": ["plastic", "塑料"], "crate": ["crate", "框架箱"]},
    "incompatible": [["empty", "loaded"]],
}
OTHER_POLICY = {**POLICY, "glossary_version": "terms-13",
                "glossary": {**POLICY["glossary"], "spool": [*POLICY["glossary"]["spool"], "巻線リール"]}}
BASE = {"text": "empty cable reel", "region": "north", "on": "2026-09-03", "language": "zh"}
DEMOS = [(BASE, "NR-041B"), ({**BASE, "text": "空置 绕线盘", "on": "2026-08-31"}, "NR-041A"),
         ({**BASE, "text": "plastic cable spool", "region": "south"}, "SR-228"),
         ({**BASE, "text": "empty wound cable reel"}, None), ({**BASE, "text": "NR-041A"}, None)]

COMMANDS = {"publish_glossary": "校验是否有跨概念冲突，并验证语料演练后切换双语术语版本。",
            "retire_ruling": "按法律生效日登记裁定失效，历史日期的裁定仍可复核。",
            "supersede_ruling": "接替尚未截止的裁定，从新生效日同时切换归类号与引文。"}
PUBLISHER_COMMANDS = tuple(COMMANDS)
