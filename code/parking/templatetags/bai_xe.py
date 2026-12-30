from django import template

register = template.Library()


@register.filter
def tien(value):
    return "-" if value is None or value == "" else f"{value:,} đ".replace(",", ".")
