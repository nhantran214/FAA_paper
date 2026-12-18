# Đặt bút bi theo hợp đồng khung - Giao thiếu 30 hộp

Công ty TNHH Văn phòng phẩm Minh Anh, một doanh nghiệp có quy mô 150 nhân sự và 30 cửa hàng văn phòng phẩm trên toàn quốc, đang thực hiện việc mua hàng theo hợp đồng khung. Trong trường hợp này, công ty đặt mua 500 hộp bút bi theo hợp đồng khung, với đơn giá 60.000đ/hộp. Tuy nhiên, khi giao hàng, chỉ nhận được 470 hộp, thiếu 30 hộp so với số lượng đã đặt. Thủ kho báo cáo sự chênh lệch này, và hệ thống đề xuất thanh toán theo số lượng đã nhận, đồng thời yêu cầu nhà cung cấp giao bù 30 hộp còn thiếu. Kế toán trưởng phê duyệt đề nghị chi thanh toán 470 hộp và xử lý ngoại lệ. Trường hợp dừng lại sau khi thanh toán hoàn tất.

## Diễn biến

1. **DP-MA** khởi tạo case với tiêu đề "Đặt bút bi theo hợp đồng khung - Giao thiếu 30 hộp".
2. **DE-MH** tạo phiếu đặt hàng **PO-MA-2604** với 500 hộp bút bi từ nhà cung cấp **NCC-01**.
3. **THU-KHO** xác nhận nhận được 470 hộp bút bi và tạo phiếu nhập **GRN-MA-2604**.
4. **DE-MH** so sánh số lượng nhận được và số lượng đặt, phát hiện thiếu 30 hộp, ghi nhận ngoại lệ.
5. **DE-MH** ghi nhận ngoại lệ "Giao thiếu 30 hộp bút bi".
6. **DE-MH** tính tổng số tiền cần thanh toán (470 × 60.000 + VAT 10%) và tạo đề nghị chi **PAY-MA-2604**.
7. **DE-MH** gửi đề nghị chi **APR-MA-2604** để phê duyệt.
8. **NCC-01** gửi hóa đơn mua **VINV-MA-2604** với số lượng 470 hộp bút bi.
9. **DE-MH** kiểm tra khớp hóa đơn, đơn đặt hàng và phiếu nhập.
10. **KTT** phê duyệt đề nghị chi **APR-MA-2604** với giá trị 31.020.000 đồng.
11. **DE-MH** thực hiện thanh toán 31.020.000 đồng cho **NCC-01**.
12. **DP-MA** dừng case với lý do "Hoàn tất xử lý ngoại lệ giao thiếu 30 hộp".

## Quy định áp dụng

- **KB-01**: Quy trình phê duyệt đề nghị chi: Đề nghị chi đến 50.000.000 đồng được phê duyệt bởi **KTT** (Kế toán trưởng).
