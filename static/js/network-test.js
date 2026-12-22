(() => {
    const el = id => document.getElementById(id);
    const keys = ['down', 'up', 'lat', 'jit'];
    const SPEED_STOPS = [0, 5, 25, 100, 350, 1000];
    const DEFAULT_LIMITS = { minD: 10, minU: 3, maxL: 100, maxJ: 30 };

    const PING_WARMUP = 2;
    const PING_SAMPLES = 10;
    const PARALLEL_STREAMS = 3;
    const DOWNLOAD_SIZE_PER_STREAM = 5000000; // 5 MB x 3 = 15 MB
    const UPLOAD_SIZE_PER_STREAM = 2500000;   // 2.5 MB x 3 = 7.5 MB

    let currentSpeed = 0;
    let targetSpeed = 0;
    let rafId = null;

    function speedToFill(speedVal) {
        const safe = Number.isFinite(speedVal) ? Math.max(0, speedVal) : 0;
        const lastIdx = SPEED_STOPS.length - 1;
        if (safe >= SPEED_STOPS[lastIdx]) return 100;

        for (let i = 0; i < lastIdx; i++) {
            const low = SPEED_STOPS[i];
            const high = SPEED_STOPS[i + 1];
            if (safe <= high) {
                const segRatio = (safe - low) / (high - low);
                return ((i + segRatio) / lastIdx) * 100;
            }
        }
        return 0;
    }

    function applyGaugeFrame(speedVal) {
        const safeSpeed = Number.isFinite(speedVal) ? Math.max(0, speedVal) : 0;
        const fill = speedToFill(safeSpeed);

        el('speed').textContent = safeSpeed.toFixed(1);
        el('nt').style.setProperty('--fill', fill + '%');

        const gauge = el('gaugeProgress');
        if (gauge) gauge.style.strokeDashoffset = String(100 - fill);
    }

    function animateGauge() {
        const diff = targetSpeed - currentSpeed;
        if (Math.abs(diff) < 0.05) {
            currentSpeed = targetSpeed;
            applyGaugeFrame(currentSpeed);
            rafId = null;
            return;
        }
        currentSpeed += diff * 0.18;
        applyGaugeFrame(currentSpeed);
        rafId = requestAnimationFrame(animateGauge);
    }

    function showSpeed(n, instant = false) {
        targetSpeed = Number.isFinite(n) ? Math.max(0, n) : 0;
        if (instant) {
            if (rafId) cancelAnimationFrame(rafId);
            rafId = null;
            currentSpeed = targetSpeed;
            applyGaugeFrame(currentSpeed);
            return;
        }
        if (!rafId) rafId = requestAnimationFrame(animateGauge);
    }

    function median(values) {
        const sorted = [...values].sort((a, b) => a - b);
        const middle = Math.floor(sorted.length / 2);
        return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
    }

    const _ = window.gettext || ((s) => s);
    function diagnose(v, t) {
        const notes = [];
        if (v.down < t.minD) notes.push(_('Tải xuống dưới ngưỡng khuyến nghị. Video có thể bị gián đoạn. Thử dừng tải tệp trên các thiết bị dùng chung mạng.'));
        if (v.up < t.minU) notes.push(_('Tải lên dưới ngưỡng khuyến nghị. Camera khi họp có thể bị mờ. Tạm dừng đồng bộ đám mây rồi đo lại.'));
        if (v.lat > t.maxL) notes.push(_('Độ trễ cao. Cuộc gọi hoặc trò chơi có thể phản hồi chậm. Thử đo lại bằng dây LAN.'));
        if (v.jit > t.maxJ) notes.push(_('Jitter cao. Âm thanh có thể bị ngắt quãng. Thử đến gần điểm Wi-Fi và so sánh kết quả.'));
        return notes;
    }

    let busy = false;

    async function pingOnce() {
        const controller = new AbortController();
        const timeout = setTimeout(() => controller.abort(), 10000);
        try {
            const start = performance.now();
            const res = await fetch('https://speed.cloudflare.com/__down?bytes=0&_=' + Math.random(), {
                method: 'GET',
                cache: 'no-store',
                credentials: 'omit',
                signal: controller.signal
            });
            if (!res.ok) throw Error('HTTP ' + res.status);
            await res.arrayBuffer();
            return Math.max(performance.now() - start, 0.01);
        } finally {
            clearTimeout(timeout);
        }
    }

    async function singleTransfer(key, size, body) {
        const url = key === 'up'
            ? 'https://speed.cloudflare.com/__up?_=' + Math.random()
            : 'https://speed.cloudflare.com/__down?bytes=' + size + '&_=' + Math.random();
        const controller = new AbortController();
        const timeout = setTimeout(() => controller.abort(), 25000);
        try {
            const res = await fetch(url, {
                method: key === 'up' ? 'POST' : 'GET',
                body,
                cache: 'no-store',
                credentials: 'omit',
                signal: controller.signal
            });
            if (!res.ok) throw Error('HTTP ' + res.status);
            const bytes = (await res.arrayBuffer()).byteLength;
            if (key === 'down' && bytes !== size) throw Error(_('Kích thước mẫu tải xuống không hợp lệ'));
            return size;
        } finally {
            clearTimeout(timeout);
        }
    }

    async function parallelThroughput(key, sizePerStream) {
        el('speedType').textContent = key === 'up' ? 'UPLOAD' : 'DOWNLOAD';
        el('phase').textContent = (key === 'up' ? _('Đang tải lên đa luồng') : _('Đang tải xuống đa luồng')) + ` (${PARALLEL_STREAMS})`;

        let body;
        if (key === 'up') {
            body = new Uint8Array(sizePerStream);
            for (let i = 0; i < sizePerStream; i += 65536) {
                crypto.getRandomValues(body.subarray(i, i + 65536));
            }
        }

        const start = performance.now();
        let completedBytes = 0;

        const tasks = Array.from({ length: PARALLEL_STREAMS }, () =>
            singleTransfer(key, sizePerStream, body).then(bytes => {
                completedBytes += bytes;
                const elapsed = Math.max(performance.now() - start, 1);
                const liveRate = (completedBytes * 8) / (1000 * elapsed);
                if (Number.isFinite(liveRate) && liveRate >= 0) showSpeed(liveRate);
                return bytes;
            })
        );

        await Promise.all(tasks);
        const totalElapsed = Math.max(performance.now() - start, 1);
        const finalRate = (completedBytes * 8) / (1000 * totalElapsed);

        if (Number.isFinite(finalRate) && finalRate >= 0) showSpeed(finalRate);
        el(key).textContent = finalRate.toFixed(2);
        return finalRate;
    }

    async function run() {
        if (busy) return;
        busy = true;
        el('askNetwork').hidden = true;
        el('review').hidden = true;
        el('go').disabled = true;
        keys.forEach(k => el(k).textContent = '—');
        el('speedType').textContent = _('ĐANG KHỞI ĐỘNG');
        showSpeed(0, true);
        el('phase').textContent = _('Đang khởi tạo kết nối (warm-up)...');

        const v = {};
        let notes = [],
            error = '';
        try {
            // Warm-up để mở sẵn kết nối HTTP/2 Keep-Alive
            for (let i = 0; i < PING_WARMUP; i++) {
                await pingOnce();
            }

            el('phase').textContent = _('Đang kiểm tra độ trễ (10 mẫu)');
            const times = [];
            for (let i = 0; i < PING_SAMPLES; i++) {
                times.push(await pingOnce());
            }

            // Lấy giá trị nhỏ nhất để loại bỏ độ trễ spike từ trình duyệt
            v.lat = Math.min(...times);

            // Tính Jitter bằng trung vị chênh lệch tuyệt đối liên tiếp để chống nhiễu
            const diffs = [];
            for (let i = 1; i < times.length; i++) {
                diffs.push(Math.abs(times[i] - times[i - 1]));
            }
            v.jit = median(diffs);

            for (const k of ['lat', 'jit']) el(k).textContent = v[k].toFixed(2);

            v.down = await parallelThroughput('down', DOWNLOAD_SIZE_PER_STREAM);
            v.up = await parallelThroughput('up', UPLOAD_SIZE_PER_STREAM);
        } catch (e) {
            error = navigator.onLine
                ? _('Không hoàn tất phép đo. Kiểm tra kết nối, khả năng truy cập Cloudflare hoặc tiện ích chặn yêu cầu rồi thử lại.') + ' ' + e.message
                : _('Thiết bị đang ngoại tuyến. Kiểm tra Wi-Fi hoặc dây mạng.');
        }

        notes = error ? [error] : diagnose(v, DEFAULT_LIMITS);
        const bad = notes.length > 0;
        const title = error ? _('Đo chưa đầy đủ') : bad ? _('Chất lượng mạng cần lưu ý') : _('Kết nối ổn định');
        const box = el('diagnosis');
        el('result').className = bad ? 'bad' : 'good';
        const heading = document.createElement('h2');
        heading.textContent = title;
        box.replaceChildren(heading);
        for (const note of notes) {
            const p = document.createElement('p');
            p.textContent = note;
            box.append(p);
        }

        if (!error) {
            el('askNetwork').dataset.chatbotPrompt = [
                _('Hãy phân tích kết quả SpeedTest, giải thích tác động và đề xuất cách kiểm tra.'),
                `${_('Tải xuống')} ${v.down.toFixed(2)} Mbps.`,
                `${_('Tải lên')} ${v.up.toFixed(2)} Mbps.`,
                `${_('Độ trễ HTTP')} ${v.lat.toFixed(2)} ms.`,
                `Jitter ${v.jit.toFixed(2)} ms.`
            ].join(' ');
            el('askNetwork').hidden = false;
            el('review').hidden = false;
        }

        const rows = el('historyRows');
        const emptyRow = rows.querySelector('.empty-history');
        if (emptyRow) emptyRow.remove();
        const row = rows.insertRow(0);
        for (const val of [new Date().toLocaleTimeString(), ...keys.map(k => v[k]?.toFixed(2) ?? '—'), title]) {
            row.insertCell().textContent = val;
        }
        if (rows.rows.length > 10) rows.deleteRow(10);

        el('speedType').textContent = error ? _('ĐO THẤT BẠI') : _('HOÀN TẤT');
        if (error) showSpeed(0, true);
        else showSpeed(v.up);
        el('phase').textContent = error ? _('Phép đo bị gián đoạn') : _('Đã đo xong · Kết quả được cập nhật ở các chỉ số bên dưới');
        el('go').disabled = false;
        busy = false;
    }

    el('go').onclick = run;
})();
