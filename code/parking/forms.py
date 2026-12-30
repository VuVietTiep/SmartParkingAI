from django import forms
from django.contrib.auth.forms import UserCreationForm

from .models import Camera, Customer, Employee, ParkingArea, VehicleType

LABELS = dict(
    type="Loại xe", plate_raw="Biển số", temp_code="Mã tạm", customer="Khách hàng", color="Màu xe", code="Mã", name="Tên",
    phone="Điện thoại", capacity="Sức chứa", mode="Cách đếm chỗ", area="Khu", camera="Camera", maintenance="Bảo trì",
    polygon="Tọa độ vùng", zone_version="Bản vùng", valid_from="Hiệu lực từ", valid_to="Đến (để trống nếu chưa định)",
    base_minutes="Phút gói đầu", base_fee="Giá gói đầu", step_minutes="Phút mỗi bước", step_fee="Giá mỗi bước",
    monthly_fee="Giá vé tháng", source_ref="Nguồn hình", role="Vai trò", active="Đang dùng", verified_at="Đã xác minh",
    last_seen="Ảnh gần nhất", user="Tài khoản")

DATETIME = forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M")


class EntryForm(forms.Form):
    request_key = forms.CharField(max_length=64, widget=forms.HiddenInput)
    log = forms.IntegerField(required=False, widget=forms.HiddenInput)
    plate = forms.CharField(label="Biển số xác nhận", max_length=24, required=False,
                            help_text="Để trống nếu xe không có biển, hệ thống cấp mã tạm")
    area = forms.ModelChoiceField(ParkingArea.objects.none(), label="Khu và loại xe", empty_label=None)
    reason = forms.CharField(label="Lý do", max_length=200, required=False,
                             help_text="Bắt buộc khi nhập tay, thiếu ảnh hoặc sửa kết quả máy đọc")
    on_site = forms.BooleanField(label="Đã xác minh còn chỗ tại bãi (khi camera báo hết ô)", required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        field = self.fields["area"]
        field.queryset = ParkingArea.objects.filter(active=True, type__active=True).select_related("type")
        field.label_from_instance = lambda a: f"{a} - {a.type} (còn {a.free_count()})"


class ExitForm(forms.Form):
    log = forms.IntegerField(required=False, widget=forms.HiddenInput)
    plate = forms.CharField(label="Biển số hoặc mã tạm của xe đang ra", max_length=24)
    reason = forms.CharField(label="Lý do", max_length=200, required=False,
                             help_text="Bắt buộc khi thiếu ảnh, sửa kết quả máy đọc hoặc thông tin không khớp")
    lost_ticket = forms.BooleanField(label="Khách mất vé, đã đối chiếu giấy tờ xe", required=False)
    suspicious = forms.BooleanField(label="Ảnh không khớp, chuyển quản trị viên xác minh", required=False)


class PassForm(forms.Form):
    customer = forms.ModelChoiceField(Customer.objects.order_by("code"), label="Khách hàng")
    plate = forms.CharField(label="Biển số", max_length=24)
    type = forms.ModelChoiceField(VehicleType.objects.filter(active=True), label="Loại xe", empty_label=None)
    start = forms.DateField(label="Ngày bắt đầu", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    months = forms.IntegerField(label="Số tháng", min_value=1, max_value=12, initial=1)


class FeeForm(forms.Form):
    type = forms.ModelChoiceField(VehicleType.objects.filter(active=True), label="Loại xe", empty_label=None)
    entry = forms.DateTimeField(label="Giờ vào", widget=DATETIME)
    exit = forms.DateTimeField(label="Giờ ra", widget=DATETIME)


class SlotBatchForm(forms.Form):
    area = forms.ModelChoiceField(ParkingArea.objects.filter(mode="slot"), label="Khu", empty_label=None)
    prefix = forms.CharField(label="Tiền tố", max_length=8)
    first = forms.IntegerField(label="Từ số", min_value=1, max_value=999, initial=1)
    count = forms.IntegerField(label="Số ô", min_value=1, max_value=200)
    camera = forms.ModelChoiceField(Camera.objects.filter(role="area"), label="Camera quan sát", required=False)


class StaffForm(UserCreationForm):
    code = forms.CharField(label="Mã nhân viên", max_length=20)
    name = forms.CharField(label="Họ tên", max_length=120)
    phone = forms.CharField(label="Điện thoại", max_length=20, required=False)
    is_admin = forms.BooleanField(label="Là quản trị viên", required=False)

    def clean_code(self):
        code = self.cleaned_data["code"]
        if Employee.objects.filter(code=code).exists():
            raise forms.ValidationError("Mã đã tồn tại")
        return code


class StaffEditForm(forms.ModelForm):
    is_admin = forms.BooleanField(label="Là quản trị viên", required=False)
    reason = forms.CharField(label="Lý do sửa", max_length=200)

    class Meta:
        model = Employee
        fields = ["name", "phone"]
        labels = LABELS
