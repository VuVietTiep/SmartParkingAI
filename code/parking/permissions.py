from functools import wraps

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied


def is_operator(user):
    employee = getattr(user, "employee", None)
    return bool(user.is_authenticated and employee and employee.active)


def is_manager(user):
    return is_operator(user) and user.is_staff


def customer_of(user):
    return getattr(user, "customer", None) if user.is_authenticated else None


def _require(test):
    def decorator(view):
        @wraps(view)
        def run(request, *args, **kwargs):
            if not test(request.user):
                raise PermissionDenied
            return view(request, *args, **kwargs)
        return login_required(run)
    return decorator


staff_only = _require(is_operator)
admin_only = _require(is_manager)
customer_only = _require(lambda u: bool(customer_of(u)))
member_only = _require(lambda u: is_operator(u) or bool(customer_of(u)))


def roles(request):
    extra = [(f"/{name.replace('_', '-')}/", label) for name, label in settings.EXTRA_APPS.items()]
    return {"is_operator": is_operator(request.user), "is_manager": is_manager(request.user), "extra_apps": extra}
