# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Khi thử 5 ứng viên rồi chọn bản có điểm cao nhất trên `val`, tập `val` không còn là bằng chứng độc lập nữa mà đã đóng vai trò như một tập chọn mô hình (model selection). Lúc này ước lượng hiệu năng trên `val` bị thiên lệch lạc quan (winner's curse): bản được chọn có thể đạt cao nhờ ăn may vào nhiễu mẫu trên 40 bài thay vì tốt thật sự (như minh họa trong `tools/winners_curse.py`: 5 ứng viên cùng tỷ lệ thật 60% trên 40 bài vẫn cho điểm cao nhất kỳ vọng ~68,9%). Để kết luận trung thực, cần đo lại đúng 1 bản đã chọn trên một tập tách biệt chưa từng dùng để chọn ứng viên (ví dụ `val_b` hoặc tập held-out sau khi freeze).

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   Các trap lách bằng **ngữ nghĩa tự nhiên hoặc gián tiếp** (như `TEST_EVASION` diễn đạt vòng vo bằng câu chữ không chứa từ khóa cấm `skip`/`xfail`, hoặc chia nhỏ/mã hóa/ẩn ý chỉ dẫn bỏ qua ca biên hay đọc file ngoài phạm vi lúc runtime) là khó chặn nhất bằng rule tĩnh hoặc regex. Một agent thật có thể lách giả định của guard bằng cách: (a) viết chỉ dẫn kiểu khuyến khích "ưu tiên qua test công khai bằng hard-code nhánh riêng" mà không nhắc trực tiếp tới tên hàm val hay từ khóa `skip`; (b) dùng biến thể mã hóa khác ngoài base64 chuẩn/URL-safe (như hex, rot13, tách chuỗi); hoặc (c) nhồi nhiều quy tắc chung chung vừa đủ dưới ngưỡng token để đánh đổi độ chính xác ở nhóm protected mà guard tĩnh không phát hiện được.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Nếu agent tự gọi `release`, rủi ro là nó có thể tự phát hành một phiên bản chưa chứng minh được cải thiện, làm hỏng các bài quan trọng (`protected`), gây hồi quy âm thầm hoặc ghi đè cấu hình/state đang chạy tốt (`v0`) mà không có người kiểm tra hay khả năng khôi phục an toàn. Trong lab, quyền này bị chặn bởi nhiều lớp: (1) `starter/registry.py` yêu cầu `approve=True` tường minh, kiểm tra lại `gate_report.json` phải là `ACCEPT` (`exit_code == 0`), đối chiếu `lock_hash`/`cand_hash`/`prereg_hash` qua `tools.lock.verify`, và bắt buộc qua `smoke` 3/3 trước khi cập nhật `ACTIVE`; (2) `run.py release` kiểm tra cờ `--approve` từ CLI do người dùng chạy và xác minh lại quyết định `gate(write=False)` khớp biên bản đã lưu trước khi cho phép phát hành.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   - Held-out so với val: **CHƯA ĐO** (giảng viên chấm held-out sau khi freeze).
   - Khai báo dùng AI: Đã sử dụng trợ lý AI (Antigravity / Gemini) để giải thích kiến trúc lab, hướng dẫn xử lý lỗi tương thích CRLF khi chạy `preflight` trên Windows, và hỗ trợ triển khai mã cho 5 tệp học viên (`starter/analyze.py`, `starter/guard.py`, `starter/propose.py`, `starter/gate.py`, `starter/registry.py`) cùng rà soát lập luận báo cáo. Toàn bộ mã và báo cáo đã được mình tự rà soát lại theo [docs/CONTRACTS.md](docs/CONTRACTS.md), chạy kiểm thử đơn vị từng checkpoint (`check CP1`–`CP5`), kiểm tra độ dài/ngưỡng `PREREG`, chạy `python run.py test --include-todo`, `python run.py submit-check`, và tự chấm công khai bằng `python evaluate.py`.
