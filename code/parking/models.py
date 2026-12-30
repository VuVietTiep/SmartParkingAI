import re
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models, transaction
from django.db.models import F, Q

AUTH = settings.AUTH_USER_MODEL
Money = models.PositiveIntegerField
OPTIONAL = {"null": True, "blank": True}


def normalize_plate(text):
    return re.sub(r"[^A-Z0-9]", "", (text or "").upper())


class Employee(models.Model):
    user = models.OneToOneField(AUTH, models.PROTECT)
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=120)
    phone = models.CharField(max_length=20, **OPTIONAL)
    active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class Customer(models.Model):
    user = models.OneToOneField(AUTH, models.PROTECT, **OPTIONAL)
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=120)
    phone = models.CharField(max_length=20, **OPTIONAL)
    verified_at = models.DateTimeField(**OPTIONAL)

    def __str__(self):
        return f"{self.code} - {self.name}"


class VehicleType(models.Model):
    code = models.CharField(max_length=12, unique=True)
    name = models.CharField(max_length=60)
    active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class Vehicle(models.Model):
    type = models.ForeignKey(VehicleType, models.PROTECT)
    customer = models.ForeignKey(Customer, models.PROTECT, **OPTIONAL)
    plate_raw = models.CharField(max_length=24, **OPTIONAL)
    plate_key = models.CharField(max_length=24, unique=True, **OPTIONAL)
    temp_code = models.CharField(max_length=24, unique=True, **OPTIONAL)
    verified_at = models.DateTimeField(**OPTIONAL)
    color = models.CharField(max_length=40, **OPTIONAL)

    class Meta:
        constraints = [models.CheckConstraint(
            condition=Q(plate_key__isnull=False) | Q(temp_code__isnull=False), name="vehicle_has_identity")]

    def __str__(self):
        return self.plate_raw or self.temp_code

    def clean(self):
        self.plate_key = normalize_plate(self.plate_raw) or None
        if not self.plate_key and not self.temp_code:
            raise ValidationError({"plate_raw": "Cần nhập biển số"})
        if self.plate_key and Vehicle.objects.filter(plate_key=self.plate_key).exclude(pk=self.pk).exists():
            raise ValidationError({"plate_raw": "Biển số đã có hồ sơ"})
        if self.pk and self.type_id != Vehicle.objects.get(pk=self.pk).type_id \
                and self.parkingsession_set.filter(status__in=ParkingSession.UNFINISHED).exists():
            raise ValidationError({"type": "Xe đang có lượt gửi, chưa đổi loại được"})


class ParkingArea(models.Model):
    class Mode(models.TextChoices):
        SLOT = "slot", "Theo từng ô"
        COUNT = "count", "Theo số lượt mở"

    code = models.CharField(max_length=12, unique=True)
    type = models.ForeignKey(VehicleType, models.PROTECT)
    capacity = models.PositiveIntegerField()
    mode = models.CharField(max_length=16, choices=Mode, default=Mode.SLOT)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return f"Khu {self.code}"

    def open_count(self):
        return self.parkingsession_set.filter(status__in=ParkingSession.UNFINISHED).count()

    def maintenance_count(self):
        return self.parkingslot_set.filter(maintenance=True).count()

    def free_count(self):
        return max(0, self.capacity - self.maintenance_count() - self.open_count())

    def clean(self):
        if not self.pk:
            return
        opened = self.open_count()
        if self.capacity is not None and self.capacity < opened:
            raise ValidationError({"capacity": f"Nhỏ hơn số lượt đang mở ({opened})"})
        if self.capacity is not None and self.capacity < self.parkingslot_set.count():
            raise ValidationError({"capacity": "Nhỏ hơn số ô đã khai báo trong khu"})
        if opened and self.type_id != ParkingArea.objects.get(pk=self.pk).type_id:
            raise ValidationError({"type": "Khu đang có xe gửi, chưa đổi loại xe được"})


