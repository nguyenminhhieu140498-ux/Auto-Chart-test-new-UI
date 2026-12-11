# Hướng dẫn cài đặt & chạy từ file ZIP GitHub (Windows & macOS)

Chỉ cần tải file ZIP từ GitHub và máy có sẵn **Python 3.10–3.15** (khuyên dùng Python 3.12) — **không cần build file `.app`, `.dmg` hay `.exe`**. Có thể chạy trực tiếp hoặc chạy trong môi trường ảo (`venv`, `conda`, `uv`) có sẵn của bạn.

## Yêu cầu
- **Python 3.10–3.15** (PySide6 hiện chưa hỗ trợ Python 3.16).
  - **Windows:** Cài từ [python.org](https://www.python.org/downloads/windows/) và tick **"Add python.exe to PATH"**. Nếu lệnh `python` mở Microsoft Store, hãy dùng `py -3`.
  - **macOS:** Cài từ [python.org](https://www.python.org/downloads/macos/) hoặc `brew install python@3.12`.
- **Kết nối Internet ở lần chạy đầu** để cài các thư viện trong `requirements.txt`. Từ lần thứ 2 trở đi ứng dụng khởi động trực tiếp và dùng được cả khi offline.

---

## Cách 1: Chạy trực tiếp (Tự động tạo `.venv`)

1. Tải ZIP từ GitHub (`Code` → `Download ZIP`) và giải nén.
2. Mở **PowerShell** (Windows) hoặc **Terminal** (macOS) tại thư mục vừa giải nén (nơi có `run_app.py`).
3. Chạy lệnh:

**Windows (PowerShell / CMD):**
```powershell
py -3 run_app.py
```

**macOS (Terminal):**
```bash
python3 run_app.py
```

---

## Cách 2: Chạy trong môi trường ảo Python sẵn có (`venv` / `conda` / `uv`)

Nếu bạn đã tạo và kích hoạt môi trường ảo Python 3.10–3.15, `run_app.py` sẽ tự nhận diện và dùng trực tiếp môi trường đó:

**Windows (PowerShell):**
```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python run_app.py
```

**macOS (Terminal):**
```bash
python3 -m venv .venv
source .venv/bin/activate
python run_app.py
```

---

## Các tùy chọn dòng lệnh hữu ích
- `python run_app.py --check` (hoặc `py -3 run_app.py --check`): Kiểm tra / cài thư viện mà chưa mở giao diện.
- `python run_app.py --reinstall`: Cài lại toàn bộ thư viện từ `requirements.txt`.
- `python run_app.py --upgrade`: Nâng cấp `pip` và cài lại thư viện.
- `python run_app.py --isolated`: Luôn dùng thư mục `.venv` cục bộ kể cả khi đang kích hoạt venv khác.
