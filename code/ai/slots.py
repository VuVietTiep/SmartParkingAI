import json
from pathlib import Path
from datetime import datetime, timezone

# ĐƯỜNG DẪN MẶC ĐỊNH
BASE_DIR = Path(__file__).resolve().parent
DEFAULT_ZONE_FILE = BASE_DIR / "zones" / "cam_a.json"

# ĐỌC DỮ LIỆU VÙNG ĐỖ
def load_zones(zone_file=None):
    if zone_file is None:
        zone_file = DEFAULT_ZONE_FILE
    zone_file = Path(zone_file)
    if not zone_file.exists():
        raise FileNotFoundError(
            f"Không tìm thấy file vùng đỗ: {zone_file}"
        )
    with open(
        zone_file,
        "r",
        encoding="utf-8"
    ) as file:
        data = json.load(file)
    if "zones" not in data:
        raise ValueError(
            "File JSON không có trường zones."
        )
    return data

# HÀM PHÁT HIỆN VỊ TRÍ ĐỖ XE
def detect_slots(
    frame=None,
    camera_code="cam_a",
    zone_file=None,
    mock_states=None
):
    """
    Hàm phát hiện vị trí đỗ xe.
    TUẦN 1:
        Trả kết quả giả để thử tích hợp.
    TUẦN 2:
        Sẽ bổ sung YOLO để phát hiện phương tiện
        và xác định trạng thái thực tế.
    Parameters
    ----------
    frame:
        Khung hình camera (tuần 1 chưa sử dụng).
    camera_code:
        Mã camera.
    zone_file:
        Đường dẫn file JSON chứa tọa độ vùng đỗ.
    mock_states:
        Dictionary trạng thái giả theo mã ô đỗ.
    Returns
    -------
    list:
        Danh sách trạng thái các ô đỗ xe.
    """
    # Đọc vùng đỗ
    data = load_zones(zone_file)
    # Thời điểm quan sát
    observed_at = datetime.now(
        timezone.utc
    ).isoformat()
    # Trạng thái giả mặc định
    if mock_states is None:
        mock_states = {}
    results = []
    for index, zone in enumerate(data["zones"]):
        slot_id = zone["id"]
        # Trạng thái giả
        state = mock_states.get(
            slot_id,
            "empty" if index % 2 == 0 else "occupied"
        )
        # Kiểm tra trạng thái hợp lệ
        if state not in ("empty", "occupied"):
            raise ValueError(
                f"Trạng thái không hợp lệ: {state}"
            )
        result = {
            "slot_id": slot_id,
            "camera_code": camera_code,
            "state": state,
            "score": 0.95,
            "zone_version": data.get(
                "zone_version",
                1
            ),
            "observed_at": observed_at
        }
        results.append(result)
    return results

# CHẠY THỬ
if __name__ == "__main__":
    try:
        results = detect_slots()
        print("\nKẾT QUẢ GIÁM SÁT BÃI ĐỖ XE")
        print("=" * 50)
        for slot in results:
            print(
                f"Ô đỗ: {slot['slot_id']} | "
                f"Trạng thái: {slot['state']} | "
                f"Độ tin cậy: {slot['score']}"
            )
        print("=" * 50)
        print(
            f"Tổng số ô đỗ: {len(results)}"
        )
    except Exception as error:
        print(f"Lỗi: {error}")