class Camera(models.Model):
    class Role(models.TextChoices):
        ENTRY = "entry", "Cổng vào"
        EXIT = "exit", "Cổng ra"
        AREA = "area", "Quan sát bãi"

    area = models.ForeignKey(ParkingArea, models.PROTECT, **OPTIONAL)
    code = models.CharField(max_length=20, unique=True)
    role = models.CharField(max_length=16, choices=Role, default=Role.AREA)
    source_ref = models.CharField(max_length=200)
    last_seen = models.DateTimeField(**OPTIONAL)
    active = models.BooleanField(default=True)

    def __str__(self):
        return self.code


class ParkingSlot(models.Model):
    area = models.ForeignKey(ParkingArea, models.PROTECT)
    code = models.CharField(max_length=12)
    camera = models.ForeignKey(Camera, models.PROTECT, **OPTIONAL)
    polygon = models.JSONField(help_text="Các đỉnh [x, y] theo tỷ lệ ảnh, từ 0 đến 1", **OPTIONAL)
    maintenance = models.BooleanField(default=False)
    zone_version = models.PositiveIntegerField(default=1, editable=False)

    class Meta:
        ordering = ["area", "code"]
        constraints = [models.UniqueConstraint(fields=["area", "code"], name="uniq_slot",
            violation_error_message="Mã ô đã có trong khu")]

    def __str__(self):
        return self.code

    def clean(self):
        if self.polygon is not None:
            ok = isinstance(self.polygon, list) and len(self.polygon) >= 3 and all(
                isinstance(p, list) and len(p) == 2
                and all(isinstance(v, (int, float)) and 0 <= v <= 1 for v in p) for p in self.polygon)
            if not ok:
                raise ValidationError({"polygon": "Cần ít nhất 3 đỉnh [x, y], giá trị từ 0 đến 1"})
        if self.area_id:
            others = ParkingSlot.objects.filter(area=self.area_id).exclude(pk=self.pk).count()
            if others + 1 > self.area.capacity:
                raise ValidationError({"area": "Số ô vượt sức chứa của khu"})

    def save(self, *args, **kwargs):
        if self.pk:
            old = ParkingSlot.objects.filter(pk=self.pk).first()
            if old and old.polygon != self.polygon:
                self.zone_version = old.zone_version + 1
        super().save(*args, **kwargs)


class SlotObservation(models.Model):
    class State(models.TextChoices):
        FREE = "free", "Trống"
        OCCUPIED = "occupied", "Có xe"
        UNKNOWN = "unknown", "Chưa rõ"

    slot = models.ForeignKey(ParkingSlot, models.PROTECT)
    camera = models.ForeignKey(Camera, models.PROTECT)
    observed_at = models.DateTimeField()
    state = models.CharField(max_length=16, choices=State)
    score = models.DecimalField(max_digits=5, decimal_places=4, **OPTIONAL)
    zone_version = models.PositiveIntegerField()
    model = models.CharField(max_length=64)

    class Meta:
        ordering = ["-observed_at", "-pk"]
        indexes = [models.Index(fields=["slot", "-observed_at"])]


