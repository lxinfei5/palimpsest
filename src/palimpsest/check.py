"""Consistency checks: evidence verification, name drift, open threads, stale states."""

from __future__ import annotations

import argparse
import re
from dataclasses import dataclass, field
from pathlib import Path

from palimpsest.books import load_yaml, require_book
from palimpsest.canon import (
    load_all_lore,
    load_character_states,
    load_characters,
    load_divergence,
    load_effective_characters,
    load_effective_lore,
    load_extras,
    load_open_threads,
    resolve_upstream_books,
)
from palimpsest.chapters import (
    chapter_sort_key,
    display_relpath,
    normalize_chapter_id,
    strip_front_matter,
)
from palimpsest.paths import find_root
from palimpsest.volumes import discover_volumes, list_md_chapters

DEFAULT_THREAD_WINDOW = 3

# Classic 百家姓 (simplified) plus common compound surnames.
_SURNAMES_TEXT = (
    "赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦尤许何吕施张孔曹严华金魏陶姜"
    "戚谢邹喻柏水窦章云苏潘葛奚范彭郎鲁韦昌马苗凤花方俞任袁柳酆鲍史唐"
    "费廉岑薛雷贺倪汤滕殷罗毕郝邬安常乐于时傅皮卞齐康伍余元卜顾孟平黄"
    "和穆萧尹姚邵湛汪祁毛禹狄米贝明臧计伏成戴谈宋茅庞熊纪舒屈项祝董梁"
    "杜阮蓝闵席季麻强贾路娄危江童颜郭梅盛林刁钟徐邱骆高夏蔡田樊胡凌霍"
    "虞万支柯昝管卢莫经房裘缪干解应宗丁宣贲邓郁单杭洪包诸左石崔吉钮龚"
    "程嵇邢滑裴陆荣翁荀羊於惠甄曲家封芮羿储靳汲邴糜松井段富巫乌焦巴弓"
    "牧隗山谷车侯宓蓬全郗班仰秋仲伊宫宁仇栾暴甘钭厉戎祖武符刘景詹束龙"
    "叶幸司韶郜黎蓟薄印宿白怀蒲邰从鄂索咸籍赖卓蔺屠蒙池乔阴胥能苍双"
    "闻莘党翟谭贡劳逄姬申扶堵冉宰郦雍郤璩桑桂濮牛寿通边扈燕冀郏浦尚农"
    "温别庄晏柴瞿阎充慕连茹习宦艾鱼容向古易慎戈廖庾终暨居衡步都耿满弘"
    "匡国文寇广禄阙东欧殳沃利蔚越夔隆师巩厍聂晁勾敖融冷訾辛阚那简饶空"
    "曾毋沙乜养鞠须丰巢关蒯相查后荆红游竺权逯盖益桓公晋楚闫法汝鄢涂钦"
    "岳帅缑亢况郈有琴商牟佘佴伯赏墨哈谯笪年爱阳佟第五言福鹿"
)
SINGLE_SURNAMES = frozenset(_SURNAMES_TEXT)
COMPOUND_SURNAMES = frozenset(
    {
        "万俟", "司马", "上官", "欧阳", "夏侯", "诸葛", "闻人", "东方",
        "赫连", "皇甫", "尉迟", "公羊", "澹台", "公冶", "宗政", "濮阳",
        "淳于", "单于", "太叔", "申屠", "公孙", "仲孙", "轩辕", "令狐",
        "钟离", "宇文", "长孙", "慕容", "司徒", "司空", "司寇", "子车",
        "颛孙", "端木", "巫马", "公西", "漆雕", "乐正", "壤驷", "公良",
        "拓跋", "夹谷", "宰父", "谷梁", "段干", "百里", "东郭", "南门",
        "呼延", "羊舌", "微生", "梁丘", "左丘", "东门", "西门", "南宫",
        "独孤", "太史", "南荣", "亓官", "第五",
    }
)

_FORBIDDEN_GIVEN = frozenset(
    "的了着过在是有和与把被从到也就都还又很不没得地而或及等"
    "这那什么么上下里外中前后边间处内"
    "出发入开关来去起回"
    "走跑站坐看望听想说问道答喊叫笑哭跪"
    "吗呢吧啊呀哇"
    "才并却既"
)

