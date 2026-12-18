# Kiểm kê hàng tồn kho phát hiện tài sản hư hỏng và mất

Công ty TNHH Phân phối An Phát, với quy mô 120 nhân viên, 30 cửa hàng bán lẻ và doanh thu hàng năm 200 tỷ VND, đang thực hiện quy trình kiểm kê hàng tồn kho tại kho hàng trung tâm. Trong đợt kiểm kê, thủ kho phát hiện 400 sản phẩm bột giặt bị thiếu và hư hỏng so với sổ sách ghi là 3.000 gói. Việc xử lý tài sản này cần được kiểm tra và phê duyệt theo quy định, nhưng tỷ lệ chênh lệch vượt quá giới hạn cho phép, khiến quy trình bị dừng chờ phê duyệt.

## Diễn biến

1. **DP-01** khởi tạo hồ sơ kiểm kê hàng tồn kho, tạo tiêu đề “Kiểm kê hàng tồn kho phát hiện tài sản hư hỏng và mất”.
2. **THU-KHO** lập biên bản kiểm tra **BB-001**, ghi nhận 200 gói bột giặt bị hư hỏng.
3. **THU-KHO** lập biên bản kiểm tra **BB-003**, ghi nhận 200 gói bột giặt bị thiếu.
4. **DE-KT** kiểm tra và tính toán tỷ lệ chênh lệch giữa tổng số sản phẩm thiếu và hư hỏng (400 gói) so với tồn kho sổ sách (3.000 gói). Tỷ lệ chênh lệch là 13,3%, vượt quá giới hạn 2% cho phép theo quy định.
5. **DE-KT** ghi nhận lỗi và yêu cầu xác minh nguyên nhân trước khi phê duyệt thanh lý.
6. **DE-KT** lập biên bản thanh lý **BB-002** cho 200 gói bột giặt bị hư hỏng.
7. **DE-KT** yêu cầu phê duyệt xử lý hàng hóa hư hỏng qua **APR-001**.
8. **DP-01** dừng tiến trình, chờ **KTT** phê duyệt **APR-001**. Hiện chưa có phản hồi từ người phê duyệt.

## Quy định áp dụng

- **KB-01**: Quy trình xử lý hàng hóa hư hỏng và thiếu hụt: hàng hóa hư hỏng được thanh lý, hàng hóa thiếu phải xác định trách nhiệm và xử lý theo quy định. Việc phê duyệt thanh lý hàng hóa hư hỏng chỉ được thực hiện sau khi kiểm tra và xác nhận chênh lệch không vượt quá 2% tồn kho sổ sách. Người phê duyệt là **KTT** (Kế toán trưởng).
