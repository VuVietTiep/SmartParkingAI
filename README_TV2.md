# Module nhận diện biển số

Phụ trách: Vũ Đức Hải

## Chức năng
- Phát hiện biển số bằng YOLO, đọc ký tự bằng EasyOCR.
- Hỗ trợ ghép chữ biển 1 dòng và 2 dòng, chuẩn hóa biển số.
- Lọc ghi trùng khi xử lý nhiều khung hình.

## Chạy thử
    python -m unittest discover -s tests
    python -m scripts.demo anh_bien_so.jpg

## Trạng thái
Chưa có mô hình phát hiện biển số đã huấn luyện, nên hiện dùng ảnh cắt sát biển.
