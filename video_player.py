"""
Видеоплеер с функциями предобработки кадров.
Лабораторная работа: Работа с видеопотоком в программе.

Задание 2.1 — видеоплеер (воспроизведение, пауза, перемотка, выбор файла).
Задание 2.2 — предобработка: оттенки серого, сглаживание, HSV.
"""

import tkinter as tk
from tkinter import filedialog, ttk
import cv2
from PIL import Image, ImageTk
import time

VLC_IMPORT_ERROR = None
try:
    import vlc
except Exception as exc:
    vlc = None
    VLC_IMPORT_ERROR = exc


class VideoPlayer:
    """Основной класс видеоплеера с GUI на tkinter и обработкой через OpenCV."""

    def __init__(self, root):
        self.root = root
        self.root.title("Видеоплеер — Лабораторная работа")
        self.root.configure(bg="#2b2b2b")

        # Состояние плеера
        self.cap = None
        self.is_playing = False
        self.current_frame_number = 0
        self.total_frames = 0
        self.fps = 0
        self.delay = 33  # задержка между кадрами (мс)
        self.seeking = False  # флаг перетаскивания ползунка
        self.current_filter = "none"  # текущий фильтр предобработки
        self.volume = 70
        self.audio_player = None
        self.vlc_instance = None
        self.last_info_log_time = 0.0
        self.last_audio_resync_time = 0.0
        self.last_slider_update_frame = -1

        self._build_gui()

    # =========================================================================
    # GUI
    # =========================================================================

    def _build_gui(self):
        """Построение графического интерфейса."""
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TButton", padding=6, font=("Helvetica", 11))
        style.configure("TLabel", background="#2b2b2b", foreground="white",
                        font=("Helvetica", 10))
        style.configure("Horizontal.TScale", background="#2b2b2b")

        # --- Область отображения видео ---
        video_frame = tk.Frame(self.root, bg="#1e1e1e")
        video_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        # Оригинальное видео
        left = tk.Frame(video_frame, bg="#1e1e1e")
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        ttk.Label(left, text="Оригинал", anchor="center").pack()
        self.canvas_original = tk.Canvas(left, bg="black", width=480, height=360)
        self.canvas_original.pack(fill=tk.BOTH, expand=True)

        # Обработанное видео
        right = tk.Frame(video_frame, bg="#1e1e1e")
        right.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)
        ttk.Label(right, text="Обработка", anchor="center").pack()
        self.canvas_processed = tk.Canvas(right, bg="black", width=480, height=360)
        self.canvas_processed.pack(fill=tk.BOTH, expand=True)

        # --- Информационная панель ---
        info_frame = tk.Frame(self.root, bg="#2b2b2b")
        info_frame.pack(fill=tk.X, padx=5)

        self.label_info = ttk.Label(info_frame,
                                    text="Кадр: 0 / 0  |  FPS: 0")
        self.label_info.pack(side=tk.LEFT)

        self.label_filter = ttk.Label(info_frame, text="Фильтр: нет")
        self.label_filter.pack(side=tk.RIGHT)

        # --- Полоса прокрутки ---
        slider_frame = tk.Frame(self.root, bg="#2b2b2b")
        slider_frame.pack(fill=tk.X, padx=5, pady=(0, 5))

        self.slider = ttk.Scale(slider_frame, from_=0, to=100,
                                orient=tk.HORIZONTAL,
                                command=self._on_slider_move)
        self.slider.pack(fill=tk.X)
        self.slider.bind("<ButtonPress-1>", self._on_slider_press)
        self.slider.bind("<ButtonRelease-1>", self._on_slider_release)

        # --- Панель управления ---
        controls = tk.Frame(self.root, bg="#2b2b2b")
        controls.pack(fill=tk.X, padx=5, pady=5)

        ttk.Button(controls, text="Выбрать видео",
                   command=self.open_video_file).pack(side=tk.LEFT, padx=2)
        ttk.Button(controls, text="Воспроизведение",
                   command=self.play_video).pack(side=tk.LEFT, padx=2)
        ttk.Button(controls, text="Пауза",
                   command=self.pause_video).pack(side=tk.LEFT, padx=2)

        volume_frame = tk.Frame(controls, bg="#2b2b2b")
        volume_frame.pack(side=tk.LEFT, padx=(10, 2))
        ttk.Label(volume_frame, text="Громкость").pack(side=tk.LEFT, padx=(0, 5))
        self.volume_slider = ttk.Scale(
            volume_frame,
            from_=0,
            to=100,
            orient=tk.HORIZONTAL,
            command=self._on_volume_change,
            length=120
        )
        self.volume_slider.set(self.volume)
        self.volume_slider.pack(side=tk.LEFT)

        # Кнопки фильтров
        ttk.Button(controls, text="Без фильтра",
                   command=self.set_filter_none).pack(side=tk.RIGHT, padx=2)
        ttk.Button(controls, text="HSV",
                   command=self.set_filter_hsv).pack(side=tk.RIGHT, padx=2)
        ttk.Button(controls, text="Сглаживание",
                   command=self.set_filter_blur).pack(side=tk.RIGHT, padx=2)
        ttk.Button(controls, text="Оттенки серого",
                   command=self.set_filter_gray).pack(side=tk.RIGHT, padx=2)

    # =========================================================================
    # 1. Функция открытия видеофайла
    # =========================================================================

    def open_video_file(self):
        """Открыть видеофайл через диалог выбора файла."""
        file_path = filedialog.askopenfilename(
            title="Выберите видеофайл",
            filetypes=[
                ("Видеофайлы", "*.mp4 *.avi *.mkv *.mov *.wmv *.flv *.webm"),
                ("Все файлы", "*.*")
            ]
        )
        if not file_path:
            return

        if self.cap is not None:
            self.cap.release()

        self.cap = cv2.VideoCapture(file_path)
        if not self.cap.isOpened():
            print("[ОШИБКА] Не удалось открыть видеофайл:", file_path)
            return
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

        self.total_frames = int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT))
        self.fps = self.cap.get(cv2.CAP_PROP_FPS) or 30
        self.delay = max(1, int(1000 / self.fps))
        self.current_frame_number = 0
        self.slider.configure(to=max(self.total_frames - 1, 1))
        self.is_playing = False
        self._init_audio(file_path)
        self._sync_audio_to_current_frame()

        print("Видеофайл открыт:", file_path)
        print("Всего кадров:", self.total_frames, " FPS:", self.fps)

        # Показать первый кадр
        self._read_and_show_frame()

    # =========================================================================
    # 2. Функция покадрового чтения видеопотока
    # =========================================================================

    def read_frame(self):
        """Считать следующий кадр из видеопотока. Возвращает (success, frame)."""
        if self.cap is None or not self.cap.isOpened():
            return False, None

        ret, frame = self.cap.read()
        if ret:
            self.current_frame_number = min(self.current_frame_number + 1, self.total_frames)
        return ret, frame

    # =========================================================================
    # 3. Функция отображения кадра в окне (Canvas tkinter)
    # =========================================================================

    def display_frame(self, frame, canvas, prepared_photo=None):
        """Отобразить уже подготовленный кадр на указанном tk.Canvas."""
        if frame is None and prepared_photo is None:
            return

        cw = canvas.winfo_width()
        ch = canvas.winfo_height()
        if cw < 10 or ch < 10:
            cw, ch = 480, 360

        photo = prepared_photo
        if photo is None:
            # BGR → RGB для Pillow
            if len(frame.shape) == 2:
                img = Image.fromarray(frame, mode="L")
            else:
                img = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            photo = ImageTk.PhotoImage(image=img)

        image_id = getattr(canvas, "_image_id", None)
        if image_id is None:
            image_id = canvas.create_image(cw // 2, ch // 2, anchor=tk.CENTER, image=photo)
            canvas._image_id = image_id
        else:
            canvas.coords(image_id, cw // 2, ch // 2)
            canvas.itemconfig(image_id, image=photo)

        canvas._photo = photo  # предотвращаем сборку мусора
        return photo

    # =========================================================================
    # 4. Функция вывода информации в консоль
    # =========================================================================

    def print_frame_info(self):
        """Вывести в консоль номер кадра, общее количество и FPS."""
        current_fps = self.fps
        print(
            "Кадр: {}/{} | FPS: {:.1f}".format(
                self.current_frame_number, self.total_frames, current_fps
            )
        )

    # =========================================================================
    # 5. Функция воспроизведения видео
    # =========================================================================

    def play_video(self):
        """Начать / возобновить воспроизведение видео."""
        if self.cap is None:
            print("[ИНФО] Сначала выберите видеофайл.")
            return
        if not self.is_playing:
            self.is_playing = True
            self._start_audio()
            print("[ИНФО] Воспроизведение запущено.")
            self._playback_loop()

    # =========================================================================
    # 6. Функция паузы видео
    # =========================================================================

    def pause_video(self):
        """Поставить видео на паузу."""
        self.is_playing = False
        self._pause_audio()
        print("[ИНФО] Видео приостановлено.")

    # =========================================================================
    # 7. Функция перемотки видео (полоса прокрутки)
    # =========================================================================

    def seek_video(self, frame_number):
        """Перемотать видео на указанный кадр."""
        if self.cap is None:
            return
        frame_number = int(float(frame_number))
        frame_number = max(0, min(frame_number, self.total_frames - 1))
        self.cap.set(cv2.CAP_PROP_POS_FRAMES, frame_number)
        self.current_frame_number = frame_number
        self._sync_audio_to_current_frame()
        self._read_and_show_frame()
        print("Перемотка на кадр:", frame_number)

    # =========================================================================
    # 8. Функция перевода кадра в оттенки серого
    # =========================================================================

    def convert_to_grayscale(self, frame):
        """Перевести кадр в оттенки серого (Задание 2.2)."""
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        return gray

    # =========================================================================
    # 9. Функция сглаживания кадра (Гауссов фильтр)
    # =========================================================================

    def apply_gaussian_blur(self, frame):
        """Применить гауссово сглаживание к кадру (Задание 2.2)."""
        blurred = cv2.GaussianBlur(frame, (15, 15), 0)
        return blurred

    # =========================================================================
    # 10. Функция преобразования цветового пространства RGB → HSV
    # =========================================================================

    def convert_to_hsv(self, frame):
        """Преобразовать кадр из BGR в HSV (Задание 2.2)."""
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        return hsv

    # =========================================================================
    # 11. Функция применения текущего фильтра предобработки
    # =========================================================================

    def apply_current_filter(self, frame):
        """Применить выбранный фильтр к кадру и вернуть обработанный кадр."""
        if self.current_filter == "gray":
            return self.convert_to_grayscale(frame)
        elif self.current_filter == "blur":
            return self.apply_gaussian_blur(frame)
        elif self.current_filter == "hsv":
            return self.convert_to_hsv(frame)
        else:
            return frame

    # =========================================================================
    # Переключатели фильтров
    # =========================================================================

    def set_filter_none(self):
        """Отключить фильтр предобработки."""
        self.current_filter = "none"
        self.label_filter.configure(text="Фильтр: нет")
        print("[ФИЛЬТР] Без фильтра")
        self._refresh_current_frame()

    def set_filter_gray(self):
        """Включить фильтр оттенков серого."""
        self.current_filter = "gray"
        self.label_filter.configure(text="Фильтр: оттенки серого")
        print("[ФИЛЬТР] Оттенки серого")
        self._refresh_current_frame()

    def set_filter_blur(self):
        """Включить гауссово сглаживание."""
        self.current_filter = "blur"
        self.label_filter.configure(text="Фильтр: сглаживание (Гаусс)")
        print("[ФИЛЬТР] Сглаживание (Гаусс)")
        self._refresh_current_frame()

    def set_filter_hsv(self):
        """Включить преобразование в HSV."""
        self.current_filter = "hsv"
        self.label_filter.configure(text="Фильтр: HSV")
        print("[ФИЛЬТР] Преобразование BGR → HSV")
        self._refresh_current_frame()

    # =========================================================================
    # Внутренние вспомогательные методы
    # =========================================================================

    def _playback_loop(self):
        """Цикл воспроизведения с синхронизацией видео по аудио (Frame Dropping)."""
        if not self.is_playing:
            return

        tick_start = time.perf_counter()

        # 1. Читаем текущее время аудио (если оно есть и играет)
        audio_ms = -1
        expected_frame = self.current_frame_number
        if self.audio_player is not None:
            try:
                audio_ms = self.audio_player.get_time()
            except Exception:
                pass

        # 2. Синхронизация: если видео отстало, пропускаем кадры
        if audio_ms > 0 and self.fps > 0:
            expected_frame = int((audio_ms / 1000.0) * self.fps)
            diff = expected_frame - self.current_frame_number

            # Если отстаем более чем на 1 кадр, быстро прочитываем "лишние" кадры (до 3 за раз)
            if diff > 1:
                for _ in range(min(diff, 3)):
                    ret, _ = self.read_frame()
                    if not ret:
                        break

        # 3. Читаем целевой кадр для отрисовки
        ret, frame = self.read_frame()
        if not ret:
            self.is_playing = False
            self._stop_audio()
            print("[ИНФО] Воспроизведение завершено.")
            return

        self._render_frames(frame)

        # 4. Обновление интерфейса (GUI)
        self._update_info_label()

        now = time.time()
        if now - self.last_info_log_time >= 1.0:
            self.print_frame_info()
            self.last_info_log_time = now

        if not self.seeking and self.current_frame_number - self.last_slider_update_frame >= 2:
            self.slider.set(self.current_frame_number)
            self.last_slider_update_frame = self.current_frame_number

        # 5. Расчет времени до следующего кадра
        processing_ms = int((time.perf_counter() - tick_start) * 1000)

        # Если звук обгоняет видео, уменьшаем задержку до 1 мс, чтобы быстрее нарисовать следующий кадр
        if audio_ms > 0 and (expected_frame > self.current_frame_number):
            next_delay = 1
        else:
            next_delay = max(1, self.delay - processing_ms)

        self.root.after(next_delay, self._playback_loop)

    def _read_and_show_frame(self):
        """Прочитать и показать один кадр (без запуска цикла)."""
        ret, frame = self.read_frame()
        if not ret:
            return
        self._render_frames(frame)
        self._update_info_label()

    def _refresh_current_frame(self):
        """Перерисовать текущий кадр с новым фильтром (без изменения позиции)."""
        if self.cap is None or self.is_playing:
            return
        pos = self.current_frame_number
        if pos > 0:
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, pos - 1)
        else:
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
        self._read_and_show_frame()

    def _update_info_label(self):
        """Обновить информационную метку в GUI."""
        self.label_info.configure(
            text="Кадр: {} / {}  |  FPS: {:.1f}".format(
                self.current_frame_number, self.total_frames, self.fps
            )
        )

    def _on_slider_press(self, event):
        """Обработчик нажатия на ползунок или клика по полосе."""
        self.seeking = True
        # Вычислить позицию клика и перемотать сразу
        slider_width = self.slider.winfo_width()
        if slider_width > 0:
            click_position = event.x / slider_width
            frame_number = int(click_position * self.total_frames)
            self.slider.set(frame_number)
            self.seek_video(frame_number)

    def _on_slider_release(self, event):
        """Обработчик отпускания ползунка — перемотка на выбранный кадр."""
        self.seeking = False
        value = self.slider.get()
        self.seek_video(value)

    def _on_slider_move(self, value):
        """Обработчик перемещения ползунка."""
        if self.seeking and not self.is_playing:
            self.seek_video(float(value))

    def _on_volume_change(self, value):
        """Обработчик изменения громкости."""
        self.volume = int(float(value))
        if self.audio_player is not None:
            self.audio_player.audio_set_volume(self.volume)

    def _init_audio(self, file_path):
        """Инициализировать аудиоплеер для выбранного файла."""
        self._stop_audio()
        if vlc is None:
            print("[ПРЕДУПРЕЖДЕНИЕ] Звук отключен: модуль VLC недоступен.")
            if VLC_IMPORT_ERROR is not None:
                print("[ПРЕДУПРЕЖДЕНИЕ] Причина:", VLC_IMPORT_ERROR)
            print("[ПОДСКАЗКА] Установите VLC Player в /Applications для работы звука.")
            return
        try:
            self.vlc_instance = vlc.Instance("--quiet")
            media = self.vlc_instance.media_new(file_path)
            self.audio_player = self.vlc_instance.media_player_new()
            self.audio_player.set_media(media)
            self.audio_player.audio_set_volume(self.volume)
        except Exception as exc:
            self.audio_player = None
            self.vlc_instance = None
            print("[ПРЕДУПРЕЖДЕНИЕ] Не удалось инициализировать звук:", exc)

    def _start_audio(self):
        """Запустить аудио с текущей позиции видео."""
        if self.audio_player is None:
            return
        try:
            self._sync_audio_to_current_frame()
            self.audio_player.play()
            self.root.after(80, self._sync_audio_to_current_frame)
            self.audio_player.audio_set_volume(self.volume)
        except Exception as exc:
            print("[ПРЕДУПРЕЖДЕНИЕ] Ошибка запуска звука:", exc)

    def _pause_audio(self):
        """Поставить аудио на паузу."""
        if self.audio_player is None or vlc is None:
            return
        state = self.audio_player.get_state()
        if state == vlc.State.Playing:
            self.audio_player.pause()

    def _stop_audio(self):
        """Полностью остановить аудио и очистить ресурсы."""
        if self.audio_player is not None:
            try:
                self.audio_player.stop()
            except Exception:
                pass
        self.audio_player = None
        self.vlc_instance = None

    def _sync_audio_to_current_frame(self):
        """Синхронизировать аудио с текущей позицией видео."""
        if self.audio_player is None or self.fps <= 0:
            return
        target_ms = int((self.current_frame_number / self.fps) * 1000)
        try:
            self.audio_player.set_time(target_ms)
        except Exception:
            pass

    def _resync_audio_if_drift(self):
        """Подправить аудио, если накопился заметный рассинхрон."""
        if self.audio_player is None or self.fps <= 0:
            return
        try:
            audio_ms = self.audio_player.get_time()
        except Exception:
            return
        if audio_ms is None or audio_ms < 0:
            return

        video_ms = int((self.current_frame_number / self.fps) * 1000)
        if abs(audio_ms - video_ms) > 120:
            try:
                self.audio_player.set_time(video_ms)
            except Exception:
                pass

    def _render_frames(self, frame):
        """Отрисовать оригинальный и обработанный кадры (сначала ресайз, потом фильтры)."""
        # Получаем целевые размеры
        cw = self.canvas_original.winfo_width()
        ch = self.canvas_original.winfo_height()
        if cw < 10 or ch < 10:
            cw, ch = 480, 360

        h, w = frame.shape[:2]
        scale = min(cw / w, ch / h)
        new_w, new_h = int(w * scale), int(h * scale)

        # 1. Уменьшаем кадр ПЕРЕД обработкой (используем быструю интерполяцию INTER_LINEAR)
        if new_w != w or new_h != h:
            frame_resized = cv2.resize(frame, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
        else:
            frame_resized = frame

        # 2. Отображаем оригинал
        original_photo = self.display_frame(frame_resized, self.canvas_original)

        # Если фильтр не нужен, просто дублируем картинку
        if self.current_filter == "none":
            same_size = (
                self.canvas_original.winfo_width() == self.canvas_processed.winfo_width()
                and self.canvas_original.winfo_height() == self.canvas_processed.winfo_height()
            )
            if same_size and original_photo is not None:
                self.display_frame(None, self.canvas_processed, prepared_photo=original_photo)
                return

        # 3. Применяем фильтр УЖЕ К УМЕНЬШЕННОМУ кадру
        processed = self.apply_current_filter(frame_resized)
        self.display_frame(processed, self.canvas_processed)


# =============================================================================
# Точка входа
# =============================================================================

def main():
    root = tk.Tk()
    root.geometry("1000x550")
    root.minsize(800, 450)
    player = VideoPlayer(root)
    root.mainloop()


if __name__ == "__main__":
    main()
