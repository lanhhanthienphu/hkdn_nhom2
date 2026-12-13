# Helpdesk Nhóm 2

Ứng dụng Django tiếp nhận và xử lý sự cố mạng. Người dùng đo kết nối ngay trong trình duyệt, xem cảnh báo, trao đổi với trợ lý và gửi ticket cho kỹ thuật viên. Dự án dùng SQLite và gọi Cloudflare Workers AI từ Django.

## 1. Chạy trên Windows

Giải nén vào thư mục riêng. Mở thư mục chứa `manage.py` bằng VS Code và chọn Terminal → PowerShell. Nếu đang nâng cấp, sao lưu `db.sqlite3`, `private_uploads` và `media` nếu có. Khi máy chủ đã dừng, chép dữ liệu cần giữ sang thư mục mới trước khi chạy migrate. Tạo môi trường Python riêng cho bản mới.

Dùng Python 3.13 như cấu hình kiểm thử của nhóm. Kiểm tra các phiên bản bằng `py -0p`. Nếu đã có Python 3.12 phù hợp, có thể thay `-3.13` bằng `-3.12`.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py migrate
```

Với cơ sở dữ liệu mới, tạo quản trị viên và xuất bản các bài hướng dẫn mẫu nếu cần.

```powershell
.\.venv\Scripts\python.exe manage.py createsuperuser
.\.venv\Scripts\python.exe manage.py seed_kb_demo --publish
```

Lệnh tạo bài mẫu bỏ qua tiêu đề đã tồn tại. Quản trị viên có thể xuất bản bản nháp trong Django Admin.

## 2. Cấu hình biến môi trường (`.env`) và Cloudflare Workers AI

Dự án tự động đọc file `.env` (nằm cùng cấp với `manage.py`) nếu tồn tại, đồng thời vẫn ưu tiên biến đặt trực tiếp trong Terminal (`$env:...`).

Tạo file `.env` từ file mẫu `.env.example` (chỉ cần làm 1 lần, file `.env` đã bị chặn trong `.gitignore`):

```powershell
Copy-Item .env.example .env
```

Mở `.env` và điền các biến cần thiết:

- **Cloudflare Workers AI (tùy chọn)**: Người quản lý tài khoản nhóm vào Workers AI → Use REST API, lấy Account ID và tạo Workers AI API Token cho đúng tài khoản. Chọn Workers Free nếu muốn giới hạn sử dụng trong hạn mức miễn phí. Xem [hướng dẫn REST](https://developers.cloudflare.com/workers-ai/get-started/rest-api/) và [hạn mức](https://developers.cloudflare.com/workers-ai/platform/pricing/).

```env
CF_ACCOUNT_ID=<Account ID Cloudflare>
CF_AI_TOKEN=<Workers AI API Token>
CF_AI_MODEL=@cf/google/gemma-4-26b-a4b-it
```

Nếu không muốn dùng file `.env`, vẫn có thể đặt trực tiếp biến trong phiên PowerShell hiện tại:

```powershell
$env:CF_ACCOUNT_ID = (Read-Host "Cloudflare Account ID").Trim()
$env:CF_AI_TOKEN = (Get-Credential -UserName cloudflare -Message "Workers AI API Token").GetNetworkCredential().Password
$env:CF_AI_MODEL = "@cf/google/gemma-4-26b-a4b-it"
```

Giữ token ngoài Git, JavaScript và ảnh chụp màn hình.

Mô hình mặc định là `@cf/google/gemma-4-26b-a4b-it`. Có thể đổi bằng biến `CF_AI_MODEL` và khởi động lại Django.

Khởi động ứng dụng trong chính terminal vừa cấu hình.

```powershell
.\.venv\Scripts\python.exe manage.py runserver
```

Mở [Helpdesk](http://127.0.0.1:8000/) và đăng nhập. Có thể chạy ngay lệnh trên nếu chỉ muốn dùng các hướng dẫn có sẵn. Khi thay biến, dừng máy chủ bằng Ctrl+C rồi chạy lại.

### Kiểm tra AI

Hỏi “Độ trễ thấp nhưng jitter cao thì cuộc gọi có bị giật không?”. Nhãn **Cloudflare AI** xác nhận có phản hồi từ mô hình Gemma 4. Nhãn **Helpdesk · Hướng dẫn có sẵn** cho biết hệ thống dùng kịch bản hoặc bài hướng dẫn. Lời chào và thao tác ticket thường đi thẳng đến kịch bản.

Khi cần AI, Django gửi câu hỏi, một phần hội thoại gần đây và trích đoạn bài đã xuất bản đến Cloudflare. Chỉ dùng nội dung phù hợp để chia sẻ. Khi thiếu cấu hình, hết hạn mức, quá thời gian hoặc API lỗi, hệ thống dùng nội dung dự phòng. Nếu luôn gặp phản hồi dự phòng, kiểm tra ID, quyền Workers AI, hạn mức và terminal đang chạy Django.

## 3. Đo mạng và cảnh báo

Đăng nhập → **Đo tốc độ mạng** → **GO**. Trình duyệt đo kết nối từ thiết bị đang mở trang đến Cloudflare. Mỗi lượt hoàn chỉnh truyền khoảng 18 MB, tương đương khoảng 72 MB mỗi giờ nếu đo bốn lần. Máy chủ đo nhận IP kết nối.

| Chỉ số | Cách tính | Cảnh báo mặc định |
|---|---|---|
| Tải xuống | Trung vị tốc độ của 3 mẫu 4 MB | Dưới 10 Mbps |
| Tải lên | Trung vị tốc độ của 3 mẫu 2 MB | Dưới 3 Mbps |
| Độ trễ HTTP | Trung vị 8 lần phản hồi sau lần làm nóng | Trên 100 ms |
| Jitter | Trung bình chênh lệch tuyệt đối giữa các lần phản hồi liên tiếp | Trên 30 ms |

Đây là ngưỡng gợi ý có thể sửa trước lượt đo. Mẫu ngắn có thể đánh giá thấp đường truyền nhanh. Phép đo HTTP phụ thuộc trình duyệt và điểm đo. Lỗi máy chủ đo hoặc tiện ích chặn truy cập cũng có thể khiến phép đo thất bại. Tính năng hiện chưa đo mất gói ICMP.

- **Phân tích với trợ lý** điền số đo và ngưỡng vào khung chat sau một lượt đo đầy đủ. Xem lại rồi nhấn Gửi. Chọn **Tạo ticket** nếu cần kỹ thuật viên và ghi kết quả vào mô tả.
- **Tự đo** chạy ngay khi bật, sau đó đợi 5, 15, 30 hoặc 60 phút kể từ cuối lượt trước. Giữ tab mở. Trình duyệt có thể trì hoãn tab nền.
- Trang cảnh báo ngay khi có bất thường. Nếu được cấp quyền trên localhost hoặc HTTPS, trình duyệt thông báo sau hai lần bất thường liên tiếp, tránh lặp và báo khi phục hồi. Thông báo đến thiết bị đang đo. Lịch sử 10 lượt và ngưỡng tùy chỉnh mất khi tải lại trang.
- **Demo** bật thông báo, đặt ngưỡng tải xuống cao hơn tốc độ thực, đo hai lần. Điều chỉnh các ngưỡng phù hợp rồi đo lại để kiểm tra phục hồi.

## 4. Nghiệp vụ và phân quyền

| Vai trò | Công việc |
|---|---|
| Người dùng | Đăng ký, tạo ticket, gửi tệp, theo dõi và phản hồi yêu cầu của mình |
| Kỹ thuật viên | Theo dõi yêu cầu được giao, cập nhật trạng thái và trao đổi cách xử lý |
| Quản trị viên | Quản lý người dùng, phân công, quản lý bài hướng dẫn, xem thống kê và xuất CSV |

Quản lý tài khoản và hồ sơ vai trò tại [Django Admin](http://127.0.0.1:8000/admin/). Các đường dẫn thường dùng gồm `/accounts/login/`, `/tickets/`, `/tickets/new/`, `/dashboard/`, `/dashboard/reports/` và `/network-test/`. Quyền truy cập tùy tài khoản. Tệp ticket được tải qua xử lý kiểm tra quyền.

## 5. Email tùy chọn (Xác thực email, Quên mật khẩu & Thông báo Ticket)

Mặc định `HELPDESK_EMAIL_MODE=console` sẽ in email (bao gồm đường dẫn xác thực email và đặt lại mật khẩu) trực tiếp trong Terminal để dễ demo. Nếu nhóm dùng Gmail SMTP, chỉ cần cập nhật trong `.env` (hoặc đặt biến PowerShell trước khi khởi động Django) bằng mật khẩu ứng dụng (App Password) của tài khoản gửi:

```env
HELPDESK_EMAIL_MODE=smtp
HELPDESK_SMTP_USER=your-gmail@gmail.com
HELPDESK_SMTP_PASSWORD=your-app-password
HELPDESK_FROM_EMAIL=your-gmail@gmail.com
HELPDESK_BASE_URL=http://127.0.0.1:8000
```

## 6. Kiểm tra tốc độ và giám sát mạng

Trang `/network-test/` cung cấp phép đo mạng thực tế thông qua endpoint công khai `speed.cloudflare.com` của Cloudflare. Người dùng cần đăng nhập để truy cập. Một lượt đo gồm:

- **Ping HTTP:** đo thời gian phản hồi đến Cloudflare qua nhiều mẫu và lấy trung vị. Đây không phải ICMP ping.
- **Jitter:** tính trung bình độ chênh lệch tuyệt đối giữa các mẫu độ trễ liên tiếp.
- **Download:** tải dữ liệu thử nghiệm từ Cloudflare, đo tốc độ truyền và lấy trung vị của ba mẫu.
- **Upload:** gửi dữ liệu thử nghiệm lên Cloudflare, đo tốc độ truyền và lấy trung vị của ba mẫu.

Đồng hồ tốc độ hiển thị tiến trình đo Download/Upload. Sau khi hoàn tất, hệ thống so sánh kết quả với các ngưỡng do người dùng cấu hình, đưa ra gợi ý khắc phục, lưu tối đa 10 kết quả trong phiên trình duyệt và có thể gửi kết quả sang chatbot để phân tích. Người dùng cũng có thể bật đo định kỳ và thông báo trình duyệt; tab phải được giữ mở để lịch đo tiếp tục chạy.

Phép đo cần kết nối Internet và trình duyệt cho phép truy cập `https://speed.cloudflare.com`. Mỗi lượt truyền khoảng 18 MB dữ liệu thử nghiệm theo cấu hình hiện tại. Kết quả phụ thuộc tuyến mạng, máy chủ đo và tải của kết nối tại thời điểm kiểm tra; không nên xem là kết quả tuyệt đối tương đương Ookla Speedtest.

