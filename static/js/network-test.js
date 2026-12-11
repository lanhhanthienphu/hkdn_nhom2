(() => {
    const el = id => document.getElementById(id);
    const keys = ['down', 'up', 'lat', 'jit'];
    const limits = ['minD', 'minU', 'maxL', 'maxJ'];
    const SPEED_STOPS = [0, 5, 25, 100, 350, 1000];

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

    function diagnose(v, t) {
        const notes = [];
        if (v.down < t.minD) notes.push('Tải xuống dưới ' + t.minD + ' Mbps. Video có thể bị gián đoạn. Thử dừng tải tệp trên các thiết bị dùng chung mạng.');
        if (v.up < t.minU) notes.push('Tải lên dưới ' + t.minU + ' Mbps. Camera khi họp có thể bị mờ. Tạm dừng đồng bộ đám mây rồi đo lại.');
        if (v.lat > t.maxL) notes.push('Độ trễ vượt ' + t.maxL + ' ms. Cuộc gọi hoặc trò chơi có thể phản hồi chậm. Thử đo lại bằng dây LAN.');
        if (v.jit > t.maxJ) notes.push('Jitter vượt ' + t.maxJ + ' ms. Âm thanh có thể bị ngắt quãng. Thử đến gần điểm Wi-Fi và so sánh kết quả.');
        return notes;
    }

    let busy = false,
        failures = 0,
        alarm = false,
        timer;

    async function transfer(size, body) {
        const url = 'https://speed.cloudflare.com/' + (body ? '__up' : '__down?bytes=' + size);
        const controller = new AbortController();
        const timeout = setTimeout(() => controller.abort(), 25000);
        try {
            const start = performance.now();
            const res = await fetch(url, {
                method: body ? 'POST' : 'GET',
                body,
                cache: 'no-store',
                credentials: 'omit',
                signal: controller.signal
            });
            if (!res.ok) throw Error('HTTP ' + res.status);
            const bytes = (await res.arrayBuffer()).byteLength;
            if (!body && bytes !== size) throw Error('Kích thước mẫu tải xuống không hợp lệ');
            return Math.max(performance.now() - start, 0.01);
        } finally {
            clearTimeout(timeout);
        }
    }

    async function throughput(key, size) {
        const body = key === 'up' ? new Uint8Array(size) : undefined;
        if (body)
            for (let i = 0; i < size; i += 65536) crypto.getRandomValues(body.subarray(i, i + 65536));
        const samples = [];
        for (let i = 1; i <= 3; i++) {
            el('speedType').textContent = body ? 'UPLOAD' : 'DOWNLOAD';
            el('phase').textContent = (body ? 'Đang tải lên ' : 'Đang tải xuống ') + i + '/3';
            const elapsed = await transfer(size, body);
            const rate = (size * 8) / (1000 * elapsed);
            samples.push(rate);
            if (Number.isFinite(rate) && rate >= 0) showSpeed(rate);
        }
        const value = median(samples);
        if (Number.isFinite(value) && value >= 0) showSpeed(value);
        el(key).textContent = value.toFixed(2);
        return value;
    }

    function inform(title, message) {
        if (el('notify').checked && window.Notification && Notification.permission === 'granted') {
            try {
                new Notification(title, {
                    body: message,
                    tag: 'helpdesk-network'
                });
            } catch {
                el('notice').textContent = 'Thiết bị chỉ hỗ trợ cảnh báo trên trang này.';
            }
        }
    }

    function schedule() {
        clearTimeout(timer);
        if (el('auto').checked) timer = setTimeout(run, Number(el('interval').value) * 60000);
    }

    async function run() {
        if (busy) return;
        if (!el('limits').reportValidity()) {
            el('auto').checked = false;
            return;
        }
        busy = true;
        el('askNetwork').hidden = true;
        el('review').hidden = true;
        clearTimeout(timer);
        el('go').disabled = true;
        const t = Object.fromEntries(limits.map(k => [k, Number(el(k).value)]));
        keys.forEach(k => el(k).textContent = '—');
        el('speedType').textContent = 'ĐANG KHỞI ĐỘNG';
        showSpeed(0, true);
        el('phase').textContent = 'Đang kiểm tra độ trễ';
        const v = {};
        let notes = [],
            error = '';
        try {
            await transfer(0);
            const times = [];
            for (let i = 0; i < 8; i++) times.push(await transfer(0));
            v.lat = median(times);
            v.jit = times.slice(1).reduce((s, x, i) => s + Math.abs(x - times[i]), 0) / 7;
            for (const k of ['lat', 'jit']) el(k).textContent = v[k].toFixed(2);
            v.down = await throughput('down', 4000000);
            v.up = await throughput('up', 2000000);
        } catch (e) {
            error = navigator.onLine
                ? 'Không hoàn tất phép đo. Kiểm tra kết nối, khả năng truy cập Cloudflare hoặc tiện ích chặn yêu cầu rồi thử lại. ' + e.message
                : 'Thiết bị đang ngoại tuyến. Kiểm tra Wi-Fi hoặc dây mạng.';
        }
        notes = diagnose(v, t);
        if (error) notes.unshift(error);
        const bad = notes.length > 0;
        const title = error ? 'Đo chưa đầy đủ' : bad ? 'Cảnh báo chất lượng mạng' : alarm ? 'Kết nối đã phục hồi' : 'Đạt các ngưỡng đã chọn';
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
                'Hãy phân tích kết quả SpeedTest, giải thích tác động và đề xuất cách kiểm tra.',
                'Tải xuống ' + v.down.toFixed(2) + ' Mbps (tối thiểu ' + t.minD + ').',
                'Tải lên ' + v.up.toFixed(2) + ' Mbps (tối thiểu ' + t.minU + ').',
                'Độ trễ HTTP ' + v.lat.toFixed(2) + ' ms (tối đa ' + t.maxL + ').',
                'Jitter ' + v.jit.toFixed(2) + ' ms (tối đa ' + t.maxJ + ').'
            ].join(' ');
            el('askNetwork').hidden = false;
            el('review').hidden = false;
        }
        failures = bad ? failures + 1 : 0;
        if (failures >= 2 && !alarm) {
            alarm = true;
            inform(title, notes.join(' '));
        }
        if (!bad && alarm) {
            alarm = false;
            inform(title, 'Các chỉ số đã trở về ngưỡng đã chọn.');
        }
        const rows = el('historyRows');
        const emptyRow = rows.querySelector('.empty-history');
        if (emptyRow) emptyRow.remove();
        const row = rows.insertRow(0);
        for (const val of [new Date().toLocaleTimeString('vi-VN'), ...keys.map(k => v[k]?.toFixed(2) ?? '—'), title]) row.insertCell().textContent = val;
        if (rows.rows.length > 10) rows.deleteRow(10);
        el('speedType').textContent = error ? 'ĐO THẤT BẠI' : 'HOÀN TẤT';
        if (error) showSpeed(0, true);
        else showSpeed(v.up);
        el('phase').textContent = error ? 'Phép đo bị gián đoạn' : 'Đã đo xong · Kết quả được cập nhật ở các chỉ số bên dưới';
        el('go').disabled = false;
        busy = false;
        schedule();
    }

    el('go').onclick = run;
    el('auto').onchange = () => el('auto').checked ? run() : schedule();
    el('interval').onchange = schedule;
    el('notify').onchange = async () => {
        if (!el('notify').checked) return;
        try {
            if (!window.Notification || await Notification.requestPermission() !== 'granted') throw Error();
            el('notice').textContent = 'Đã bật thông báo trên máy.';
        } catch {
            el('notify').checked = false;
            el('notice').textContent = 'Hãy dùng HTTPS hoặc localhost và cấp quyền thông báo. Cảnh báo trên trang vẫn hoạt động.';
        }
    };
})();
