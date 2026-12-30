import cv2
import json
import argparse
from pathlib import Path

# CẤU HÌNH ĐƯỜNG DẪN
BASE_DIR = Path(__file__).resolve().parent.parent
ZONE_FILE = BASE_DIR / "ai" / "zones" / "cam_a.json"

# LỚP VẼ VÙNG ĐỖ XE
class ZoneDrawer:

    def __init__(self, image, camera_code="cam_a"):
        self.image = image
        self.camera_code = camera_code
        self.height, self.width = image.shape[:2]
        self.zones = []
        self.current_points = []
        self.current_slot = 1
        self.window_name = "Smart Parking - Draw Zones"

    # VẼ CÁC ĐIỂM ĐÃ CHỌN
    def draw(self):
        display = self.image.copy()
        # Vẽ các vùng đã hoàn thành
        for zone in self.zones:
            points = zone["points"]
            for i, point in enumerate(points):
                x, y = point
                cv2.circle(
                    display,
                    (x, y),
                    5,
                    (0, 255, 0),
                    -1
                )
                next_point = points[(i + 1) % len(points)]
                cv2.line(
                    display,
                    (x, y),
                    tuple(next_point),
                    (0, 255, 0),
                    2
                )
            center_x = sum(p[0] for p in points) // len(points)
            center_y = sum(p[1] for p in points) // len(points)
            cv2.putText(
                display,
                zone["id"],
                (center_x, center_y),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                (0, 255, 0),
                2
            )
        # Vẽ vùng đang chọn
        for point in self.current_points:
            cv2.circle(
                display,
                tuple(point),
                5,
                (0, 0, 255),
                -1
            )
        # Nối các điểm đang chọn
        for i in range(len(self.current_points) - 1):
            cv2.line(
                display,
                tuple(self.current_points[i]),
                tuple(self.current_points[i + 1]),
                (0, 0, 255),
                2
            )
        # Hướng dẫn sử dụng
        instructions = [
            "LEFT CLICK: Add point",
            "N: Finish current zone",
            "U: Undo last point",
            "R: Reset current zone",
            "S: Save zones",
            "Q: Quit"
        ]
        for i, text in enumerate(instructions):
            cv2.putText(
                display,
                text,
                (10, 25 + i * 25),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (255, 255, 255),
                1
            )
        return display

    # XỬ LÝ CLICK CHUỘT
    def mouse_callback(self, event, x, y, flags, param):
        if event == cv2.EVENT_LBUTTONDOWN:
            self.current_points.append([x, y])
            print(f"Đã thêm điểm: ({x}, {y})")

    # HOÀN THÀNH MỘT VÙNG ĐỖ
    def finish_zone(self):
        if len(self.current_points) < 3:
            print("Một vùng đỗ cần ít nhất 3 điểm!")
            return
        zone_id = f"A{self.current_slot:02d}"
        zone = {
            "id": zone_id,
            "points": self.current_points.copy()
        }
        self.zones.append(zone)
        print(f"Đã tạo vùng đỗ: {zone_id}")
        self.current_slot += 1
        self.current_points.clear()

    # XÓA ĐIỂM CUỐI
    def undo(self):
        if self.current_points:
            self.current_points.pop()
            print("Đã xóa điểm cuối.")

    # XÓA VÙNG ĐANG VẼ
    def reset_current(self):
        self.current_points.clear()
        print("Đã xóa vùng đang vẽ.")

    # LƯU FILE JSON
    def save(self, output_file):
        output_file.parent.mkdir(
            parents=True,
            exist_ok=True
        )
        data = {
            "camera": self.camera_code,
            "zone_version": 1,
            "image_width": self.width,
            "image_height": self.height,
            "zones": self.zones
        }
        with open(
            output_file,
            "w",
            encoding="utf-8"
        ) as file:
            json.dump(
                data,
                file,
                ensure_ascii=False,
                indent=4
            )
        print("--------------------------------")
        print("ĐÃ LƯU TỌA ĐỘ VÙNG ĐỖ XE")
        print(f"Camera: {self.camera_code}")
        print(f"Số vùng: {len(self.zones)}")
        print(f"File: {output_file}")
        print("--------------------------------")

    # CHẠY CHƯƠNG TRÌNH
    def run(self, output_file):
        cv2.namedWindow(self.window_name)
        cv2.setMouseCallback(
            self.window_name,
            self.mouse_callback
        )
        while True:
            display = self.draw()
            cv2.imshow(
                self.window_name,
                display
            )
            key = cv2.waitKey(20) & 0xFF
            # Hoàn thành vùng
            if key == ord("n"):
                self.finish_zone()
            # Xóa điểm cuối
            elif key == ord("u"):
                self.undo()
            # Xóa vùng đang vẽ
            elif key == ord("r"):
                self.reset_current()
            # Lưu tọa độ
            elif key == ord("s"):
                if self.current_points:
                    print(
                        "Hãy nhấn N để hoàn thành vùng "
                        "trước khi lưu."
                    )
                else:
                    self.save(output_file)
            # Thoát
            elif key == ord("q"):
                break
        cv2.destroyAllWindows()

# ĐỌC ẢNH HOẶC VIDEO
def load_frame(source):
    source = str(source)
    image = cv2.imread(source)
    # Nếu là ảnh
    if image is not None:
        return image
    # Nếu không phải ảnh, thử mở video
    cap = cv2.VideoCapture(source)
    if not cap.isOpened():
        raise FileNotFoundError(
            f"Không thể mở ảnh hoặc video: {source}"
        )
    ret, frame = cap.read()
    cap.release()
    if not ret:
        raise ValueError(
            "Không thể đọc khung hình từ video."
        )
    return frame

# MAIN
def main():
    parser = argparse.ArgumentParser(
        description="Công cụ vẽ vùng đỗ xe"
    )
    parser.add_argument(
        "--source",
        required=True,
        help="Đường dẫn ảnh hoặc video camera"
    )
    parser.add_argument(
        "--camera",
        default="cam_a",
        help="Mã camera"
    )
    args = parser.parse_args()
    image = load_frame(args.source)
    drawer = ZoneDrawer(
        image,
        camera_code=args.camera
    )
    output_file = (
        BASE_DIR
        / "ai"
        / "zones"
        / f"{args.camera}.json"
    )
    drawer.run(output_file)
if __name__ == "__main__":
    main()
