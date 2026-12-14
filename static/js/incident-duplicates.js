// Advisory lookup; the server repeats the check transactionally on every POST.
document.addEventListener('DOMContentLoaded', () => {
    const warning = document.querySelector('[data-incident-warning]');
    if (!warning) return;
    const form = warning.closest('form');
    let controller;
    let generation = 0;
    const check = async () => {
        const current = ++generation;
        if (controller) controller.abort();
        warning.hidden = true;
        const values = new URLSearchParams();
        for (const name of ['category', 'building', 'location']) values.set(name, form.elements[name]?.value || '');
        if (!values.get('category') || !values.get('location')) return;
        controller = new AbortController();
        try {
            const response = await fetch(`${warning.dataset.checkUrl}?${values}`, {
                credentials: 'same-origin', signal: controller.signal, headers: {'Accept': 'application/json'},
            });
            if (!response.ok) return;
            const result = await response.json();
            if (current !== generation || !result.duplicate) return;
            warning.querySelector('[data-incident-message]').textContent = `${result.message} (${result.code})`;
            warning.hidden = false;
        } catch (error) {
            // A failed advisory lookup must not stop the normal form. The
            // authoritative POST still prevents duplicates without JavaScript.
        }
    };
    for (const name of ['category', 'building', 'location']) form.elements[name]?.addEventListener('change', check);
    window.addEventListener('pageshow', check);
    check();
});
