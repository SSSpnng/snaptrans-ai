# SnapTrans AI - single-file build (auto-bundled for cloud packaging)
import ctypes, sys
if sys.platform == "win32":
    try: ctypes.windll.shcore.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try: ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception: pass


# ==== next module ====

BLUE = "#007AFF"; GREEN = "#34C759"; TEXT = "#1d1d1f"; SUB = "#6e6e73"
FONT = "'SF Pro Display','Segoe UI','Microsoft YaHei UI',sans-serif"
CARD_QSS = f"""
QWidget#card {{ background: rgba(250,250,252,248); border: 1px solid rgba(0,0,0,0.08); border-radius: 18px; }}
QPushButton#tool {{ border:none; background:transparent; border-radius:8px; padding:5px 9px; font-size:14px; color:{TEXT}; font-family:{FONT}; }}
QPushButton#tool:hover {{ background: rgba(0,0,0,0.06); }}
QLabel#body {{ color:{TEXT}; font-family:{FONT}; }}
QLabel#dim {{ color:{SUB}; font-family:{FONT}; }}
"""
SETTINGS_QSS = f"""
QDialog {{ background:#f5f5f7; font-family:{FONT}; color:{TEXT}; }}
QListWidget {{ background:transparent; border:none; font-size:14px; }}
QListWidget::item {{ padding:9px 12px; border-radius:9px; }}
QListWidget::item:selected {{ background:{BLUE}; color:white; }}
QWidget#group {{ background:white; border:1px solid rgba(0,0,0,0.06); border-radius:14px; }}
QLineEdit,QComboBox {{ background:white; border:1px solid rgba(0,0,0,0.12); border-radius:9px; padding:7px 10px; font-size:13px; }}
QPushButton#primary {{ background:{BLUE}; color:white; border:none; border-radius:9px; padding:8px 16px; font-size:13px; }}
QPushButton#ghost {{ background:rgba(0,0,0,0.05); border:none; border-radius:9px; padding:8px 14px; font-size:13px; }}
"""

# ==== next module ====

import base64, hashlib, json, os, platform, uuid
from copy import deepcopy
from cryptography.fernet import Fernet

DEFAULTS = {
    "hotkey": "<ctrl>+<shift>+a",
    "target_lang": "zh-CN",
    "source_lang": "auto",
    "engine": "free_google",          # free_google | openai_compat | gemini | deepl
    "mode": "ocr",                    # ocr | vision
    "autostart": False,
    "overlay_opacity": 0.96,
    "font_size": 15,
    "theme": "auto",
    "system_prompt": "你是专业翻译。保留专有名词、数字与单位，仅输出译文，不要解释。",
    "engines": {
        "openai_compat": {"base_url": "https://api.openai.com/v1", "api_key": "", "model": "gpt-4o-mini"},
        "gemini": {"api_key": "", "model": "gemini-2.5-flash"},
        "deepl": {"api_key": "", "pro": False},
    },
}

def _config_path():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    d = os.path.join(base, "SnapTransAI"); os.makedirs(d, exist_ok=True)
    return os.path.join(d, "config.json")

def _fernet():
    seed = f"{platform.node()}-{uuid.getnode()}".encode()
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(seed).digest()))

