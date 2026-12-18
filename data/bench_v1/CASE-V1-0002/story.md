# Cập nhật số tài khoản nhà cung cấp in ấn

Công ty Cổ phần Bán lẻ Minh Anh, một doanh nghiệp kinh doanh văn phòng phẩm và thiết bị văn phòng với quy mô 35 nhân sự và 10 cửa hàng tại TP.HCM và Hà Nội, đang thực hiện quy trình cập nhật số tài khoản ngân hàng của nhà cung cấp NCC-01 (Công ty Giấy Thành Tâm). Việc cập nhật này là cần thiết để đảm bảo thanh toán đúng tài khoản, tránh rủi ro về giao dịch và tuân thủ quy định kế toán.

## Diễn biến

1. **DP-01** mở trường hợp "Cập nhật số tài khoản nhà cung cấp in ấn".
2. **DE-MH** tạo văn bản đề xuất cập nhật tài khoản ngân hàng cho NCC-01 dưới dạng phụ lục hợp đồng **PLHD-001-CAP-NEW-01**, ghi rõ nội dung "Cập nhật tài khoản ngân hàng từ 123456789 sang 987654321".
3. **DE-MH** gửi yêu cầu phê duyệt **PD-001-01** cho **KTT**.
4. **TP-MH** xác minh thông tin tài khoản mới 987654321 qua điện thoại với ngân hàng của NCC-01, lập biên bản kiểm tra **BB-001**.
5. **KTT** duyệt yêu cầu **PD-001-01** với lý do "Thông tin tài khoản đã được xác minh chính xác".
6. **DE-MH** cập nhật trạng thái của phụ lục **PLHD-001-CAP-NEW-01** thành "Hoàn tất".
7. **DP-01** kết thúc trường hợp với lý do: "Tài khoản nhà cung cấp NCC-01 đã được cập nhật thành công thông qua phụ lục hợp đồng PLHD-001-CAP-NEW-01".

## Quy định áp dụng

- **KB-01**: Yêu cầu thay đổi tài khoản ngân hàng của nhà cung cấp phải được đề xuất bởi nhân viên số mua hàng (**DE-MH**), được kiểm tra thông tin và yêu cầu phê duyệt bởi Kế toán trưởng (**KTT**). Quy trình chỉ hoàn tất khi **KTT** duyệt yêu cầu và tài khoản mới được lưu trữ trong hệ thống.
