from trifilar_i18n import tr, fmt
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from PySide6.QtCore import QSignalBlocker, QStandardPaths, QTimer, Qt
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout
from inertia import average_period, positive, relative_error, ring_inertia, sphere_inertia, scientific, suspension_radius, total_inertia
from session import analyze_capture
from trifilar_i18n import tr, local_path
CONDITIONS = ('空盘', '盘＋圆环', '盘＋8 个钢球')
RESULTS = ('空盘', '盘＋圆环', '盘＋8 个钢球', '圆环', '8 个钢球合计', '单个钢球')

class InertiaDialog(QDialog):

    def __init__(self, parent, path=None):
        super().__init__(parent)
        self.setWindowTitle(tr('三线摆惯量计算'))
        self.resize(1300, 720)
        self.path = path if path is not None else local_path('inertia_inputs.json')
        self.fields = {}
        self.radius_labels = {}
        self.period_means = {}
        root = QVBoxLayout(self)
        root.setContentsMargins(21, 18, 21, 18)
        root.setSpacing(15)
        self.setStyleSheet('\n            QDialog { background:#f2f5f9; color:#243e53; }\n            QFrame[section="true"] { background:white; border:1px solid #d7e2eb; border-radius:8px; }\n            QLabel[heading="true"] { color:#254962; font-weight:650; }\n            QLabel[secondary="true"] { color:#637d91; }\n            QLineEdit { background:#f8fafc; color:#1f3547; border:1px solid #c7d6e2;\n                        border-radius:4px; padding:3px 7px; selection-background-color:#2474ad; }\n            QLineEdit:focus { border:1px solid #3283bc; background:white; }\n            QPushButton { background:#f2f7fb; color:#295470; border:1px solid #c6d8e6;\n                          border-radius:4px; padding:3px 8px; }\n            QPushButton:hover { background:#e5f0f9; }\n            QLabel[resultRow="true"] { padding:5px 5px; background:#f4f8fb; }\n        ')
        parameter_section = self.section(root, '')
        parameters = QHBoxLayout()
        parameters.setSpacing(34)
        parameter_section.addLayout(parameters)
        left, right = (QFormLayout(), QFormLayout())
        for form in (left, right):
            form.setFieldGrowthPolicy(QFormLayout.FieldsStayAtSizeHint)
            form.setFormAlignment(Qt.AlignHCenter | Qt.AlignTop)
            form.setLabelAlignment(Qt.AlignLeft | Qt.AlignTop)
            form.setHorizontalSpacing(14)
            form.setVerticalSpacing(7)
            parameters.addLayout(form, 1)
        for key, label, hint, layout in (('lower', tr('下盘吊点 R（mm）'), tr('半径或三个中心距'), left), ('upper', tr('上盘吊点 r（mm）'), tr('半径或三个中心距'), right), ('g', tr('重力加速度（m/s²）'), '', left), ('disk_mass', tr('空盘质量（g）'), '', left), ('disk_diameter', tr('空盘外径（mm）'), tr('计算均匀圆盘理论值'), left), ('ring_mass', tr('圆环质量（g）'), '', left), ('inner', tr('圆环内径（mm）'), '', right), ('outer', tr('圆环外径（mm）'), '', right), ('ball_mass', tr('单个钢球质量（g）'), '', right), ('ball_size', tr('钢球直径（mm）'), '', right), ('offset', tr('盘轴到球心 d（mm）'), tr('若量了对径球心距，先除以 2'), right)):
            field = self.field(key, hint)
            if key in ('lower', 'upper'):
                radius = QVBoxLayout()
                radius.setSpacing(3)
                radius.addWidget(field)
                line = QLabel(tr('换算半径 —'))
                line.setFixedWidth(153)
                line.setTextInteractionFlags(Qt.TextSelectableByMouse)
                line.setProperty('secondary', True)
                radius.addWidget(line)
                layout.addRow(label, radius)
                self.radius_labels[key] = line
            else:
                layout.addRow(label, field)
        self.fields['g'].setText('9.80665')
        timing_section = self.section(root, '')
        inputs = QGridLayout()
        inputs.setHorizontalSpacing(15)
        inputs.setVerticalSpacing(4)
        timing_section.addLayout(inputs)
        for col, caption in enumerate((tr('工况'), 'H（mm）', tr('视觉周期（s）'), tr('光电门周期（s）'), tr('导入视觉周期'))):
            heading = QLabel(caption)
            heading.setProperty('heading', True)
            inputs.addWidget(heading, 0, col, Qt.AlignLeft)
            inputs.setColumnStretch(col, 1)
        for index, label in enumerate(CONDITIONS):
            row = 2 * index + 1
            inputs.addWidget(QLabel(tr(label)), row, 0, Qt.AlignLeft | Qt.AlignVCenter)
            height = self.field(f'h{index}')
            height.setToolTip(tr('平衡时上下吊点平面之间的竖直距离'))
            inputs.addWidget(height, row, 1, Qt.AlignLeft)
            for col, method in ((2, 'v'), (3, 'p')):
                key = f'{method}{index}'
                inputs.addWidget(self.field(key, tr('周期秒数，空格分隔')), row, col, Qt.AlignLeft)
                average = QLabel(tr('平均 —'))
                average.setFixedWidth(153)
                average.setProperty('secondary', True)
                inputs.addWidget(average, row + 1, col, Qt.AlignLeft)
                self.period_means[key] = average
            actions = QHBoxLayout()
            actions.setSpacing(7)
            current, opened = (QPushButton(tr('加入当前实验')), QPushButton(tr('从文件加入')))
            current.clicked.connect(lambda checked=False, i=index: self.accept_period(i))
            opened.clicked.connect(lambda checked=False, i=index: self.accept_period(i, from_file=True))
            for button in (current, opened):
                button.setFixedHeight(30)
                actions.addWidget(button)
            actions.addStretch()
            inputs.addLayout(actions, row, 4)
        result_section = self.section(root, tr('转动惯量（kg·m²）'))
        results = QGridLayout()
        results.setHorizontalSpacing(8)
        results.setVerticalSpacing(0)
        result_section.addLayout(results)
        for col, caption in enumerate((tr('工况'), tr('理论'), tr('视觉'), tr('光电门'), tr('视觉对理论误差'), tr('光电门对理论误差'), tr('视觉对光电门误差'))):
            heading = QLabel(caption)
            heading.setProperty('heading', True)
            heading.setContentsMargins(5, 2, 5, 7)
            heading.setAlignment(Qt.AlignCenter)
            if col == 6:
                heading.setToolTip(tr('（视觉对理论误差绝对值 − 光电门对理论误差绝对值）÷ 光电门对理论误差绝对值 × 100%；负值表示视觉误差减少，光电门误差为零时显示 —'))
            results.addWidget(heading, 0, col)
        self.output = [[QLabel('—') for _ in range(6)] for _ in RESULTS]
        for row, index in enumerate(range(len(RESULTS)), 1):
            values = self.output[index]
            for value in values[:3]:
                value.setTextFormat(Qt.RichText)
            for col, value in enumerate((QLabel(tr(RESULTS[index])), values[1], values[0], *values[2:])):
                value.setProperty('resultRow', row % 2 == 1)
                value.setAlignment(Qt.AlignCenter)
                if row % 2 == 0:
                    value.setContentsMargins(5, 5, 5, 5)
                results.addWidget(value, row, col)
        self.status = QLabel()
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        try:
            saved = json.loads(self.path.read_text(encoding='utf-8'))
            for key, field in self.fields.items():
                if isinstance(saved.get(key), str):
                    field.setText(saved[key])
        except (OSError, ValueError, AttributeError):
            pass
        self.autosave = QTimer(self, interval=350, singleShot=True)
        self.autosave.timeout.connect(self.calculate)
        for field in self.fields.values():
            field.textChanged.connect(lambda: self.autosave.start())
            field.editingFinished.connect(self.calculate)
        self.calculate(persist=False)

    def section(self, root, caption):
        frame = QFrame(self)
        frame.setProperty('section', True)
        root.addWidget(frame)
        content = QVBoxLayout(frame)
        content.setContentsMargins(15, 12, 15, 12)
        content.setSpacing(10)
        if caption:
            heading = QLabel(caption)
            heading.setProperty('heading', True)
            content.addWidget(heading)
        return content

    def done(self, result):
        self.autosave.stop()
        self.calculate()
        super().done(result)

    def field(self, key, hint=''):
        field = QLineEdit()
        field.setFixedSize(153, 30)
        field.setPlaceholderText(hint)
        field.setToolTip(hint)
        self.fields[key] = field
        return field

    def accept_period(self, index, *, from_file=False):
        parent = self.parent()
        doc = parent.document
        if from_file:
            path, _ = QFileDialog.getOpenFileName(self, tr('读取实测周期'), '', tr('实验 (*.json)'), options=QFileDialog.DontUseNativeDialog)
            if not path:
                return
            try:
                doc = json.loads(Path(path).read_text(encoding='utf-8'))
            except (OSError, ValueError) as error:
                self.status.setText(fmt(tr('读取失败：{1}'), {'1': f'{error}'}))
                return
        if not isinstance(doc, dict) or doc.get('version') not in (1, 2) or doc.get('source') not in ('orbbec', 'stereo', 'mono'):
            self.status.setText(tr('请选择有有效周期的实测实验'))
            return
        try:
            if doc.get('continuity_rule') != 1 and doc.get('rows'):
                result = analyze_capture(doc['rows'], doc.get('target_cycles', 0), keep_times=True)
                period = positive(result.get('period_s'), tr('实测周期'))
            else:
                period = positive(doc.get('period_s'), tr('实测周期'))
        except (ValueError, KeyError, TypeError):
            self.status.setText(tr('该实验没有有效周期'))
            return
        field = self.fields[f'v{index}']
        field.setText(' '.join(filter(None, (field.text().strip(), f'{period:.9g}'))))
        self.calculate()

    def calculate(self, *, persist=True):
        errors = []
        entries = {key: field.text().strip() for key, field in self.fields.items()}

        def read(key, name, parser=positive, scale=1):
            if entries[key]:
                try:
                    return parser(entries[key], name) * scale
                except ValueError as error:
                    errors.append(str(error))
        g = read('g', tr('重力加速度'))
        lower = read('lower', tr('下盘吊点'), suspension_radius)
        upper = read('upper', tr('上盘吊点'), suspension_radius)
        for key, radius in (('lower', lower), ('upper', upper)):
            value = f'{1000 * radius:.2f} mm' if radius is not None else '—'
            self.radius_labels[key].setText(fmt(tr('换算半径 {1}'), {'1': f'{value}'}))
        disk = read('disk_mass', tr('空盘质量'), scale=0.001)
        diameter = read('disk_diameter', tr('空盘外径'), scale=0.001)
        ring = read('ring_mass', tr('圆环质量'), scale=0.001)
        ball = read('ball_mass', tr('单个钢球质量'), scale=0.001)
        ball_size = read('ball_size', tr('钢球直径'), scale=0.001)
        offset = read('offset', tr('盘轴到球心距离'), scale=0.001)
        inner = read('inner', tr('圆环内径'), scale=0.001)
        outer = read('outer', tr('圆环外径'), scale=0.001)
        heights = [read(f'h{i}', f'{tr(name)} H', scale=0.001) for i, name in enumerate(CONDITIONS)]
        masses = [disk, disk + ring if disk and ring else None, disk + 8 * ball if disk and ball else None]
        theory_ring = None
        if ring and inner and outer:
            try:
                theory_ring = ring_inertia(ring, inner, outer)
            except ValueError as error:
                errors.append(str(error))
        theory_ball = sphere_inertia(ball, ball_size, offset) if ball and ball_size and offset else None
        theory_disk = disk * diameter ** 2 / 8 if disk and diameter else None
        theory_balls = theory_ball * 8 if theory_ball is not None else None

        def moments(source):
            values = []
            for i, name in enumerate(CONDITIONS):
                key = f'{source}{i}'
                period = read(key, fmt(tr('{0}{1}周期'), {'0': f'{tr(name)}', '1': f"{(tr('视觉') if source == 'v' else tr('光电门'))}"}), average_period)
                self.period_means[key].setText(fmt(tr('平均 {1} s'), {'1': f'{period:.6f}'}) if period is not None else tr('平均 —'))
                inputs = (masses[i], g, lower, upper, heights[i], period)
                values.append(total_inertia(*inputs) if all(inputs) else None)
            base, with_ring, with_balls = values
            extra_ring = with_ring - base if with_ring is not None and base is not None else None
            extra_balls = with_balls - base if with_balls is not None and base is not None else None
            if any((value is not None and value <= 0 for value in (extra_ring, extra_balls))):
                method = tr('视觉') if source == 'v' else tr('光电门')
                errors.append(fmt(tr('{0}附加载荷惯量 ≤ 0，请核对质量、H 和周期'), {'0': f'{method}'}))
            return [*values, extra_ring, extra_balls, extra_balls / 8 if extra_balls is not None else None]
        visual, gate = (moments('v'), moments('p'))
        theoretical = [theory_disk, theory_disk + theory_ring if theory_disk and theory_ring else None, theory_disk + theory_balls if theory_disk and theory_balls else None, theory_ring, theory_balls, theory_ball]
        for cells, v, t, p in zip(self.output, visual, theoretical, gate):
            visual_error = relative_error(v, t, signed=True) if v and v > 0 else None
            gate_error = relative_error(p, t, signed=True) if p and p > 0 else None
            cross_error = None
            if visual_error is not None and gate_error is not None:
                cross_error = relative_error(abs(visual_error), abs(gate_error), signed=True)
            values = (v, t, p, visual_error, gate_error, cross_error)
            for column, (cell, value) in enumerate(zip(cells, values)):
                if value is None:
                    cell.setText('—')
                elif column >= 3:
                    rounded = round(value, 3)
                    cell.setText('0.000%' if rounded == 0 else f'{rounded:.3f}%')
                else:
                    cell.setText(scientific(value))
            visual_color = gate_color = ''
            if visual_error is not None and gate_error is not None:
                visual_magnitude = round(abs(visual_error), 3)
                gate_magnitude = round(abs(gate_error), 3)
                if visual_magnitude < gate_magnitude:
                    visual_color, gate_color = ('color: #16803c;', 'color: #c12f36;')
                elif gate_magnitude < visual_magnitude:
                    visual_color, gate_color = ('color: #c12f36;', 'color: #16803c;')
            cells[3].setStyleSheet(visual_color)
            cells[4].setStyleSheet(gate_color)
        try:
            if persist and entries != getattr(self, 'saved_entries', None):
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with NamedTemporaryFile(mode='w', encoding='utf-8', dir=self.path.parent, delete=False) as stream:
                    temporary = Path(stream.name)
                    json.dump(entries, stream, ensure_ascii=False)
                try:
                    temporary.replace(self.path)
                finally:
                    temporary.unlink(missing_ok=True)
                self.saved_entries = entries
        except OSError:
            errors.append(tr('无法保存参数，计算结果仍可使用'))
        self.status.setText(' · '.join(dict.fromkeys(errors)))