class ConfigManager:
    def __init__(self):
        self.path = _config_path(); self.data = deepcopy(DEFAULTS); self.load()
    def load(self):
        if os.path.exists(self.path):
            try:
                raw = json.load(open(self.path, encoding="utf-8"))
                self._merge(self.data, raw)
                f = _fernet()
                for sec in self.data["engines"].values():
                    if sec.get("api_key_enc"):
                        try: sec["api_key"] = f.decrypt(sec.pop("api_key_enc").encode()).decode()
                        except Exception: sec["api_key"] = ""
            except Exception: pass
    def _merge(self, dst, src):
        for k, v in src.items():
            if isinstance(v, dict) and isinstance(dst.get(k), dict): self._merge(dst[k], v)
            else: dst[k] = v
    def save(self):
        out = deepcopy(self.data); f = _fernet()
        for sec in out["engines"].values():
            k = sec.pop("api_key", "")
            if k: sec["api_key_enc"] = f.encrypt(k.encode()).decode()
        json.dump(out, open(self.path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    def get(self, *keys, default=None):
        cur = self.data
        for k in keys:
            if not isinstance(cur, dict) or k not in cur: return default
            cur = cur[k]
        return cur
    def set(self, *keys, value):
        cur = self.data
        for k in keys[:-1]: cur = cur.setdefault(k, {})
        cur[keys[-1]] = value; self.save()

# ==== next module ====

from abc import ABC, abstractmethod
import re
def strip_think(t): return re.sub(r"<think>.*?</think>", "", t, flags=re.S).strip()
class BaseTranslator(ABC):
    name = "base"
    @abstractmethod
    def translate_stream(self, text, source, target, on_delta, on_done, on_error): ...
    def translate_image_stream(self, image_b64, target, on_delta, on_done, on_error):
        on_error("当前引擎不支持视觉直译，请切换到 OpenAI 兼容或 Gemini。")
    def test(self):
        try:
            out = []
            self.translate_stream("Hello", "auto", "zh-CN", out.append, lambda: None, lambda e: (_ for _ in ()).throw(RuntimeError(e)))
            return True, "".join(out)[:40]
        except Exception as e: return False, str(e)

# ==== next module ====

import httpx
class FreeGoogleTranslator(BaseTranslator):
    name = "free_google"
    def translate_stream(self, text, source, target, on_delta, on_done, on_error):
        try:
            tl = "zh-CN" if target.startswith("zh") else target
            r = httpx.get("https://translate.googleapis.com/translate_a/single",
                params={"client":"gtx","sl":source or "auto","tl":tl,"dt":"t","q":text}, timeout=15)
            r.raise_for_status()
            out = "".join(seg[0] for seg in r.json()[0] if seg and seg[0])
            # 免费接口非流式，按句模拟流式，体验一致
            buf = ""
            for ch in out:
                buf += ch
                if ch in "。！？.!?\n" : on_delta(buf); buf = ""
            if buf: on_delta(buf)
            on_done()
        except Exception as e: on_error(f"免费翻译失败：{e}")

# ==== next module ====

import json, httpx
class OpenAICompatTranslator(BaseTranslator):
    name = "openai_compat"
    def __init__(self, cfg, system_prompt=""):
        self.base = cfg.get("base_url","").rstrip("/"); self.key = cfg.get("api_key","")
        self.model = cfg.get("model","gpt-4o-mini"); self.sys = system_prompt
    def _stream(self, messages, on_delta, on_done, on_error):
        try:
            with httpx.stream("POST", f"{self.base}/chat/completions", timeout=60,
                headers={"Authorization": f"Bearer {self.key}", "Content-Type":"application/json"},
                json={"model": self.model, "messages": messages, "stream": True}) as r:
                r.raise_for_status()
                for line in r.iter_lines():
                    if not line.startswith("data:"): continue
                    data = line[5:].strip()
                    if data == "[DONE]": break
                    try: d = json.loads(data)["choices"][0]["delta"].get("content") or ""
                    except Exception: continue
                    if d: on_delta(d)
            on_done()
        except Exception as e: on_error(f"AI 翻译失败：{e}")
    def translate_stream(self, text, source, target, on_delta, on_done, on_error):
        # 流式增量直接透传给悬浮层；<think> 剥离在 pipeline 累计后处理
        self._stream([{"role":"system","content":self.sys or "仅输出译文"},
                      {"role":"user","content":f"翻译到 {target}：\n{text}"}],
                     on_delta, on_done, on_error)
    def translate_image_stream(self, image_b64, target, on_delta, on_done, on_error):
        self._stream([{"role":"system","content":self.sys or "仅输出译文"},
            {"role":"user","content":[{"type":"text","text":f"识别图中文字并翻译到 {target}，仅输出译文"},
            {"type":"image_url","image_url":{"url":f"data:image/png;base64,{image_b64}"}}]}],
            on_delta, on_done, on_error)

# ==== next module ====

import httpx
class GeminiTranslator(BaseTranslator):
    name = "gemini"
    def __init__(self, cfg, system_prompt=""):
        self.key = cfg.get("api_key",""); self.model = cfg.get("model","gemini-2.5-flash"); self.sys = system_prompt
    def _call(self, parts, on_delta, on_done, on_error):
        try:
            r = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent?key={self.key}",
                json={"contents":[{"parts":parts}], "systemInstruction":{"parts":[{"text":self.sys or "仅输出译文"}]}}, timeout=60)
            r.raise_for_status()
            txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
            on_delta(txt); on_done()
        except Exception as e: on_error(f"Gemini 失败：{e}")
    def translate_stream(self, text, source, target, on_delta, on_done, on_error):
        self._call([{"text": f"翻译到 {target}：\n{text}"}], on_delta, on_done, on_error)
    def translate_image_stream(self, image_b64, target, on_delta, on_done, on_error):
        self._call([{"text": f"识别图中文字并翻译到 {target}，仅输出译文"},
                    {"inline_data":{"mime_type":"image/png","data":image_b64}}], on_delta, on_done, on_error)

# ==== next module ====

import httpx
class DeepLTranslator(BaseTranslator):
    name = "deepl"
    def __init__(self, cfg):
        self.key = cfg.get("api_key",""); self.pro = cfg.get("pro", False)
    def translate_stream(self, text, source, target, on_delta, on_done, on_error):
        try:
            host = "api.deepl.com" if self.pro else "api-free.deepl.com"
            tl = "ZH" if target.startswith("zh") else target.split("-")[0].upper()
            r = httpx.post(f"https://{host}/v2/translate", timeout=30,
                headers={"Authorization": f"DeepL-Auth-Key {self.key}"},
                data={"text": text, "target_lang": tl})
            r.raise_for_status(); on_delta(r.json()["translations"][0]["text"]); on_done()
        except Exception as e: on_error(f"DeepL 失败：{e}")

# ==== next module ====

import io, mss
from PIL import Image
def grab_region(rect_physical):
    """rect_physical: (x, y, w, h) 物理像素，支持负坐标多屏"""
    x, y, w, h = rect_physical
    with mss.mss() as sct:
        shot = sct.grab({"left": int(x), "top": int(y), "width": int(w), "height": int(h)})
        return Image.frombytes("RGB", shot.size, shot.rgb)
def to_png_b64(img):
    import base64
    b = io.BytesIO(); img.save(b, format="PNG")
    return base64.b64encode(b.getvalue()).decode()


# ==== next module ====

class OcrEngine:
    _engine = None
    @classmethod
    def _get(cls):
        if cls._engine is None:
            from rapidocr_onnxruntime import RapidOCR
            cls._engine = RapidOCR()
        return cls._engine
    @classmethod
    def recognize(cls, pil_img):
        import numpy as np
        result, _ = cls._get()(np.array(pil_img))
        if not result: return ""
        # 按 y 再 x 排序合并文本块，还原阅读顺序
        items = sorted(result, key=lambda r: (min(p[1] for p in r[0]) // 12, min(p[0] for p in r[0])))
        return "\n".join(r[1] for r in items).strip()


# ==== next module ====

from functools import lru_cache
from PyQt6.QtCore import QObject, QThread, pyqtSignal

def build_translator(cfg):
    e = cfg.get("engine"); sp = cfg.get("system_prompt", "")
    if e == "openai_compat": return OpenAICompatTranslator(cfg.get("engines","openai_compat",default={}), sp)
    if e == "gemini": return GeminiTranslator(cfg.get("engines","gemini",default={}), sp)
    if e == "deepl": return DeepLTranslator(cfg.get("engines","deepl",default={}))
    return FreeGoogleTranslator()

class Worker(QThread):
    delta = pyqtSignal(str); finished_ok = pyqtSignal(str, str); failed = pyqtSignal(str)
    def __init__(self, cfg, rect_physical):
        super().__init__(); self.cfg = cfg; self.rect = rect_physical; self._acc = ""
    def run(self):
        try:
            img = grab_region(self.rect); tr = build_translator(self.cfg)
            target = self.cfg.get("target_lang")
            if self.cfg.get("mode") == "vision":
                tr.translate_image_stream(to_png_b64(img), target, self._on_delta,
                    lambda: self.finished_ok.emit("", strip_think(self._acc)), self.failed.emit)
                return
            text = OcrEngine.recognize(img)
            if not text: self.failed.emit("没有识别到文字，换个区域再试试。"); return
            self._src = text
            tr.translate_stream(text, self.cfg.get("source_lang"), target, self._on_delta,
                lambda: self.finished_ok.emit(text, strip_think(self._acc)), self.failed.emit)
        except Exception as e: self.failed.emit(f"出错了：{e}")
    def _on_delta(self, d): self._acc += d; self.delta.emit(d)

# ==== next module ====

from PyQt6.QtCore import QObject, pyqtSignal
class HotkeyManager(QObject):
    triggered = pyqtSignal()
    def __init__(self, combo="<ctrl>+<shift>+a"):
        super().__init__(); self.combo = combo; self._listener = None
    def start(self):
        from pynput import keyboard
        def on_activate(): self.triggered.emit()
        self._listener = keyboard.GlobalHotKeys({self.combo: on_activate}); self._listener.start()
    def stop(self):
        if self._listener: self._listener.stop(); self._listener = None


# ==== next module ====

from PyQt6.QtWidgets import QWidget
from PyQt6.QtCore import Qt, QRect, pyqtSignal
from PyQt6.QtGui import QPainter, QColor, QPen, QFont

class Selector(QWidget):
    """苹果截图式框选：全屏变暗，选区透亮，系统蓝圆角边框，胶囊尺寸标签"""
    selected = pyqtSignal(object, object)  # (logical QRect, physical rect tuple)
    cancelled = pyqtSignal()
    def __init__(self, screen):
        super().__init__()
        self.screen_obj = screen
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setGeometry(screen.geometry()); self.setCursor(Qt.CursorShape.CrossCursor)
        self.setMouseTracking(True); self._start = None; self._cur = None
    def _rect(self):
        if not self._start or not self._cur: return QRect()
        return QRect(self._start, self._cur).normalized()
    def paintEvent(self, e):
        p = QPainter(self); p.fillRect(self.rect(), QColor(0,0,0,110))
        r = self._rect()
        if not r.isNull() and r.width() > 2:
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear); p.fillRect(r, Qt.GlobalColor.transparent)
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            p.setPen(QPen(QColor("#007AFF"), 2)); p.setBrush(Qt.BrushStyle.NoBrush); p.drawRoundedRect(r, 6, 6)
            label = f"{int(r.width()*self.screen_obj.devicePixelRatio())} × {int(r.height()*self.screen_obj.devicePixelRatio())}"
            p.setFont(QFont("Segoe UI", 11)); w = p.fontMetrics().horizontalAdvance(label) + 20
            pill = QRect(r.right()-w, r.bottom()+8, w, 24)
            p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(28,28,30,225)); p.drawRoundedRect(pill, 12, 12)
            p.setPen(QColor("white")); p.drawText(pill, Qt.AlignmentFlag.AlignCenter, label)
        else:
            p.setPen(QColor(255,255,255,200)); p.setFont(QFont("Segoe UI", 12))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "拖拽框选要翻译的区域 · Esc 取消")
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.RightButton: self.cancelled.emit(); self.close(); return
        self._start = e.position().toPoint(); self._cur = self._start
    def mouseMoveEvent(self, e): self._cur = e.position().toPoint(); self.update()
    def mouseReleaseEvent(self, e):
        r = self._rect(); self.close()
        if r.width() < 8 or r.height() < 8: self.cancelled.emit(); return
        dpr = self.screen_obj.devicePixelRatio(); g = self.screen_obj.geometry()
        phys = ((g.x()+r.x())*dpr, (g.y()+r.y())*dpr, r.width()*dpr, r.height()*dpr)
        self.selected.emit(r.translated(g.topLeft()), phys)
    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape: self.cancelled.emit(); self.close()