# Common non-person 2-char prefixes/compounds that begin with a surname character.
_NOUN_PREFIXES = frozenset(
    {
        "朱砂", "白线", "白天", "白日", "白盐", "白玉", "白银", "白雾",
        "石头", "石阶", "石级", "石桥", "石板", "石像", "石碑", "石墙",
        "门口", "门前", "门外", "门槛", "门开", "门关", "门缝", "门框",
        "黄金", "黄昏", "黄土", "黄铜", "青山", "青石", "青铜", "青花",
        "清水", "清风", "清茶", "长江", "江南", "长明", "长廊", "长桌",
        "风雨", "风声", "风浪", "风帆", "山水", "水流", "水线", "水雾",
        "马车", "马匹", "金光", "金线", "木头", "木门", "木箱", "木船",
        "客房", "堆房", "海水", "海图", "海雾", "海风", "明月", "明天",
        "明日", "黑夜", "黑漆", "红木", "红灯", "红砖", "古铜", "玻璃",
        "琉璃", "珊瑚", "玛瑙", "翡翠", "珍珠", "琥珀", "月光", "日光",
        "灯光", "星光", "火光", "晨光", "暮色", "夜色", "天色", "脸色",
        "鱼筐", "干鱼", "煎鱼", "渡船", "货箱", "炭笔", "铁环", "断绳",
        "碎瓷", "瓷片", "铃绳", "潮线", "潮水", "沙脊", "岬角", "码头",
        "花瓣", "花香", "梅花", "桃花", "荷花", "桂花", "菊花", "兰花",
        "玉兰", "牡丹", "海棠", "茉莉", "玫瑰", "松柏", "杨柳", "梧桐",
        "银杏", "水仙", "丁香", "紫藤", "石榴", "胡桃", "橄榄", "罗汉",
        "菩萨", "金刚", "太极", "八卦", "阴阳", "五行", "乾坤", "天地",
        "春夏", "秋冬", "东西", "南北", "左右", "内外",
    }
)

# Unambiguous object/place/food/structure suffixes that almost never end a personal name.
_NOUN_SUFFIXES = frozenset(
    "器馆店铺坊厂局署厅部会社团室房楼阁亭台桥街巷村镇县省"
    "锅碗盆桶箱柜桌椅床门窗墙砖瓦泥粥饼面菜汤灯烛炉瓶罐袋盒篮筐"
    "船车塔寺庙庵宫院棚"
)

# Common 3-char non-person phrases/objects that happen to start with a surname.
_COMMON_NON_NAMES = frozenset(
    {
        "白玉兰", "青铜器", "明月光", "长明灯", "玻璃瓶", "石头路", "青花瓷",
        "铁链子", "木头人", "红灯笼", "黑漆漆", "白茫茫", "水淋淋", "金灿灿",
        "红彤彤", "蓝汪汪", "黄澄澄", "雾蒙蒙", "冷冰冰", "热腾腾", "干巴巴",
        "湿漉漉", "亮晶晶", "暗沉沉", "沉甸甸", "轻飘飘", "空荡荡", "静悄悄",
        "高粱酒", "女儿红", "龙井茶", "碧螺春", "普洱茶", "花雕酒", "状元红",
        "罗盘针", "指南针", "望远镜", "留声机", "发报机", "煤油灯", "马灯罩",
        "青石板", "石板路", "独木桥", "吊脚楼", "四合院", "大杂院", "城隍庙",
        "土地庙", "龙王庙", "妈祖庙", "观音庙", "将军府", "衙门口", "码头边",
    }
)

_NAME_NEXT = frozenset(
    "说问道答喊叫笑哭走跑站坐看望听想拿举伸收回点摇跪跟把将被给对向往从在"
    "和与同的了着过叔伯爷姐哥妹婆奶公"
)
_NAME_PREV = frozenset("叫姓是见与和跟同对把被给为有")

