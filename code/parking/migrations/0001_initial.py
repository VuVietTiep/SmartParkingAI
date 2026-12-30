import django.core.validators
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='ParkingArea',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('code', models.CharField(max_length=12, unique=True)),
                ('capacity', models.PositiveIntegerField()),
                ('mode', models.CharField(choices=[('slot', 'Theo từng ô'), ('count', 'Theo số lượt mở')], default='slot', max_length=16)),
                ('active', models.BooleanField(default=True)),
            ],
            options={
                'ordering': ['code'],
            },
        ),
        migrations.CreateModel(
            name='PricingPolicy',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('valid_from', models.DateTimeField()),
                ('valid_to', models.DateTimeField(blank=True, null=True)),
                ('base_minutes', models.PositiveIntegerField(default=120)),
                ('base_fee', models.PositiveIntegerField()),
                ('step_minutes', models.PositiveIntegerField(default=60, validators=[django.core.validators.MinValueValidator(1)])),
                ('step_fee', models.PositiveIntegerField()),
                ('monthly_fee', models.PositiveIntegerField()),
            ],
            options={
                'ordering': ['type', '-valid_from'],
            },
        ),
        migrations.CreateModel(
            name='VehicleType',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('code', models.CharField(max_length=12, unique=True)),
                ('name', models.CharField(max_length=60)),
                ('active', models.BooleanField(default=True)),
            ],
        ),
        migrations.CreateModel(
            name='ActivityLog',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('action', models.CharField(max_length=40)),
                ('entity', models.CharField(max_length=40)),
                ('object_id', models.CharField(max_length=40)),
                ('before', models.JSONField(blank=True, null=True)),
                ('after', models.JSONField(blank=True, null=True)),
                ('reason', models.CharField(blank=True, max_length=200, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'ordering': ['-pk'],
            },
        ),
        migrations.CreateModel(
            name='Customer',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('code', models.CharField(max_length=20, unique=True)),
                ('name', models.CharField(max_length=120)),
                ('phone', models.CharField(blank=True, max_length=20, null=True)),
                ('verified_at', models.DateTimeField(blank=True, null=True)),
                ('user', models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.CreateModel(
            name='Employee',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('code', models.CharField(max_length=20, unique=True)),
                ('name', models.CharField(max_length=120)),
                ('phone', models.CharField(blank=True, max_length=20, null=True)),
                ('active', models.BooleanField(default=True)),
                ('user', models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.CreateModel(
            name='MonthlyPass',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('start_at', models.DateTimeField()),
                ('end_at', models.DateTimeField()),
                ('status', models.CharField(choices=[('pending', 'Chờ thu'), ('active', 'Đã thu tiền'), ('locked', 'Bị khóa'), ('cancelled', 'Đã hủy')], default='pending', max_length=16)),
                ('pass_code', models.CharField(max_length=24, unique=True)),
                ('customer', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='parking.customer')),
                ('policy', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='parking.pricingpolicy')),
            ],
            options={
                'ordering': ['-end_at'],
            },
        ),
        migrations.CreateModel(
            name='Camera',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('code', models.CharField(max_length=20, unique=True)),
                ('role', models.CharField(choices=[('entry', 'Cổng vào'), ('exit', 'Cổng ra'), ('area', 'Quan sát bãi')], default='area', max_length=16)),
                ('source_ref', models.CharField(max_length=200)),
                ('last_seen', models.DateTimeField(blank=True, null=True)),
                ('active', models.BooleanField(default=True)),
                ('area', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to='parking.parkingarea')),
            ],
        ),
        migrations.CreateModel(
            name='ParkingSession',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('code', models.CharField(max_length=24, unique=True)),
                ('entry_at', models.DateTimeField()),
                ('quote_at', models.DateTimeField(blank=True, null=True)),
                ('exit_at', models.DateTimeField(blank=True, null=True)),
                ('status', models.CharField(choices=[('open', 'Đang gửi'), ('verifying', 'Chờ xác minh'), ('awaiting_payment', 'Chờ thu'), ('closed', 'Đã đóng'), ('cancelled', 'Đã hủy')], default='open', max_length=20)),
                ('entry_plate', models.CharField(blank=True, max_length=24, null=True)),
                ('exit_plate', models.CharField(blank=True, max_length=24, null=True)),
                ('entry_image', models.FileField(blank=True, max_length=255, null=True, upload_to='uploads')),
                ('exit_image', models.FileField(blank=True, max_length=255, null=True, upload_to='uploads')),
                ('request_key', models.CharField(max_length=64, unique=True)),
                ('waiver_reason', models.CharField(blank=True, max_length=200, null=True)),
                ('area', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='parking.parkingarea')),
                ('customer', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to='parking.customer')),
                ('entry_by', models.ForeignKey(db_column='entry_by', on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('exit_by', models.ForeignKey(blank=True, db_column='exit_by', null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('monthly_pass', models.ForeignKey(blank=True, db_column='pass_id', null=True, on_delete=django.db.models.deletion.PROTECT, to='parking.monthlypass')),
                ('policy', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='parking.pricingpolicy')),
            ],
            options={
                'ordering': ['-entry_at'],
            },
        ),
        migrations.CreateModel(
            name='Invoice',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('number', models.CharField(max_length=24, unique=True)),
                ('issued_at', models.DateTimeField()),
                ('amount', models.PositiveIntegerField()),
                ('breakdown', models.JSONField()),
                ('status', models.CharField(choices=[('unpaid', 'Chưa thu'), ('paid', 'Đã thu'), ('cancelled', 'Đã hủy')], default='unpaid', max_length=16)),
                ('issuer', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('monthly_pass', models.OneToOneField(blank=True, db_column='pass_id', null=True, on_delete=django.db.models.deletion.PROTECT, to='parking.monthlypass')),
                ('session', models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to='parking.parkingsession')),
            ],
            options={
                'ordering': ['-issued_at'],
            },
        ),
        migrations.CreateModel(
            name='ParkingSlot',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('code', models.CharField(max_length=12)),
                ('polygon', models.JSONField(blank=True, help_text='Các đỉnh [x, y] theo tỷ lệ ảnh, từ 0 đến 1', null=True)),
                ('maintenance', models.BooleanField(default=False)),
                ('zone_version', models.PositiveIntegerField(default=1, editable=False)),
                ('area', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='parking.parkingarea')),
                ('camera', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to='parking.camera')),
            ],
            options={
                'ordering': ['area', 'code'],
            },
        ),
        migrations.CreateModel(
            name='Payment',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('amount', models.PositiveIntegerField()),
                ('method', models.CharField(choices=[('cash', 'Tiền mặt'), ('bank', 'Chuyển khoản')], max_length=16)),
                ('status', models.CharField(choices=[('success', 'Thành công'), ('failed', 'Thất bại')], max_length=16)),
                ('request_key', models.CharField(max_length=64, unique=True)),
                ('paid_at', models.DateTimeField(blank=True, null=True)),
                ('cashier', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('invoice', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='parking.invoice')),
            ],
            options={
                'ordering': ['-pk'],
            },
        ),
        migrations.CreateModel(
            name='RecognitionLog',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('raw_text', models.CharField(blank=True, max_length=40, null=True)),
                ('confirmed', models.CharField(blank=True, max_length=24, null=True)),
                ('score', models.DecimalField(blank=True, decimal_places=4, max_digits=5, null=True)),
                ('image', models.FileField(blank=True, max_length=255, null=True, upload_to='uploads')),
                ('model', models.CharField(max_length=64)),
                ('elapsed_ms', models.PositiveIntegerField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('reason', models.CharField(blank=True, max_length=200, null=True)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('camera', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to='parking.camera')),
                ('session', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to='parking.parkingsession')),
            ],
            options={
                'ordering': ['-pk'],
            },
        ),
        migrations.CreateModel(
            name='SlotObservation',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('observed_at', models.DateTimeField()),
                ('state', models.CharField(choices=[('free', 'Trống'), ('occupied', 'Có xe'), ('unknown', 'Chưa rõ')], max_length=16)),
                ('score', models.DecimalField(blank=True, decimal_places=4, max_digits=5, null=True)),
                ('zone_version', models.PositiveIntegerField()),
                ('model', models.CharField(max_length=64)),
                ('camera', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='parking.camera')),
                ('slot', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='parking.parkingslot')),
            ],
            options={
                'ordering': ['-observed_at', '-pk'],
            },
        ),
        migrations.CreateModel(
            name='Vehicle',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('plate_raw', models.CharField(blank=True, max_length=24, null=True)),
                ('plate_key', models.CharField(blank=True, max_length=24, null=True, unique=True)),
                ('temp_code', models.CharField(blank=True, max_length=24, null=True, unique=True)),
                ('verified_at', models.DateTimeField(blank=True, null=True)),
                ('color', models.CharField(blank=True, max_length=40, null=True)),
                ('customer', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to='parking.customer')),
                ('type', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='parking.vehicletype')),
            ],
        ),
        migrations.AddField(
            model_name='parkingsession',
            name='vehicle',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='parking.vehicle'),
        ),
        migrations.AddField(
            model_name='monthlypass',
            name='vehicle',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='parking.vehicle'),
        ),
        migrations.AddField(
            model_name='pricingpolicy',
            name='type',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='parking.vehicletype'),
        ),
        migrations.AddField(
            model_name='parkingarea',
            name='type',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='parking.vehicletype'),
        ),
        migrations.AddConstraint(
            model_name='invoice',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('monthly_pass__isnull', True), ('session__isnull', False)), models.Q(('monthly_pass__isnull', False), ('session__isnull', True)), _connector='OR'), name='invoice_one_source'),
        ),
        migrations.AddConstraint(
            model_name='parkingslot',
            constraint=models.UniqueConstraint(fields=('area', 'code'), name='uniq_slot', violation_error_message='Mã ô đã có trong khu'),
        ),
        migrations.AddConstraint(
            model_name='payment',
            constraint=models.UniqueConstraint(condition=models.Q(('status', 'success')), fields=('invoice',), name='one_success_payment'),
        ),
        migrations.AddIndex(
            model_name='slotobservation',
            index=models.Index(fields=['slot', '-observed_at'], name='parking_slo_slot_id_4812f2_idx'),
        ),
        migrations.AddConstraint(
            model_name='parkingsession',
            constraint=models.UniqueConstraint(condition=models.Q(('status__in', ['open', 'verifying', 'awaiting_payment'])), fields=('vehicle',), name='one_open_session'),
        ),
        migrations.AddConstraint(
            model_name='parkingsession',
            constraint=models.CheckConstraint(condition=models.Q(('exit_at__isnull', True), ('exit_at__gte', models.F('entry_at')), _connector='OR'), name='exit_after_entry'),
        ),
        migrations.AddConstraint(
            model_name='monthlypass',
            constraint=models.CheckConstraint(condition=models.Q(('end_at__gt', models.F('start_at'))), name='pass_range'),
        ),
        migrations.AddConstraint(
            model_name='vehicle',
            constraint=models.CheckConstraint(condition=models.Q(('plate_key__isnull', False), ('temp_code__isnull', False), _connector='OR'), name='vehicle_has_identity'),
        ),
        migrations.AddConstraint(
            model_name='pricingpolicy',
            constraint=models.UniqueConstraint(fields=('type', 'valid_from'), name='uniq_price'),
        ),
        migrations.AddConstraint(
            model_name='pricingpolicy',
            constraint=models.CheckConstraint(condition=models.Q(('step_minutes__gt', 0)), name='price_step_positive'),
        ),
        migrations.AddConstraint(
            model_name='pricingpolicy',
            constraint=models.CheckConstraint(condition=models.Q(('valid_to__isnull', True), ('valid_to__gt', models.F('valid_from')), _connector='OR'), name='price_range'),
        ),
    ]
