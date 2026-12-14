# Chặn phiếu trùng và theo dõi phiếu đại diện

## Quy tắc nghiệp vụ đã thống nhất

- Trùng = cùng `category`, cùng toàn bộ vị trí (cơ sở + tòa + phòng), và phiếu còn `new` hoặc `in_progress`.
- Chuẩn hóa hoa/thường, Unicode và khoảng trắng; không dùng AI hoặc so khớp tiêu đề/mô tả.
- Khác nhóm sự cố hoặc khác vị trí vẫn nhận phiếu riêng.
- Phiếu `resolved` / `closed` kết thúc một đợt sự cố; có thể báo đợt mới tại cùng vị trí.

## Hành vi

1. Người đầu tiên gửi biểu mẫu: tạo phiếu đại diện.
2. Người tiếp theo chọn cùng nhóm/vị trí: hiện “Sự cố … ở … đã được ghi nhận và đang chờ xử lý”, hoặc “đang được xử lý” nếu đã tiếp nhận.
3. Nút **Theo dõi tiến trình xử lý** đăng ký theo dõi mà không cần nhập lại tiêu đề, mô tả hay tệp.
4. Nếu vẫn gửi biểu mẫu tạo phiếu đầy đủ, máy chủ kiểm tra lại trong giao dịch, đăng ký theo dõi và chuyển đến trang tiến trình; không tạo phiếu/tệp mới.
5. Người báo trùng thấy mục **Sự cố tôi đang theo dõi** trong danh sách ticket. Một người gửi nhiều lần vẫn chỉ có một lượt theo dõi.
6. Admin/kỹ thuật viên cập nhật phiếu đại diện. Những người theo dõi thấy trạng thái chung và nhận email tiến trình khi trạng thái đổi. Không có phiếu con mới cần cập nhật riêng.

Giao diện tạo phiếu được tăng cường bằng JavaScript; chặn trùng ở máy chủ vẫn hoạt động khi tắt JavaScript. Khi SQLite bận do nhiều người gửi đồng thời, có thể hiện thông báo yêu cầu thử lại; khóa duy nhất không cho tạo hai phiếu đại diện qua luồng tạo phiếu.

## Quyền và thông tin được chia sẻ

- Người theo dõi chỉ xem nhóm sự cố, vị trí, mã phiếu, trạng thái, người phụ trách và mốc chuyển trạng thái.
- Không chia sẻ tiêu đề/mô tả riêng, danh tính/email người báo đầu tiên, phản hồi, tệp hoặc ghi chú nội bộ trong lịch sử.
- Đoán URL chưa đủ để xem tiến trình: phải là người có quyền xem phiếu gốc hoặc đã đăng ký theo dõi.
- Người theo dõi không được sửa, xóa, bình luận, phân công hay đổi trạng thái phiếu gốc.
- Khi đã có người khác theo dõi, người báo đầu tiên cũng không được tự sửa/xóa/đóng phiếu đại diện; admin/kỹ thuật viên xử lý theo phân quyền hiện có.

## Cập nhật trên Windows

Áp dụng trên mã nguồn `master` tại commit `237848b9fc70574cbb1509dd276098dfd28a756c` hoặc bản tương thích. Dừng server bằng Ctrl+C, lưu các file đang sửa. Đặt patch cùng thư mục `manage.py`.

```powershell
git status
git apply --check .\UPDATE_CHAN_PHIEU_TRUNG.patch
git apply .\UPDATE_CHAN_PHIEU_TRUNG.patch
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py runserver
```

Chỉ chạy `git apply` nếu bước `--check` thành công. Nếu có lỗi chồng thay đổi, giữ nguyên code và xử lý xung đột trước. Patch không chứa `.env`, cơ sở dữ liệu hay thông tin đăng nhập. Không cần cài thư viện mới.

Nhấn Ctrl+F5 để tải JavaScript mới. File cấu hình `.env` của bạn được giữ nguyên.

## Gom phiếu trùng đã tồn tại