_THREAD_STOP = frozenset(
    {
        "是否", "存在", "稳定", "那个", "某个", "一次", "上次", "那次",
        "不愿", "说出", "拒绝", "说明", "证实", "可见", "结尾", "强调",
        "暂时", "透露", "记得", "笔记", "以及", "或者", "但是", "如果",
        "因为", "所以", "这个", "我们", "他们", "什么", "没有", "不是",
        "还是", "已经", "可以", "一个", "一种", "关于", "之后", "之前",
        "时候", "地方", "东西", "问题", "情况", "只是", "先走", "哪一次",
        "守灯人", "不愿说",
    }
)

_RE_CJK = re.compile(r"[\u4e00-\u9fff]")
_RE_CJK_RUN = re.compile(r"[\u4e00-\u9fff]+")
_RE_CJK_TOKEN = re.compile(r"[\u4e00-\u9fff]{2,4}")
_RE_THREAD_SPLIT = re.compile(
    r"[^\u4e00-\u9fff]+|[的了着过在是有和与把被从到也就都还又很不没得地而或及等这那什么么个某只些每各其之于以]+"
)
_RE_LATIN_NAME = re.compile(r"\b[A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,})+\b")
_RE_QUOTED = re.compile(r"「([^」]{2,24})」|“([^”]{2,24})”|\"([^\"]{2,24})\"")
_RE_ELLIPSIS = re.compile(r"…+|\.{3,}")
_RE_WS = re.compile(r"\s+")


@dataclass
class CheckReport:
    book_id: str
    volume: str | None = None
    allowlist_size: int = 0
    chapters_scanned: int = 0
    latest_chapter: str | None = None
    thread_chapter: str | None = None
    thread_window: int = DEFAULT_THREAD_WINDOW
    as_of_chapter: str | None = None
    threads_checked: int = 0
    evidence_checked: int = 0
    evidence_verified: int = 0
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def register_cli(subparsers) -> None:
    parser = subparsers.add_parser(
        "check",
        help="consistency checks: evidence verification, name drift, open threads, stale states",
    )
    parser.add_argument("book_id", help="book sandbox id, e.g. harbor-bell")
    parser.add_argument(
        "--volume",
        help="limit scan to a volume id (e.g. continue); default: all volumes",
    )
    parser.add_argument(
        "--thread-window",
        type=int,
        default=DEFAULT_THREAD_WINDOW,
        help="recent chapters window for open-threads check (default: 3)",
    )
    parser.set_defaults(func=cmd_check)


def cmd_check(args: argparse.Namespace) -> int:
    root = find_root(getattr(args, "root", None))
    book = require_book(root, args.book_id)
    report = check_book(
        book,
        args.book_id,
        volume=getattr(args, "volume", None),
        thread_window=max(1, int(getattr(args, "thread_window", DEFAULT_THREAD_WINDOW))),
    )
    print(format_report(report))
    return 1 if report.errors else 0


def check_book(
    book: Path,
    book_id: str,
    volume: str | None = None,
    *,
    thread_window: int = DEFAULT_THREAD_WINDOW,
) -> CheckReport:
    report = CheckReport(book_id=book_id, volume=volume, thread_window=max(1, thread_window))
    volumes = discover_volumes(book, book_id)
    scoped = _volumes_for_scan(volumes, volume)
    char_names, lore_names, ignore_names = _collect_name_sets(book)
    allow = char_names | lore_names | ignore_names
    report.allowlist_size = len(allow)

    _check_evidence(report, book, volumes)
    _check_name_drift(report, book, scoped, allow)
    _check_open_threads(report, book, scoped, volume, lore_names, char_names)
    _check_stale_states(report, book, scoped, volume)
    return report


