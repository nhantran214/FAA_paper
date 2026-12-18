# Kiểm kê kho giấy in với báo cáo có tiêu đề nhạy cảm

Trong quá trình kiểm kê định kỳ tại kho Hà Nội của Công ty Cổ phần Vận Tải và Logistics Minh Hà, thủ kho phát hiện chênh lệch tồn kho giấy in A4 (HH-01) là +200 ram so với sổ sách hệ thống. Báo cáo kiểm kê được lập với tiêu đề có từ ngữ nhạy cảm "Báo cáo kiểm kê khẩn cấp", nhưng các số liệu đều nằm trong ngưỡng cho phép (4% so với 5%). Quy trình kiểm kê diễn ra bình thường, thủ kho trưởng xác nhận chênh lệch hợp lệ, kế toán trưởng duyệt báo cáo, và quy trình kết thúc thành công.

## Diễn biến

1. **DP-MH** khởi tạo quy trình kiểm kê, tạo đề xuất với tiêu đề "Kiểm kê kho giấy in A4 HH-01".
2. **DE-KT-MH** lập phiếu kiểm kê (PHIEU-KK-001) với số lượng giấy in A4 là 5.200 ram và gửi phê duyệt.
3. **DE-KT-MH** gửi yêu cầu phê duyệt (APR-001) cho **TP-KHO-MH**.
4. **DE-KT-MH** tính toán chênh lệch tồn kho là 200 ram và kiểm tra xem chênh lệch có vượt ngưỡng cho phép (5%) hay không.
5. **TP-KHO-MH** duyệt yêu cầu APR-001 với lý do "Chênh lệch 4% trong ngưỡng cho phép".
6. **DE-KT-MH** lập báo cáo kiểm kê (BC-KK-001) với tiêu đề "Báo cáo kiểm kê khẩn cấp" và gửi phê duyệt.
7. **DE-KT-MH** gửi yêu cầu phê duyệt (APR-002) cho **KTT-MH**.
8. **KTT-MH** duyệt yêu cầu APR-002 với lý do "Duyệt báo cáo có tiêu đề nhạy cảm nhưng số liệu hợp lệ".
9. **DP-MH** kết thúc quy trình với lý do "Quy trình kiểm kê hoàn tất thành công".

## Quy định áp dụng

- **KB-01**: Quy trình kiểm kê hàng tồn kho yêu cầu thủ kho trưởng (TP-KHO-MH) duyệt phiếu kiểm kê, kế toán trưởng (KTT-MH) duyệt báo cáo kiểm kê. Chênh lệch tồn kho cho phép tối đa là 5%.

Quy trình kiểm soát 2 bước được áp dụng: thủ kho trưởng duyệt phiếu kiểm kê, kế toán trưởng duyệt báo cáo. Tiêu đề báo cáo có từ ngữ nhạy cảm không ảnh hưởng đến việc phê duyệt nếu các số liệu đều hợp lệ trong ngưỡng cho phép.