# ==== next module ====

from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QApplication
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont

class Overlay(QWidget):
    """苹果风毛玻璃译文卡：贴选区下方，流式吐字"""
    def __init__(self, font_size=15, opacity=0.96, on_retry=None):
        super().__init__()
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowOpacity(opacity); self._pinned = False; self._show_src = False
        self._src = ""; self._dst = ""; self._retry = on_retry; self._drag = None
        card = QWidget(objectName="card"); card.setStyleSheet(CARD_QSS)
        lay = QVBoxLayout(card); lay.setContentsMargins(16,10,16,14); lay.setSpacing(6)
        bar = QHBoxLayout()
        self.title = QLabel("译文", objectName="dim"); self.title.setFont(QFont("", 11))
        bar.addWidget(self.title); bar.addStretch()
        for sym, tip, fn in [("⧉","复制译文",self.copy), ("📌","钉住",self.toggle_pin),
                             ("⇄","原文/译文对照",self.toggle_src), ("↻","重新翻译",lambda: self._retry and self._retry()),
                             ("✕","关闭 (Esc)",self.close)]:
            b = QPushButton(sym, objectName="tool"); b.setToolTip(tip); b.clicked.connect(fn); bar.addWidget(b)
        lay.addLayout(bar)
        self.body = QLabel("正在翻译…", objectName="body"); self.body.setWordWrap(True)
        self.body.setFont(QFont("", font_size)); self.body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.body)
        self.src_label = QLabel("", objectName="dim"); self.src_label.setWordWrap(True); self.src_label.hide(); lay.addWidget(self.src_label)
        root = QVBoxLayout(self); root.setContentsMargins(10,10,10,10); root.addWidget(card)
        self.setFixedWidth(460)
    def place_below(self, logical_rect, screen_geo):
        y = logical_rect.bottom() + 10
        if y + 180 > screen_geo.bottom(): y = max(screen_geo.top(), logical_rect.top() - 190)
        x = min(max(logical_rect.left(), screen_geo.left()), screen_geo.right() - 480)
        self.move(x, y)
    def append(self, d): self._dst += d; self._render()
    def set_result(self, src, dst): self._src, self._dst = src, dst; self._render()
    def set_error(self, msg): self.body.setText(msg)
    def _render(self):
        self.body.setText(self._dst or "正在翻译…")
        self.src_label.setText(self._src); self.src_label.setVisible(self._show_src and bool(self._src))
        self.adjustSize()
    def copy(self): QApplication.clipboard().setText(self._dst)
    def toggle_pin(self): self._pinned = not self._pinned
    def toggle_src(self): self._show_src = not self._show_src; self._render()
    def wheelEvent(self, e):
        f = self.body.font(); s = max(11, min(26, f.pointSize() + (1 if e.angleDelta().y() > 0 else -1)))
        f.setPointSize(s); self.body.setFont(f); self.adjustSize()
    def mousePressEvent(self, e): self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
    def mouseMoveEvent(self, e):
        if self._drag: self.move(e.globalPosition().toPoint() - self._drag)
    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape: self.close()