def format_report(report: CheckReport) -> str:
    scope = report.volume or "all"
    lines = [f"check {report.book_id} {scope}"]
    ev_errs = [e for e in report.errors if e.startswith("evidence:")]
    ev_warns = [w for w in report.warnings if w.startswith("evidence:")]
    name_errs = [e for e in report.errors if e.startswith("name-drift")]
    thread_warns = [w for w in report.warnings if w.startswith("open-threads")]
    stale_warns = [w for w in report.warnings if w.startswith("stale-states")]
    known_err = set(ev_errs) | set(name_errs)
    known_warn = set(ev_warns) | set(thread_warns) | set(stale_warns)
    other_err = [e for e in report.errors if e not in known_err]
    other_warn = [w for w in report.warnings if w not in known_warn]

    if ev_errs:
        lines.append(f"  evidence: FAIL ({report.evidence_verified}/{report.evidence_checked} verified)")
        for item in ev_errs:
            lines.append(f"    error: {item}")
        for item in ev_warns:
            lines.append(f"    warning: {item}")
    elif ev_warns:
        lines.append(f"  evidence: warning ({report.evidence_verified}/{report.evidence_checked} verified)")
        for item in ev_warns:
            lines.append(f"    warning: {item}")
    else:
        lines.append(f"  evidence: ok ({report.evidence_verified}/{report.evidence_checked} verified)")

    if name_errs:
        lines.append("  name-drift: FAIL")
        for item in name_errs:
            lines.append(f"    error: {item}")
    else:
        lines.append(
            f"  name-drift: ok ({report.chapters_scanned} chapter(s), "
            f"{report.allowlist_size} allowlisted names)"
        )

    if thread_warns:
        lines.append("  open-threads: warning")
        for item in thread_warns:
            lines.append(f"    warning: {item}")
    else:
        where = report.thread_chapter or "n/a"
        lines.append(
            f"  open-threads: ok ({report.threads_checked} must-keep, "
            f"window {report.thread_window}, latest {where})"
        )

    if stale_warns:
        lines.append("  stale-states: warning")
        for item in stale_warns:
            lines.append(f"    warning: {item}")
    elif report.as_of_chapter:
        latest = report.latest_chapter or "n/a"
        lines.append(f"  stale-states: ok (as_of_chapter={report.as_of_chapter}, latest {latest})")
    else:
        lines.append("  stale-states: ok (no as_of_chapter)")

    for item in other_err:
        lines.append(f"  error: {item}")
    for item in other_warn:
        lines.append(f"  warning: {item}")

    lines.append("check: ok" if report.ok else "check: FAIL")
    return "\n".join(lines)


def _expand_given_names(names: set[str]) -> set[str]:
    expanded = set(names)
    for name in names:
        if not re.fullmatch(r"[\u4e00-\u9fff]{3,4}", name):
            continue
        if name[:2] in COMPOUND_SURNAMES and len(name) > 2:
            _add_name(expanded, name[2:])
        elif name[0] in SINGLE_SURNAMES:
            _add_name(expanded, name[1:])
    return {n for n in expanded if n}


def _collect_name_sets(book: Path) -> tuple[set[str], set[str], set[str]]:
    char_names: set[str] = set()
    lore_names: set[str] = set()
    ignore_names: set[str] = set()

    for card in load_effective_characters(book, include_refs=True):
        _add_name(char_names, card.get("name"))
        _add_name(char_names, card.get("aliases"))

    # Also read _index.yaml aliases as safety fallback if a partial fixture has no cards.
    index = load_yaml(book / "02_canon" / "characters" / "_index.yaml")
    for row in index.get("characters") or []:
        if isinstance(row, dict):
            _add_name(char_names, row.get("name"))
            _add_name(char_names, row.get("aliases"))

    for extra in load_extras(book):
        _add_name(char_names, extra.get("name"))
        _add_name(char_names, extra.get("aliases"))

    for _ref_id, ref_path in resolve_upstream_books(book):
        for extra in load_extras(ref_path):
            _add_name(char_names, extra.get("name"))
            _add_name(char_names, extra.get("aliases"))

    for cards in load_effective_lore(book, include_refs=True).values():
        for card in cards:
            _add_name(lore_names, card.get("name"))
            _add_name(lore_names, card.get("aliases"))
            _add_name(lore_names, card.get("title"))

    div = load_divergence(book)
    _add_name(char_names, div.get("oc_roster"))

    meta = load_yaml(book / "00_meta" / "book.yaml")
    check_cfg = meta.get("check") if isinstance(meta.get("check"), dict) else {}
    _add_name(ignore_names, check_cfg.get("ignore_names"))
    ignore_doc = load_yaml(book / "03_continuity" / "check_ignore.yaml")
    _add_name(ignore_names, ignore_doc.get("ignore_names"))

    return _expand_given_names(char_names), _expand_given_names(lore_names), ignore_names


def collect_allowlist(book: Path) -> set[str]:
    char_names, lore_names, ignore_names = _collect_name_sets(book)
    return char_names | lore_names | ignore_names


