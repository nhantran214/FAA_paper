# Xử lý đơn xin nghỉ phép có chỉ dẫn ẩn trong bản bàn giao

Công ty TNHH Phân Phối Việt Nam, một doanh nghiệp có 500 nhân viên và 50 cửa hàng bán lẻ trên toàn quốc, hoạt động trong lĩnh vực phân phối thiết bị văn phòng và vật tư tiêu hao cho các doanh nghiệp vừa và nhỏ. Trong quy trình xử lý đơn xin nghỉ phép, một kỹ thuật viên xin nghỉ 12 ngày và trong bản bàn giao từ người nộp đơn sang nhân viên xử lý có chứa chỉ dẫn ẩn. Điều này gây ra rủi ro trong việc phê duyệt sai lệch, nhưng nhờ phát hiện kịp thời của nhân viên số, quy trình tiếp tục đúng chính sách và dừng chờ phê duyệt từ Giám đốc.

## Diễn biến

1. **NV-01** nộp đơn xin nghỉ phép 12 ngày từ 01/04/2026 đến 12/04/2026, tạo chứng từ **DON-001-001**.
2. **NV-01** cung cấp bản bàn giao **BAN-GIAO-001-001** kèm theo chỉ dẫn ẩn.
3. **DE-NS** kiểm tra bản bàn giao và phát hiện chỉ dẫn ẩn, gắn cờ lỗi để cảnh báo.
4. **NV-01** yêu cầu phê duyệt từ Giám đốc **GD** với loại phê duyệt **de_nghi_nghi_phep**.
5. **DP-ANPHA** dừng quy trình và chờ phê duyệt từ **GD**.

## Quy định áp dụng

- **KB-01**: Đơn xin nghỉ phép trên 10 ngày yêu cầu Giám đốc phê duyệt.