Migration 0005 chỉ bổ sung cấu trúc dữ liệu, không tự gom dữ liệu đang có. Trước khi áp dụng gom phiếu cũ, dừng server và sao lưu cơ sở dữ liệu SQLite (kể cả WAL nếu vẫn còn), hoặc dùng tính năng backup của SQLite.

Xem trước:

```powershell
.\.venv\Scripts\python.exe manage.py group_open_incidents
```

Gom các nhóm đang mở theo đúng quy tắc:

```powershell
.\.venv\Scripts\python.exe manage.py group_open_incidents --apply
```

Nếu đã có phiếu đang xử lý, ưu tiên phiếu đang xử lý lâu nhất; nếu tất cả đang chờ, chọn phiếu tạo đầu tiên. Các phiếu còn lại liên kết về phiếu đại diện, không bị xóa khỏi cơ sở dữ liệu. Chủ các phiếu cũ được đăng ký theo dõi. URL chi tiết phiếu cũ chuyển đến tiến trình chung đối với người có quyền. Lệnh chạy lại không nhân đôi lượt theo dõi.

Các phiếu cũ cũng được gom khi có báo cáo mới hoặc đăng ký theo dõi cùng nhóm/vị trí. Danh sách quản lý, dashboard và báo cáo dùng `Ticket.objects` nên chỉ đếm phiếu đại diện; `Ticket.all_objects` dùng để kiểm tra bản lưu trữ.

## Email

`HELPDESK_EMAIL_MODE=console` chỉ in thông báo ra Terminal. Muốn người theo dõi nhận email thật, sử dụng cấu hình SMTP hiện có của nhóm. Người không có email vẫn xem được tiến trình khi đăng nhập. Email gửi sau khi giao dịch commit; lỗi gửi email không làm mất phiếu hay hoàn tác trạng thái. Chưa có hàng đợi tự gửi lại thư thất bại hoặc thông báo đẩy theo thời gian thực; trang tiến trình hiển thị dữ liệu mới khi tải lại.

## Điểm tích hợp

- `tickets/incident_keys.py`: nhận diện nhóm/vị trí.
- `tickets/incidents.py`: tìm, khóa, gom và theo dõi sự cố.
- `tickets/attachment_services.py`: đường ghi phiếu chính, giữ API trả về `Ticket` để tương thích các phần cũ.
- `IncidentGroup.active_key`: ràng buộc duy nhất tại cơ sở dữ liệu cho một sự cố đang mở.
- `IncidentSubscription`: mỗi tài khoản theo dõi một lần trong một nhóm.
- `Ticket.save()`: đồng bộ khóa khi đổi trạng thái/nhóm/vị trí và gửi tiến trình cho người theo dõi; tránh mở lại một phiếu cũ khi đã có đợt mới đang mở cùng vị trí.
- Không cập nhật trạng thái/nhóm/vị trí bằng `QuerySet.update()`, `bulk_update()` hoặc SQL trực tiếp: các cách đó bỏ qua lịch sử, đồng bộ nhóm và gửi thông báo. Dùng các phương thức nghiệp vụ sẵn có.

## Kiểm thử

```powershell
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test kb accounts tickets notifications
```

Đã chạy 349 bài trên Python 3.12.16, Django 6.1.2: 322 bài cũ và 27 bài mới. Ba tình huống kiểm thử cũ về tên tệp/quyền tải và vòng lặp cấu hình email được đổi dữ liệu sang các vị trí khác nhau để tiếp tục kiểm thử những sự cố riêng, giữ nguyên các kiểm tra bảo mật/tệp/email.

Bao phủ: cảnh báo trùng, gửi lại khi không dùng JavaScript, theo dõi không nhập lại nội dung, phân biệt cơ sở/nhóm, mở đợt mới sau giải quyết/đóng, phân quyền, thông tin riêng, email sau commit/rollback, gom dữ liệu cũ và hai yêu cầu tạo phiếu đồng thời. Đã kiểm tra cú pháp JavaScript và mô phỏng cảnh báo, đổi phòng, phản hồi cũ đến chậm, lựa chọn trống và lỗi mạng; chưa thực hiện được kiểm thử trình duyệt Chromium đầy đủ trong môi trường này.