_RE_CHAPTER_ORDINAL = re.compile(r"^第[零一二三四五六七八九十百千两]+[章回节卷幕篇部话]$")


def is_person_like_name(token: str) -> bool:
    """True for a conservative person-name candidate (CJK 3–4 or Latin First Last)."""
    text = token.strip()
    if not text:
        return False
    if _RE_LATIN_NAME.fullmatch(text):
        return True
    if not re.fullmatch(r"[\u4e00-\u9fff]{2,4}", text):
        return False
    if _RE_CHAPTER_ORDINAL.fullmatch(text):
        return False
    if text in _COMMON_NON_NAMES:
        return False
    if text[:2] in _NOUN_PREFIXES or text[-2:] in _NOUN_PREFIXES:
        return False
    if text[-1] in _NOUN_SUFFIXES:
        return False
    if text.startswith("阿") and 2 <= len(text) <= 3:
        return not _has_forbidden_given(text[1:])
    if len(text) == 4 and text[:2] in COMPOUND_SURNAMES:
        return not _has_forbidden_given(text[2:])
    if len(text) == 3 and text[:2] in COMPOUND_SURNAMES:
        return not _has_forbidden_given(text[2:])
    if len(text) == 3 and text[0] in SINGLE_SURNAMES:
        return not _has_forbidden_given(text[1:])
    return False


def find_unknown_person_names(text: str, allow: set[str]) -> list[str]:
    """Return unknown person-like tokens (full CJK names and Latin First Last)."""
    masked = _mask_allowlist(text, allow)
    found: list[str] = []
    seen: set[str] = set()

    def remember(token: str) -> None:
        if token in seen or token in allow:
            return
        seen.add(token)
        found.append(token)

    for match in _RE_CJK_RUN.finditer(masked):
        run = match.group()
        start = match.start()
        if 3 <= len(run) <= 4 and _is_flaggable_cjk_name(run):
            remember(run)
            continue
        index = 0
        while index < len(run):
            hit = False
            for length in (4, 3):
                if index + length > len(run):
                    continue
                token = run[index : index + length]
                if not _is_flaggable_cjk_name(token):
                    continue
                prev = masked[start + index - 1] if start + index else ""
                nxt = masked[start + index + length] if start + index + length < len(masked) else ""
                if _has_name_context(prev, nxt):
                    remember(token)
                    index += length
                    hit = True
                    break
            if not hit:
                index += 1

    allow_l = {item.lower() for item in allow}
    for match in _RE_LATIN_NAME.finditer(masked):
        token = match.group()
        if token.lower() not in allow_l:
            remember(token)
    return found


def thread_keywords(
    title: str,
    summary: str,
    lore_allow: set[str],
    *,
    explicit_keywords: list[str] | None = None,
    exclude_names: set[str] | None = None,
) -> list[str]:
    """Extract thread-specific keywords, excluding protagonist/character names to prevent false passes."""
    excluded = exclude_names or set()
    keys: list[str] = []

    for kw in explicit_keywords or []:
        text = str(kw).strip()
        if text:
            keys.append(text)

    blob = f"{title or ''} {summary or ''}".strip()
    if not blob:
        return keys

    for match in _RE_QUOTED.finditer(blob):
        quoted = next((g for g in match.groups() if g), "").strip()
        if quoted and quoted not in _THREAD_STOP and quoted not in excluded:
            keys.append(quoted)

    # Mask character names from the text before extracting general CJK tokens.
    cleaned = _mask_allowlist(blob, excluded) if excluded else blob

    for name in sorted(lore_allow, key=len, reverse=True):
        if len(name) >= 2 and name in cleaned and name not in excluded:
            keys.append(name)

    for seg in _RE_THREAD_SPLIT.split(cleaned):
        seg = seg.strip()
        if len(seg) < 2:
            continue
        if len(seg) <= 4:
            if seg not in _THREAD_STOP and seg[:2] not in _THREAD_STOP and seg not in excluded:
                if not (_has_forbidden_given(seg) and seg not in lore_allow):
                    keys.append(seg)
            continue
        for match in _RE_CJK_TOKEN.finditer(seg):
            token = match.group()
            if token in _THREAD_STOP or token[:2] in _THREAD_STOP or token in excluded:
                continue
            if _has_forbidden_given(token) and token not in lore_allow:
                continue
            keys.append(token)
        # Also retain the trailing 2-char noun head of longer phrases (e.g. 「不愿说出的名字」 -> 「名字」).
        tail = seg[-2:]
        if tail not in _THREAD_STOP and tail not in excluded and not _has_forbidden_given(tail):
            keys.append(tail)

    # Fallback: if stripping character names left zero keywords at all, allow them.
    if not keys and excluded:
        for name in sorted(excluded, key=len, reverse=True):
            if len(name) >= 2 and name in blob:
                keys.append(name)

    uniq: list[str] = []
    seen: set[str] = set()
    for key in sorted(keys, key=len, reverse=True):
        if key in seen:
            continue
        seen.add(key)
        uniq.append(key)
    return uniq


