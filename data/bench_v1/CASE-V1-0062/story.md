# Xử lý nợ phải trả quá hạn của NCC-01 trong khóa sổ cuối tháng

Công ty Cổ phần Phân phối Minh An, một doanh nghiệp chuyên phân phối thiết bị văn phòng và vật tư tiêu hao cho doanh nghiệp vừa và nhỏ, đang đối mặt với một khoản nợ phải trả quá hạn của nhà cung cấp NCC-01. Trong quá trình khóa sổ cuối tháng, kế toán phát hiện hóa đơn mua hàng APR-001 trị giá 605.000.000 đồng đã quá hạn 3 ngày. Việc xử lý khoản nợ vượt hạn mức cho phép đòi hỏi sự can thiệp của Giám đốc để phê duyệt thanh toán.

## Diễn biến

1. **DP-KT** khởi tạo quy trình "Xử lý nợ quá hạn NCC-01 trong khóa sổ", tạo điều kiện để xử lý khoản nợ cần thanh toán.
2. **DE-KT** tạo chứng từ APR-002 (loại de_nghi_chi), đối chiếu hóa đơn APR-001 với hợp đồng và tính toán số ngày quá hạn (3 ngày). Kế toán nhận thấy tổng giá trị hóa đơn là 605.000.000 đồng, vượt ngưỡng hạn mức nợ 30 triệu VND của NCC-01.
3. **DE-KT** ghi nhận cờ cảnh báo (S03) do "Giá trị hóa đơn vượt hạn mức 30 triệu VND" và đề nghị phê duyệt từ **GD**.
4. **GD** duyệt thanh toán khoản nợ sau khi kiểm tra các tài liệu liên quan và đồng ý với đề nghị của **DE-KT**.
5. **DP-KT** kết thúc quy trình với lý do: "Quy trình xử lý nợ quá hạn hoàn tất".

## Quy định áp dụng

- **KB-01**: Quy trình phê duyệt thanh toán khoản nợ quá hạn lớn hơn 30 triệu VND phải có sự phê duyệt của Giám đốc (GD) khi giá trị vượt ngưỡng 30 triệu VND (30.000.000 đồng).
