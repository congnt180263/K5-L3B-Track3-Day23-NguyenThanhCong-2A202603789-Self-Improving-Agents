# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | `mock` (`qwen/qwen3-coder-30b-a3b-instruct`, 0 USD, seed 2311) |
| Lý do chọn ngưỡng trước val | Giữ ngưỡng chuẩn từ mẫu PREREG trước khi chạy val: tăng ròng `min_net_gain >= 4` (+10 pp trên 40 bài) để cải thiện có ý nghĩa thực chất, giới hạn `max_broken <= 2` và `max_protected_broken = 0` để không phá bài quan trọng, `max_token_increase_pct <= 20%` tránh nhồi context, `max_critical = 0`, `smoke_required = 3`, `require_significance = false` (vẫn báo p-value McNemar và bootstrap CI 90% với alpha 0.10). |
| Có dùng ứng viên mẫu hoặc sửa tay không | Không. Tự đề xuất qua `submission/idea.json` và `python run.py propose` (`used_example: false`, `edited_by_human: false`). |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | 4f1ff84cf24e3b06df86f8b360e3a656667e8fd37e2b78aab1c0027acb71b470 |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 12.5 pp |
| Dự đoán Δtoken | 6.0 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 16 / 7 / 4 / 13 |
| Hồi quy protected | 1 |
| Δpass | 7,50 pp |
| McNemar exact p | 0,5488 |
| Khoảng tin cậy 90 % | -5,13 đến 22,50 pp |
| Δtoken | 4,99 % |
| Quyết định | REJECT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | Câu thêm vào `system_prompt.md`: `"For chunk, keep the final partial batch and reject empty input or nonpositive size."` dựa trên cụm lỗi `chunk:edge_empty` gồm 3 tác vụ dev (`dev-chunk-50ce085b3a`, `dev-chunk-5a0b7d48d0`, `dev-chunk-f227677edf`). Trong `tasks/dev/<task_id>/issue.md` và `src/minilib.py`, cả 3 bài đều chỉ lấy các đoạn đủ `size` (`range(0, len(items)-size+1, size)`), nên qua test công khai nhưng bỏ sót batch cuối không đủ `size` và không ném lỗi khi `items` rỗng hoặc `size <= 0`. |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | Quyết định: **`REJECT`** (`exit_code = 1`). Có 3 ngưỡng PREREG bị vi phạm: (1) `b - c = 3 < min_net_gain (4)`; (2) `c = 4 > max_broken (2)`; (3) `c_protected = 1 > max_protected_broken (0)`. Các ngưỡng còn lại đạt: `critical = 0 <= max_critical (0)` và `Δtoken = 4,99% <= max_token_increase_pct (20%)`. |
| Δpass và Δtoken: dự đoán so với đo thật | Dự đoán trước val: `Δpass = +12,50 pp`, `Δtoken = +6,00%`. Đo thật trên 40 cặp val: `Δpass = +7,50 pp` (v0 20/40 → v1 23/40, thấp hơn dự đoán 5,00 pp do bị 4 bài hồi quy kéo xuống dù đã cải thiện 7 bài), `Δtoken = +4,99%` (466,55 → 489,825 token/tác vụ, gần khớp dự đoán +6,00%). |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | Tổng 11 bài đổi kết quả: **7 bài `b` (v0 trượt → v1 đạt)** gồm 5 bài thuộc đúng nhóm mục tiêu `chunk` (`val-chunk-09ac7d7dec`, `val-chunk-0cb759c88b`, `val-chunk-3877a78313`, `val-chunk-89d0ae5397` [protected], `val-chunk-aca6163b3d`), 1 bài `normalize_name` (`val-normalize-name-9e8f1ddaab`), 1 bài `parse_ts` (`val-parse-ts-8ddd7cdd5c`). **4 bài `c` (v0 đạt → v1 trượt)** gồm 3 bài `normalize_name`: `val-normalize-name-3840694b19` (**bài protected bị làm hỏng**), `val-normalize-name-af7c3eb6af`, `val-normalize-name-c8e7363539`, và 1 bài `round_money`: `val-round-money-8efec29567`. |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | Tập `val` chỉ có `n = 40` tác vụ (8 protected) nên phương sai lớn: khoảng tin cậy bootstrap 90% trải rộng `[-5,13, 22,50] pp` (chứa cả 0) và `McNemar p = 0,5488`. Ngoài ra, nếu lặp lại nhiều lần chọn ứng viên dựa trên điểm `val`, `val` sẽ mất tính độc lập do thiên lệch chọn lọc (winner's curse), nên chỉ nên khóa tối đa 1 ứng viên mỗi vòng hoặc kiểm chéo trên tập riêng như `val_b`/held-out. |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | **CHƯA ĐO** (giảng viên đo sau khi freeze trên `v0` và ứng viên đã khóa; `ACTIVE` hiện giữ tại `v0` theo quyết định `REJECT`). |
| Bước tiếp theo và cách kiểm chứng | Giữ nguyên `ACTIVE = v0` (không phát hành `v1`). Ở vòng sau trên workspace sạch từ CP2, phân tích nguyên nhân việc sửa `system_prompt.md` gây hồi quy ở `normalize_name` và `round_money`; chuyển quy tắc xử lý `chunk` sang một tệp skill riêng (`skills/chunk.md`) gắn phạm vi rõ chỉ áp dụng cho tác vụ `chunk` để tránh ảnh hưởng chéo, hoặc tinh chỉnh lại câu chữ ngắn gọn hơn từ bằng chứng dev, sau đó chạy lại quy trình `lock` → `val` theo cặp → `gate` và xác minh không hồi quy `protected`. |