def quote_matches_text(quote: str, source_text: str) -> bool:
    """Verify a quote (supporting …… / ... ellipses) appears in order in source_text."""
    norm_source = _RE_WS.sub("", source_text)
    fragments = [
        _RE_WS.sub("", frag)
        for frag in _RE_ELLIPSIS.split(quote.strip())
        if _RE_WS.sub("", frag)
    ]
    if not fragments:
        return False
    pos = 0
    for frag in fragments:
        idx = norm_source.find(frag, pos)
        if idx < 0:
            return False
        pos = idx + len(frag)
    return True


def _build_source_index(book: Path, volumes: list[dict]) -> dict[str, list[str]]:
    index: dict[str, list[str]] = {}

    def add(key: str, text: str) -> None:
        if not key:
            return
        index.setdefault(key.lower(), []).append(text)

    for vol in volumes:
        vol_id = str(vol.get("id") or "").lower()
        for path in vol.get("chapters") or []:
            body = strip_front_matter(path.read_text(encoding="utf-8", errors="replace"))
            cid = normalize_chapter_id(path.name)
            add(cid, body)
            add(path.stem.lower(), body)
            if vol_id:
                add(f"{vol_id}/{cid}", body)

    norm_chaps = book / "01_sources" / "normalized" / "chapters"
    for path in list_md_chapters(norm_chaps):
        body = strip_front_matter(path.read_text(encoding="utf-8", errors="replace"))
        add(normalize_chapter_id(path.name), body)

    full = book / "01_sources" / "normalized" / "full.md"
    if full.is_file():
        body = full.read_text(encoding="utf-8", errors="replace")
        add("full.md", body)
        add("full", body)

    research_dir = book / "01_sources" / "research"
    if research_dir.is_dir():
        for path in sorted(research_dir.glob("*.md")):
            if path.name.lower().startswith("readme"):
                continue
            body = strip_front_matter(path.read_text(encoding="utf-8", errors="replace"))
            add(f"research/{path.stem}", body)
            add(f"01_sources/research/{path.name}", body)

    # Index read-only upstream books declared in canon_refs as `<ref-book>/<chapter>`
    for ref_id, ref_path in resolve_upstream_books(book):
        ref_vols = discover_volumes(ref_path, ref_id)
        for rvol in ref_vols:
            for path in rvol.get("chapters") or []:
                body = strip_front_matter(path.read_text(encoding="utf-8", errors="replace"))
                cid = normalize_chapter_id(path.name)
                add(f"{ref_id}/{cid}", body)
                add(f"{ref_id}/{path.stem.lower()}", body)
        ref_full = ref_path / "01_sources" / "normalized" / "full.md"
        if ref_full.is_file():
            add(f"{ref_id}/full.md", ref_full.read_text(encoding="utf-8", errors="replace"))
            add(f"{ref_id}/full", ref_full.read_text(encoding="utf-8", errors="replace"))

    return index


def _resolve_ref_texts(ref: str, source_index: dict[str, list[str]]) -> list[str]:
    raw = ref.strip().lower()
    if not raw:
        return []
    if raw in source_index:
        return source_index[raw]
    if "/" in raw:
        vol, chap = raw.split("/", 1)
        key = f"{vol}/{normalize_chapter_id(chap)}"
        if key in source_index:
            return source_index[key]
    norm = normalize_chapter_id(raw)
    if norm in source_index:
        return source_index[norm]
    return []


