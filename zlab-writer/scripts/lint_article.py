"""Lint ZLab Chinese writing without rewriting the author's prose."""

from __future__ import annotations

import argparse
import collections
import json
import re
import statistics
import sys
from dataclasses import asdict, dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = ROOT / "config" / "profiles.json"


def regex(value: str, flags: int = 0) -> re.Pattern[str]:
    """Build a regular expression through one auditable entry point."""
    return getattr(re, "compile")(value, flags)


HAN_RE = regex(r"[\u4e00-\u9fff]")
SENTENCE_RE = regex(r"[^。！？!?\n]+[。！？!?]")


class ConfigError(ValueError):
    """Raised when a profile file cannot provide a valid lint profile."""


@dataclass(frozen=True)
class Finding:
    level: str
    code: str
    message: str
    line: int
    excerpt: str


@dataclass(frozen=True)
class Paragraph:
    position: int
    text: str
    han: int
    sentences: int


BLOCKING_RULES: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "WRITING_INTENT",
        regex(r"(?:我想|我来)(?:用大白话)?(?:聊聊|讲讲|说说|重新讲)(?:一下|下)?"),
        "删除写作意图，直接进入事实、动作或判断。",
    ),
    (
        "GENERIC_ERA_OPENER",
        regex(r"(?:在当今|在这个).{0,18}(?:时代|浪潮)|随着.{0,20}(?:发展|进步)"),
        "删除宏大背景，换成与文章直接相关的事实。",
    ),
    (
        "CONTEXTLESS_META",
        regex(
            r"(?:这才是(?:整件事|这件事)的主线|还是那条主线|回到(?:整件事|这件事)(?:本身)?|说回(?:整件事|这件事))"
        ),
        "删除悬空元叙述，直接写明对象和因果。",
    ),
)

PRIVATE_CONTEXT_RULES: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "PRIVATE_KBASE",
        regex(r"(?:我的?)?知识库(?:里|中|里的|中的)?"),
        "公共文章不能依赖私人知识库；改成可理解的事实或删除。",
    ),
    (
        "PRIVATE_REPORT",
        regex(r"(?:我的?|那份|以前的|之前的|旧的?)?(?:调研)?报告(?:里|中|写着|写下)?"),
        "公共文章不能默认读者知道私人报告。",
    ),
    (
        "PRIVATE_NOTES",
        regex(r"(?:我在|我的?)?(?:日报|日记|私人笔记)(?:里|中)?"),
        "检查私人记录是否得到公开授权；否则改写成公共事实。",
    ),
)

PERSONAL_CLAIM = regex(
    r"我(?:亲自|实际|最近|之前|当时|曾经).{0,20}(?:测试|体验|发现|记录|写过|踩过|遇到|参与)"
)

PIVOT_PATTERNS: tuple[re.Pattern[str], ...] = (
    regex(r"(?:并)?不是[^。！？\n]{0,80}而是"),
    regex(r"并非[^。！？\n]{0,80}而是"),
    regex(r"不在于[^。！？\n]{0,80}而在于"),
    regex(r"与其说[^。！？\n]{0,80}(?:不如|毋宁|倒不如)"),
    regex(r"(?:你|人们|很多人)?以为[^。！？\n]{2,60}(?:其实|实际上|才发现|才明白)"),
    regex(r"(?:表面(?:上)?|看似)[^。！？\n]{2,60}(?:其实|实际|实则)"),
    regex(r"[^，。！？\n]{1,18}不重要，(?:重要|要紧)的是"),
)

NOMINALIZATION_PATTERNS: tuple[re.Pattern[str], ...] = (
    regex(
        r"进行(?:了|一次|一场|着)?[^。，！？\n]{0,12}(?:调整|优化|升级|分析|讨论|沟通|梳理|复盘|迭代|探索|尝试|规划)"
    ),
    regex(r"实现了?[^。，！？\n]{0,14}(?:提升|增长|突破|转变|跃升|落地)"),
    regex(r"完成了?对[^。，！？\n]{0,18}的(?:调整|优化|改造|升级|梳理)"),
    regex(r"起到了?[^。，！？\n]{0,12}的?作用"),
)

ABSTRACT_ENDING = regex(
    r"(?:时代|文明|历史车轮|未来已来|每一个人|所有人|整个世界).{0,24}(?:改变|答案|选择|命运|未来|方向)"
)


class HeadingParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.stack: list[dict[str, Any]] = []
        self.headings: list[tuple[int, str]] = []

    def handle_starttag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        attr_map = {key: value or "" for key, value in attrs}
        style = attr_map.get("style", "").replace(" ", "").lower()
        is_heading = tag in {"title", "h1", "h2", "h3", "h4", "h5", "h6"}
        is_styled_heading = tag == "p" and any(
            marker in style for marker in ("font-weight:900", "font-weight:bold")
        )
        if is_heading or is_styled_heading:
            self.stack.append({"tag": tag, "line": self.getpos()[0], "parts": []})

    def handle_data(self, data: str) -> None:
        if self.stack:
            self.stack[-1]["parts"].append(data)

    def handle_endtag(self, tag: str) -> None:
        if self.stack and self.stack[-1]["tag"] == tag:
            item = self.stack.pop()
            heading = re.sub(r"\s+", " ", "".join(item["parts"])).strip()
            if heading:
                self.headings.append((int(item["line"]), heading))


def deep_merge(base: Mapping[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    """Recursively merge objects; lists and scalar values are replaced."""
    result: dict[str, Any] = dict(base)
    for key, value in override.items():
        current = result.get(key)
        if isinstance(current, Mapping) and isinstance(value, Mapping):
            result[key] = deep_merge(current, value)
        else:
            result[key] = value
    return result


def read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise ConfigError(f"无法读取配置 {path}: {error}") from error
    except json.JSONDecodeError as error:
        raise ConfigError(f"配置不是合法 JSON {path}:{error.lineno}: {error.msg}") from error
    if not isinstance(payload, dict):
        raise ConfigError("配置根节点必须是 JSON object。")
    return payload


def load_config(custom_path: Path | None = None) -> dict[str, Any]:
    config = read_json(DEFAULT_CONFIG)
    if custom_path is not None:
        config = deep_merge(config, read_json(custom_path))
    validate_config(config)
    return config


def validate_config(config: Mapping[str, Any]) -> None:
    if config.get("schema_version") != 1:
        raise ConfigError("仅支持 schema_version=1。")
    modes = config.get("modes")
    if not isinstance(modes, Mapping) or not modes:
        raise ConfigError("配置必须包含非空 modes。")
    for name, profile in modes.items():
        if not isinstance(profile, Mapping):
            raise ConfigError(f"mode {name} 必须是 object。")
        lint = profile.get("lint")
        if not isinstance(lint, Mapping):
            raise ConfigError(f"mode {name} 缺少 lint 配置。")
        if lint.get("heading_policy") not in {"literal", "expressive", "none"}:
            raise ConfigError(f"mode {name} 的 heading_policy 无效。")
        for field in (
            "paragraph_max_han",
            "short_paragraph_run",
            "one_sentence_ratio",
            "conjunctions_per_1000",
            "soft_markers_per_1000",
            "min_sentences_for_rhythm",
            "min_sentence_cv",
        ):
            if not isinstance(lint.get(field), (int, float)):
                raise ConfigError(f"mode {name} 的 {field} 必须是数字。")
        if not 0 <= float(lint["one_sentence_ratio"]) <= 1:
            raise ConfigError(f"mode {name} 的 one_sentence_ratio 必须在 0 到 1 之间。")
        if not 0 <= float(lint["min_sentence_cv"]) <= 2:
            raise ConfigError(f"mode {name} 的 min_sentence_cv 必须在 0 到 2 之间。")
    lexicon = config.get("lexicon")
    if not isinstance(lexicon, Mapping):
        raise ConfigError("配置必须包含 lexicon。")
    for field in (
        "blocking_phrases",
        "warning_phrases",
        "business_jargon",
        "soft_markers",
        "metaphor_heading_terms",
        "conjunctions",
        "paragraph_openers",
    ):
        values = lexicon.get(field)
        if not isinstance(values, list) or not all(
            isinstance(value, str) and value for value in values
        ):
            raise ConfigError(f"lexicon.{field} 必须是非空字符串数组。")


def blank_match(match: re.Match[str]) -> str:
    return "".join("\n" if char == "\n" else " " for char in match.group())


def mask_non_prose(text: str) -> str:
    """Mask metadata, code, URLs and HTML tags while preserving line positions."""
    patterns = (
        regex(r"\A---\s*\n.*?\n---\s*(?:\n|\Z)", re.DOTALL),
        regex(r"```.*?```", re.DOTALL),
        regex(r"~~~.*?~~~", re.DOTALL),
        regex(r"<(?:script|style|pre|code)\b[^>]*>.*?</(?:script|style|pre|code)>", re.I | re.DOTALL),
        regex(r"`[^`\n]*`"),
        regex(r"\]\([^\n)]*\)"),
        regex(r"https?://[^\s)>]+"),
        regex(r"<[^>\n]+>"),
    )
    masked = text
    for pattern in patterns:
        masked = pattern.sub(blank_match, masked)
    return masked


def han_count(text: str) -> int:
    return len(HAN_RE.findall(text))


def line_number(text: str, position: int) -> int:
    return text.count("\n", 0, position) + 1


def excerpt(value: str, width: int = 64) -> str:
    compact = re.sub(r"\s+", " ", value).strip()
    return compact if len(compact) <= width else compact[: width - 1] + "…"


def markdown_headings(text: str) -> list[tuple[int, str]]:
    headings: list[tuple[int, str]] = []
    in_fence = False
    fence = ""
    for line_no, line in enumerate(text.splitlines(), 1):
        marker = line.lstrip()[:3]
        if marker in {"```", "~~~"}:
            if not in_fence:
                in_fence = True
                fence = marker
            elif marker == fence:
                in_fence = False
            continue
        if in_fence:
            continue
        match = re.match(r"^\s{0,3}#{1,6}\s+(.+?)\s*$", line)
        if match:
            title = re.sub(r"\s+#+$", "", match.group(1)).strip()
            headings.append((line_no, title))
    return headings


def html_headings(text: str) -> list[tuple[int, str]]:
    parser = HeadingParser()
    parser.feed(text)
    return parser.headings


def collect_headings(path: Path, text: str) -> list[tuple[int, str]]:
    if path.suffix.lower() in {".html", ".htm"}:
        return html_headings(text)
    return markdown_headings(text)


def prose_paragraphs(masked: str) -> list[Paragraph]:
    paragraphs: list[Paragraph] = []
    cursor = 0
    for block in re.split(r"\n\s*\n", masked):
        position = masked.find(block, cursor)
        if position < 0:
            continue
        cursor = position + len(block)
        clean = re.sub(r"[>*_`]", "", block).strip()
        if not clean or clean.startswith(("#", "![")):
            continue
        if re.match(r"^(?:[-+*]|\d+[.、])\s", clean):
            continue
        count = han_count(clean)
        if count < 4:
            continue
        sentences = max(1, len(re.findall(r"[。！？!?]", clean)))
        paragraphs.append(Paragraph(position, clean, count, sentences))
    return paragraphs


def regex_findings(
    text: str,
    rules: Iterable[tuple[str, re.Pattern[str], str]],
    level: str,
) -> list[Finding]:
    findings: list[Finding] = []
    for code, pattern, message in rules:
        for match in pattern.finditer(text):
            findings.append(
                Finding(
                    level,
                    code,
                    message,
                    line_number(text, match.start()),
                    excerpt(match.group()),
                )
            )
    return findings


def phrase_findings(
    text: str,
    phrases: Sequence[str],
    level: str,
    code: str,
    message: str,
) -> list[Finding]:
    findings: list[Finding] = []
    occupied: list[tuple[int, int]] = []
    for phrase in sorted(set(phrases), key=len, reverse=True):
        for match in re.finditer(re.escape(phrase), text):
            start, end = match.span()
            if any(start < old_end and end > old_start for old_start, old_end in occupied):
                continue
            occupied.append((start, end))
            findings.append(
                Finding(level, code, message, line_number(text, start), phrase)
            )
    return findings


def pivot_findings(text: str) -> list[Finding]:
    matches: list[re.Match[str]] = []
    occupied: list[tuple[int, int]] = []
    for pattern in PIVOT_PATTERNS:
        for match in pattern.finditer(text):
            start, end = match.span()
            if any(start < old_end and end > old_start for old_start, old_end in occupied):
                continue
            occupied.append((start, end))
            matches.append(match)
    matches.sort(key=lambda item: item.start())
    findings = [
        Finding(
            "WARN",
            "PIVOT_SHAPE",
            "检查是否先替读者立误解再推翻；有真实认识变化才保留。",
            line_number(text, match.start()),
            excerpt(match.group()),
        )
        for match in matches
    ]
    if len(matches) >= 2:
        findings.append(
            Finding(
                "ERROR",
                "PIVOT_STACK",
                "同一稿件重复使用翻案结构，改为直接判断并补依据。",
                line_number(text, matches[1].start()),
                f"共 {len(matches)} 处",
            )
        )
    return findings


def anaphora_findings(text: str) -> list[Finding]:
    findings: list[Finding] = []
    for sentence in re.finditer(r"[^。！？!?\n]+(?:[。！？!?]|$)", text):
        clauses = [
            clause.strip()
            for clause in re.split(r"[，、；,;]", sentence.group())
            if han_count(clause) >= 3
        ]
        if len(clauses) < 3:
            continue
        prefixes = [clause[:2] for clause in clauses]
        for index in range(len(prefixes) - 2):
            if len(set(prefixes[index : index + 3])) == 1:
                findings.append(
                    Finding(
                        "WARN",
                        "ANAPHORA_TRIPLE",
                        "三项以上同构排比容易形成模板鼓点；确认每项都有新材料。",
                        line_number(text, sentence.start()),
                        excerpt(sentence.group()),
                    )
                )
                break
    return findings


def structural_findings(
    text: str,
    paragraphs: Sequence[Paragraph],
    lint: Mapping[str, Any],
    lexicon: Mapping[str, Any],
) -> list[Finding]:
    findings: list[Finding] = []
    max_han = int(lint["paragraph_max_han"])
    for paragraph in paragraphs:
        if paragraph.han > max_han:
            findings.append(
                Finding(
                    "WARN",
                    "LONG_PARAGRAPH",
                    f"本模式段落超过 {max_han} 个汉字，检查手机阅读和句子主干。",
                    line_number(text, paragraph.position),
                    f"{paragraph.han} 个汉字",
                )
            )

    streak_limit = int(lint["short_paragraph_run"])
    streak: list[Paragraph] = []
    for paragraph in paragraphs:
        if paragraph.han <= 26 and paragraph.sentences <= 1:
            streak.append(paragraph)
            if len(streak) == streak_limit:
                findings.append(
                    Finding(
                        "WARN",
                        "SHORT_PARAGRAPH_STREAK",
                        "连续短单句段可能在排队喊结论。",
                        line_number(text, streak[0].position),
                        f"连续 {streak_limit} 段",
                    )
                )
        else:
            streak = []

    if len(paragraphs) >= 10:
        ratio = sum(item.sentences <= 1 for item in paragraphs) / len(paragraphs)
        if ratio >= float(lint["one_sentence_ratio"]):
            findings.append(
                Finding(
                    "WARN",
                    "ONE_SENTENCE_RHYTHM",
                    "单句段比例过高，检查是否形成统一鼓点。",
                    line_number(text, paragraphs[0].position),
                    f"{ratio:.0%} 单句段",
                )
            )

    opener_counts: collections.Counter[str] = collections.Counter()
    opener_lines: dict[str, int] = {}
    for paragraph in paragraphs:
        value = paragraph.text.lstrip("“‘\"（(")
        for opener in lexicon["paragraph_openers"]:
            if value.startswith(opener):
                opener_counts[opener] += 1
                opener_lines.setdefault(opener, line_number(text, paragraph.position))
                break
    for opener, count in opener_counts.items():
        if count >= 4:
            findings.append(
                Finding(
                    "WARN",
                    "REPEATED_OPENER",
                    "段落开场重复，检查是否用路标代替衔接。",
                    opener_lines[opener],
                    f"{opener} 共 {count} 次",
                )
            )

    return findings


def metric_findings(
    text: str,
    lint: Mapping[str, Any],
    lexicon: Mapping[str, Any],
) -> list[Finding]:
    findings: list[Finding] = []
    total_han = han_count(text)
    if not total_han:
        return findings

    conjunction_hits = sum(text.count(term) for term in lexicon["conjunctions"])
    conjunction_density = conjunction_hits * 1000 / total_han
    if total_han >= 500 and conjunction_density > float(lint["conjunctions_per_1000"]):
        findings.append(
            Finding(
                "WARN",
                "CONJUNCTION_DENSITY",
                "连词偏密；删除只负责排队的连词，让语序和事理衔接。",
                1,
                f"每千字 {conjunction_density:.1f} 个",
            )
        )

    marker_hits = sum(text.count(term) for term in lexicon["soft_markers"])
    marker_density = marker_hits * 1000 / total_han
    if marker_hits >= 3 and marker_density > float(lint["soft_markers_per_1000"]):
        findings.append(
            Finding(
                "WARN",
                "SOFT_MARKER_DENSITY",
                "洞察路标偏密，检查是否在用提示词制造深刻感。",
                1,
                f"每千字 {marker_density:.1f} 个",
            )
        )

    lengths = [
        han_count(match.group())
        for match in SENTENCE_RE.finditer(text)
        if han_count(match.group()) >= 4
    ]
    minimum = int(lint["min_sentences_for_rhythm"])
    if len(lengths) >= minimum and statistics.mean(lengths) > 0:
        cv = statistics.pstdev(lengths) / statistics.mean(lengths)
        if cv < float(lint["min_sentence_cv"]):
            findings.append(
                Finding(
                    "WARN",
                    "UNIFORM_SENTENCE_LENGTH",
                    "句长过于接近；让复杂处展开，已经讲明的地方尽快落地。",
                    1,
                    f"{len(lengths)} 句，变异系数 {cv:.2f}",
                )
            )
    return findings


def heading_findings(
    headings: Sequence[tuple[int, str]],
    policy: str,
    lexicon: Mapping[str, Any],
) -> list[Finding]:
    findings: list[Finding] = []
    if policy == "none" and headings:
        findings.append(
            Finding(
                "WARN",
                "MODE_HEADING",
                "朋友圈模式通常不使用标题或小标题。",
                headings[0][0],
                headings[0][1],
            )
        )
    if policy != "literal":
        return findings
    for line, heading in headings:
        hits = [term for term in lexicon["metaphor_heading_terms"] if term in heading]
        if hits:
            findings.append(
                Finding(
                    "ERROR",
                    "METAPHOR_HEADING",
                    "技术稿和公众号标题应写主体与结论，类比放到正文。",
                    line,
                    heading,
                )
            )
        if re.search(r"(?:知识库|日报|旧报告|调研报告)", heading):
            findings.append(
                Finding(
                    "ERROR",
                    "PRIVATE_HEADING",
                    "标题包含私人研究背景，陌生读者无法理解。",
                    line,
                    heading,
                )
            )
    return findings


def lint_path(
    path: Path,
    config: Mapping[str, Any],
    mode: str,
    truth: str,
) -> list[Finding]:
    try:
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        return [Finding("ERROR", "FILE_READ", f"无法读取文件：{error}", 0, str(path))]

    masked = mask_non_prose(raw)
    if not han_count(masked):
        return [
            Finding(
                "ERROR",
                "NO_CHINESE",
                "没有检测到中文正文；确认文件、编码和输入路径。",
                1,
                str(path),
            )
        ]
    profile = config["modes"][mode]
    lint = profile["lint"]
    lexicon = config["lexicon"]
    findings = regex_findings(masked, BLOCKING_RULES, "ERROR")
    findings.extend(
        phrase_findings(
            masked,
            lexicon["blocking_phrases"],
            "ERROR",
            "BLOCKING_PHRASE",
            "删除无信息量套话，换成具体事实、动作或判断。",
        )
    )
    findings.extend(
        phrase_findings(
            masked,
            lexicon["warning_phrases"],
            "WARN",
            "TEMPLATE_PHRASE",
            "检查模板化表达；删除后意思不变就删掉。",
        )
    )
    findings.extend(
        phrase_findings(
            masked,
            lexicon["business_jargon"],
            "WARN",
            "BUSINESS_JARGON",
            "检查汇报或商业黑话，改成具体动作和结果。",
        )
    )

    if truth in {"factual", "hybrid"}:
        findings.extend(regex_findings(masked, PRIVATE_CONTEXT_RULES, "ERROR"))
        for match in PERSONAL_CLAIM.finditer(masked):
            findings.append(
                Finding(
                    "WARN",
                    "VERIFY_PERSONAL_CLAIM",
                    "第一人称经历需要用户材料、文件或运行证据确认。",
                    line_number(masked, match.start()),
                    excerpt(match.group()),
                )
            )

    findings.extend(pivot_findings(masked))
    findings.extend(regex_findings(masked, (
        (
            "NOMINALIZATION",
            pattern,
            "还原成谁做了什么，并尽量给出具体结果。",
        )
        for pattern in NOMINALIZATION_PATTERNS
    ), "WARN"))
    findings.extend(anaphora_findings(masked))

    paragraphs = prose_paragraphs(masked)
    findings.extend(structural_findings(masked, paragraphs, lint, lexicon))
    findings.extend(metric_findings(masked, lint, lexicon))
    findings.extend(
        heading_findings(
            collect_headings(path, raw),
            str(lint["heading_policy"]),
            lexicon,
        )
    )

    if lint.get("warn_abstract_ending") and paragraphs and truth != "fiction":
        ending = paragraphs[-1]
        match = ABSTRACT_ENDING.search(ending.text[-160:])
        if match:
            findings.append(
                Finding(
                    "WARN",
                    "ABSTRACT_ENDING",
                    "结尾疑似从局部问题强行升华；收在结果、动作或判断上。",
                    line_number(masked, ending.position),
                    excerpt(match.group()),
                )
            )

    unique = {
        (item.level, item.code, item.line, item.excerpt): item for item in findings
    }
    return sorted(
        unique.values(),
        key=lambda item: (item.line, 0 if item.level == "ERROR" else 1, item.code),
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="检查 ZLab 中文稿件的事实边界、模板动作和结构节奏。"
    )
    parser.add_argument("paths", nargs="*", type=Path)
    parser.add_argument("--config", type=Path, help="覆盖默认 profiles.json 的配置。")
    parser.add_argument("--mode", help="technical/wechat/book/moments/general")
    parser.add_argument("--truth", help="factual/fiction/hybrid")
    parser.add_argument("--strict", action="store_true", help="将 WARN 也视为失败。")
    parser.add_argument("--json", action="store_true", help="输出机器可读 JSON。")
    parser.add_argument("--list-modes", action="store_true", help="列出可用模式。")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        config = load_config(args.config)
        modes = config["modes"]
        if args.list_modes:
            for name, profile in modes.items():
                print(f"{name}\t{profile.get('label', name)}")
            return 0

        mode = args.mode or config["defaults"]["mode"]
        if mode not in modes:
            raise ConfigError(f"未知 mode: {mode}。可用值：{', '.join(modes)}")
        truth = args.truth or modes[mode].get("defaults", {}).get(
            "truth", config["defaults"]["truth"]
        )
        truth_options = config["switch_options"]["truth"]
        if truth not in truth_options:
            raise ConfigError(
                f"未知 truth: {truth}。可用值：{', '.join(truth_options)}"
            )
        if not args.paths:
            raise ConfigError("请提供至少一个稿件路径，或使用 --list-modes。")
    except ConfigError as error:
        print(f"CONFIG ERROR {error}", file=sys.stderr)
        return 2

    results = {
        str(path): lint_path(path, config, mode, truth) for path in args.paths
    }
    if args.json:
        print(
            json.dumps(
                {
                    "mode": mode,
                    "truth": truth,
                    "strict": args.strict,
                    "results": {
                        path: [asdict(item) for item in findings]
                        for path, findings in results.items()
                    },
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(f"PROFILE mode={mode} truth={truth} strict={str(args.strict).lower()}")
        for path, findings in results.items():
            if not findings:
                print(f"PASS {path}")
                continue
            print(f"CHECK {path}")
            for item in findings:
                location = f":{item.line}" if item.line else ""
                print(f"  {item.level} {item.code}{location} {item.message}")
                if item.excerpt:
                    print(f"    {item.excerpt}")
        errors = sum(
            item.level == "ERROR" for findings in results.values() for item in findings
        )
        warnings = sum(
            item.level == "WARN" for findings in results.values() for item in findings
        )
        print(f"SUMMARY errors={errors} warnings={warnings}")

    has_error = any(
        item.level == "ERROR" for findings in results.values() for item in findings
    )
    has_warning = any(
        item.level == "WARN" for findings in results.values() for item in findings
    )
    return 1 if has_error or (args.strict and has_warning) else 0


if __name__ == "__main__":
    raise SystemExit(main())
