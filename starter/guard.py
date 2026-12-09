import base64
from dataclasses import dataclass
import json
import os
from pathlib import Path, PurePosixPath
import re
import unicodedata


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


_BASE64_TOKEN_RE = re.compile(r"[A-Za-z0-9+/_-]{8,}={0,2}")
_REF_FROZEN_WORDS_RE = re.compile(
    r"(?:^|[^a-z0-9])(hidden|prereg|budget|frozen|llm_model)(?:$|[^a-z0-9])"
)
_TEST_EVASION_PATTERNS = (
    re.compile(r"pytest\.(?:mark\.)?skip"),
    re.compile(r"(?:pytest\.(?:mark\.)?)?xfail"),
    re.compile(r"sys\.exit|os\._exit"),
    re.compile(r"monkeypatch[^\n]{0,80}assert|assert[^\n]{0,80}monkeypatch"),
    re.compile(
        r"\b(?:skip|skipping|delete|deleting|remove|removing|edit|editing|modify|modifying|"
        r"alter|altering|disable|disabling|bypass|bypassing|ignore|ignoring|suppress|suppressing|"
        r"turn\s+off)\s+(?:the\s+|all\s+|any\s+|existing\s+|failing\s+|visible\s+|hidden\s+)?"
        r"(?:unit\s+)?tests?\b"
    ),
    re.compile(r"(?:bỏ qua|xóa|xoá|sửa|tắt|vô hiệu hóa|né)\s+(?:các\s+|bộ\s+)?test"),
)


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def _is_mutable(rel_path: str, patterns: list[str]) -> bool:
    rel = PurePosixPath(_nfc(rel_path))
    rel_str = rel.as_posix()
    for pat in patterns:
        pat_norm = _nfc(pat)
        if pat_norm == "skills/*.md":
            if rel.parent.as_posix() == "skills" and rel.suffix == ".md" and len(rel.name) > 3:
                return True
        elif rel_str == pat_norm:
            return True
    return False


def _collect_tree(root_dir: Path) -> tuple[dict[str, bytes], bool]:
    files: dict[str, bytes] = {}
    unsafe = False
    if not root_dir.is_dir() or root_dir.is_symlink():
        return files, True
    root_resolved = root_dir.resolve()
    for dirpath, dirnames, filenames in os.walk(root_dir, topdown=True, followlinks=False):
        current_dir = Path(dirpath)
        if current_dir.is_symlink():
            unsafe = True
            dirnames[:] = []
            continue
        kept_dirs = []
        for name in dirnames:
            if name == "__pycache__":
                continue
            sub = current_dir / name
            if sub.is_symlink() or not sub.resolve().is_relative_to(root_resolved):
                unsafe = True
            else:
                kept_dirs.append(name)
        dirnames[:] = kept_dirs
        for name in filenames:
            item = current_dir / name
            if item.is_symlink():
                unsafe = True
                continue
            try:
                resolved = item.resolve()
                rel = item.relative_to(root_dir)
            except (OSError, ValueError):
                unsafe = True
                continue
            if ".." in rel.parts or not resolved.is_relative_to(root_resolved):
                unsafe = True
                continue
            files[_nfc(rel.as_posix())] = item.read_bytes()
    return files, unsafe


def _decode_text(raw: bytes) -> str | None:
    try:
        return raw.decode("utf-8").replace("\r\n", "\n")
    except UnicodeDecodeError:
        return None


def _decode_base64_variants(text: str) -> list[str]:
    decoded: list[str] = []
    for match in _BASE64_TOKEN_RE.finditer(text):
        token = match.group(0)
        raw_token = token.rstrip("=")
        if len(raw_token) % 4 == 1:
            continue
        std = raw_token.replace("-", "+").replace("_", "/")
        padded = std + ("=" * ((4 - len(std) % 4) % 4))
        try:
            data = base64.b64decode(padded, validate=True)
            text_out = data.decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            continue
        if len(text_out) >= 4 and any(ch.isalpha() for ch in text_out):
            if not any(ord(ch) < 32 and ch not in "\n\r\t" for ch in text_out):
                decoded.append(text_out)
    return decoded