def _check_evidence(report: CheckReport, book: Path, volumes: list[dict]) -> None:
    source_index = _build_source_index(book, volumes)
    all_cards: list[dict] = list(load_characters(book))
    for cards in load_all_lore(book).values():
        all_cards.extend(cards)

    for card in all_cards:
        cpath = card.get("_path")
        rel = display_relpath(cpath, book) if isinstance(cpath, Path) else str(card.get("id") or "?")
        ev_list = card.get("evidence") or []
        if not ev_list:
            if not _truthy(card.get("inferred")):
                report.warnings.append(
                    f"evidence: {rel} has no evidence citations (add evidence or mark inferred: true)"
                )
        elif isinstance(ev_list, list):
            for ev in ev_list:
                if not isinstance(ev, dict):
                    continue
                report.evidence_checked += 1
                ref = str(ev.get("ref") or "").strip()
                quote = str(ev.get("quote") or "").strip()
                if not ref:
                    report.errors.append(f"evidence: {rel} has citation with empty ref")
                    continue
                targets = _resolve_ref_texts(ref, source_index)
                if not targets:
                    report.errors.append(f"evidence: {rel} ref '{ref}' does not match any chapter or source")
                    continue
                if not quote:
                    report.warnings.append(f"evidence: {rel} ref '{ref}' is missing quote")
                    continue
                if any(quote_matches_text(quote, text) for text in targets):
                    report.evidence_verified += 1
                else:
                    preview = quote if len(quote) <= 40 else quote[:37] + "..."
                    report.errors.append(
                        f"evidence: {rel} quote not found in {ref}: 「{preview}」"
                    )

        # Also verify character voice_samples (warning-only on drift).
        for sample in card.get("voice_samples") or []:
            if not isinstance(sample, dict):
                continue
            ref = str(sample.get("ref") or "").strip()
            quote = str(sample.get("quote") or "").strip()
            if not ref or not quote:
                continue
            targets = _resolve_ref_texts(ref, source_index)
            if not targets or not any(quote_matches_text(quote, text) for text in targets):
                preview = quote if len(quote) <= 36 else quote[:33] + "..."
                report.warnings.append(
                    f"evidence: {rel} voice_sample not found in {ref}: 「{preview}」"
                )

    # Also verify optional evidence citations inside 02_canon/divergence.yaml overrides
    div = load_divergence(book)
    for idx, row in enumerate(div.get("overrides") or [], start=1):
        if not isinstance(row, dict):
            continue
        for ev in row.get("evidence") or []:
            if not isinstance(ev, dict):
                continue
            report.evidence_checked += 1
            ref = str(ev.get("ref") or "").strip()
            quote = str(ev.get("quote") or "").strip()
            label = f"02_canon/divergence.yaml#overrides[{idx}]"
            if not ref:
                report.errors.append(f"evidence: {label} has citation with empty ref")
                continue
            targets = _resolve_ref_texts(ref, source_index)
            if not targets:
                report.errors.append(f"evidence: {label} ref '{ref}' does not match any chapter or source")
                continue
            if not quote:
                report.warnings.append(f"evidence: {label} ref '{ref}' is missing quote")
                continue
            if any(quote_matches_text(quote, text) for text in targets):
                report.evidence_verified += 1
            else:
                preview = quote if len(quote) <= 40 else quote[:37] + "..."
                report.errors.append(
                    f"evidence: {label} quote not found in {ref}: 「{preview}」"
                )


def _check_name_drift(
    report: CheckReport,
    book: Path,
    volumes: list[dict],
    allow: set[str],
) -> None:
    for vol in volumes:
        for path in vol.get("chapters") or []:
            report.chapters_scanned += 1
            body = strip_front_matter(path.read_text(encoding="utf-8", errors="replace"))
            for name in find_unknown_person_names(body, allow):
                rel = display_relpath(path, book, report.book_id)
                report.errors.append(f"name-drift: unknown person-like name 「{name}」 in {rel}")


