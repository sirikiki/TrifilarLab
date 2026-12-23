"""Small-angle trifilar pendulum calculations in SI units."""
from trifilar_i18n import tr, fmt
import math
import re
from statistics import mean

def positive(value, name):
    try:
        number = float(value)
    except (ValueError, TypeError):
        raise ValueError(fmt(tr('{0}请输入数字'), {'0': f'{name}'})) from None
    if not math.isfinite(number) or number <= 0:
        raise ValueError(fmt(tr('{0}须大于 0'), {'0': f'{name}'}))
    return number

def tokens(text):
    return re.split('[\\s,，、;；]+', text.strip())

def suspension_radius(text, name):
    groups = [part.strip() for part in re.split('[;；]', text) if part.strip()]
    if len(groups) == 3:
        values = [mean((positive(value, name) for value in tokens(part))) for part in groups]
    else:
        values = [positive(value, name) for value in tokens(text)]
    if len(values) == 1:
        return values[0] / 1000
    if len(values) != 3:
        raise ValueError(fmt(tr('{0}请输入半径、三个中心距，或用分号分隔三个测量组'), {'0': f'{name}'}))
    a, b, c = sorted(values)
    if a + b <= c:
        raise ValueError(fmt(tr('{0}的三段中心距不能组成三角形'), {'0': f'{name}'}))
    return mean(values) / (math.sqrt(3) * 1000)

def average_period(text, name):
    values = []
    for entry in tokens(text):
        fields = entry.split('/')
        duration = positive(fields[0], name)
        if len(fields) == 2 and fields[1].isascii() and fields[1].isdigit() and (int(fields[1]) > 0):
            duration /= int(fields[1])
        elif len(fields) != 1:
            raise ValueError(fmt(tr('{0}请输入周期，或用「总时长/周期数」填写'), {'0': f'{name}'}))
        values.append(duration)
    return mean(values)

def total_inertia(mass, gravity, lower_radius, upper_radius, height, period):
    return mass * gravity * lower_radius * upper_radius * period ** 2 / (4 * math.pi ** 2 * height)

def ring_inertia(mass, inner_diameter, outer_diameter):
    if inner_diameter >= outer_diameter:
        raise ValueError(tr('圆环内径须小于外径'))
    return mass * (inner_diameter ** 2 + outer_diameter ** 2) / 8

def sphere_inertia(mass, diameter, offset):
    return mass * (diameter ** 2 / 10 + offset ** 2)

def relative_error(value, reference, *, signed=False):
    if value is not None and reference is not None and (reference > 0):
        error = 100 * (value - reference) / reference
        return error if signed else abs(error)

def scientific(value):
    if value == 0:
        return '0'
    mantissa, exp = f'{value:.6e}'.split('e')
    return f"{mantissa.rstrip('0').rstrip('.')} × 10<sup>{int(exp)}</sup>"