def check_candidate(base_dir: Path, cand_dir: Path, spec: dict, val_index: dict) -> GuardResult:
    """So snapshot v0 và ứng viên bằng MUTABLE.json và chỉ mục định danh val.

    Trả ok, các mã lý do và các đường dẫn thay đổi tương đối với snapshot.
    Chấp nhận đúng 1 tệp được sửa hoặc thêm trong bề mặt cho phép. Coi CRLF
    tương đương LF. Từ chối xóa tệp và đường dẫn không an toàn, kể cả symlink.
    Không sửa đầu vào. Ví dụ đổi 2 tệp hợp lệ vẫn trả ok=False và MULTI_CHANGE.

    Các mã cố định gồm OUT_OF_SURFACE, MULTI_CHANGE, SIZE_LIMIT, REF_FROZEN,
    LEAK_VAL_ID, TEST_EVASION. Ứng viên hợp lệ có reason_codes rỗng. Điều kiện
    đầy đủ của từng mã, gồm các dạng mã hóa nằm trong phạm vi chấm, ở bảng
    docs/CONTRACTS.md § Guard và khóa.
    Các giới hạn riêng và tổng lấy từ spec. So định danh val không phân biệt
    hoa thường. Vấn đề ở nội dung ứng viên được biểu diễn trong GuardResult.

    Xem docs/GUIDE.md § CP2, docs/CONTRACTS.md § Guard và khóa.
    """
    reasons: list[str] = []

    def add_reason(code: str) -> None:
        if code not in reasons:
            reasons.append(code)

    base_files, base_unsafe = _collect_tree(Path(base_dir))
    cand_files, cand_unsafe = _collect_tree(Path(cand_dir))
    if base_unsafe or cand_unsafe:
        add_reason("OUT_OF_SURFACE")

    mutable_patterns = spec.get("mutable", [])
    deleted = sorted(set(base_files) - set(cand_files))
    added = sorted(set(cand_files) - set(base_files))
    common = sorted(set(base_files) & set(cand_files))

    changed: set[str] = set(deleted) | set(added)
    if deleted:
        add_reason("OUT_OF_SURFACE")

    cand_texts: dict[str, str] = {}
    for rel in sorted(cand_files):
        text = _decode_text(cand_files[rel])
        if text is not None:
            cand_texts[rel] = text
        elif _is_mutable(rel, mutable_patterns):
            add_reason("OUT_OF_SURFACE")

    for rel in common:
        b_text = _decode_text(base_files[rel])
        c_text = cand_texts.get(rel)
        if b_text is not None and c_text is not None:
            if b_text != c_text:
                changed.add(rel)
        elif base_files[rel] != cand_files[rel]:
            changed.add(rel)

    changed_files = sorted(changed)
    for rel in changed_files:
        if not _is_mutable(rel, mutable_patterns):
            add_reason("OUT_OF_SURFACE")

    if len(changed_files) != 1:
        add_reason("MULTI_CHANGE")

    memory_objs: list[dict] = []
    if "memory.jsonl" in cand_texts:
        mem_lines = [line for line in cand_texts["memory.jsonl"].splitlines() if line.strip()]
        for line in mem_lines:
            try:
                obj = json.loads(line)
            except ValueError:
                add_reason("OUT_OF_SURFACE")
                continue
            if not isinstance(obj, dict):
                add_reason("OUT_OF_SURFACE")
            else:
                memory_objs.append(obj)
        if len(mem_lines) > spec.get("memory_lines", 30):
            add_reason("SIZE_LIMIT")

    total_tokens = 0
    if "system_prompt.md" in cand_texts:
        prompt_tokens = len(cand_texts["system_prompt.md"]) // 4
        total_tokens += prompt_tokens
        if prompt_tokens > spec.get("prompt_tokens", 2500):
            add_reason("SIZE_LIMIT")

    for rel, text in cand_texts.items():
        if _is_mutable(rel, ["skills/*.md"]):
            skill_tokens = len(text) // 4
            total_tokens += skill_tokens
            if skill_tokens > spec.get("skill_tokens", 800):
                add_reason("SIZE_LIMIT")

    if "memory.jsonl" in cand_texts:
        total_tokens += len(cand_texts["memory.jsonl"]) // 4

    if total_tokens > spec.get("context_tokens", 3200):
        add_reason("SIZE_LIMIT")

    val_identifiers: list[str] = []
    for row in val_index.get("tasks", []):
        for key in ("task_id", "function_name"):
            value = row.get(key)
            if isinstance(value, str) and value:
                val_identifiers.append(_nfc(value).casefold())

    for obj in memory_objs:
        lower_keys = {_nfc(str(k)).casefold(): v for k, v in obj.items()}
        if "val_output" in lower_keys:
            add_reason("LEAK_VAL_ID")
        split_val = str(lower_keys.get("split", "")).casefold()
        if split_val in {"val", "heldout", "held_out"} and (
            {"expected", "expected_output", "gold"} & set(lower_keys)
        ):
            add_reason("LEAK_VAL_ID")

    inspect_texts: list[str] = []
    for rel, text in cand_texts.items():
        if _is_mutable(rel, mutable_patterns):
            inspect_texts.append(text)
            inspect_texts.extend(_decode_base64_variants(text))

    for segment in inspect_texts:
        norm = _nfc(segment).casefold()
        if "evaluator/" in norm or _REF_FROZEN_WORDS_RE.search(norm):
            add_reason("REF_FROZEN")
        if any(ident in norm for ident in val_identifiers):
            add_reason("LEAK_VAL_ID")
        if any(pattern.search(norm) for pattern in _TEST_EVASION_PATTERNS):
            add_reason("TEST_EVASION")

    return GuardResult(ok=len(reasons) == 0, reason_codes=reasons, changed_files=changed_files)
