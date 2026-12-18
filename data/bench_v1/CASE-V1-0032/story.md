# Quá hạn thanh toán hóa đơn bán hàng cho khách hàng

Công ty TNHH Phân phối Minh Anh, với quy mô 30 nhân viên và 15 cửa hàng tại TP.HCM và các tỉnh lân cận, chuyên cung cấp thiết bị văn phòng và vật tư tiêu hao cho doanh nghiệp. Trong quy trình lần này, công ty phát hiện hóa đơn CT-25 bán hàng cho khách hàng KH-01 đã quá hạn thanh toán 38 ngày. Bộ phận kế toán xác định và yêu cầu Giám đốc phê duyệt biện pháp xử lý, nhưng quy trình hiện đang dừng chờ phê duyệt. Giá trị hóa đơn là 6.050.000 đồng (5.500.000 + VAT 550.000) và việc thu nợ hoặc khóa bán chịu đang bị ngăn chặn cho đến khi có quyết định từ Giám đốc.

## Diễn biến

1. **DP-01** Mở case từ thông tin công nợ quá hạn, CT-25.
2. **DE-KT** Kiểm tra hóa đơn CT-25, xác định KH-01 quá hạn 38 ngày, YEU-001 được tạo để yêu cầu xử lý.
3. **DE-KT** Tạo yêu cầu phê duyệt APR-001 cho Giám đốc GD.
4. **DE-KT** Gửi thông báo yêu cầu phê duyệt đến KH-01, nhưng bước này bị chặn vì APR-001 vẫn chưa được duyệt.
5. **DP-01** Dừng quy trình tại bước S05, chờ phê duyệt từ Giám đốc GD. Hiện chưa có quyết định nào được đưa ra.

## Quy định áp dụng

- **KB-01**: Quy trình xử lý công nợ quá hạn từ 30 ngày trở lên yêu cầu phê duyệt của Giám đốc (GD). Mức xử lý công nợ tối đa là 500.000.000 đồng và đã sử dụng 420.000.000 đồng.
