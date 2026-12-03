import os
import sys
import shutil
import subprocess
import cv2

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QLabel, QFileDialog, QSlider, QProgressBar,
    QMessageBox, QGroupBox, QFormLayout
)

APP_NAME = "Drama Shorts Studio"
OUTPUT_WIDTH = 1080
OUTPUT_HEIGHT = 1920


def ffmpeg_path():
    candidates = []
    if hasattr(sys, "_MEIPASS"):
        candidates.append(os.path.join(sys._MEIPASS, "ffmpeg.exe" if os.name == "nt" else "ffmpeg"))
    app_dir = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
    candidates.append(os.path.join(app_dir, "ffmpeg.exe" if os.name == "nt" else "ffmpeg"))
    for candidate in candidates:
        if os.path.isfile(candidate):
            return candidate
    return shutil.which("ffmpeg")


class ExportWorker(QThread):
    progress = Signal(int)
    status = Signal(str)
    done = Signal(str)
    failed = Signal(str)

    def __init__(self, source, destination, duration):
        super().__init__()
        self.source = source
        self.destination = destination
        self.duration = max(0.0, float(duration))

    def available_encoders(self, ffmpeg):
        try:
            result = subprocess.run(
                [ffmpeg, "-hide_banner", "-encoders"],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", timeout=20
            )
            return result.stdout
        except Exception:
            return ""

    def run_encoder(self, ffmpeg, encoder, encoder_args, video_filter):
        command = [
            ffmpeg, "-hide_banner", "-y", "-i", self.source,
            "-filter_complex", video_filter,
            "-map", "[video_out]", "-map", "0:a?",
            "-c:v", encoder
        ] + encoder_args + [
            "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "160k",
            "-movflags", "+faststart",
            "-progress", "pipe:1", "-nostats",
            self.destination
        ]

        process = subprocess.Popen(
            command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", bufsize=1
        )
        error_lines = []
        for raw_line in process.stdout:
            line = raw_line.strip()
            if line.startswith("out_time=") and self.duration > 0:
                stamp = line.split("=", 1)[1]
                try:
                    hours, minutes, seconds = stamp.split(":")
                    elapsed = int(hours) * 3600 + int(minutes) * 60 + float(seconds)
                    percent = min(99, max(0, int(elapsed * 100 / self.duration)))
                    self.progress.emit(percent)
                    self.status.emit("Exporting full video... {}%".format(percent))
                except (ValueError, TypeError):
                    pass
            elif line.startswith("progress=end"):
                self.progress.emit(100)
            elif line and not line.startswith((
                "frame=", "fps=", "bitrate=", "total_size=",
                "out_time_ms=", "speed="
            )):
                error_lines.append(line)
                error_lines = error_lines[-20:]

        return process.wait(), "\n".join(error_lines[-14:])

    def run(self):
        ffmpeg = ffmpeg_path()
        if not ffmpeg:
            self.failed.emit("FFmpeg was not found. Please rebuild the portable application.")
            return

        # Mild background blur; the full original frame remains visible in front.
        # Mild sharpening and color adjustment improve perceived clarity without heavy filters.
        video_filter = (
            "[0:v]split=2[background][foreground];"
            "[background]scale=1080:1920:force_original_aspect_ratio=increase,"
            "crop=1080:1920,boxblur=8:1[background_soft];"
            "[foreground]scale=1080:1920:force_original_aspect_ratio=decrease,"
            "unsharp=3:3:0.25:3:3:0.0,eq=contrast=1.03:saturation=1.04[foreground_clean];"
            "[background_soft][foreground_clean]overlay=(W-w)/2:(H-h)/2,"
            "setsar=1,format=yuv420p[video_out]"
        )

        self.status.emit("Checking available video acceleration...")
        encoder_list = self.available_encoders(ffmpeg)
        hardware_options = []
        if "h264_nvenc" in encoder_list:
            hardware_options.append(("h264_nvenc", ["-preset", "p1", "-cq", "23", "-b:v", "0"]))
        if "h264_qsv" in encoder_list:
            hardware_options.append(("h264_qsv", ["-preset", "veryfast", "-global_quality", "24"]))
        if "h264_amf" in encoder_list:
            hardware_options.append(("h264_amf", ["-quality", "speed", "-rc", "cqp", "-qp_i", "23", "-qp_p", "23"]))

        attempts = hardware_options + [("libx264", ["-preset", "ultrafast", "-crf", "23"])]
        last_error = ""
        for encoder, args in attempts:
            self.status.emit("Exporting with {}...".format(encoder))
            try:
                return_code, details = self.run_encoder(ffmpeg, encoder, args, video_filter)
                if return_code == 0 and os.path.isfile(self.destination) and os.path.getsize(self.destination) > 0:
                    self.progress.emit(100)
                    self.done.emit(self.destination)
                    return
                last_error = details or "Encoder returned an error."
                if os.path.exists(self.destination):
                    try:
                        os.remove(self.destination)
                    except OSError:
                        pass
            except Exception as error:
                last_error = str(error)
                if os.path.exists(self.destination):
                    try:
                        os.remove(self.destination)
                    except OSError:
                        pass

        self.failed.emit("Export failed. Details:\n" + (last_error or "Unknown FFmpeg error."))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1100, 720)
        self.source = ""
        self.duration = 0.0
        self.worker = None

        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)

        header = QLabel("DRAMA SHORTS STUDIO")
        header.setStyleSheet("font-size: 25px; font-weight: 800; color: #f5f5f5; padding: 12px;")
        subtitle = QLabel("Full-Length Video to Reels & Shorts | Vertical 9:16 Export")
        subtitle.setStyleSheet("color: #aaa; padding-left: 14px;")
        layout.addWidget(header)
        layout.addWidget(subtitle)

        file_row = QHBoxLayout()
        import_button = QPushButton("Import Video")
        import_button.clicked.connect(self.open_video)
        self.file_label = QLabel("No video selected")
        self.file_label.setStyleSheet("color: #ddd; padding: 8px;")
        file_row.addWidget(import_button)
        file_row.addWidget(self.file_label, 1)
        layout.addLayout(file_row)

        middle = QHBoxLayout()
        self.preview = QLabel("Video Preview")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumSize(340, 500)
        self.preview.setStyleSheet("background: #101010; color: #888; border: 1px solid #333;")
        middle.addWidget(self.preview, 1)

        settings = QGroupBox("Export Settings")
        settings.setStyleSheet(
            "QGroupBox{color:#eee;font-weight:bold;border:1px solid #444;margin-top:10px;padding:12px;}"
            "QLabel{color:#ddd;}"
        )
        form = QFormLayout(settings)
        self.duration_label = QLabel("Import a video to detect its duration")
        self.aspect_label = QLabel("1080 x 1920 | 9:16")
        self.processing_label = QLabel("Full video | No cutting | No trimming")
        self.processing_label.setWordWrap(True)
        form.addRow("Video Duration", self.duration_label)
        form.addRow("Output Resolution", self.aspect_label)
        form.addRow("Processing", self.processing_label)

        note = QLabel(
            "The complete video will be converted. The full original picture stays visible "
            "over a lightly blurred vertical background. Mild clarity and color enhancement "
            "are applied. Original audio is preserved when available."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color: #aaa;")
        form.addRow(note)
        middle.addWidget(settings, 1)
        layout.addLayout(middle)

        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 1000)
        self.slider.valueChanged.connect(self.update_preview)
        layout.addWidget(self.slider)

        action_row = QHBoxLayout()
        self.export_button = QPushButton("Export Full Video")
        self.export_button.clicked.connect(self.export_video)
        self.export_button.setEnabled(False)
        action_row.addWidget(self.export_button)

        self.status_label = QLabel("Ready")
        self.status_label.setStyleSheet("color: #bbb;")
        action_row.addWidget(self.status_label, 1)
        layout.addLayout(action_row)

        self.progress_bar = QProgressBar()
        self.progress_bar.setValue(0)
        layout.addWidget(self.progress_bar)

        self.setStyleSheet(
            "QMainWindow{background:#181818;}"
            "QPushButton{background:#292929;color:white;padding:10px 16px;border:1px solid #555;border-radius:5px;}"
            "QPushButton:hover{background:#3b3b3b;}"
        )

    def open_video(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Video", "", "Videos (*.mp4 *.mov *.mkv *.avi *.webm)"
        )
        if not path:
            return

        capture = cv2.VideoCapture(path)
        if not capture.isOpened():
            QMessageBox.warning(self, "Video Error", "The selected video could not be opened.")
            return

        fps = capture.get(cv2.CAP_PROP_FPS) or 25.0
        frame_count = capture.get(cv2.CAP_PROP_FRAME_COUNT)
        self.duration = frame_count / fps if fps > 0 and frame_count > 0 else 0.0
        capture.release()

        if self.duration <= 0:
            QMessageBox.warning(self, "Video Error", "Could not detect the video duration.")
            return

        self.source = path
        self.file_label.setText(os.path.basename(path))
        self.duration_label.setText("{} ({:.1f} minutes)".format(
            self.format_time(self.duration), self.duration / 60
        ))
        self.export_button.setEnabled(True)
        self.status_label.setText("Video loaded. Full-length export is ready.")
        self.slider.setValue(0)
        self.update_preview()

    @staticmethod
    def format_time(seconds):
        seconds = int(max(0, seconds))
        hours, remainder = divmod(seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        return "{:02d}:{:02d}:{:02d}".format(hours, minutes, seconds)

    def update_preview(self):
        if not self.source or self.duration <= 0:
            return
        capture = cv2.VideoCapture(self.source)
        position = (self.slider.value() / 1000.0) * max(0, self.duration - 0.1)
        capture.set(cv2.CAP_PROP_POS_MSEC, position * 1000)
        ok, frame = capture.read()
        capture.release()
        if ok:
            height, width = frame.shape[:2]
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            image = QImage(rgb.data, width, height, 3 * width, QImage.Format_RGB888)
            self.preview.setPixmap(
                QPixmap.fromImage(image).scaled(
                    self.preview.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation
                )
            )

    def export_video(self):
        if not self.source:
            return

        destination, _ = QFileDialog.getSaveFileName(
            self, "Save Vertical Video",
            os.path.splitext(self.source)[0] + "_vertical.mp4",
            "MP4 Video (*.mp4)"
        )
        if not destination:
            return
        if not destination.lower().endswith(".mp4"):
            destination += ".mp4"

        self.export_button.setEnabled(False)
        self.progress_bar.setValue(0)
        self.status_label.setText("Starting full-length export...")

        self.worker = ExportWorker(self.source, destination, self.duration)
        self.worker.progress.connect(self.progress_bar.setValue)
        self.worker.status.connect(self.status_label.setText)
        self.worker.done.connect(self.export_finished)
        self.worker.failed.connect(self.export_failed)
        self.worker.start()

    def export_finished(self, path):
        self.export_button.setEnabled(True)
        self.status_label.setText("Export completed successfully.")
        QMessageBox.information(self, "Export Complete", "Video saved successfully:\n{}".format(path))

    def export_failed(self, message):
        self.export_button.setEnabled(True)
        self.status_label.setText("Export failed.")
        QMessageBox.critical(self, "Export Error", message)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())
