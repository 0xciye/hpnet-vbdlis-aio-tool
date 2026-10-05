from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Iterable

from .models import Confidence, ExcelColumnDescriptor, FieldMatchCandidate


def normalize_header(value: object) -> str:
    text = "" if value is None else str(value)
    text = unicodedata.normalize("NFC", text.replace("\u00a0", " ").replace("\n", " ").replace("\r", " "))
    text = re.sub(r"[/:;|,()\[\]{}]+", " ", text)
    text = re.sub(r"[-–—]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip().casefold()
    return text


def folded(value: object) -> str:
    text = normalize_header(value).replace("đ", "d")
    text = unicodedata.normalize("NFD", text)
    return "".join(char for char in text if unicodedata.category(char) != "Mn")


GENERIC_LEAVES = {"so"}


class FieldAliasRegistry:
    """Central, extendable recognition dictionary kept out of the UI."""

    DEFINITIONS = {
        "HOUSEHOLD_ID": {"strong": ("stt", "số tt", "số thứ tự", "mã hộ", "stt hộ", "số hộ", "mã chủ"), "weak": ("thứ tự",), "context": ("hộ", "chủ hộ", "gia đình"), "negative": ()},
        "FULL_NAME": {"strong": ("họ tên", "họ và tên", "tên hộ", "tên chủ hộ", "họ tên chủ hộ", "họ và tên chủ hộ", "tên người sử dụng đất", "họ tên người sử dụng đất", "chủ sử dụng", "chủ sử dụng đất", "người đứng tên", "người sử dụng đất", "tên chủ sử dụng"), "weak": ("tên",), "context": ("chủ hộ", "chủ sử dụng", "thông tin chủ hộ"), "negative": ("địa chỉ",)},
        "BIRTH_DATE": {"strong": ("ngày sinh", "n sinh", "sinh ngày", "ngày tháng năm sinh", "dob", "date of birth"), "weak": ("năm sinh", "ns"), "context": ("cá nhân", "chủ hộ"), "negative": ("ngày cấp",)},
        "IDENTITY_NUMBER": {"strong": ("cccd", "số cccd", "căn cước", "căn cước công dân", "số căn cước", "số căn cước công dân", "cmnd", "số cmnd", "cmnd cccd", "cccd cmnd", "số giấy tờ", "giấy tờ tùy thân", "định danh cá nhân", "số định danh"), "weak": (), "context": ("thông tin giấy tờ", "giấy tờ nhân thân"), "negative": ("ngày cấp", "nơi cấp")},
        "MAP_SHEET_NUMBER": {"strong": ("số tờ", "tờ", "tờ bản đồ", "số tờ bản đồ", "tờ bd", "số tờ bd", "tbd", "map sheet", "map sheet no"), "weak": (), "context": ("thửa đất", "thông tin thửa đất", "bản đồ"), "negative": ("cccd", "thửa", "hồ sơ", "số vào sổ")},
        "PARCEL_NUMBER_PRIMARY": {"strong": ("số thửa", "thửa", "thửa đất", "số hiệu thửa", "số thửa đất", "thửa số", "parcel", "parcel no", "parcel number", "số thửa mới"), "weak": (), "context": ("thửa đất", "thông tin thửa đất"), "negative": ("số tờ", "cccd", "cũ")},
        "PARCEL_NUMBER_FALLBACK": {"strong": ("số thửa cũ", "thửa cũ", "số thửa trước", "số hiệu thửa cũ", "old parcel"), "weak": (), "context": ("thửa đất", "lịch sử"), "negative": ()},
        "AREA": {"strong": ("diện tích", "diện tích thửa", "diện tích đất", "diện tích m2", "diện tích m²", "dt thửa", "area", "dt", "diện tích giao", "diện tích giao m2", "diện tích giao m²", "diện tích theo bản đồ", "diện tích bản đồ", "dt bản đồ"), "weak": (), "context": ("thửa đất", "thông tin thửa đất"), "negative": (),
                 # The new-map area wins over the allocated area when a sheet has both.
                 "preferred": ("diện tích theo bản đồ", "diện tích bản đồ", "dt bản đồ")},
        "FIELD_NAME": {"strong": ("xứ đồng", "xứ", "tên xứ đồng", "địa danh", "địa điểm", "khu đồng", "tên đồng", "địa danh thửa đất"), "weak": ("vị trí", "khu vực"), "context": ("thửa đất", "địa chỉ"), "negative": ()},
    }

    def aliases(self, field_id: str) -> tuple[str, ...]:
        definition = self.DEFINITIONS.get(field_id, {})
        return tuple(definition.get("strong", ())) + tuple(definition.get("weak", ()))


class FieldRecognitionService:
    def __init__(self, registry: FieldAliasRegistry | None = None):
        self.registry = registry or FieldAliasRegistry()

    @staticmethod
    def _confidence(score: float) -> Confidence:
        if score >= 95:
            return Confidence.HIGH
        if score >= 75:
            return Confidence.MEDIUM
        if score >= 50:
            return Confidence.LOW
        return Confidence.NONE

    def score(self, field_id: str, descriptor: ExcelColumnDescriptor) -> FieldMatchCandidate:
        definition = self.registry.DEFINITIONS.get(field_id, {})
        full = folded(descriptor.canonical_name)
        leaf = folded(descriptor.header_path[-1] if descriptor.header_path else descriptor.canonical_name)
        best_score = 0.0
        best_alias = None
        best_reasons: list[str] = []
        for alias in self.registry.aliases(field_id):
            target = folded(alias)
            ratio = SequenceMatcher(None, full, target).ratio() * 70
            if leaf == target or full == target:
                score = 100.0 if leaf == target else 110.0
                reasons = [f"exact alias '{alias}'"]
            elif target in leaf:
                score = 90.0
                reasons = [f"strong alias '{alias}'"]
            elif target in full:
                # Matched only through a group header such as "CCCD > SỐ": trust it
                # for a generic leaf, otherwise the leaf names a different field.
                score = 96.0 if leaf in GENERIC_LEAVES else 70.0
                reasons = [f"group alias '{alias}'"]
            else:
                score = ratio
                reasons = [f"fuzzy '{alias}' ({ratio:.0f})"]
            if alias in definition.get("weak", ()):
                score -= 15
                reasons.append("alias yếu")
            if score > best_score:
                best_score, best_alias, best_reasons = score, alias, reasons
        context = folded(" ".join(descriptor.header_path[:-1]))
        for keyword in definition.get("context", ()):
            if folded(keyword) in context or folded(keyword) in full:
                best_score += 8
                best_reasons.append(f"context '{keyword}'")
        for keyword in definition.get("preferred", ()):
            if folded(keyword) == leaf:
                best_score += 10
                best_reasons.append(f"preferred '{keyword}'")
        for keyword in definition.get("negative", ()):
            if folded(keyword) in leaf:
                best_score = min(best_score, 40.0)
                best_reasons.append(f"negative leaf '{keyword}'")
            elif folded(keyword) in full:
                best_score = max(0.0, best_score - 24)
                best_reasons.append(f"negative '{keyword}'")
        if leaf in GENERIC_LEAVES and leaf == full:
            best_score = min(best_score, 58.0)
            best_reasons.append("từ generic 'số'")
        score = min(110.0, max(0.0, best_score))
        return FieldMatchCandidate(field_id, descriptor.column_index, descriptor.column_letter, score, self._confidence(score), best_alias, tuple(best_reasons))

    def candidates(self, field_id: str, descriptors: Iterable[ExcelColumnDescriptor]) -> list[FieldMatchCandidate]:
        return sorted((self.score(field_id, descriptor) for descriptor in descriptors), key=lambda item: item.score, reverse=True)

    def suggest(self, descriptors: list[ExcelColumnDescriptor]) -> dict[str, FieldMatchCandidate]:
        result: dict[str, FieldMatchCandidate] = {}
        used: set[int] = set()
        for field_id, _, _ in (
            ("HOUSEHOLD_ID", "", False), ("FULL_NAME", "", False), ("BIRTH_DATE", "", False),
            ("IDENTITY_NUMBER", "", False), ("MAP_SHEET_NUMBER", "", False),
            ("PARCEL_NUMBER_PRIMARY", "", False), ("PARCEL_NUMBER_FALLBACK", "", False),
            ("AREA", "", False), ("FIELD_NAME", "", False),
        ):
            ranked = [candidate for candidate in self.candidates(field_id, descriptors) if candidate.column_index not in used]
            if not ranked:
                continue
            best = ranked[0]
            second = ranked[1] if len(ranked) > 1 else None
            if best.confidence == Confidence.HIGH and (second is None or best.score - second.score >= 8):
                result[field_id] = best
                used.add(best.column_index)
        return result