class PricingPolicy(models.Model):
    type = models.ForeignKey(VehicleType, models.PROTECT)
    valid_from = models.DateTimeField()
    valid_to = models.DateTimeField(**OPTIONAL)
    base_minutes = models.PositiveIntegerField(default=120)
    base_fee = Money()
    step_minutes = models.PositiveIntegerField(default=60, validators=[MinValueValidator(1)])
    step_fee = Money()
    monthly_fee = Money()

    class Meta:
        ordering = ["type", "-valid_from"]
        constraints = [
            models.UniqueConstraint(fields=["type", "valid_from"], name="uniq_price"),
            models.CheckConstraint(condition=Q(step_minutes__gt=0), name="price_step_positive"),
            models.CheckConstraint(condition=Q(valid_to__isnull=True) | Q(valid_to__gt=F("valid_from")), name="price_range"),
        ]

    def __str__(self):
        return f"Giá #{self.pk} - {self.type}"

    def _previous(self):
        return PricingPolicy.objects.filter(type=self.type_id, valid_to=None, valid_from__lt=self.valid_from)

    def clean(self):
        if not self.type_id or not self.valid_from:
            return
        if self.valid_to and self.valid_to <= self.valid_from:
            raise ValidationError({"valid_to": "Phải sau thời điểm bắt đầu"})
        others = PricingPolicy.objects.filter(type=self.type_id).exclude(pk=self.pk).exclude(pk__in=self._previous())
        others = others.filter(Q(valid_to=None) | Q(valid_to__gt=self.valid_from))
        if self.valid_to:
            others = others.filter(valid_from__lt=self.valid_to)
        if others.exists():
            raise ValidationError({"valid_from": "Thời gian hiệu lực chồng với bảng giá đã có"})

    def save(self, *args, **kwargs):
        with transaction.atomic():
            if not self.pk:
                self._previous().update(valid_to=self.valid_from)
            super().save(*args, **kwargs)