## 7. Kiểm thử và bảo trì

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test
```

Các bài kiểm thử chatbot mô phỏng API. Để kiểm tra thực tế, dùng câu hỏi kỹ thuật và quan sát nhãn phản hồi. Nếu menu hoặc JavaScript cũ còn hiển thị, nhấn Ctrl+F5. Lỗi thiếu bảng thường cần chạy migrate. Nếu PowerShell chặn Activate.ps1, dùng trực tiếp python.exe như trên.

| Vị trí | Nội dung |
|---|---|
| accounts, tickets, notifications | Tài khoản, nghiệp vụ ticket và thông báo |
| kb/chatbot.py, kb/api.py | Kịch bản, truy xuất bài hướng dẫn và kết nối AI |
| templates/includes/chatbot.html, static/js/chatbot.js | Bong bóng trợ lý |
| templates/network_test.html, static/js/network-test.js, static/css/network-test.css | Đo mạng, chẩn đoán và cảnh báo |
| helpdesk_system | Cấu hình Django và định tuyến |

Bản này cấu hình mặc định cho môi trường phát triển. Khi triển khai lên VPS thật bằng domain riêng, xem hướng dẫn chi tiết từng bước tại [deploy/DEPLOY_VPS.md](deploy/DEPLOY_VPS.md) (hỗ trợ `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `DJANGO_SECURE_SSL` qua `.env`, cùng `requirements-prod.txt` và file mẫu Nginx / systemd) rồi kiểm tra bằng `manage.py check --deploy`.