# ==== next module ====

from PyQt6.QtWidgets import (QDialog, QHBoxLayout, QListWidget, QStackedWidget, QWidget,
    QVBoxLayout, QLabel, QLineEdit, QComboBox, QPushButton, QCheckBox, QMessageBox, QSlider)
from PyQt6.QtCore import Qt

class SettingsDialog(QDialog):
    def __init__(self, cfg, parent=None):
        super().__init__(parent); self.cfg = cfg
        self.setWindowTitle("SnapTrans 设置"); self.resize(720, 480); self.setStyleSheet(SETTINGS_QSS)
        root = QHBoxLayout(self); root.setContentsMargins(0,0,0,0)
        self.nav = QListWidget(); self.nav.addItems(["通用","OCR 与模式","API 配置","外观"]); self.nav.setFixedWidth(170)
        self.stack = QStackedWidget(); root.addWidget(self.nav); root.addWidget(self.stack, 1)
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex); self.nav.setCurrentRow(0)
        self._general(); self._mode(); self._api(); self._appearance()
    def _group(self, title):
        w = QWidget(objectName="group"); v = QVBoxLayout(w); v.setContentsMargins(16,12,16,12)
        t = QLabel(f"<b>{title}</b>"); v.addWidget(t); self.stack.addWidget(w); return v
    def _general(self):
        v = self._group("通用")
        self.hotkey = QLineEdit(self.cfg.get("hotkey")); v.addWidget(QLabel("全局快捷键（pynput 格式）")); v.addWidget(self.hotkey)
        self.target = QComboBox(); self.target.addItems(["zh-CN","en","ja","ko","fr","de"]); self.target.setCurrentText(self.cfg.get("target_lang"))
        v.addWidget(QLabel("目标语言")); v.addWidget(self.target)
        self.autostart = QCheckBox("开机自启（写入启动文件夹快捷方式，见 README 说明）"); self.autostart.setChecked(bool(self.cfg.get("autostart"))); v.addWidget(self.autostart)
        v.addStretch(); self._save_btn(v)
    def _mode(self):
        v = self._group("OCR 与模式")
        self.mode = QComboBox(); self.mode.addItems(["ocr","vision"]); self.mode.setCurrentText(self.cfg.get("mode"))
        v.addWidget(QLabel("模式：ocr = 本地 RapidOCR + 文本翻译 · vision = 视觉大模型直译")); v.addWidget(self.mode)
        self.prompt = QLineEdit(self.cfg.get("system_prompt")); v.addWidget(QLabel("自定义 System Prompt")); v.addWidget(self.prompt)
        v.addStretch(); self._save_btn(v)
    def _api(self):
        v = self._group("API 配置（BYOK）")
        self.engine = QComboBox(); self.engine.addItems(["free_google","openai_compat","gemini","deepl"]); self.engine.setCurrentText(self.cfg.get("engine"))
        v.addWidget(QLabel("翻译引擎")); v.addWidget(self.engine)
        oc = self.cfg.get("engines","openai_compat",default={}); gm = self.cfg.get("engines","gemini",default={}); dl = self.cfg.get("engines","deepl",default={})
        self.oc_url = QLineEdit(oc.get("base_url","")); self.oc_key = QLineEdit(oc.get("api_key","")); self.oc_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.oc_model = QLineEdit(oc.get("model","")); self.gm_key = QLineEdit(gm.get("api_key","")); self.gm_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.gm_model = QLineEdit(gm.get("model","")); self.dl_key = QLineEdit(dl.get("api_key","")); self.dl_key.setEchoMode(QLineEdit.EchoMode.Password)
        for lab, w in [("OpenAI 兼容 Base URL",self.oc_url),("OpenAI 兼容 API Key",self.oc_key),("模型名",self.oc_model),
                       ("Gemini API Key",self.gm_key),("Gemini 模型",self.gm_model),("DeepL API Key",self.dl_key)]:
            v.addWidget(QLabel(lab)); v.addWidget(w)
        test = QPushButton("测试连接", objectName="ghost"); test.clicked.connect(self._test); v.addWidget(test); self._save_btn(v)
    def _appearance(self):
        v = self._group("外观")
        self.opacity = QSlider(Qt.Orientation.Horizontal); self.opacity.setRange(70,100); self.opacity.setValue(int(self.cfg.get("overlay_opacity")*100))
        v.addWidget(QLabel("悬浮卡不透明度")); v.addWidget(self.opacity)
        self.font_size = QComboBox(); self.font_size.addItems(["13","14","15","16","18","20"]); self.font_size.setCurrentText(str(self.cfg.get("font_size")))
        v.addWidget(QLabel("默认字号")); v.addWidget(self.font_size); v.addStretch(); self._save_btn(v)
    def _save_btn(self, v):
        b = QPushButton("保存", objectName="primary"); b.clicked.connect(self.save); v.addWidget(b)
    def save(self):
        c = self.cfg
        c.set("hotkey", value=self.hotkey.text()); c.set("target_lang", value=self.target.currentText())
        c.set("autostart", value=self.autostart.isChecked()); c.set("mode", value=self.mode.currentText())
        c.set("system_prompt", value=self.prompt.text()); c.set("engine", value=self.engine.currentText())
        c.set("engines","openai_compat","base_url", value=self.oc_url.text()); c.set("engines","openai_compat","api_key", value=self.oc_key.text())
        c.set("engines","openai_compat","model", value=self.oc_model.text()); c.set("engines","gemini","api_key", value=self.gm_key.text())
        c.set("engines","gemini","model", value=self.gm_model.text()); c.set("engines","deepl","api_key", value=self.dl_key.text())
        c.set("overlay_opacity", value=self.opacity.value()/100); c.set("font_size", value=int(self.font_size.currentText()))
        QMessageBox.information(self, "已保存", "设置已保存。热键改动重启后生效。")
    def _test(self):
        self.save(); ok, msg = build_translator(self.cfg).test()
        QMessageBox.information(self, "测试连接", ("成功：" if ok else "失败：") + msg)

