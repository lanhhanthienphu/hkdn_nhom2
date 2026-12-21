# Hướng dẫn triển khai lên VPS Ubuntu 24.04 (`helpdesk-n2.cv`)

## 1. Chuẩn bị hệ thống & 2 GB Swap (chạy với quyền `root`)

```bash
fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
echo '/swapfile none swap sw 0 0' >> /etc/fstab
apt update && apt upgrade -y
apt install -y python3-venv python3-pip git nginx certbot python3-certbot-nginx ufw
```

## 2. Kéo code & cài thư viện

```bash
mkdir -p /var/www
git clone https://github.com/lanhhanthienphu/hkdn_nhom2.git /var/www/hkdn_nhom2
cd /var/www/hkdn_nhom2
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements-prod.txt
```

## 3. Tạo file `.env` production

Tạo khóa bí mật ngẫu nhiên rồi copy cấu hình mẫu:

```bash
cp .env.example .env
.venv/bin/python -c "import secrets; print('DJANGO_SECRET_KEY=' + secrets.token_urlsafe(50))"
```

Mở `.env` (`nano /var/www/hkdn_nhom2/.env`) và chỉnh các dòng quan trọng sau (giữ `DJANGO_SECURE_SSL=False` cho đến khi cài xong SSL ở bước 6):

```env
DJANGO_SECRET_KEY=<dán chuỗi vừa sinh ở trên>
DJANGO_DEBUG=False
DJANGO_ALLOWED_HOSTS=helpdesk-n2.cv,www.helpdesk-n2.cv,180.93.120.2
DJANGO_CSRF_TRUSTED_ORIGINS=https://helpdesk-n2.cv,https://www.helpdesk-n2.cv,http://helpdesk-n2.cv,http://www.helpdesk-n2.cv
DJANGO_SECURE_SSL=False
HELPDESK_BASE_URL=https://helpdesk-n2.cv
```

*(Điền thêm `HELPDESK_EMAIL_MODE=smtp` + Gmail App Password và `DEPLOY_API_KEY` nếu cần bật chatbot DeepSeek AI.)*

## 4. Khởi tạo Database, Static & quyền thư mục

```bash
cd /var/www/hkdn_nhom2
.venv/bin/python manage.py migrate
.venv/bin/python manage.py collectstatic --noinput
.venv/bin/python manage.py createsuperuser
.venv/bin/python manage.py seed_kb_demo --publish
chown -R www-data:www-data /var/www/hkdn_nhom2
chmod 600 /var/www/hkdn_nhom2/.env
```

## 5. Bật Gunicorn (`systemd`) & Nginx

```bash
cp /var/www/hkdn_nhom2/deploy/helpdesk.service /etc/systemd/system/helpdesk.service
systemctl daemon-reload
systemctl enable --now helpdesk
systemctl status helpdesk

cp /var/www/hkdn_nhom2/deploy/nginx-helpdesk.conf /etc/nginx/sites-available/helpdesk
ln -sf /etc/nginx/sites-available/helpdesk /etc/nginx/sites-enabled/helpdesk
rm -f /etc/nginx/sites-enabled/default
nginx -t && systemctl reload nginx

ufw allow OpenSSH
ufw allow 'Nginx Full'
ufw --force enable
```

## 6. Cài SSL HTTPS miễn phí (sau khi Cloudflare đã Active & giữ DNS only màu xám)

```bash
certbot --nginx -d helpdesk-n2.cv -d www.helpdesk-n2.cv
```

Sau khi Certbot cấp chứng chỉ thành công:
1. Mở `.env` (`nano /var/www/hkdn_nhom2/.env`) đổi `DJANGO_SECURE_SSL=True`, bỏ `http://...` khỏi `DJANGO_CSRF_TRUSTED_ORIGINS`, rồi chạy:
   ```bash
   systemctl restart helpdesk
   ```
2. Vào Cloudflare → **DNS** bật đám mây **cam (`Proxied`)** cho 2 bản ghi `A`, và vào **SSL/TLS → Overview** chọn chế độ **Full (strict)**.

## 7. Cập nhật code mới về sau

```bash
cd /var/www/hkdn_nhom2
sudo -u www-data git pull
sudo -u www-data .venv/bin/pip install -r requirements-prod.txt
sudo -u www-data .venv/bin/python manage.py migrate
sudo -u www-data .venv/bin/python manage.py collectstatic --noinput
systemctl restart helpdesk
```
