import sys, os, subprocess, shutil, cv2, tempfile
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QPushButton,QLabel,QFileDialog,QSlider,QComboBox,QLineEdit,QProgressBar,QMessageBox,QGroupBox,QFormLayout,QCheckBox)
from PySide6.QtCore import Qt, QThread, Signal, QTimer
from PySide6.QtGui import QImage, QPixmap

APP_NAME = 'DramaShorts Studio'

def ffmpeg_path():
    # In a PyInstaller portable build, FFmpeg is bundled beside the app's internal files.
    base = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
    bundled = os.path.join(base, 'ffmpeg.exe' if os.name == 'nt' else 'ffmpeg')
    if os.path.isfile(bundled):
        return bundled
    return shutil.which('ffmpeg')

class ExportWorker(QThread):
    progress = Signal(int)
    done = Signal(str)
    failed = Signal(str)
    def __init__(self, src, dst, start, end, mode, subtitle):
        super().__init__(); self.src=src; self.dst=dst; self.start=start; self.end=end; self.mode=mode; self.subtitle=subtitle
    def run(self):
        ff=ffmpeg_path()
        if not ff:
            self.failed.emit('FFmpeg পাওয়া যায়নি। FFmpeg ইনস্টল করে PATH-এ যোগ করুন।'); return
        cap=cv2.VideoCapture(self.src)
        if not cap.isOpened(): self.failed.emit('ভিডিও খোলা যাচ্ছে না।'); return
        fps=cap.get(cv2.CAP_PROP_FPS) or 25
        width=int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)); height=int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        duration=cap.get(cv2.CAP_PROP_FRAME_COUNT)/fps
        start=max(0,min(self.start,duration)); end=max(start+0.2,min(self.end,duration))
        tmp=os.path.join(tempfile.gettempdir(),f'drama_shorts_{os.getpid()}_{id(self)}.mp4')
        out=cv2.VideoWriter(tmp,cv2.VideoWriter_fourcc(*'mp4v'),fps,(1080,1920))
        face=cv2.CascadeClassifier(cv2.data.haarcascades+'haarcascade_frontalface_default.xml')
        cap.set(cv2.CAP_PROP_POS_MSEC,start*1000); total=max(1,int((end-start)*fps)); idx=0
        try:
            while idx<total:
                ok,frame=cap.read()
                if not ok: break
                gray=cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY)
                faces=face.detectMultiScale(gray,1.15,5,minSize=(35,35))
                # Keep both visible when two faces are detected; otherwise center on the detected face.
                if len(faces)>=2:
                    xs=[x for x,y,w,h in faces]; rs=[x+w for x,y,w,h in faces]
                    cx=(min(xs)+max(rs))/2
                    boxw=min(width,max(int((max(rs)-min(xs))*1.7),int(height*9/16)))
                elif len(faces)==1:
                    x,y,w,h=faces[0]; cx=x+w/2
                    boxw=min(width,max(int(height*9/16),int(w*4.2)))
                else:
                    cx=width/2; boxw=min(width,int(height*9/16))
                boxh=int(boxw*16/9)
                if boxh>height:
                    boxh=height; boxw=int(height*9/16)
                left=max(0,min(width-boxw,int(cx-boxw/2))); top=max(0,min(height-boxh,int(height/2-boxh/2)))
                crop=frame[top:top+boxh,left:left+boxw]
                if crop.size==0: crop=frame
                portrait=cv2.resize(crop,(1080,1920),interpolation=cv2.INTER_AREA)
                out.write(portrait); idx+=1
                if idx%max(1,total//100)==0: self.progress.emit(min(95,int(idx*95/total)))
        finally:
            cap.release(); out.release()
        # Re-encode to H.264 with original audio segment.
        cmd=[ff,'-y','-i',tmp,'-ss',str(start),'-i',self.src,'-t',str(end-start),'-map','0:v:0','-map','1:a?','-c:v','libx264','-preset','veryfast','-crf','20','-c:a','aac','-shortest','-movflags','+faststart',self.dst]
        try:
            p=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            if p.returncode: self.failed.emit('Export ব্যর্থ: '+p.stderr[-900:]); return
        except Exception as e: self.failed.emit(str(e)); return
        try: os.remove(tmp)
        except: pass
        self.progress.emit(100); self.done.emit(self.dst)

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__(); self.setWindowTitle(APP_NAME+' | Windows MVP'); self.resize(1100,720); self.src=''; self.duration=0; self.worker=None
        root=QWidget(); self.setCentralWidget(root); layout=QVBoxLayout(root)
        header=QLabel('DRAMASHORTS STUDIO'); header.setStyleSheet('font-size:24px;font-weight:800;color:#f5f5f5;padding:12px;')
        sub=QLabel('Drama → Reels & Shorts  |  Vertical 9:16 Editor  |  Portable build'); sub.setStyleSheet('color:#aaa;padding-left:14px;')
        layout.addWidget(header); layout.addWidget(sub)
        top=QHBoxLayout(); self.file_label=QLabel('কোনো ভিডিও নির্বাচন করা হয়নি'); self.file_label.setStyleSheet('color:#ddd;padding:8px;')
        b=QPushButton('＋ ভিডিও Import'); b.clicked.connect(self.open_video); top.addWidget(b); top.addWidget(self.file_label,1); layout.addLayout(top)
        mid=QHBoxLayout(); self.preview=QLabel('ভিডিও Preview'); self.preview.setAlignment(Qt.AlignCenter); self.preview.setMinimumSize(340,500); self.preview.setStyleSheet('background:#101010;color:#888;border:1px solid #333;')
        mid.addWidget(self.preview,1)
        settings=QGroupBox('ক্লিপ ও Export সেটিংস'); settings.setStyleSheet('QGroupBox{color:#eee;font-weight:bold;border:1px solid #444;margin-top:10px;padding:12px;} QLabel{color:#ddd;}')
        form=QFormLayout(settings)
        self.start=QLineEdit('0'); self.end=QLineEdit('30'); self.mode=QComboBox(); self.mode.addItems(['Auto Face Reframe','Keep Two Actors Together','Center Crop'])
        self.subtitle=QComboBox(); self.subtitle.addItems(['No Subtitle (Default)','English Subtitle (SRT import - next version)']); self.subtitle.setCurrentIndex(0)
        self.aspect=QLabel('1080 × 1920  |  9:16'); form.addRow('শুরুর সময় (সেকেন্ড)',self.start); form.addRow('শেষ সময় (সেকেন্ড)',self.end); form.addRow('Reframe Mode',self.mode); form.addRow('Subtitle',self.subtitle); form.addRow('Output',self.aspect)
        self.note=QLabel('ক্লিপের Start/End আপনি নির্ধারণ করবেন। দুইজনের মুখ শনাক্ত হলে একই Vertical ফ্রেমে রাখার চেষ্টা করবে। Auto highlight selection ও English SRT পরবর্তী সংস্করণে আসবে।'); self.note.setWordWrap(True); self.note.setStyleSheet('color:#aaa;')
        form.addRow(self.note); mid.addWidget(settings,1); layout.addLayout(mid)
        self.slider=QSlider(Qt.Horizontal); self.slider.setRange(0,1000); self.slider.valueChanged.connect(self.seek); layout.addWidget(self.slider)
        actions=QHBoxLayout(); self.export_btn=QPushButton('Export MP4'); self.export_btn.clicked.connect(self.export); self.export_btn.setEnabled(False); actions.addWidget(self.export_btn)
        self.status=QLabel('প্রস্তুত'); self.status.setStyleSheet('color:#bbb;'); actions.addWidget(self.status,1); layout.addLayout(actions)
        self.progress=QProgressBar(); self.progress.setValue(0); layout.addWidget(self.progress)
        self.setStyleSheet('QMainWindow{background:#181818;} QPushButton{background:#292929;color:white;padding:10px 16px;border:1px solid #555;border-radius:5px;} QPushButton:hover{background:#3b3b3b;} QLineEdit,QComboBox{background:#222;color:white;padding:7px;border:1px solid #555;}')
        self.timer=QTimer(); self.timer.timeout.connect(self.update_preview); self.timer.start(700)
    def open_video(self):
        path,_=QFileDialog.getOpenFileName(self,'ভিডিও নির্বাচন করুন','','Videos (*.mp4 *.mov *.mkv *.avi)')
        if not path:return
        self.src=path; cap=cv2.VideoCapture(path); fps=cap.get(cv2.CAP_PROP_FPS) or 25; self.duration=cap.get(cv2.CAP_PROP_FRAME_COUNT)/fps; cap.release()
        self.file_label.setText(os.path.basename(path)); self.end.setText(str(round(min(self.duration,30),2))); self.export_btn.setEnabled(True); self.status.setText(f'ভিডিও লোড হয়েছে • {self.duration:.1f} সেকেন্ড')
        self.update_preview()
    def seek(self): self.update_preview()
    def update_preview(self):
        if not self.src:return
        cap=cv2.VideoCapture(self.src); pos=(self.slider.value()/1000)*max(0,self.duration-0.1); cap.set(cv2.CAP_PROP_POS_MSEC,pos*1000); ok,frame=cap.read(); cap.release()
        if ok:
            h,w=frame.shape[:2]; rgb=cv2.cvtColor(frame,cv2.COLOR_BGR2RGB); img=QImage(rgb.data,w,h,3*w,QImage.Format_RGB888)
            self.preview.setPixmap(QPixmap.fromImage(img).scaled(self.preview.size(),Qt.KeepAspectRatio,Qt.SmoothTransformation))
    def export(self):
        if not self.src:return
        try: a=float(self.start.text()); b=float(self.end.text())
        except: QMessageBox.warning(self,'ভুল ইনপুট','শুরু ও শেষের সময় সংখ্যায় লিখুন।'); return
        if a<0 or b<=a or b>self.duration+0.1: QMessageBox.warning(self,'ভুল সময়','ক্লিপের সময়সীমা সঠিক নয়।'); return
        dst,_=QFileDialog.getSaveFileName(self,'MP4 Export করুন',os.path.splitext(self.src)[0]+'_short.mp4','MP4 Video (*.mp4)')
        if not dst:return
        if not dst.lower().endswith('.mp4'):dst+='.mp4'
        self.export_btn.setEnabled(False); self.progress.setValue(0); self.status.setText('ভিডিও প্রসেস হচ্ছে...')
        self.worker=ExportWorker(self.src,dst,a,b,self.mode.currentIndex(),self.subtitle.currentIndex()); self.worker.progress.connect(self.progress.setValue); self.worker.done.connect(self.finished); self.worker.failed.connect(self.error); self.worker.start()
    def finished(self,path): self.export_btn.setEnabled(True); self.status.setText('Export সম্পন্ন: '+path); QMessageBox.information(self,'সম্পন্ন','ভিডিও Export হয়েছে:\n'+path)
    def error(self,msg): self.export_btn.setEnabled(True); self.status.setText('Export ব্যর্থ'); QMessageBox.critical(self,'সমস্যা',msg)

if __name__=='__main__':
    app=QApplication(sys.argv); w=MainWindow(); w.show(); sys.exit(app.exec())