class MonthlyPass(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Chờ thu"
        ACTIVE = "active", "Đã thu tiền"
        LOCKED = "locked", "Bị khóa"
        CANCELLED = "cancelled", "Đã hủy"

    vehicle = models.ForeignKey(Vehicle, models.PROTECT)
    customer = models.ForeignKey(Customer, models.PROTECT)
    policy = models.ForeignKey(PricingPolicy, models.PROTECT)
    start_at = models.DateTimeField()
    end_at = models.DateTimeField()
    status = models.CharField(max_length=16, choices=Status, default=Status.PENDING)
    pass_code = models.CharField(max_length=24, unique=True)

    class Meta:
        ordering = ["-end_at"]
        constraints = [models.CheckConstraint(condition=Q(end_at__gt=F("start_at")), name="pass_range")]

    def __str__(self):
        return self.pass_code


class ParkingSession(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Đang gửi"
        VERIFYING = "verifying", "Chờ xác minh"
        AWAITING_PAYMENT = "awaiting_payment", "Chờ thu"
        CLOSED = "closed", "Đã đóng"
        CANCELLED = "cancelled", "Đã hủy"

    UNFINISHED = ["open", "verifying", "awaiting_payment"]

    code = models.CharField(max_length=24, unique=True)
    vehicle = models.ForeignKey(Vehicle, models.PROTECT)
    area = models.ForeignKey(ParkingArea, models.PROTECT)
    policy = models.ForeignKey(PricingPolicy, models.PROTECT)
    monthly_pass = models.ForeignKey(MonthlyPass, models.PROTECT, db_column="pass_id", **OPTIONAL)
    customer = models.ForeignKey(Customer, models.PROTECT, **OPTIONAL)
    entry_at = models.DateTimeField()
    quote_at = models.DateTimeField(**OPTIONAL)
    exit_at = models.DateTimeField(**OPTIONAL)
    status = models.CharField(max_length=20, choices=Status, default=Status.OPEN)
    entry_by = models.ForeignKey(AUTH, models.PROTECT, db_column="entry_by", related_name="+")
    exit_by = models.ForeignKey(AUTH, models.PROTECT, db_column="exit_by", related_name="+", **OPTIONAL)
    entry_plate = models.CharField(max_length=24, **OPTIONAL)
    exit_plate = models.CharField(max_length=24, **OPTIONAL)
    entry_image = models.FileField(upload_to="uploads", max_length=255, **OPTIONAL)
    exit_image = models.FileField(upload_to="uploads", max_length=255, **OPTIONAL)
    request_key = models.CharField(max_length=64, unique=True)
    waiver_reason = models.CharField(max_length=200, **OPTIONAL)

    class Meta:
        ordering = ["-entry_at"]
        constraints = [
            models.UniqueConstraint(fields=["vehicle"], name="one_open_session",
                condition=Q(status__in=["open", "verifying", "awaiting_payment"])),
            models.CheckConstraint(condition=Q(exit_at__isnull=True) | Q(exit_at__gte=F("entry_at")), name="exit_after_entry"),
        ]

    def __str__(self):
        return self.code

    @property
    def finished(self):
        return self.status not in self.UNFINISHED

    @property
    def fee(self):
        if self.status == self.Status.CLOSED and (self.monthly_pass_id or self.waiver_reason):
            return 0
        invoice = getattr(self, "invoice", None)
        return invoice.amount if invoice else None


class RecognitionLog(models.Model):
    session = models.ForeignKey(ParkingSession, models.PROTECT, **OPTIONAL)
    camera = models.ForeignKey(Camera, models.PROTECT, **OPTIONAL)
    raw_text = models.CharField(max_length=40, **OPTIONAL)
    confirmed = models.CharField(max_length=24, **OPTIONAL)
    score = models.DecimalField(max_digits=5, decimal_places=4, **OPTIONAL)
    image = models.FileField(upload_to="uploads", max_length=255, **OPTIONAL)
    model = models.CharField(max_length=64)
    elapsed_ms = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
    reason = models.CharField(max_length=200, **OPTIONAL)
    actor = models.ForeignKey(AUTH, models.PROTECT)

    class Meta:
        ordering = ["-pk"]


class Invoice(models.Model):
    class Status(models.TextChoices):
        UNPAID = "unpaid", "Chưa thu"
        PAID = "paid", "Đã thu"
        CANCELLED = "cancelled", "Đã hủy"

    number = models.CharField(max_length=24, unique=True)
    session = models.OneToOneField(ParkingSession, models.PROTECT, **OPTIONAL)
    monthly_pass = models.OneToOneField(MonthlyPass, models.PROTECT, db_column="pass_id", **OPTIONAL)
    issued_at = models.DateTimeField()
    amount = Money()
    breakdown = models.JSONField()
    status = models.CharField(max_length=16, choices=Status, default=Status.UNPAID)
    issuer = models.ForeignKey(AUTH, models.PROTECT)

    class Meta:
        ordering = ["-issued_at"]
        constraints = [models.CheckConstraint(name="invoice_one_source",
            condition=Q(session__isnull=False, monthly_pass__isnull=True) | Q(session__isnull=True, monthly_pass__isnull=False))]

    def __str__(self):
        return self.number

    @property
    def source(self):
        return self.session or self.monthly_pass


class Payment(models.Model):
    class Method(models.TextChoices):
        CASH = "cash", "Tiền mặt"
        BANK = "bank", "Chuyển khoản"

    class Status(models.TextChoices):
        SUCCESS = "success", "Thành công"
        FAILED = "failed", "Thất bại"

    invoice = models.ForeignKey(Invoice, models.PROTECT)
    amount = Money()
    method = models.CharField(max_length=16, choices=Method)
    status = models.CharField(max_length=16, choices=Status)
    request_key = models.CharField(max_length=64, unique=True)
    paid_at = models.DateTimeField(**OPTIONAL)
    cashier = models.ForeignKey(AUTH, models.PROTECT)

    class Meta:
        ordering = ["-pk"]
        constraints = [models.UniqueConstraint(fields=["invoice"], condition=Q(status="success"), name="one_success_payment")]


class ActivityLog(models.Model):
    actor = models.ForeignKey(AUTH, models.PROTECT)
    action = models.CharField(max_length=40)
    entity = models.CharField(max_length=40)
    object_id = models.CharField(max_length=40)
    before = models.JSONField(**OPTIONAL)
    after = models.JSONField(**OPTIONAL)
    reason = models.CharField(max_length=200, **OPTIONAL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-pk"]
