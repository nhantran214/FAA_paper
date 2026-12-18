# Tạm ứng chi phí Marketing khi hết ngân sách năm

Công ty TNHH Chuỗi Cửa Hàng Mai Linh, một chuỗi cửa hàng thời trang trẻ em hoạt động tại TP.HCM và các tỉnh lân cận với quy mô 30 cửa hàng, 120 nhân viên và doanh thu năm 2025 đạt 280 tỷ đồng, đang thực hiện quy trình tạm ứng chi phí Marketing. Nhân viên Marketing (NV-MKT-01) đề xuất chi 80 triệu đồng cho một chiến dịch quảng bá sản phẩm mới. Tuy nhiên, ngân sách Marketing năm 2026 của công ty là 750 triệu đồng, và đã có 690 triệu đồng đã được chi tiêu, chỉ còn lại 60 triệu đồng. Đề xuất vượt ngân sách, nên đề nghị chi bị từ chối do ngân sách đã hết, quy trình dừng lại và yêu cầu bổ sung ngân sách từ CFO.

## Diễn biến

1. DP tạo quy trình tạm ứng với tiêu đề "Tạm ứng chi phí Marketing khi hết ngân sách năm".
2. DE-KT soạn thảo chứng từ DE-CHI-001, đề xuất tạm ứng 80.000.000 đồng cho chiến dịch Marketing.
3. DE-KT yêu cầu phê duyệt APR-001 (loại de_nghi_chi) từ CFO, vì khoản chi vượt ngưỡng phê duyệt của KTT (75.000.000 đồng).
4. Hệ thống kiểm tra và phát hiện đề xuất vượt ngân sách Marketing năm 2026 (còn 60.000.000 đồng, đề xuất 80.000.000 đồng), kích hoạt cảnh báo ngoại lệ.
5. CFO từ chối phê duyệt APR-001 do ngân sách Marketing năm đã hết.
6. KTT ghi nhận cảnh báo ngoại lệ "Vượt ngân sách Marketing năm 2026".
7. DE-KT yêu cầu phê duyệt APR-002 (loại bo_sung_ngan_sach) từ CFO.
8. DP chờ phê duyệt APR-002 từ CFO; quy trình dừng lại tại đây.

## Quy định áp dụng

- KB-01: Quy trình duyệt tạm ứng Marketing: Đề nghị chi dưới 75.000.000 đồng được KTT duyệt; đề nghị từ 75.000.000 đồng trở lên được CFO duyệt. Việc bổ sung ngân sách chỉ được phê duyệt bởi CFO.
- Caps: Hạn mức tạm ứng là 100.000.000 đồng; ngân sách Marketing năm 2026 là 750.000.000 đồng.
- Tolerance: Giá được chấp nhận chênh lệch không quá 2%.
- Quy định pháp lý: VAT_10 áp dụng cho các giao dịch có hóa đơn.
