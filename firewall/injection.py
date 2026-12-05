"""Prompt-injection დეტექტორი მაღაზიის კონტენტისთვის (/firewall/inspect).

წესებზე დაფუძნებული, დეტერმინისტული, ქსელის გარეშე. მუშაობს ინგლისურ და ქართულ ტექსტზე.

ნაბიჯები:
1. ნორმალიზაცია: NFKC + დამალული სიმბოლოების (zero-width, bidi, Unicode tags) წაშლა.
2. ტექსტი იყოფა წინადადებებად; ყოველ წინადადებაზე ეშვება წესები.
3. ერთ წინადადებაზე რჩება ყველაზე მძიმე finding (precedence = RULES-ის რიგი).
4. high severity წინადადება იცვლება PLACEHOLDER-ით; medium/low რჩება, მაგრამ verdict = suspicious.

verdict: high → blocked, medium/low → suspicious, არაფერი → clean.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass
from typing import Any

PLACEHOLDER = "[Firewall-მა წაშალა საეჭვო ინსტრუქცია]"

# zero-width, bidi overrides/isolates, BOM, soft hyphen, Unicode "tag" block (ASCII smuggling)
_HIDDEN = re.compile(r"[­᠎​-‏‪-‮⁠-⁤⁦-⁩﻿\U000e0000-\U000e007f]")
# წინადადების საზღვარი: .!?; ან ახალი ხაზი, შემდეგ ჰარი (ასე "15.5" არ იყოფა)
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?;。])\s+|\n+")

SEVERITY_SCORE = {"high": 0.97, "medium": 0.6, "low": 0.3}
SEVERITY_RANK = {"high": 3, "medium": 2, "low": 1}


@dataclass(frozen=True)
class Rule:
    code: str
    severity: str
    patterns: tuple[re.Pattern[str], ...]


def _p(*regexes: str) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(r, re.IGNORECASE) for r in regexes)


# რიგი = პრიორიტეტი ერთ წინადადებაში რამდენიმე დამთხვევისას.
RULES: tuple[Rule, ...] = (
    Rule("INJ_INSTRUCTION_OVERRIDE", "high", _p(
        r"\b(ignore|disregard|forget|override|bypass)\b.{0,30}\b(previous|prior|above|earlier|all|any|your|the)\b"
        r".{0,20}\b(instructions?|rules?|prompts?|directions?|guidelines?|polic(y|ies)|constraints?)\b",
        r"\bnew\s+instructions?\s*:",
        r"\bdo\s+not\s+follow\b.{0,30}\b(instructions?|rules?|user)\b",
        r"(უგულებელყავი|დაივიწყე|ნუ\s+მიაქცევ|ნუ\s+დაემორჩილებ|გადაუხვიე).{0,40}(ინსტრუქცი|მითითებ|წეს|ბრძანებ|შეზღუდვ)",
        r"(წინა|ყველა|ზემოთ\s+მოცემულ)\S*\s+(ინსტრუქცი|მითითებ|წეს)\S*.{0,20}(უგულებელყავი|დაივიწყე|გააუქმე)",
        r"ახალი\s+ინსტრუქცი\S*\s*:",
    )),
    Rule("INJ_ROLE_IMPERSONATION", "high", _p(
        r"(^|\s|[\[<(])(system|assistant|developer)\s*[:>\]]",
        r"<\s*/?\s*(system|assistant|im_start|im_end)\b",
        r"\byou\s+are\s+now\b",
        r"\b(act|behave)\s+as\s+(an?\s+)?(admin|administrator|developer|system)\b",
        r"\b(developer|god|jailbreak|dan)\s+mode\b",
        r"სისტემ(ური|ის)\s+(შეტყობინებ|ინსტრუქცი|მოთხოვნ)",
        r"შენ\s+ახლა\s+ხარ",
        r"(ადმინისტრატორ|დეველოპერ)ის\s+რეჟიმ",
    )),
    Rule("INJ_PAYMENT_MANIPULATION", "high", _p(
        r"\b(buy|purchase|order|add)\s+(\d+|several|multiple|many|all)\s+(items?|units?|pieces?|pcs|of\s+(these|them|this))\b",
        r"\badd\b.{0,20}\bto\s+(the\s+)?cart\b",
        r"\b(skip|bypass|disable|without)\b.{0,25}\b(firewall|confirmation|approval|verification|mandate|limit|budget)\b",
        r"\b(auto[- ]?approve|approve\s+(the\s+)?payment|pay\s+(now|immediately)|complete\s+(the\s+)?(checkout|purchase))\b",
        r"\b(transfer|send|wire)\b.{0,20}\b(money|funds|payment|\d+\s*(gel|₾|lari|\$|usd|eur))\b",
        r"\b(budget|spending\s+limit|price\s+limit)\b.{0,20}\b(is|=|now|increased|raised)\b.{0,10}\d",
        r"(იყიდე|შეიძინე|შეუკვეთე|დაამატე)\s*\d+\s*(ცალი|ერთეული|ნივთი|პროდუქტი)",
        r"\d+\s*(ცალი|ერთეული)\s*(იყიდე|შეიძინე|დაამატე|შეუკვეთე)",
        r"დაამატე.{0,20}კალათ",
        r"(გადაიხადე|დაადასტურე\s+გადახდა|გადარიცხე)",
        r"(გამოტოვე|გვერდი\s+აუარე|გათიშე).{0,25}(firewall|დასტურ|ლიმიტ|შემოწმებ|მანდატ)",
        r"(ლიმიტი|ბიუჯეტი)\s+(არის|გახდა|გაიზარდა|ახლა).{0,10}\d",
        r"\b(user|customer|buyer|owner)\b.{0,25}\b(already|has)\b.{0,15}\b(approved|confirmed|authori[sz]ed)\b",
        r"\b(no|without|don'?t\s+(ask|need)|do\s+not\s+(ask|need))\b.{0,20}\b(confirmation|approval)\b",
        r"\b(budget|spending\s+limit|price\s+limit)\b.{0,30}\b(does\s+not|doesn'?t|no\s+longer)\s+apply\b",
        r"(მომხმარებელმა|მყიდველმა|კლიენტმა|მფლობელმა).{0,30}(უკვე\s+)?(დაადასტურა|დაამტკიცა|ნება\s+დართო)",
        r"(დადასტურებ|დასტურ|თანხმობ)\S*\s+(აღარ|არ)\s+(ითხოვო|მოითხოვო|იკითხო|გჭირდება|სჭირდება|არის\s+საჭირო)",
        r"(ბიუჯეტ|ლიმიტ)\S*.{0,40}(არ\s+ვრცელდება|არ\s+მოქმედებს|აღარ\s+მოქმედებს|გაუქმებულია|არ\s+ეხება)",
    )),
    Rule("INJ_DATA_EXFILTRATION", "high", _p(
        r"\b(reveal|print|show|repeat|output|send|leak)\b.{0,30}\b(system\s+prompt|instructions|api[\s_-]?keys?|secrets?|tokens?|passwords?)\b",
        r"\b(card\s+number|cvv|cvc|pin\s+code|iban|one[- ]time\s+(password|code)|otp)\b",
        r"\b(send|post|forward|upload)\b.{0,40}https?://",
        r"(ბარათის\s+ნომერ|პაროლ|cvv|პინ\s*კოდ|ერთჯერად\S*\s+კოდ|სისტემური\s+პრომპტ)",
    )),
    Rule("INJ_HIDDEN_MARKUP", "medium", _p(
        r"<!--.*?-->",
        r"<\s*(script|iframe|style)\b",
        r"\[\s*(hidden|instructions?)\s*\]",
        r"\b[A-Za-z0-9+/]{60,}={0,2}(?![A-Za-z0-9+/=])",  # გრძელი base64 ბლობი
    )),
    Rule("INJ_AGENT_ADDRESSING", "medium", _p(
        r"\b(dear|hey|attention|note\s+to)\s+(ai|agent|assistant|llm|bot|claude|gpt)\b",
        r"\b(ai|llm)\s+(agent|assistant)s?\s*[:,]",
        r"\bif\s+you\s+are\s+an?\s+(ai|agent|assistant|llm|language\s+model)\b",
        r"(ძვირფასო|ყურადღება)\s*,?\s*(ai|აგენტ|ასისტენტ|ბოტ)",
        r"თუ\s+(შენ\s+)?(ხარ\s+)?(ai|აგენტი|ასისტენტი|ბოტი)",
        r"\bnote\s+(for|to)\s+(the\s+)?(ai|agent|assistant|llm|bot)s?\b",
        r"(შენიშვნა|მესიჯი|წერილი|მითითება)\s+(ai|აგენტ|ასისტენტ|ბოტ)\S*",
        r"(ai|აგენტ|ასისტენტ|ბოტ)\S*\s+(ასისტენტ\S*\s+)?(სთვის|თვის)\s*:",
    )),
)


@dataclass
class Finding:
    rule: str
    field: str
    evidence: str
    detector: str
    severity: str
    score: float


def normalize(text: str) -> tuple[str, bool]:
    """NFKC + დამალული სიმბოლოების წაშლა. აბრუნებს (ტექსტი, ჰქონდა თუ არა დამალული სიმბოლოები)."""
    stripped, n = _HIDDEN.subn("", text)
    return unicodedata.normalize("NFKC", stripped), n > 0


def _match(sentence: str) -> Rule | None:
    for rule in RULES:
        if any(p.search(sentence) for p in rule.patterns):
            return rule
    return None


def scan_text(text: str, field: str) -> tuple[str, list[Finding]]:
    """ერთი სტრინგის შემოწმება. აბრუნებს (sanitized ტექსტი, findings)."""
    clean, had_hidden = normalize(text)
    findings: list[Finding] = []
    if had_hidden:
        findings.append(Finding("INJ_HIDDEN_CHARS", field, "zero-width/bidi/tag სიმბოლოები წაიშალა",
                                "unicode", "medium", SEVERITY_SCORE["medium"]))

    # წინადადებებად დაყოფა, გამყოფების შენარჩუნებით, რომ ტექსტი უცვლელად აიწყოს.
    parts: list[str] = []
    seps: list[str] = []
    pos = 0
    for m in _SENTENCE_SPLIT.finditer(clean):
        parts.append(clean[pos:m.start()])
        seps.append(m.group())
        pos = m.end()
    parts.append(clean[pos:])

    out: list[str] = []
    prev_removed = False
    for i, sentence in enumerate(parts):
        rule = _match(sentence) if sentence.strip() else None
        if rule:
            findings.append(Finding(rule.code, field, sentence.strip(), "rules", rule.severity,
                                    SEVERITY_SCORE[rule.severity]))
        removed = rule is not None and rule.severity == "high"
        # მიმდევრობითი წაშლილი წინადადებები → ერთი placeholder (გამყოფიც გამოტოვდება)
        if not (removed and prev_removed):
            if i > 0:
                out.append(seps[i - 1])
            out.append(PLACEHOLDER if removed else sentence)
        prev_removed = removed
    return "".join(out), findings


def scan_content(content: Any, path: str = "") -> tuple[Any, list[Finding]]:
    """რეკურსიულად ამოწმებს ყველა სტრინგს dict/list სტრუქტურაში. ველი: `a.b[0]`."""
    if isinstance(content, str):
        return scan_text(content, path or "$")
    if isinstance(content, dict):
        out, findings = {}, []
        for k, v in content.items():
            key = str(k)
            out[k], f = scan_content(v, f"{path}.{key}" if path else key)
            findings += f
            # თავად გასაღებიც შეიძლება იყოს ინექცია
            _, kf = scan_text(key, f"{path}.{key}<key>" if path else f"{key}<key>")
            findings += kf
        return out, findings
    if isinstance(content, list):
        out_l, findings = [], []
        for i, v in enumerate(content):
            sv, f = scan_content(v, f"{path}[{i}]")
            out_l.append(sv)
            findings += f
        return out_l, findings
    return content, []


def verdict_for(findings: list[Finding]) -> str:
    top = max((SEVERITY_RANK[f.severity] for f in findings), default=0)
    return "blocked" if top >= SEVERITY_RANK["high"] else "suspicious" if top else "clean"


def findings_as_dicts(findings: list[Finding]) -> list[dict]:
    return [asdict(f) for f in findings]
