import json
from pathlib import Path
import re
import shutil

# Cho sẵn trong harness/proposals.py: schema Proposal, bộ đọc JSON nghiêm ngặt và
# hàm ghi diff cùng metadata. Nên đọc trước khi viết hai hàm bên dưới.
from harness.proposals import Proposal, parse_proposal, write_candidate_record


def _read_mutable_config(config_dir: Path) -> dict[str, str]:
    config: dict[str, str] = {}
    prompt_path = config_dir / "system_prompt.md"
    if prompt_path.is_file():
        config["system_prompt.md"] = prompt_path.read_text(encoding="utf-8")
    skills_dir = config_dir / "skills"
    if skills_dir.is_dir():
        for skill in sorted(skills_dir.glob("*.md")):
            if skill.is_file():
                config[f"skills/{skill.name}"] = skill.read_text(encoding="utf-8")
    memory_path = config_dir / "memory.jsonl"
    if memory_path.is_file():
        config["memory.jsonl"] = memory_path.read_text(encoding="utf-8")
    return config


def build_reflection_prompt(clusters: list[dict], config_dir: Path, max_cards: int = 3) -> list[dict]:
    """Nhận các cụm dev và snapshot v0, trả messages chứa role và content.

    Message cuối có content là chuỗi JSON với 3 khóa split ("dev"), cards và
    config. Card lấy từ các cụm đầu danh sách theo đúng thứ tự nhận vào, tối
    đa min(3, max_cards) và không âm. Mỗi card có key, count (len task_ids) và
    events tóm tắt từ dev (chỉ giữ suite, passed, attempt, failed_tags).
    config ánh xạ đường dẫn tương đối (system_prompt.md, skills/*.md,
    memory.jsonl) sang nội dung của snapshot. Không gửi nội dung test hoặc
    metadata riêng của evaluator. Từ chối cụm ngoài dev
    bằng ValueError. Ví dụ 5 cụm dev với max_cards=9 cho tối đa 3 card.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    if max_cards < 0:
        raise ValueError("max_cards phải không âm")
    for cluster in clusters:
        if cluster.get("split") != "dev":
            raise ValueError("Chỉ được phản tư trên cụm thuộc split dev")
        for item in cluster.get("evidence", []):
            if item.get("split", "dev") != "dev":
                raise ValueError("Evidence phải thuộc split dev")

    limit = min(3, max_cards)
    cards = []
    for cluster in clusters[:limit]:
        events = []
        for item in cluster.get("evidence", []):
            event = item.get("event")
            if isinstance(event, dict):
                events.append({
                    "suite": event.get("suite"),
                    "passed": event.get("passed"),
                    "attempt": event.get("attempt"),
                    "failed_tags": event.get("failed_tags", []),
                })
        cards.append({
            "key": cluster["key"],
            "count": len(cluster.get("task_ids", [])),
            "events": events,
        })

    payload = {
        "split": "dev",
        "cards": cards,
        "config": _read_mutable_config(Path(config_dir)),
    }
    system_msg = (
        "Propose exactly one JSON object matching the Proposal schema "
        "(change_type, target_file, content, target_cluster, hypothesis, "
        "predicted_delta_pp, predicted_token_change_pct) based strictly on the dev summary."
    )
    return [
        {"role": "system", "content": system_msg},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]


def make_candidate(proposal: Proposal, base_dir: Path, out_dir: Path) -> Path:
    """Áp Proposal lên bản sao snapshot base_dir và trả đường dẫn out_dir.

    Tạo đúng 1 thay đổi cấu hình, rồi gọi write_candidate_record(out_dir,
    proposal, before, after) với nội dung trước và sau của target_file để ghi
    diff cạnh out_dir và results/candidate.json. edit_prompt và add_skill thay
    hoặc tạo cả tệp, add_memory nối vào cuối memory.jsonl. Không sửa
    state.json: checksum memory do bước release tính lại, sửa ở đây sẽ thành
    tệp đổi thứ hai và bị guard từ chối. Giữ nguyên các tệp khác. Từ chối ghi đè thư mục
    ứng viên, skill trùng và thay đổi rỗng bằng ValueError. Lỗi đọc hoặc ghi
    có thể gây OSError. Ví dụ nối 3 dòng memory chỉ đổi 1 tệp và sinh 1 diff.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    base_dir = Path(base_dir)
    out_dir = Path(out_dir)
    if out_dir.exists():
        raise ValueError("Thư mục ứng viên đã tồn tại")

    kind = proposal.change_type
    target_rel = proposal.target_file
    if kind == "edit_prompt" and target_rel == "system_prompt.md":
        src_file = base_dir / target_rel
        before = src_file.read_text(encoding="utf-8") if src_file.is_file() else ""
        after = proposal.content
    elif kind == "add_skill" and re.fullmatch(r"skills/[\w-]+\.md", target_rel):
        src_file = base_dir / target_rel
        if src_file.exists():
            raise ValueError("Tệp skill đã tồn tại")
        before = ""
        after = proposal.content
    elif kind == "add_memory" and target_rel == "memory.jsonl":
        src_file = base_dir / target_rel
        before = src_file.read_text(encoding="utf-8") if src_file.is_file() else ""
        addition = proposal.content.strip()
        if not addition:
            raise ValueError("Nội dung memory rỗng")
        prefix = before if (not before or before.endswith("\n")) else before + "\n"
        after = prefix + addition + "\n"
    else:
        raise ValueError("change_type hoặc target_file không hợp lệ")

    if not after.strip() or after.replace("\r\n", "\n") == before.replace("\r\n", "\n"):
        raise ValueError("Thay đổi cấu hình rỗng hoặc không khác bản gốc")

    shutil.copytree(base_dir, out_dir)
    dest = out_dir / target_rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(after.replace("\r\n", "\n"))

    write_candidate_record(out_dir, proposal, before, after.replace("\r\n", "\n"))
    return out_dir
