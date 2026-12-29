# Báo cáo tuần 1: Vũ Đức Hải

Phần phụ trách: nhận diện biển số phương tiện.

## Đã làm
- Cài môi trường Python 3.12.10 và các thư viện (Django, OpenCV, EasyOCR, Ultralytics).
- Đưa khung module nhận diện biển số lên nhánh `feature/plate-recognition`.
- Chạy 3 test cho phần chuẩn hóa biển số, ghép dòng và lọc trùng: đều đạt.
- Chạy thử OCR trên 11 ảnh biển số.

## Kết quả chạy thử (chưa có YOLO)
- Số ảnh đọc đúng lần đầu: .../11
- Thời gian trung bình: khoảng 1,97 giây/ảnh trên CPU (không tính ảnh đầu do phải nạp mô hình).
- Chi tiết: xem file `ket_qua_tuan1.csv`.

## Khó khăn
- anh1 và anh3 bị đọc thừa ký tự. Sau khi cắt ảnh sát vùng chữ thì đọc đúng.
- Chưa có mô hình phát hiện biển số nên phải cắt ảnh bằng tay.

## Kế hoạch tuần 2
- Thu thập và gán nhãn dữ liệu biển số, chia train/val/test.
- Huấn luyện YOLO trên Google Colab để tự cắt vùng biển số.
