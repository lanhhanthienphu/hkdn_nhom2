/**
 * dashboard-charts.js
 * Khởi tạo và tương tác 4 biểu đồ Chart.js trên Admin Dashboard
 * Dùng dữ liệu thực tế truyền an toàn qua Django json_script, tự động đổi màu theo Dark/Light Mode.
 */

let timeSeriesChartInstance = null;
let currentChartData = null;
const dashboardChartInstances = {
    status: null,
    priority: null,
    timeSeries: null,
    network: null,
};

function getDashboardChartTheme() {
    const isDark = document.documentElement.dataset.theme === 'dark';
    return {
        isDark,
        gridColor: isDark ? 'rgba(148, 163, 184, 0.14)' : '#f1f5f9',
        tickColor: isDark ? '#94a8c2' : '#64748b',
        labelColor: isDark ? '#cbd7e6' : '#334155',
        surfaceBorder: isDark ? '#111c2e' : '#ffffff',
        tooltipBg: isDark ? '#091322' : '#0f172a',
        tooltipBorder: isDark ? '#2b405f' : 'transparent',
        lineColor: isDark ? '#38bdf8' : '#2563eb',
        lineFillTop: isDark ? 'rgba(56, 189, 248, 0.24)' : 'rgba(37, 99, 235, 0.18)',
        lineFillBottom: isDark ? 'rgba(56, 189, 248, 0.0)' : 'rgba(37, 99, 235, 0.0)',
    };
}

function applyDashboardChartsTheme() {
    const palette = getDashboardChartTheme();

    if (dashboardChartInstances.status) {
        const c = dashboardChartInstances.status;
        c.data.datasets[0].borderColor = palette.surfaceBorder;
        c.options.plugins.legend.labels.color = palette.labelColor;
        c.options.plugins.tooltip.backgroundColor = palette.tooltipBg;
        c.options.plugins.tooltip.borderColor = palette.tooltipBorder;
        c.update('none');
    }

    if (dashboardChartInstances.priority) {
        const c = dashboardChartInstances.priority;
        c.options.scales.y.ticks.color = palette.tickColor;
        c.options.scales.y.grid.color = palette.gridColor;
        c.options.scales.x.ticks.color = palette.tickColor;
        c.options.plugins.tooltip.backgroundColor = palette.tooltipBg;
        c.options.plugins.tooltip.borderColor = palette.tooltipBorder;
        c.update('none');
    }

    if (dashboardChartInstances.timeSeries) {
        const c = dashboardChartInstances.timeSeries;
        const ctx = c.ctx;
        const gradient = ctx.createLinearGradient(0, 0, 0, 260);
        gradient.addColorStop(0, palette.lineFillTop);
        gradient.addColorStop(1, palette.lineFillBottom);

        const ds = c.data.datasets[0];
        ds.borderColor = palette.lineColor;
        ds.backgroundColor = gradient;
        ds.pointBorderColor = palette.surfaceBorder;
        ds.pointBackgroundColor = palette.lineColor;

        c.options.scales.y.ticks.color = palette.tickColor;
        c.options.scales.y.grid.color = palette.gridColor;
        c.options.scales.x.ticks.color = palette.tickColor;
        c.options.plugins.tooltip.backgroundColor = palette.tooltipBg;
        c.options.plugins.tooltip.borderColor = palette.tooltipBorder;
        c.update('none');
    }

    if (dashboardChartInstances.network) {
        const c = dashboardChartInstances.network;
        c.options.scales.x.ticks.color = palette.tickColor;
        c.options.scales.x.grid.color = palette.gridColor;
        c.options.scales.y.ticks.color = palette.labelColor;
        c.options.plugins.tooltip.backgroundColor = palette.tooltipBg;
        c.options.plugins.tooltip.borderColor = palette.tooltipBorder;
        c.update('none');
    }
}

document.addEventListener('helpdesk:themechange', applyDashboardChartsTheme);

