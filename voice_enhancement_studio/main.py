import os
import sys
import tempfile
import subprocess
import numpy as np
import sounddevice as sd
import soundfile as sf
import noisereduce as nr
from scipy import signal
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
    QHBoxLayout, QPushButton, QLabel, QFileDialog, QComboBox, QSlider,
    QProgressBar, QMessageBox, QGroupBox, QFormLayout, QInputDialog)

APP_NAME = "AI Voice Enhancement Studio"
SAMPLE_RATE = 44100

def ffmpeg_exe():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()

def load_audio(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in (".wav", ".flac"):
        audio, sr = sf.read(path, dtype="float32", always_2d=True)
    else:
        cmd = [ffmpeg_exe(), "-v", "error", "-i", path, "-f", "f32le", "-acodec", "pcm_f32le", "-ar", str(SAMPLE_RATE), "-ac", "2", "pipe:1"]
        raw = subprocess.check_output(cmd)
        audio = np.frombuffer(raw, dtype=np.float32).reshape(-1, 2)
        sr = SAMPLE_RATE
    return audio, sr

def save_audio(path, audio, sr):
    ext = os.path.splitext(path)[1].lower()
    if ext in (".wav", ".flac"):
        sf.write(path, audio, sr, subtype="PCM_24" if ext == ".wav" else "PCM_16")
    else:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            temp = f.name
        try:
            sf.write(temp, audio, sr, subtype="PCM_24")
            subprocess.run([ffmpeg_exe(), "-y", "-v", "error", "-i", temp, "-codec:a", "libmp3lame", "-b:a", "320k", path], check=True)
        finally:
            if os.path.exists(temp):
                os.remove(temp)

def process_voice(audio, sr, profile, strength, noise_level):
    x = audio.astype(np.float32, copy=True)
    # Conservative spectral noise reduction; all processing is local and CPU-based.
    amount = max(0.05, min(0.95, noise_level / 100.0))
    # noisereduce 3.x processes a single channel per call; process each channel separately.
    cleaned = np.empty_like(x, dtype=np.float32)
    for channel in range(x.shape[1]):
        cleaned[:, channel] = nr.reduce_noise(
            y=x[:, channel], sr=sr, stationary=True,
            prop_decrease=amount, n_fft=1024, hop_length=256
        ).astype(np.float32)
    # Gentle high-pass filter removes handling rumble and DC-like low frequencies.
    sos = signal.butter(2, 75, btype="highpass", fs=sr, output="sos")
    cleaned = signal.sosfilt(sos, cleaned, axis=0)
    # Mild profile-dependent tonal shaping.
    warmth = {"Emotional Story": 1.035, "Cinematic Narration": 1.025, "Radio Presenter": 1.0, "Podcast Voice": 1.015, "Natural Studio": 1.0}.get(profile, 1.0)
    clarity = {"Emotional Story": 1.02, "Cinematic Narration": 1.04, "Radio Presenter": 1.06, "Podcast Voice": 1.035, "Natural Studio": 1.015}.get(profile, 1.02)
    low = signal.sosfilt(signal.butter(1, 180, btype="lowpass", fs=sr, output="sos"), cleaned, axis=0)
    high = cleaned - low
    cleaned = low * warmth + high * clarity
    # Gentle peak control and loudness normalization.
    peak = float(np.max(np.abs(cleaned))) if cleaned.size else 0.0
    target_peak = 10 ** (-1.0 / 20.0)
    if peak > 1e-8:
        cleaned *= min(1.0, target_peak / peak)
    # Blend with original to avoid an over-processed/robotic result.
    mix = max(0.25, min(1.0, strength / 100.0))
    out = audio * (1.0 - mix) + cleaned * mix
    peak = float(np.max(np.abs(out))) if out.size else 0.0
    if peak > target_peak:
        out *= target_peak / peak
    return np.clip(out, -1.0, 1.0)

class Recorder(QThread):
    level = Signal(float)
    finished_recording = Signal(object, int)
    failed = Signal(str)
    def __init__(self, device, sr):
        super().__init__()
        self.device, self.sr = device, sr
        self.frames = []
        self.running = True
    def run(self):
        try:
            def callback(indata, frames, time_info, status):
                if self.running:
                    chunk = indata.copy()
                    self.frames.append(chunk)
                    self.level.emit(float(np.sqrt(np.mean(chunk ** 2))))
            with sd.InputStream(samplerate=self.sr, channels=1, dtype="float32", device=self.device, callback=callback):
                while self.running:
                    sd.sleep(100)
            if self.frames:
                self.finished_recording.emit(np.concatenate(self.frames, axis=0), self.sr)
        except Exception as e:
            self.failed.emit(str(e))
    def stop(self):
        self.running = False

class ProcessWorker(QThread):
    done = Signal(object, int)
    failed = Signal(str)
    def __init__(self, audio, sr, profile, strength, noise):
        super().__init__()
        self.args = (audio, sr, profile, strength, noise)
    def run(self):
        try:
            self.done.emit(process_voice(*self.args), self.args[1])
        except Exception as e:
            self.failed.emit(str(e))

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(900, 650)
        self.original = None
        self.enhanced = None
        self.sr = SAMPLE_RATE
        self.recorder = None
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        title = QLabel(APP_NAME)
        title.setObjectName("title")
        layout.addWidget(title)
        layout.addWidget(QLabel("Offline microphone recording and professional voice enhancement"))
        row = QHBoxLayout()
        self.record_btn = QPushButton("●  Start Recording")
        self.record_btn.clicked.connect(self.toggle_recording)
        self.import_btn = QPushButton("Import Audio")
        self.import_btn.clicked.connect(self.import_audio)
        self.play_original_btn = QPushButton("Play Original")
        self.play_original_btn.clicked.connect(lambda: self.play(self.original))
        self.play_enhanced_btn = QPushButton("Play Enhanced")
        self.play_enhanced_btn.clicked.connect(lambda: self.play(self.enhanced))
        self.stop_play_btn = QPushButton("■  Stop Playback")
        self.stop_play_btn.clicked.connect(self.stop_playback)
        for b in (self.record_btn, self.import_btn, self.play_original_btn, self.play_enhanced_btn, self.stop_play_btn):
            row.addWidget(b)
        layout.addLayout(row)
        self.status = QLabel("Ready. Connect a microphone or import an audio file.")
        layout.addWidget(self.status)
        self.level = QProgressBar()
        self.level.setRange(0, 100)
        self.level.setFormat("Microphone input level")
        layout.addWidget(self.level)
        settings = QGroupBox("Enhancement Settings")
        form = QFormLayout(settings)
        self.profile = QComboBox()
        self.profile.addItems(["Natural Studio", "Emotional Story", "Cinematic Narration", "Radio Presenter", "Podcast Voice"])
        self.strength = QSlider(Qt.Horizontal); self.strength.setRange(25, 100); self.strength.setValue(75)
        self.noise = QSlider(Qt.Horizontal); self.noise.setRange(10, 95); self.noise.setValue(65)
        form.addRow("Voice Profile", self.profile)
        form.addRow("Enhancement Strength", self.strength)
        form.addRow("Noise Reduction", self.noise)
        layout.addWidget(settings)
        self.enhance_btn = QPushButton("✨  AI Voice Enhance")
        self.enhance_btn.clicked.connect(self.enhance)
        layout.addWidget(self.enhance_btn)
        self.export_btn = QPushButton("Export Enhanced Audio")
        self.export_btn.clicked.connect(self.export_audio)
        layout.addWidget(self.export_btn)
        layout.addStretch()
        note = QLabel("Processing runs locally on your CPU. No audio is uploaded. Best results start with a clean microphone recording.")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.setStyleSheet("""
            QMainWindow { background:#111827; color:#e5e7eb; }
            QWidget { color:#e5e7eb; font-size:14px; }
            QLabel#title { font-size:26px; font-weight:700; color:#ffffff; padding:8px 0; }
            QPushButton { background:#263449; border:1px solid #40516a; border-radius:8px; padding:12px; }
            QPushButton:hover { background:#344862; }
            QGroupBox { border:1px solid #40516a; border-radius:8px; margin-top:12px; padding:12px; }
            QComboBox { background:#263449; padding:8px; }
            QProgressBar { border:1px solid #40516a; border-radius:6px; text-align:center; height:20px; }
            QProgressBar::chunk { background:#22c55e; }
        """)
    def import_audio(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import Audio", "", "Audio Files (*.wav *.mp3 *.m4a *.flac)")
        if not path: return
        try:
            self.original, self.sr = load_audio(path)
            self.enhanced = None
            self.status.setText(f"Loaded: {os.path.basename(path)} | {len(self.original)/self.sr:.1f} seconds")
        except Exception as e:
            QMessageBox.critical(self, "Import Failed", str(e))
    def toggle_recording(self):
        if self.recorder and self.recorder.isRunning():
            self.record_btn.setText("●  Start Recording")
            self.status.setText("Finishing recording...")
            self.recorder.stop()
            return
        devices = sd.query_devices()
        inputs = [(i, d["name"]) for i, d in enumerate(devices) if d["max_input_channels"] > 0]
        if not inputs:
            QMessageBox.warning(self, "No Microphone", "No microphone input device was found.")
            return
        labels = [f"{i}: {name}" for i, name in inputs]
        choice, ok = QInputDialog.getItem(self, "Select Microphone", "Input Device", labels, 0, False)
        if not ok: return
        device = inputs[labels.index(choice)][0]
        self.recorder = Recorder(device, SAMPLE_RATE)
        self.recorder.finished_recording.connect(self.recording_ready)
        self.recorder.failed.connect(lambda msg: QMessageBox.critical(self, "Recording Error", msg))
        self.recorder.level.connect(lambda v: self.level.setValue(min(100, int(v * 500))))
        self.recorder.start()
        self.record_btn.setText("■  Stop Recording")
        self.status.setText("Recording... Speak naturally into your microphone.")
    def recording_ready(self, audio, sr):
        self.original, self.sr = audio, sr
        self.enhanced = None
        self.status.setText(f"Recording ready: {len(audio)/sr:.1f} seconds")
        self.record_btn.setText("●  Start Recording")
    def play(self, audio):
        if audio is None:
            QMessageBox.information(self, "No Audio", "Import or record audio first.")
            return
        try:
            sd.stop()
            sd.play(audio, self.sr)
            self.status.setText("Playing audio... Use Stop Playback to stop.")
        except Exception as e:
            QMessageBox.critical(self, "Playback Error", str(e))
    def stop_playback(self):
        try:
            sd.stop()
            self.status.setText("Playback stopped.")
        except Exception as e:
            QMessageBox.critical(self, "Playback Error", str(e))
    def enhance(self):
        if self.original is None:
            QMessageBox.information(self, "No Audio", "Record or import audio first.")
            return
        self.enhance_btn.setEnabled(False)
        self.status.setText("Enhancing audio locally on CPU...")
        self.worker = ProcessWorker(self.original, self.sr, self.profile.currentText(), self.strength.value(), self.noise.value())
        self.worker.done.connect(self.enhanced_ready)
        self.worker.failed.connect(self.enhance_failed)
        self.worker.start()
    def enhanced_ready(self, audio, sr):
        self.enhanced = audio
        self.enhance_btn.setEnabled(True)
        self.status.setText("Enhancement complete. Compare the original and enhanced audio.")
    def enhance_failed(self, message):
        self.enhance_btn.setEnabled(True)
        self.status.setText("Enhancement failed.")
        QMessageBox.critical(self, "Enhancement Error", message)
    def export_audio(self):
        if self.enhanced is None:
            QMessageBox.information(self, "Nothing to Export", "Enhance the recording first.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export Enhanced Audio", "enhanced_voice.wav", "WAV Audio (*.wav);;MP3 Audio (*.mp3);;FLAC Audio (*.flac)")
        if not path: return
        try:
            save_audio(path, self.enhanced, self.sr)
            self.status.setText(f"Exported: {path}")
            QMessageBox.information(self, "Export Complete", "Your enhanced audio has been saved.")
        except Exception as e:
            QMessageBox.critical(self, "Export Failed", str(e))

if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())
