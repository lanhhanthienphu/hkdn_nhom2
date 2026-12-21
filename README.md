<div align="center">
  <img src="static/images/uth-logo.png" alt="Logo Hệ thống Hỗ trợ Kỹ thuật UTH" width="120" />
  <h1>HỆ THỐNG HỖ TRỢ KỸ THUẬT UTH (UTH IT Helpdesk)</h1>
  <p>Nền tảng web tiếp nhận, phân công và xử lý sự cố CNTT tập trung cho giảng viên, sinh viên và cán bộ UTH.</p>

  <p>
    <img src="https://img.shields.io/badge/Python-3.12%20%7C%203.13-007888?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.12 | 3.13" />
    <img src="https://img.shields.io/badge/Django-6.1.2-086070?style=for-the-badge&logo=django&logoColor=white" alt="Django 6.1.2" />
    <img src="https://img.shields.io/badge/Bootstrap-5-005C68?style=for-the-badge&logo=bootstrap&logoColor=white" alt="Bootstrap 5" />
    <img src="https://img.shields.io/badge/Database-SQLite%20(m%E1%BA%B7c%20%C4%91%E1%BB%8Bnh)-F8B828?style=for-the-badge&logo=sqlite&logoColor=263B40" alt="Database SQLite" />
    <img src="https://img.shields.io/badge/Charts-Chart.js-007888?style=for-the-badge&logo=chartdotjs&logoColor=white" alt="Chart.js" />
  </p>
</div>

---

## Tổng quan

**UTH IT Helpdesk** là ứng dụng web xây dựng bằng **Django** giúp chuẩn hóa quy trình hỗ trợ kỹ thuật nội bộ: từ gửi yêu cầu kèm vị trí phòng học và tệp đính kèm, phát hiện & gom nhóm sự cố trùng lặp, điều phối kỹ thuật viên, theo dõi tiến độ theo thời gian thực, đến thống kê báo cáo (xuất CSV), tra cứu kho kiến thức (KB), trợ lý chatbot và đo tốc độ mạng trực tiếp trong trình duyệt.

> **Lưu ý về cơ sở dữ liệu:** Trong mã nguồn hiện tại ([`helpdesk_system/settings.py`](helpdesk_system/settings.py)), dự án cấu hình mặc định sử dụng **SQLite** (`db.sqlite3`, chế độ WAL, có thể đổi đường dẫn qua biến môi trường `DJANGO_DB_PATH`). Chưa cài sẵn driver MySQL trong `requirements.txt`. Nếu cần chuyển sang MySQL/PostgreSQL ở môi trường production, hãy cài thêm driver tương ứng và cập nhật `DATABASES` trong `settings.py`.

---

## Tính năng chính

### 📊 Dashboard & Thống kê thực tế
- **Admin Dashboard (`/dashboard/admin/`):** Tổng hợp KPI trực tiếp từ cơ sở dữ liệu (`Tổng Ticket`, `Chờ tiếp nhận`, `Đang xử lý`, `Đã xử lý`, `Đã đóng`, `Khẩn cấp`) và 4 biểu đồ Chart.js truyền an toàn qua `json_script` (Trạng thái, Mức độ ưu tiên, Xu hướng 7 ngày / 30 ngày / 6 tháng, Nhóm sự cố).
- **Technician Dashboard (`/dashboard/technician/`):** Không gian làm việc riêng chỉ hiển thị các ticket được phân công cho kỹ thuật viên đang đăng nhập, hỗ trợ lọc nhanh và cập nhật tiến độ trực tiếp qua modal.
- **Báo cáo & SLA (`/dashboard/reports/`):** Lọc theo khoảng ngày, nhóm sự cố, trạng thái, độ ưu tiên và người phụ trách; đo thời gian giải quyết lần đầu (first resolution time), bảng năng suất kỹ thuật viên và **xuất CSV** UTF-8 BOM (`/dashboard/reports/export.csv`).

### 🎫 Quản lý & Phân công Ticket
- Tạo ticket với chọn vị trí **Tòa nhà → Phòng học** động (từ `tickets/data/locations.json`), kiểm tra và đính kèm tệp an toàn (`JPG`, `PNG`, `PDF`, `TXT`, `LOG`, tối đa `10 MB`, lưu riêng tại `private_uploads/` và tải xuống có kiểm tra quyền).
- **Phát hiện & theo dõi sự cố trùng lặp:** Cảnh báo khi đã có phiếu đại diện đang mở cùng nhóm sự cố và vị trí; cho phép người dùng đăng ký theo dõi chung tiến trình (`/tickets/<id>/progress/`).
- **Điều phối & Audit Log:** Quản trị viên phân công / bỏ phân công kỹ thuật viên; kỹ thuật viên tự nhận xử lý ticket; mọi thao tác thay đổi trạng thái và phân công đều ghi vào `TicketHistory` và gửi thông báo email (console hoặc SMTP).