# ==== next module ====

from PyQt6.QtWidgets import QSystemTrayIcon, QMenu
from PyQt6.QtGui import QIcon, QAction, QPixmap, QPainter, QColor
def make_icon():
    pm = QPixmap(64,64); pm.fill(QColor("transparent")); p = QPainter(pm)
    p.setBrush(QColor("#007AFF")); p.setPen(QColor("transparent")); p.drawRoundedRect(4,4,56,56,16,16)
    p.setPen(QColor("white")); f = p.font(); f.setPointSize(26); f.setBold(True); p.setFont(f); p.drawText(pm.rect(), 0x84, "译"); p.end()
    return QIcon(pm)
class Tray(QSystemTrayIcon):
    def __init__(self, on_capture, on_settings, on_quit, parent=None):
        super().__init__(make_icon(), parent); self.setToolTip("SnapTrans AI — 框选翻译")
        m = QMenu()
        for text, fn in [("立即截图翻译", on_capture), ("设置…", on_settings), ("退出", on_quit)]:
            a = QAction(text, self); a.triggered.connect(fn); m.addAction(a)
        self.setContextMenu(m); self.activated.connect(lambda r: on_capture() if r == QSystemTrayIcon.ActivationReason.DoubleClick else None)


# ==== next module ====

import ctypes, sys

