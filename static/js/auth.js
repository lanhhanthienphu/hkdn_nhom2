document.addEventListener("DOMContentLoaded", () => {
    const _ = window.gettext || ((s) => s);
    const EYE_OPEN_SVG =
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
        '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7Z"/>' +
        '<circle cx="12" cy="12" r="3"/>' +
        "</svg>";

    const EYE_CLOSED_SVG =
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
        '<path d="M9.88 9.88a3 3 0 1 0 4.24 4.24"/>' +
        '<path d="M10.73 5.08A10.43 10.43 0 0 1 12 5c6.5 0 10 7 10 7a13.16 13.16 0 0 1-1.67 2.68"/>' +
        '<path d="M6.61 6.61A13.53 13.53 0 0 0 2 12s3.5 7 10 7a9.74 9.74 0 0 0 5.39-1.61"/>' +
        '<line x1="2" y1="2" x2="22" y2="22"/>' +
        "</svg>";

    // 1. Toggle password visibility with accessible SVG icon
    document.querySelectorAll("[data-password-toggle]").forEach((button) => {
        const input = document.getElementById(button.dataset.passwordToggle);
        if (!input) return;

        const baseLabel = (button.getAttribute("aria-label") || "mật khẩu").replace(/^Hiện\s+/i, "");
        button.innerHTML = EYE_OPEN_SVG;
        button.hidden = false;

        button.addEventListener("click", () => {
            const reveal = input.type === "password";
            input.type = reveal ? "text" : "password";
            button.innerHTML = reveal ? EYE_CLOSED_SVG : EYE_OPEN_SVG;
            button.setAttribute("aria-pressed", String(reveal));
            button.setAttribute("aria-label", reveal ? _("Ẩn mật khẩu") : _("Hiện mật khẩu"));
            button.setAttribute("title", reveal ? _("Ẩn mật khẩu") : _("Hiện mật khẩu"));
        });
    });

    // 2. Focus Django validation summary for keyboard & screen-reader users
    const errors = document.querySelector("[data-error-summary]");
    if (errors) {
        errors.focus();
    }

    // 3. Submit loading state to prevent double submissions
    document.querySelectorAll("form.auth-form").forEach((form) => {
        const submitBtn = form.querySelector('button[type="submit"], .auth-submit');
        if (!submitBtn) return;

        const initialHtml = submitBtn.innerHTML;
        form.addEventListener("submit", () => {
            if (!form.checkValidity()) return;
            submitBtn.disabled = true;
            submitBtn.classList.add("is-loading");
            submitBtn.innerHTML =
                '<span class="auth-spinner" aria-hidden="true"></span>' +
                `<span>${_("Đang xử lý...")}</span>`;
        });

        window.addEventListener("pageshow", () => {
            submitBtn.disabled = false;
            submitBtn.classList.remove("is-loading");
            submitBtn.innerHTML = initialHtml;
        });
    });
});