### 👥 Quản lý người dùng & Phân quyền
- Ba vai trò mặc định (`admin`, `technician`, `user`) được khởi tạo qua migration `accounts/migrations/0002_create_default_roles.py`.
- Xác thực tài khoản đầy đủ: Đăng nhập, Đăng ký (kèm **xác thực email**), Quên/Đặt lại mật khẩu, gửi lại email xác thực có thời gian chờ (`EMAIL_VERIFICATION_RESEND_COOLDOWN`).
- Trang **Cấu hình & Quản lý (`/dashboard/management/`):** Xem danh sách tài khoản, lọc theo vai trò/phòng ban/trạng thái hoạt động, thống kê nhóm sự cố, vai trò và cơ sở/tòa nhà/phòng học.

### 🎨 Giao diện chuẩn nhận diện UTH & Tiện ích
- **UTH Design System ([`static/css/uth-theme.css`](static/css/uth-theme.css)):** Đồng bộ bảng màu Teal & Gold (`#007888`, `#086070`, `#005C68`, `#F8B828`, `#FFFFFF`, `#F4F7F7`, `#263B40`, `#E2EAEA`), font **Be Vietnam Pro**, logo khiên UTH chuẩn tỷ lệ (`object-fit: contain`), hiệu ứng mượt mà có hỗ trợ `prefers-reduced-motion`.
- **Responsive & Dark Mode:** Sidebar Dark Teal thu gọn được trên Desktop, Drawer/Offcanvas trên Mobile, chuyển đổi chế độ Sáng/Tối lưu bằng `localStorage`.
- **Kho kiến thức (`/kb/`), Chatbot AI (`/api/kb/`) & Đo tốc độ mạng (`/network-test/`):** Tra cứu hướng dẫn tự khắc phục, hỏi trợ lý tích hợp tùy chọn DeepSeek V4.1 Flash (qua Deploy API), và đo Ping HTTP / Jitter / Download / Upload qua Cloudflare.

---

## Công nghệ sử dụng

| Lớp | Công nghệ | Vai trò |
| :--- | :--- | :--- |
| **Backend** | Python 3.12 / 3.13, Django 6.1.2 | Web framework, ORM, phân quyền, CSRF, xác thực email, CSV streaming |
| **Frontend** | HTML5, CSS3, Vanilla JS, Bootstrap 5 (local), Bootstrap Icons | Giao diện responsive, UTH Design System, Dark/Light mode |
| **Biểu đồ** | Chart.js | Biểu đồ thống kê động từ dữ liệu thật qua `json_script` |
| **Typography** | Google Fonts — Be Vietnam Pro | Hiển thị tiếng Việt rõ nét, phân cấp heading & số liệu KPI |
| **Database** | SQLite (`db.sqlite3`, chế độ WAL) | Cơ sở dữ liệu mặc định trong `settings.py` (tùy biến qua `DJANGO_DB_PATH`) |
| **Xử lý tệp & AI** | Pillow 13.0.0, pypdf 6.21.4, Deploy API — DeepSeek V4.1 Flash (tùy chọn) | Kiểm tra/xử lý tệp đính kèm và trợ lý chatbot KB |

---

## Cấu trúc thư mục

```text
hkdn_nhom2/
├── accounts/                 # Đăng nhập, đăng ký, xác thực email, đặt lại mật khẩu, Role & UserProfile
│   ├── migrations/
│   └── templates/accounts/   # auth_base.html, login.html, register.html, verify_email_*, password_reset_*
├── deploy/                   # Cấu hình triển khai VPS (DEPLOY_VPS.md, Nginx, systemd)
├── docs/                     # Tài liệu kỹ thuật (DUPLICATE_INCIDENTS.md)
├── helpdesk_system/          # Cấu hình Django (settings.py, urls.py, env.py, wsgi.py, asgi.py)
├── kb/                       # Kho kiến thức (Knowledge Base) & API chatbot (/kb/, /api/kb/)
│   ├── management/commands/  # seed_kb_demo.py
│   └── templates/kb/
├── notifications/            # Dịch vụ gửi thông báo email cho sự kiện ticket
│   ├── management/commands/  # preview_ticket_email.py
│   └── templates/notifications/
├── static/
│   ├── css/                  # uth-theme.css, site.css, tickets.css, portal.css, auth.css, dark-mode.css, chatbot.css, network-test.css
│   ├── images/               # uth-logo.png
│   ├── js/                   # site.js, theme.js, auth.js, tickets.js, dashboard-charts.js, locations.js, chatbot.js, network-test.js
│   └── vendor/bootstrap/     # Bootstrap 5 CSS/JS cục bộ
├── templates/
│   ├── base.html             # Layout chính (Sidebar, Header, Footer)
│   ├── network_test.html     # Trang đo tốc độ mạng
│   ├── errors/               # Template lỗi 400 / 403 / 404 / 500
│   ├── includes/             # Widget chatbot
│   └── tickets/              # home, admin_dashboard, technician_dashboard, list, create, detail, edit, reports, management
├── tickets/                  # Nghiệp vụ Ticket, tệp đính kèm riêng tư, nhóm sự cố trùng, báo cáo CSV
│   ├── data/locations.json   # Danh mục cơ sở / tòa nhà / phòng học
│   ├── management/commands/  # group_open_incidents.py
│   └── migrations/
├── .env.example              # Mẫu biến môi trường
├── manage.py
├── requirements.txt          # Thư viện môi trường phát triển
└── requirements-prod.txt     # Thư viện bổ sung cho production (Gunicorn)
```

