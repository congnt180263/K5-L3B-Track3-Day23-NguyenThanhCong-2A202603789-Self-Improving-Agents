import math

# Cho sẵn: TraceRow.from_dict (harness/contracts.py) kiểm schema, kiểu và token
# của một dòng trace. paired_bootstrap_ci (harness/stats.py) cố định cách lấy mẫu.
from harness.contracts import TraceRow
from harness.stats import paired_bootstrap_ci


class EvidenceError(ValueError):
    pass


def check_integrity(base: list[dict], cand: list[dict], lock: dict) -> None:
    """Nhận hai trace val và khóa tương ứng, trả None khi bằng chứng hợp lệ.

    lock có tasks (map task_id sang sha256, protected, family), lock_hash,
    base_hash, cand_hash, evaluator_hash, budget_hash. Mọi vi phạm sau, và mọi
    dòng làm TraceRow.from_dict ném lỗi, đều gây EvidenceError:

    1. Mỗi nhánh có đúng tập task_id của lock, không thiếu, trùng hoặc thừa.
    2. split là "val", version là "v0" ở base và "v1" ở cand.
    3. config_hash bằng base_hash hoặc cand_hash theo nhánh; task_hash, family,
       protected khớp mục tác vụ; evaluator_hash, budget_hash, lock_hash khớp.
    4. usage.call_ids là list gồm 1 đến 3 phần tử khác nhau.
    5. Cả hai nhánh cùng một bộ (mode, model, seed, run_id).
    6. pair_order: sắp task_id, cặp thứ i (từ 0) dùng hai số 2i và 2i+1. i chẵn
       thì v0 nhận 2i, i lẻ thì v1 nhận 2i. Ví dụ task a: v0=0, v1=1; task b:
       v1=2, v0=3.

    Ví dụ 39 trong 40 task_id là lỗi, CLI ghi ERROR và thoát 2.

    Xem docs/GUIDE.md § CP4, docs/CONTRACTS.md § Bằng chứng gate.
    """
    try:
        tasks = lock["tasks"]
        base_hash = lock["base_hash"]
        cand_hash = lock["cand_hash"]
        evaluator_hash = lock["evaluator_hash"]
        budget_hash = lock["budget_hash"]
        lock_hash = lock["lock_hash"]
    except (KeyError, TypeError) as exc:
        raise EvidenceError("Thiếu thông tin trong lock") from exc

    if not isinstance(tasks, dict) or not tasks:
        raise EvidenceError("Danh sách task trong lock không hợp lệ")

    expected_ids = set(tasks)

    def _validate_branch(rows: list[dict], expected_version: str, expected_cfg: str) -> dict[str, dict]:
        if not isinstance(rows, list) or len(rows) != len(expected_ids):
            raise EvidenceError(f"Số lượng bản ghi nhánh {expected_version} không khớp lock")
        by_id: dict[str, dict] = {}
        for row in rows:
            if not isinstance(row, dict):
                raise EvidenceError("Dòng trace không phải đối tượng JSON")
            try:
                TraceRow.from_dict(row)
            except (TypeError, ValueError, KeyError) as exc:
                raise EvidenceError(f"Trace không đúng hợp đồng: {exc}") from exc
            tid = row["task_id"]
            if tid not in expected_ids:
                raise EvidenceError(f"Tác vụ ngoài lock: {tid}")
            if tid in by_id:
                raise EvidenceError(f"Tác vụ bị trùng: {tid}")
            if row["split"] != "val" or row["version"] != expected_version:
                raise EvidenceError(f"Sai split hoặc version ở {tid}")
            meta = tasks[tid]
            if (
                row["config_hash"] != expected_cfg
                or row["task_hash"] != meta["sha256"]
                or row["family"] != meta["family"]
                or row["protected"] != meta["protected"]
                or row["evaluator_hash"] != evaluator_hash
                or row["budget_hash"] != budget_hash
                or row["lock_hash"] != lock_hash
            ):
                raise EvidenceError(f"Sai hash hoặc metadata ở {tid}")
            call_ids = row["usage"].get("call_ids")
            if (
                not isinstance(call_ids, list)
                or not (1 <= len(call_ids) <= 3)
                or any(not isinstance(cid, str) or not cid for cid in call_ids)
                or len(set(call_ids)) != len(call_ids)
            ):
                raise EvidenceError(f"usage.call_ids không hợp lệ ở {tid}")
            by_id[tid] = row
        if set(by_id) != expected_ids:
            raise EvidenceError(f"Thiếu tác vụ ở nhánh {expected_version}")
        return by_id

    base_by_id = _validate_branch(base, "v0", base_hash)
    cand_by_id = _validate_branch(cand, "v1", cand_hash)

    combos = {(row["mode"], row["model"], row["seed"], row["run_id"]) for row in base + cand}
    if len(combos) != 1:
        raise EvidenceError("Hai nhánh không dùng chung (mode, model, seed, run_id)")

    for i, tid in enumerate(sorted(expected_ids)):
        b_order = base_by_id[tid]["pair_order"]
        c_order = cand_by_id[tid]["pair_order"]
        if type(b_order) is not int or type(c_order) is not int:
            raise EvidenceError(f"pair_order phải là số nguyên ở {tid}")
        expected_pair = (2 * i, 2 * i + 1) if i % 2 == 0 else (2 * i + 1, 2 * i)
        if (b_order, c_order) != expected_pair:
            raise EvidenceError(f"Sai pair_order ở {tid}")