function initDashboardCharts(data) {
    if (!data || !data.has_data || typeof Chart === 'undefined') {
        return;
    }
    currentChartData = data;
    const palette = getDashboardChartTheme();

    const baseTooltip = {
        backgroundColor: palette.tooltipBg,
        borderColor: palette.tooltipBorder,
        borderWidth: 1,
        titleColor: '#f8fafc',
        bodyColor: '#e2e8f0',
        padding: 10,
        cornerRadius: 8,
        displayColors: true,
    };

    // 1. Doughnut Chart: Trạng thái Ticket
    const elStatus = document.getElementById('statusChart');
    if (elStatus && data.status) {
        dashboardChartInstances.status = new Chart(elStatus.getContext('2d'), {
            type: 'doughnut',
            data: {
                labels: data.status.labels,
                datasets: [{
                    data: data.status.data,
                    backgroundColor: data.status.colors,
                    borderWidth: 2,
                    borderColor: palette.surfaceBorder,
                    hoverOffset: 4,
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                cutout: '68%',
                plugins: {
                    legend: {
                        position: 'bottom',
                        labels: {
                            boxWidth: 10,
                            usePointStyle: true,
                            pointStyle: 'circle',
                            color: palette.labelColor,
                            font: { size: 11.5 },
                            padding: 14,
                        }
                    },
                    tooltip: {
                        ...baseTooltip,
                        callbacks: {
                            label: (ctx) => ` ${ctx.label}: ${ctx.raw} ticket`,
                        }
                    }
                }
            }
        });
    }

    // 2. Bar Chart: Mức độ ưu tiên
    const elPriority = document.getElementById('priorityChart');
    if (elPriority && data.priority) {
        dashboardChartInstances.priority = new Chart(elPriority.getContext('2d'), {
            type: 'bar',
            data: {
                labels: data.priority.labels,
                datasets: [{
                    label: 'Số ticket',
                    data: data.priority.data,
                    backgroundColor: data.priority.colors,
                    borderRadius: 6,
                    borderSkipped: false,
                    maxBarThickness: 42,
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        ...baseTooltip,
                        callbacks: {
                            label: (ctx) => ` ${ctx.raw} ticket`,
                        }
                    }
                },
                scales: {
                    y: {
                        beginAtZero: true,
                        ticks: { precision: 0, color: palette.tickColor, font: { size: 11 } },
                        grid: { color: palette.gridColor, drawBorder: false },
                        border: { display: false },
                    },
                    x: {
                        ticks: { color: palette.tickColor, font: { size: 11 } },
                        grid: { display: false },
                        border: { display: false },
                    }
                }
            }
        });
    }

    // 3. Line Chart: Xu hướng theo thời gian
    const elTime = document.getElementById('timeSeriesChart');
    if (elTime && data.time_series) {
        const initialRange = data.time_series.days_7 || { labels: [], data: [] };
        const ctx = elTime.getContext('2d');
        const gradient = ctx.createLinearGradient(0, 0, 0, 260);
        gradient.addColorStop(0, palette.lineFillTop);
        gradient.addColorStop(1, palette.lineFillBottom);

        timeSeriesChartInstance = new Chart(ctx, {
            type: 'line',
            data: {
                labels: initialRange.labels,
                datasets: [{
                    label: 'Ticket phát sinh',
                    data: initialRange.data,
                    borderColor: palette.lineColor,
                    borderWidth: 2.25,
                    backgroundColor: gradient,
                    tension: 0.35,
                    fill: true,
                    pointRadius: 3.5,
                    pointHoverRadius: 6,
                    pointBorderColor: palette.surfaceBorder,
                    pointBorderWidth: 1.5,
                    pointBackgroundColor: palette.lineColor,
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                interaction: { mode: 'index', intersect: false },
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        ...baseTooltip,
                        callbacks: {
                            label: (ctx) => ` ${ctx.raw} ticket`,
                        }
                    }
                },
                scales: {
                    y: {
                        beginAtZero: true,
                        ticks: { precision: 0, color: palette.tickColor, font: { size: 11 } },
                        grid: { color: palette.gridColor },
                        border: { display: false },
                    },
                    x: {
                        ticks: { color: palette.tickColor, font: { size: 11 } },
                        grid: { display: false },
                        border: { display: false },
                    }
                }
            }
        });
        dashboardChartInstances.timeSeries = timeSeriesChartInstance;
    }

    // 4. Horizontal Bar Chart: Nhóm sự cố
    const elNetwork = document.getElementById('networkTypeChart');
    if (elNetwork && data.category) {
        dashboardChartInstances.network = new Chart(elNetwork.getContext('2d'), {
            type: 'bar',
            data: {
                labels: data.category.labels,
                datasets: [{
                    label: 'Số ticket',
                    data: data.category.data,
                    backgroundColor: data.category.colors || [
                        '#2563eb', '#8b5cf6', '#0d9488', '#ea580c', '#64748b'
                    ],
                    borderRadius: 6,
                    borderSkipped: false,
                    maxBarThickness: 22,
                }]
            },
            options: {
                indexAxis: 'y',
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        ...baseTooltip,
                        callbacks: {
                            label: (ctx) => ` ${ctx.raw} ticket`,
                        }
                    }
                },
                scales: {
                    x: {
                        beginAtZero: true,
                        ticks: { precision: 0, color: palette.tickColor, font: { size: 11 } },
                        grid: { color: palette.gridColor },
                        border: { display: false },
                    },
                    y: {
                        ticks: { color: palette.labelColor, font: { size: 11.5 } },
                        grid: { display: false },
                        border: { display: false },
                    }
                }
            }
        });
    }
}

/**
 * Chuyển đổi bộ lọc thời gian: 7 ngày, 30 ngày, theo tháng
 */
function switchTimeRange(rangeKey) {
    if (!timeSeriesChartInstance || !currentChartData || !currentChartData.time_series) {
        return;
    }

    const btn7d = document.getElementById('btn7d');
    const btn30d = document.getElementById('btn30d');
    const btnMonths = document.getElementById('btnMonths');

    if (btn7d) btn7d.classList.remove('active');
    if (btn30d) btn30d.classList.remove('active');
    if (btnMonths) btnMonths.classList.remove('active');

    let targetData = null;
    if (rangeKey === 'days_7') {
        if (btn7d) btn7d.classList.add('active');
        targetData = currentChartData.time_series.days_7;
    } else if (rangeKey === 'days_30') {
        if (btn30d) btn30d.classList.add('active');
        targetData = currentChartData.time_series.days_30;
    } else if (rangeKey === 'months') {
        if (btnMonths) btnMonths.classList.add('active');
        targetData = currentChartData.time_series.months;
    }

    if (targetData) {
        timeSeriesChartInstance.data.labels = targetData.labels;
        timeSeriesChartInstance.data.datasets[0].data = targetData.data;
        timeSeriesChartInstance.update();
    }
}