---

## Hướng dẫn cài đặt & chạy dự án

Các lệnh dưới đây dùng cho **Windows (PowerShell)** tại thư mục chứa `manage.py`:

### 1. Clone repository & tạo môi trường ảo

```powershell
git clone https://github.com/lanhhanthienphu/hkdn_nhom2.git
cd hkdn_nhom2
py -3.13 -m venv .venv
```

*(Nếu dùng Python 3.12, thay `-3.13` bằng `-3.12`. Trên Linux/macOS dùng `python3 -m venv .venv` và `.venv/bin/python`.)*

### 2. Cài đặt thư viện

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 3. Cấu hình biến môi trường (`.env`)

Sao chép file mẫu `.env.example` thành `.env` (file `.env` đã được đưa vào `.gitignore`):

```powershell
Copy-Item .env.example .env
```

Các biến chính trong `.env`:

| Biến | Mặc định | Mô tả |
| :--- | :--- | :--- |
| `DJANGO_SECRET_KEY` | Khóa dev mặc định | Chuỗi bí mật Django (bắt buộc đổi khi deploy) |
| `DJANGO_DEBUG` | `True` | Đặt `False` khi chạy production |
| `DJANGO_DB_PATH` | `db.sqlite3` | *(Tùy chọn)* Đường dẫn tệp SQLite tùy chỉnh trong `settings.py` |
| `HELPDESK_BASE_URL` | `http://127.0.0.1:8000` | URL gốc dùng tạo liên kết trong email |
| `HELPDESK_EMAIL_MODE` | `console` | `console` (in link ra Terminal) hoặc `smtp` (gửi qua Gmail SMTP) |
| `HELPDESK_SMTP_USER` / `HELPDESK_SMTP_PASSWORD` | — | Tài khoản Gmail và App Password khi `HELPDESK_EMAIL_MODE=smtp` |
| `DEPLOY_API_KEY` / `DEPLOY_AI_MODEL` / `DEPLOY_AI_BASE_URL` / `DEPLOY_REASONING_EFFORT` | `deepseek-ai/deepseek-v4.1-flash-1214` / `none` | *(Tùy chọn)* Cấu hình Deploy DeepSeek API cho chatbot |

### 4. Khởi tạo cơ sở dữ liệu, tài khoản quản trị & chạy server

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py createsuperuser
.\.venv\Scripts\python.exe manage.py seed_kb_demo --publish
.\.venv\Scripts\python.exe manage.py runserver
```

Truy cập ứng dụng tại:
- Cổng hỗ trợ: `http://127.0.0.1:8000/`
- Đăng nhập: `http://127.0.0.1:8000/accounts/login/`
- Dashboard quản trị: `http://127.0.0.1:8000/dashboard/`
- Báo cáo thống kê: `http://127.0.0.1:8000/dashboard/reports/`
- Cấu hình & quản lý: `http://127.0.0.1:8000/dashboard/management/`
- Đo tốc độ mạng: `http://127.0.0.1:8000/network-test/`
- Django Admin: `http://127.0.0.1:8000/admin/`

### Kiểm thử hệ thống

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test
```

*(Khi triển khai lên VPS Ubuntu với Nginx & systemd, xem chi tiết tại [`deploy/DEPLOY_VPS.md`](deploy/DEPLOY_VPS.md).)*

---

## Ảnh chụp màn hình (Screenshots)

> Đặt ảnh chụp giao diện vào thư mục `docs/screenshots/` theo đúng tên tệp bên dưới để hiển thị trực tiếp trên GitHub.

| Trang | Ảnh xem trước |
| :--- | :---: |
| **Đăng nhập & Đăng ký** | `![Login](docs/screenshots/login.png)` |
| **Dashboard Quản trị** | `![Admin Dashboard](docs/screenshots/admin-dashboard.png)` |
| **Danh sách & Chi tiết Ticket** | `![Ticket List](docs/screenshots/ticket-list.png)` |
| **Báo cáo & Thống kê (SLA)** | `![Reports](docs/screenshots/reports.png)` |
| **Quản lý người dùng & Cấu hình** | `![Management](docs/screenshots/management.png)` |
| **Chế độ Tối (Dark Mode)** | `![Dark Mode](docs/screenshots/dark-mode.png)` |