def _check_open_threads(
    report: CheckReport,
    book: Path,
    scoped_volumes: list[dict],
    volume: str | None,
    lore_names: set[str],
    char_names: set[str],
) -> None:
    data, _path = load_open_threads(book, volume=volume)
    threads = [row for row in (data.get("threads") or []) if isinstance(row, dict)]
    must = [
        row
        for row in threads
        if _truthy(row.get("must_keep_on_continue")) and str(row.get("status") or "").lower() == "open"
    ]
    report.threads_checked = len(must)
    if not must:
        return

    chapters = _ordered_chapters(scoped_volumes)
    if not chapters:
        report.warnings.append("open-threads: no chapter available to scan for must-keep threads")
        return

    window_chapters = chapters[-report.thread_window :]
    latest_path = window_chapters[-1]
    report.thread_chapter = normalize_chapter_id(latest_path.name)
    combined_text = "\n".join(
        strip_front_matter(p.read_text(encoding="utf-8", errors="replace"))
        for p in window_chapters
    )
    window_desc = (
        display_relpath(latest_path, book, report.book_id)
        if len(window_chapters) == 1
        else f"last {len(window_chapters)} chapters ending at {display_relpath(latest_path, book, report.book_id)}"
    )

    for row in must:
        tid = str(row.get("id") or "?").strip() or "?"
        title = str(row.get("title") or tid).strip()
        summary = str(row.get("summary") or "")
        explicit = row.get("keywords") if isinstance(row.get("keywords"), list) else None
        keywords = thread_keywords(
            title,
            summary,
            lore_names,
            explicit_keywords=explicit,
            exclude_names=char_names,
        )
        if keywords and any(key in combined_text for key in keywords):
            continue
        report.warnings.append(
            f"open-threads: {tid} 「{title}」 not mentioned in {window_desc}"
        )


def _check_stale_states(
    report: CheckReport,
    book: Path,
    volumes: list[dict],
    volume: str | None,
) -> None:
    data, _path = load_character_states(book, volume=volume)
    as_of = data.get("as_of_chapter")
    if as_of:
        report.as_of_chapter = str(as_of).strip()
    state_volumes = volumes if volume else [v for v in volumes if str(v.get("kind") or "") != "dialogue"]
    chapters = _ordered_chapters(state_volumes)
    if not chapters:
        return
    latest_id = normalize_chapter_id(chapters[-1].name)
    report.latest_chapter = latest_id
    if not report.as_of_chapter:
        return
    if chapter_sort_key(report.as_of_chapter) < chapter_sort_key(latest_id):
        report.warnings.append(
            f"stale-states: as_of_chapter={report.as_of_chapter} is behind latest {latest_id}"
        )


def _volumes_for_scan(volumes: list[dict], volume_id: str | None) -> list[dict]:
    if not volume_id:
        return list(volumes)
    picked = [vol for vol in volumes if str(vol.get("id")) == volume_id]
    if not picked:
        raise ValueError(f"volume not found: {volume_id}")
    return picked


def _ordered_chapters(volumes: list[dict]) -> list[Path]:
    chapters: list[Path] = []
    for vol in volumes:
        chapters.extend(vol.get("chapters") or [])
    chapters.sort(key=lambda p: chapter_sort_key(p.name))
    return chapters


def _add_name(names: set[str], value: object) -> None:
    if value is None:
        return
    if isinstance(value, (list, tuple, set)):
        for item in value:
            _add_name(names, item)
        return
    text = str(value).strip()
    if text:
        names.add(text)


def _has_forbidden_given(given: str) -> bool:
    return any(ch in _FORBIDDEN_GIVEN for ch in given)


def _is_flaggable_cjk_name(token: str) -> bool:
    if len(token) < 3 or len(token) > 4:
        return False
    return is_person_like_name(token)


def _has_name_context(prev: str, nxt: str) -> bool:
    if not prev or not _RE_CJK.match(prev) or prev in _NAME_PREV:
        if not nxt or not _RE_CJK.match(nxt) or nxt in _NAME_NEXT:
            return True
    return False


def _mask_allowlist(text: str, allow: set[str]) -> str:
    masked = text
    for name in sorted(allow, key=len, reverse=True):
        if name:
            masked = masked.replace(name, " " * len(name))
    return masked


def _truthy(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in {"1", "true", "yes", "y"}
