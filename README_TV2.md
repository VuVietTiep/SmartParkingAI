# Phần TV2 (Hải): nhận diện biển số

## Chạy thử
    python -m unittest discover -s tests
    python -m scripts.demo anh_bien_so.jpg

Khi chưa có `ai/plate/weights/best.pt`, chương trình đọc cả ảnh, nên dùng ảnh đã cắt sát biển.

## Giao tiếp với web
`recognize_plate(image)` trả về: plate, raw_text, confidence, valid, bbox, model, elapsed_ms.

## Ghép vào Django (sau khi TV1 có app `parking` với Camera, ParkingSession)
1. Chép `ai/`, `recognition/`, `scripts/`, `tests/` vào thư mục có `manage.py`.
2. Thêm `"recognition"` vào INSTALLED_APPS, đặt MEDIA_ROOT = BASE_DIR / "media".
3. `python manage.py makemigrations recognition` rồi `python manage.py migrate`.

## Dữ liệu huấn luyện
- Ảnh biển số Việt Nam được phép sử dụng, nhãn định dạng YOLO, 1 lớp `plate`.
- Chia train/val/test khoảng 70/20/10. Ảnh đánh giá không được nằm trong tập train.
- Đưa dataset, `media/`, `*.pt` vào `.gitignore`; gửi `best.pt` cho nhóm qua Drive.

## Cần thống nhất với TV1
- `User` dùng model mặc định của Django hay model riêng (chọn trước lần migrate đầu).
- Cột `actor_id`, `entry_by`, `exit_by`, `cashier_id`, `issuer_id` không được đặt unique,
  vì một người thao tác nhiều lần.
- `actor_id` bắt buộc: nếu camera tự nhận diện thì cần một tài khoản "system",
  hoặc đổi cột này thành cho phép rỗng.
- Tra xe bằng `Vehicle.plate_key` với giá trị từ `make_plate_key()`.
