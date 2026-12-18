# Chuyển men tiêu hóa từ kho Sài Gòn sang kho Hà Nội

Công ty TNHH Dược phẩm Hoa Đà, một doanh nghiệp chuyên sản xuất và phân phối các sản phẩm dược phẩm thiết yếu trên toàn quốc, vừa hoàn thành quy trình chuyển 200 hộp men tiêu hóa từ kho Sài Gòn sang kho Hà Nội. Đây là một hoạt động thường xuyên nhằm cân đối tồn kho giữa các kho và đáp ứng nhu cầu cung ứng tại các khu vực khác nhau. Tổng giá trị chuyển kho là 80.000.000 đồng, nằm dưới mức duyệt của Kế toán trưởng, do đó quy trình được phê duyệt nhanh chóng và không phát sinh VAT.

## Diễn biến

1. **DP** Mở case với tiêu đề "Chuyển men tiêu hóa từ kho Sài Gòn sang kho Hà Nội".
2. **THU-KHO-SG** Tạo phiếu xuất kho nội bộ (PX-001), ghi nhận 200 hộp men tiêu hóa với đơn giá 400.000 đồng/hộp.
3. **DE-KHO** Yêu cầu phê duyệt (APR-001) cho phiếu xuất kho nội bộ, kiểm tra điều kiện "người lập khác người duyệt".
4. **DE-KHO** Kiểm tra vai trò của người lập (THU-KHO-SG) và người duyệt (KTT), xác nhận không trùng nhau.
5. **KTT** Duyệt yêu cầu với lý do "Số lượng và giá trị dưới hạn mức duyệt".
6. **THU-KHO-HN** Tạo phiếu nhập kho (PN-001) tại kho Hà Nội, ghi nhận nhận đủ 200 hộp men tiêu hóa.
7. **DE-KHO** Kiểm tra khớp số lượng giữa phiếu xuất (PX-001) và phiếu nhập (PN-001), kết quả là khớp.
8. **DP** Kết thúc quy trình với lý do "Quy trình chuyển kho hoàn tất".

## Quy định áp dụng

- **KB-AP-01**: Quy trình phê duyệt xuất kho nội bộ yêu cầu người lập khác người duyệt, và Kế toán trưởng có thể duyệt không giới hạn theo từng chứng từ nếu giá trị dưới 100.000.000 đồng.