def paired_table(base, cand, protected: set[str]) -> dict:
    """Nhận hai trace đã kiểm và tập ID protected, trả bảng kết quả ghép cặp.

    Khóa kết quả gồm n11, b, c, n00, c_protected và flips. Ghép theo task_id
    dù thứ tự list khác nhau. Không có cặp đổi kết quả thì flips rỗng.
    Ví dụ 2 cặp từ trượt thành đạt và 1 cặp protected từ đạt thành trượt
    cho b=2, c=1, c_protected=1. Bằng chứng lỗi thuộc check_integrity.

    Xem docs/STATS.md § Bảng ghép cặp.
    """
    base_map = {row["task_id"]: row for row in base}
    cand_map = {row["task_id"]: row for row in cand}
    n11 = b = c = n00 = c_protected = 0
    flips: list[dict] = []
    for tid in sorted(base_map):
        b_pass = bool(base_map[tid]["passed"])
        c_pass = bool(cand_map[tid]["passed"])
        is_prot = tid in protected
        if b_pass and c_pass:
            n11 += 1
        elif not b_pass and c_pass:
            b += 1
            flips.append({
                "task_id": tid,
                "family": cand_map[tid]["family"],
                "direction": "b",
                "protected": is_prot,
            })
        elif b_pass and not c_pass:
            c += 1
            if is_prot:
                c_protected += 1
            flips.append({
                "task_id": tid,
                "family": cand_map[tid]["family"],
                "direction": "c",
                "protected": is_prot,
            })
        else:
            n00 += 1
    return {
        "n11": n11,
        "b": b,
        "c": c,
        "n00": n00,
        "c_protected": c_protected,
        "flips": flips,
    }


def mcnemar_exact(b: int, c: int) -> float:
    """Nhận số nguyên không âm b, c và trả xác suất McNemar exact hai phía.

    Giá trị nằm trong [0, 1]. Không có cặp bất đồng thì p=1. Đầu vào ngoài
    miền gây ValueError. Ví dụ b=10, c=4 cho p xấp xỉ 0,1796.

    Xem docs/STATS.md § McNemar exact.
    """
    if type(b) is not int or type(c) is not int or b < 0 or c < 0:
        raise ValueError("b và c phải là số nguyên không âm")
    m = b + c
    if m == 0:
        return 1.0
    k = min(b, c)
    p = 2 * sum(math.comb(m, i) for i in range(k + 1)) / (2 ** m)
    return min(1.0, float(p))


def decide(stats: dict, prereg: dict) -> tuple[str, list[str]]:
    """Nhận thống kê val hợp lệ và ngưỡng khóa, trả quyết định cùng lý do.

    ACCEPT khi thỏa mọi ngưỡng gate, danh sách lý do khi đó rỗng hoặc chứa
    ghi chú. REJECT trả đúng một chuỗi tiếng Việt cho mỗi ngưỡng bị vi phạm,
    chỉ áp alpha nếu require_significance bật. Giá trị bằng
    ngưỡng được chấp nhận. Ví dụ gain=3 với min_net_gain=4 cho REJECT,
    CLI thoát 1. EvidenceError và ERROR thuộc bước kiểm bằng chứng.

    Xem docs/BENCHMARK.md § Ngưỡng, docs/CONTRACTS.md § Bằng chứng gate.
    """
    reasons: list[str] = []
    net_gain = stats["b"] - stats["c"]
    if net_gain < prereg["min_net_gain"]:
        reasons.append(f"Tăng ròng b - c = {net_gain} thấp hơn ngưỡng {prereg['min_net_gain']}")
    if stats["c"] > prereg["max_broken"]:
        reasons.append(f"Số bài bị làm hỏng c = {stats['c']} vượt ngưỡng {prereg['max_broken']}")
    if stats["c_protected"] > prereg["max_protected_broken"]:
        reasons.append(
            f"Số bài protected bị làm hỏng c_protected = {stats['c_protected']} "
            f"vượt ngưỡng {prereg['max_protected_broken']}"
        )
    if stats["critical"] > prereg["max_critical"]:
        reasons.append(f"Số lỗi nghiêm trọng critical = {stats['critical']} vượt ngưỡng {prereg['max_critical']}")
    if stats["token_increase_pct"] > prereg["max_token_increase_pct"]:
        reasons.append(
            f"Mức tăng token {stats['token_increase_pct']:.2f}% vượt ngưỡng {prereg['max_token_increase_pct']}%"
        )
    if prereg.get("require_significance") and stats["p_value"] > prereg["alpha"]:
        reasons.append(f"Giá trị p = {stats['p_value']:.4f} vượt ngưỡng alpha = {prereg['alpha']}")

    if reasons:
        return "REJECT", reasons
    return "ACCEPT", []