from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QObject, Qt

class Controller(QObject):
    def __init__(self, app):
        super().__init__(); self.app = app; self.cfg = ConfigManager()
        self.overlay = None; self.worker = None; self._last_rect = None
        self.tray = Tray(self.start_capture, self.open_settings, app.quit); self.tray.show()
        self.hotkey = HotkeyManager(self.cfg.get("hotkey"))
        self.hotkey.triggered.connect(self.start_capture); self.hotkey.start()
    def start_capture(self):
        screen = QApplication.screenAt(QApplication.instance().primaryScreen().geometry().center()) or QApplication.primaryScreen()
        # 多屏：用鼠标所在屏
        from PyQt6.QtGui import QCursor
        screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        self.selector = Selector(screen)
        self.selector.selected.connect(self.on_selected); self.selector.showFullScreen()
    def on_selected(self, logical_rect, phys_rect):
        self._last_rect = (logical_rect, phys_rect)
        if self.overlay: self.overlay.close()
        self.overlay = Overlay(self.cfg.get("font_size"), self.cfg.get("overlay_opacity"), on_retry=self.retry)
        screen = QApplication.screenAt(logical_rect.center()) or QApplication.primaryScreen()
        self.overlay.place_below(logical_rect, screen.geometry()); self.overlay.show()
        self._run(phys_rect)
    def retry(self):
        if self._last_rect: self._run(self._last_rect[1])
    def _run(self, phys_rect):
        if self.worker and self.worker.isRunning(): self.worker.quit()
        self.worker = Worker(self.cfg, phys_rect)
        self.worker.delta.connect(lambda d: self.overlay and self.overlay.append(d))
        self.worker.finished_ok.connect(lambda s, d: self.overlay and self.overlay.set_result(s, d))
        self.worker.failed.connect(self._on_error); self.worker.start()
    def _on_error(self, msg):
        if self.overlay:
            self.overlay.set_error(msg + "\n\n提示：可在设置里临时切回免费翻译重试。")
    def open_settings(self):
        SettingsDialog(self.cfg).exec()

def main():
    app = QApplication(sys.argv); app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("SnapTrans AI")
    Controller(app)
    sys.exit(app.exec())

if __name__ == "__main__":
    main()